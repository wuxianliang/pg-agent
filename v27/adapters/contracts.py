"""N0 fake CommandPort/QueryPort contracts.

These fakes are executable contract fixtures only.  They are not authority and
cannot be used as a second implementation of V24 replay, binding, run state,
receipts, or settlement.  The public surface deliberately has no connection,
cursor, raw SQL, or transaction object.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import Any, Mapping, Protocol

from v27.session.models import (
    CancelRequest,
    Error,
    RespondRequest,
    ResponseEnvelope,
    StartRequest,
    SteerRequest,
    derive_session_id,
    freeze_json,
    thaw_json,
)


@dataclass(frozen=True)
class CommandReceipt:
    verb: str
    request_key: str
    disposition: str
    payload_digest: str
    response: ResponseEnvelope


@dataclass(frozen=True)
class BindingSnapshot:
    principal: str
    session_id: str
    run_id: str
    binding_generation: int


@dataclass(frozen=True)
class Event:
    seq: int
    kind: str
    payload: Mapping[str, Any]

    def __post_init__(self) -> None:
        object.__setattr__(self, "payload", freeze_json(self.payload))


@dataclass(frozen=True)
class QueryResult:
    run_id: str
    registration_generation: int
    epoch_no: int
    revision: int
    snapshot: Mapping[str, Any]
    events: tuple[Event, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot", freeze_json(self.snapshot))
        object.__setattr__(self, "events", tuple(self.events))


class SessionCommandPort(Protocol):
    """Transport-neutral write surface; V24 is the durable implementation."""

    def session_start(self, request: StartRequest, canonical_payload: bytes) -> CommandReceipt: ...
    def session_cancel(self, request: CancelRequest, canonical_payload: bytes) -> CommandReceipt: ...
    def session_steer(self, request: SteerRequest, canonical_payload: bytes) -> CommandReceipt: ...
    def session_respond(self, request: RespondRequest, canonical_payload: bytes) -> CommandReceipt: ...


class SessionQueryPort(Protocol):
    """Transport-neutral read surface; projections returned here are authoritative in real adapters."""

    def resolve_session(self, principal: str, session_id: str) -> BindingSnapshot | None: ...
    def poll(self, run_id: str, after_revision: int = 0) -> QueryResult: ...
    def wait_check(
        self,
        run_id: str,
        registration_generation: int,
        epoch_no: int,
        after_event_seq: int,
    ) -> QueryResult: ...


class FakeSessionCommandPort:
    """In-memory fake demonstrating receipt shape and exact-replay/conflict semantics."""

    def __init__(self) -> None:
        self._receipts: dict[tuple[str, str], CommandReceipt] = {}
        self._start_keys: dict[tuple[str, str], str] = {}

    @staticmethod
    def _digest(canonical_payload: bytes) -> str:
        if not isinstance(canonical_payload, bytes):
            raise ValueError("canonical payload bytes")
        return hashlib.sha256(canonical_payload).hexdigest()

    def _submit(
        self,
        verb: str,
        request_key: str,
        canonical_payload: bytes,
        envelope: ResponseEnvelope,
    ) -> CommandReceipt:
        digest = self._digest(canonical_payload)
        key = (verb, request_key)
        existing = self._receipts.get(key)
        if existing is not None:
            if existing.payload_digest == digest:
                replay_response = replace(existing.response, disposition="replay")
                return CommandReceipt(verb, request_key, "replay", digest, replay_response)
            error_response = ResponseEnvelope(
                v=1,
                ok=False,
                disposition="conflict",
                session_id=envelope.session_id,
                run_id=envelope.run_id,
                binding_generation=envelope.binding_generation,
                error=Error("request_conflict", False),
            )
            return CommandReceipt(verb, request_key, "conflict", digest, error_response)
        receipt = CommandReceipt(verb, request_key, "committed", digest, envelope)
        self._receipts[key] = receipt
        return receipt

    def session_start(self, request: StartRequest, canonical_payload: bytes) -> CommandReceipt:
        session_id = derive_session_id(request.client_session_key)
        digest = self._digest(canonical_payload)
        session_key = (request.principal, session_id)
        existing_key = self._start_keys.get(session_key)
        envelope = ResponseEnvelope(
            v=1,
            ok=True,
            disposition="committed",
            session_id=session_id,
            run_id="00000000-0000-0000-0000-000000000101",
            binding_generation=1,
        )
        if existing_key is not None and existing_key != request.request_key:
            conflict = ResponseEnvelope(
                v=1,
                ok=False,
                disposition="conflict",
                session_id=session_id,
                run_id=None,
                binding_generation=None,
                error=Error("session_exists", False),
            )
            return CommandReceipt("start", request.request_key, "conflict", digest, conflict)
        receipt = self._submit("start", request.request_key, canonical_payload, envelope)
        if receipt.disposition == "committed":
            self._start_keys[session_key] = request.request_key
        return receipt

    def session_cancel(self, request: CancelRequest, canonical_payload: bytes) -> CommandReceipt:
        envelope = ResponseEnvelope(
            v=1,
            ok=True,
            disposition="committed",
            session_id=request.session_id,
            run_id=request.expected_run_id,
            binding_generation=1,
        )
        return self._submit("cancel", request.request_key, canonical_payload, envelope)

    def session_steer(self, request: SteerRequest, canonical_payload: bytes) -> CommandReceipt:
        envelope = ResponseEnvelope(
            v=1,
            ok=True,
            disposition="committed",
            session_id=request.session_id,
            run_id=request.expected_run_id,
            binding_generation=1,
        )
        return self._submit("steer", request.request_key, canonical_payload, envelope)

    def session_respond(self, request: RespondRequest, canonical_payload: bytes) -> CommandReceipt:
        envelope = ResponseEnvelope(
            v=1,
            ok=True,
            disposition="committed",
            session_id=request.session_id,
            run_id=request.expected_run_id,
            binding_generation=1,
        )
        return self._submit("respond", request.request_key, canonical_payload, envelope)


class FakeSessionQueryPort:
    """In-memory query fixture with immutable values and no database surface."""

    def __init__(
        self,
        bindings: Mapping[tuple[str, str], BindingSnapshot] | None = None,
        projections: Mapping[str, QueryResult] | None = None,
    ) -> None:
        self._bindings = dict(bindings or {})
        self._projections = dict(projections or {})

    def resolve_session(self, principal: str, session_id: str) -> BindingSnapshot | None:
        return self._bindings.get((principal, session_id))

    def poll(self, run_id: str, after_revision: int = 0) -> QueryResult:
        return self._projections[run_id]

    def wait_check(
        self,
        run_id: str,
        registration_generation: int,
        epoch_no: int,
        after_event_seq: int,
    ) -> QueryResult:
        result = self._projections[run_id]
        if result.registration_generation != registration_generation or result.epoch_no != epoch_no:
            raise ValueError("registration_stale")
        return result


def public_contract_surface() -> tuple[str, ...]:
    """Names intentionally exposed by the fake ports for surface audit tests."""
    return (
        "session_start",
        "session_cancel",
        "session_steer",
        "session_respond",
        "resolve_session",
        "poll",
        "wait_check",
    )


__all__ = [
    "BindingSnapshot",
    "CommandReceipt",
    "Event",
    "FakeSessionCommandPort",
    "FakeSessionQueryPort",
    "QueryResult",
    "SessionCommandPort",
    "SessionQueryPort",
    "public_contract_surface",
]
