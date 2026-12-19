"""V29 G4 persistent terminal commit barrier.

The ordered protocol is adapted from V27's ``terminal_barrier`` state machine:
drain -> recheck -> assemble -> publish -> teardown -> ready_for_successor.
The V27 process-local state is deliberately replaced by the existing
``v29_cordis.successor_readiness`` witness and ``barrier`` effects; every stage
is a separate authority transaction performed by ``CordisCommandPort``.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json

BARRIER_STAGES = (
    "drain", "recheck", "assemble", "publish", "teardown", "ready_for_successor",
)
STAGE_SEQS = {stage: index + 1 for index, stage in enumerate(BARRIER_STAGES)}
TERMINAL_DIGEST_DOMAIN = b"v29.snapshot.v1\x00"
STAGE_INPUT_DOMAIN = b"v29.barrier-input.v1\x00"
STAGE_RECEIPT_DOMAIN = b"v29.barrier-stage.v1\x00"
BARRIER_DOMAIN = b"v29.barrier.v1\x00"


class BarrierIntegrityError(RuntimeError):
    """The authority stage response did not match the frozen digest formula."""


@dataclass(frozen=True)
class TerminalBarrierResult:
    state: str
    steps: tuple[str, ...] = ()
    stage: str | None = None
    detail: Mapping[str, Any] | None = None
    terminal_digest: str | None = None
    barrier_digest: str | None = None
    stage_receipts: tuple[Mapping[str, Any], ...] = ()
    debt_ids: tuple[str, ...] = ()

    @property
    def successor_allowed(self) -> bool:
        return self.state == "complete"


class BarrierPort(Protocol):
    def barrier_stage(self, run_id: str, stage: str) -> bytes | Mapping[str, Any]:
        ...


def _digest(domain: bytes, value: Any) -> str:
    return hashlib.sha256(domain + canonical_json_bytes(value)).hexdigest()


def stage_input_digest(stage_input: Mapping[str, Any]) -> str:
    return _digest(STAGE_INPUT_DOMAIN, dict(stage_input))


def stage_receipt_digest(run_id: str, stage: str, entering_digest: str,
                         effect_id: str) -> str:
    return _digest(STAGE_RECEIPT_DOMAIN, {
        "run_id": run_id, "stage": stage,
        "stage_input_digest": entering_digest, "effect_id": effect_id,
    })


def barrier_digest(run_id: str, terminal_digest: str,
                   ordered_stage_receipts: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
                   debt_ids: list[str] | tuple[str, ...], ready: bool) -> str:
    return _digest(BARRIER_DOMAIN, {
        "run_id": run_id, "terminal_digest": terminal_digest,
        "ordered_stage_receipts": [dict(item) for item in ordered_stage_receipts],
        "debt_ids": list(debt_ids), "ready": bool(ready),
    })


def snapshot_digest(snapshot_without_digest: Mapping[str, Any]) -> str:
    return _digest(TERMINAL_DIGEST_DOMAIN, dict(snapshot_without_digest))


def _decode(value: Any) -> dict[str, Any]:
    if isinstance(value, (bytes, bytearray)):
        decoded = parse_canonical_json(bytes(value))
    else:
        decoded = value
    if not isinstance(decoded, Mapping):
        raise BarrierIntegrityError("barrier stage did not return an object")
    return dict(decoded)


def verify_stage_response(response: Mapping[str, Any]) -> dict[str, Any]:
    """Recompute every digest carried by a successful barrier stage response."""
    if response.get("ok") is not True:
        raise BarrierIntegrityError("barrier stage is not ok")
    stage = response.get("stage")
    run_id = response.get("run_id")
    if stage not in BARRIER_STAGES or not isinstance(run_id, str):
        raise BarrierIntegrityError("barrier stage identity")
    if response.get("stage_seq") != STAGE_SEQS[stage]:
        raise BarrierIntegrityError("barrier stage sequence")
    effect_id = response.get("effect_id")
    entering = response.get("stage_input_digest")
    receipt = response.get("stage_receipt_digest")
    if not isinstance(effect_id, str) or not isinstance(entering, str) or not isinstance(receipt, str):
        raise BarrierIntegrityError("barrier stage receipt fields")
    if "stage_input" in response:
        computed_input = stage_input_digest(response["stage_input"])
        if computed_input != entering:
            raise BarrierIntegrityError("barrier stage input digest")
        if response["stage_input"].get("run_id") != run_id or response["stage_input"].get("stage") != stage:
            raise BarrierIntegrityError("barrier stage input identity")
    computed_receipt = stage_receipt_digest(run_id, stage, entering, effect_id)
    if computed_receipt != receipt:
        raise BarrierIntegrityError("barrier stage receipt digest")
    if response.get("ready") is True:
        receipts = response.get("ordered_stage_receipts")
        debts = response.get("debt_ids")
        terminal = response.get("terminal_digest")
        if not isinstance(receipts, list) or not isinstance(debts, list) or not isinstance(terminal, str):
            raise BarrierIntegrityError("ready barrier witness fields")
        expected = barrier_digest(run_id, terminal, receipts, debts, True)
        if response.get("barrier_digest") != expected:
            raise BarrierIntegrityError("barrier digest")
    return dict(response)


class TerminalCommitBarrier:
    """Drive the durable six-stage barrier; never owns authority state itself."""

    def execute(self, run_id: str, port: BarrierPort) -> TerminalBarrierResult:
        run_id = str(run_id)
        steps: list[str] = []
        last: Mapping[str, Any] | None = None
        for stage in BARRIER_STAGES:
            if hasattr(port, "barrier_stage"):
                raw = port.barrier_stage(run_id, stage)
            elif hasattr(port, "stage"):
                raw = port.stage(run_id, stage)
            else:
                raise BarrierIntegrityError("barrier port has no stage operation")
            response = _decode(raw)
            if response.get("ok") is not True:
                disposition = str(response.get("disposition", "stale"))
                error = response.get("error") if isinstance(response.get("error"), Mapping) else {}
                code = str(error.get("code", "unknown"))
                detail = error.get("detail") if isinstance(error.get("detail"), Mapping) else None
                state = {
                    "teardown_uncertain": "teardown_uncertain",
                    "blocked_unknown": "blocked",
                    "teardown_pending": "deferred",
                    "invalid_state": "not_ready",
                }.get(code, "deferred" if disposition == "deferred" else "blocked")
                return TerminalBarrierResult(
                    state=state, steps=tuple(steps), stage=stage, detail=detail,
                    terminal_digest=last.get("terminal_digest") if last else None,
                    barrier_digest=last.get("barrier_digest") if last else None,
                    stage_receipts=tuple(last.get("ordered_stage_receipts", ())) if last else (),
                    debt_ids=tuple(last.get("debt_ids", ())) if last else (),
                )
            verified = verify_stage_response(response)
            steps.append(stage)
            last = verified
            if verified.get("ready") is True:
                return TerminalBarrierResult(
                    state="complete", steps=tuple(steps), stage=stage,
                    terminal_digest=verified.get("terminal_digest"),
                    barrier_digest=verified.get("barrier_digest"),
                    stage_receipts=tuple(verified.get("ordered_stage_receipts", ())),
                    debt_ids=tuple(verified.get("debt_ids", ())),
                )
        return TerminalBarrierResult(
            state="not_ready", steps=tuple(steps),
            terminal_digest=last.get("terminal_digest") if last else None,
            barrier_digest=last.get("barrier_digest") if last else None,
            stage_receipts=tuple(last.get("ordered_stage_receipts", ())) if last else (),
            debt_ids=tuple(last.get("debt_ids", ())) if last else (),
        )


__all__ = [
    "BARRIER_STAGES", "STAGE_SEQS", "BarrierIntegrityError",
    "TerminalBarrierResult", "BarrierPort", "TerminalCommitBarrier",
    "stage_input_digest", "stage_receipt_digest", "barrier_digest",
    "snapshot_digest", "verify_stage_response",
]
