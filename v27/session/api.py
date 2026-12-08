"""Pure API-shape helpers for V27 session control contracts.

N0 intentionally stops at validation, canonicalization, and cursor semantics.
It does not implement the N1 runtime coordinator or talk to V24.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v27.session.models import (
    CONTRACT_VERSION,
    Cursor,
    Error,
    FrozenMap,
    RespondRequest,
    ResponseEnvelope,
    StartRequest,
    SteerRequest,
    CancelRequest,
    WaitRequest,
    Wake,
    canonical_digest,
    canonical_json_bytes,
    freeze_json,
    thaw_json,
)

CURSOR_EVALUATIONS = frozenset({"accepted", "redirected", "cursor_stale", "cursor_expired"})


def public_canonical_payload(request: Any) -> dict[str, Any]:
    """Return the canonical public payload; request keys are lookup keys, not payload."""
    if isinstance(request, StartRequest):
        payload: dict[str, Any] = {
            "principal": request.principal,
            "client_session_key": request.client_session_key,
            "input": thaw_json(request.input),
            "budget": thaw_json(request.budget),
        }
        if request.endpoint is not None:
            payload["endpoint"] = request.endpoint
        if request.catalog is not None:
            payload["catalog"] = thaw_json(request.catalog)
        return payload
    if isinstance(request, CancelRequest):
        return {
            "session_id": request.session_id,
            "expected_run_id": request.expected_run_id,
            "expected_generation": request.expected_generation,
        }
    if isinstance(request, SteerRequest):
        return {
            "session_id": request.session_id,
            "instruction": request.instruction,
            "expected_run_id": request.expected_run_id,
            "expected_generation": request.expected_generation,
            "successor_input": thaw_json(request.successor_input),
            "successor_budget": thaw_json(request.successor_budget),
        }
    if isinstance(request, RespondRequest):
        return {
            "session_id": request.session_id,
            "interaction_id": request.interaction_id,
            "response": thaw_json(request.response),
            "expected_run_id": request.expected_run_id,
            "expected_generation": request.expected_generation,
        }
    raise TypeError("unsupported request type")


def canonical_request_bytes(request: Any) -> bytes:
    return canonical_json_bytes(public_canonical_payload(request))


def canonical_request_digest(request: Any) -> str:
    return canonical_digest(public_canonical_payload(request))


@dataclass(frozen=True)
class CursorEvidence:
    """Minimal authoritative evidence needed to construct a public cursor.

    window_start is absent in current append-only V24.  It exists only so the
    future explicit-retention contract can be fake-tested in N0.
    """

    session_id: str
    run_id: str
    binding_generation: int
    registration_generation: int
    epoch_no: int
    revision: int
    snapshot: Mapping[str, Any]
    window_start: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot", freeze_json(self.snapshot))
        for field in ("binding_generation", "registration_generation", "epoch_no", "revision"):
            value = getattr(self, field)
            if type(value) is not int or value < 0:
                raise ValueError(field)
        if self.window_start is not None and (type(self.window_start) is not int or self.window_start < 0):
            raise ValueError("window_start")


def construct_cursor(evidence: CursorEvidence, after_event_seq: int, incarnation_id: str) -> Cursor:
    return Cursor(
        v=CONTRACT_VERSION,
        session_id=evidence.session_id,
        run_id=evidence.run_id,
        binding_generation=evidence.binding_generation,
        registration_generation=evidence.registration_generation,
        epoch_no=evidence.epoch_no,
        after_event_seq=after_event_seq,
        after_revision=evidence.revision,
        incarnation_id=incarnation_id,
    )


@dataclass(frozen=True)
class CursorEvaluation:
    evaluation: str
    cursor: Cursor
    error_code: str | None = None
    window_start: int | None = None

    def __post_init__(self) -> None:
        if self.evaluation not in CURSOR_EVALUATIONS:
            raise ValueError("cursor evaluation")
        expected = None if self.evaluation == "accepted" else self.evaluation
        if self.error_code != expected:
            raise ValueError("cursor error code")


def evaluate_cursor(
    evidence: CursorEvidence,
    presented: Cursor | None,
    *,
    incarnation_id: str,
) -> CursorEvaluation:
    """Pure cursor validation/reset decision for poll/wait golden contracts."""
    if presented is None:
        return CursorEvaluation("accepted", construct_cursor(evidence, 0, incarnation_id))
    if (
        presented.session_id != evidence.session_id
        or presented.run_id != evidence.run_id
        or presented.binding_generation != evidence.binding_generation
    ):
        return CursorEvaluation("redirected", construct_cursor(evidence, 0, incarnation_id), "redirected")
    if (
        presented.registration_generation != evidence.registration_generation
        or presented.epoch_no != evidence.epoch_no
        or presented.incarnation_id != incarnation_id
    ):
        return CursorEvaluation("cursor_stale", construct_cursor(evidence, 0, incarnation_id), "cursor_stale")
    if evidence.window_start is not None and presented.after_event_seq < evidence.window_start:
        return CursorEvaluation(
            "cursor_expired",
            construct_cursor(evidence, evidence.window_start, incarnation_id),
            "cursor_expired",
            evidence.window_start,
        )
    return CursorEvaluation(
        "accepted",
        construct_cursor(evidence, presented.after_event_seq, incarnation_id),
    )


def advance_cursor(
    evidence: CursorEvidence,
    after_event_seq: int,
    event_seqs: tuple[int, ...],
    *,
    incarnation_id: str,
) -> Cursor:
    """Advance only on authoritative query evidence; notifications never advance it."""
    if len(event_seqs) > 64:
        raise ValueError("event window cap")
    if any(type(seq) is not int or seq <= after_event_seq for seq in event_seqs):
        raise ValueError("event suffix")
    if tuple(sorted(event_seqs)) != tuple(event_seqs) or len(set(event_seqs)) != len(event_seqs):
        raise ValueError("event order")
    next_seq = event_seqs[-1] if event_seqs else after_event_seq
    return construct_cursor(evidence, next_seq, incarnation_id)


def envelope_for_cursor_evaluation(evidence: CursorEvidence, evaluation: CursorEvaluation) -> ResponseEnvelope:
    if evaluation.evaluation == "accepted":
        return ResponseEnvelope(
            v=CONTRACT_VERSION,
            ok=True,
            disposition="committed",
            session_id=evidence.session_id,
            run_id=evidence.run_id,
            binding_generation=evidence.binding_generation,
            snapshot=evidence.snapshot,
            cursor=evaluation.cursor,
        )
    retryable = evaluation.evaluation in {"redirected", "cursor_stale"}
    return ResponseEnvelope(
        v=CONTRACT_VERSION,
        ok=False,
        disposition="stale",
        session_id=evidence.session_id,
        run_id=evidence.run_id,
        binding_generation=evidence.binding_generation,
        snapshot=evidence.snapshot,
        cursor=evaluation.cursor,
        error=Error(evaluation.error_code or "unknown", retryable),
    )


def timeout_envelope(evidence: CursorEvidence, cursor: Cursor) -> ResponseEnvelope:
    """wait timeout is a successful authoritative read with wake none, not a failure."""
    return ResponseEnvelope(
        v=CONTRACT_VERSION,
        ok=True,
        disposition="committed",
        session_id=evidence.session_id,
        run_id=evidence.run_id,
        binding_generation=evidence.binding_generation,
        snapshot=evidence.snapshot,
        cursor=cursor,
        wake=Wake(False, "none"),
    )


__all__ = [
    "CURSOR_EVALUATIONS",
    "CursorEvidence",
    "CursorEvaluation",
    "advance_cursor",
    "canonical_request_bytes",
    "canonical_request_digest",
    "construct_cursor",
    "envelope_for_cursor_evaluation",
    "evaluate_cursor",
    "public_canonical_payload",
    "timeout_envelope",
]
