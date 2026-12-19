"""V29 G4 public session API v1.

The wire surface is adapted from the frozen V27 session models/API contract:
closed dispositions, canonical request bytes, deterministic session id,
cursor evaluation, six public verbs, and wake classification.  The authority
for bindings, receipts, runs, and events remains ``v29_cordis``; this module
only builds/validates canonical envelopes and calls an injected command port.
"""
from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from v29.contracts.envelope import (
    canonical_json_bytes,
    parse_canonical_json,
    validate_json_value,
)

CONTRACT_VERSION = 1
EVENT_WINDOW_CAP = 64
DISPOSITIONS = frozenset({"committed", "replay", "conflict", "stale", "invalid", "unknown"})
DELIVERY_STATES = frozenset({"accepted", "not_dispatched", "delivery_uncertain"})
WAKE_REASONS = frozenset({"terminal", "interaction", "epoch", "event", "none"})
SNAPSHOT_STATUSES = frozenset({
    "running", "waiting_interaction", "awaiting_reconciliation", "blocked_unknown",
    "compensating", "terminal_success", "terminal_failure", "terminal_cancelled",
    "terminal_blocked",
})
ERROR_CODES = frozenset({
    "invalid_args", "request_conflict", "policy_mismatch", "approval_invalid",
    "invalid_state", "not_found_or_denied", "permission_denied", "stale_generation",
    "already_terminal", "session_exists", "interaction_pending", "interaction_mismatch", "redirected",
    "cursor_stale", "cursor_expired", "teardown_pending", "teardown_uncertain",
    "blocked_unknown", "config_unknown", "provider_unavailable", "unknown",
})
TERMINAL_STATUSES = frozenset({
    "terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked",
})
CONTROL_ACTIONS = frozenset({
    "obligation_reconcile", "run_reconcile", "run_compensate", "run_cancel",
    "barrier_resolve", "debt_resolve", "request_resolve",
})
CURSOR_KEYS = frozenset({
    "v", "session_id", "run_id", "binding_generation",
    "registration_generation", "epoch_no", "after_event_seq",
    "after_revision", "incarnation_id",
})
RESPONSE_KEYS = frozenset({
    "v", "ok", "disposition", "session_id", "run_id", "binding_generation",
    "snapshot", "cursor", "events", "window_start", "wake", "delivery",
    "control", "debt", "request", "result", "error",
})
REQUEST_KEYS = frozenset({"v", "method", "payload"})
SNAPSHOT_KEYS = frozenset({
    "status", "scope_id", "driving_generation", "waiting_interaction_id", "digest",
})
EVENT_KEYS = frozenset({
    "global_seq", "entity_type", "entity_id", "seq", "kind", "payload_digest",
})
DEBT_KINDS = (
    "delivery", "dispatch", "inverse", "compensation", "execution", "cleanup",
    "settlement",
)
SESSION_ID_NAMESPACE = uuid.NAMESPACE_URL


class SessionValidationError(ValueError):
    """A local canonical/API-shape rejection; never a durable result."""


class SessionPort(Protocol):
    def send(self, request_canonical: bytes) -> bytes:
        ...


def _text(value: Any, field: str, *, nonempty: bool = True) -> str:
    if not isinstance(value, str) or (nonempty and not value):
        raise SessionValidationError(field)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise SessionValidationError(field) from exc
    return value


def _int(value: Any, field: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise SessionValidationError(field)
    return value


def _uuid_text(value: Any, field: str) -> str:
    text = _text(value, field)
    try:
        uuid.UUID(text)
    except (ValueError, AttributeError, TypeError) as exc:
        raise SessionValidationError(field) from exc
    return text


def _hex64(value: Any, field: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise SessionValidationError(field)
    return value


def derive_session_id(principal: str, client_session_key: str) -> str:
    """Deterministic V29 session id from the exact ordered principal/key pair."""
    principal = _text(principal, "principal")
    client_session_key = _text(client_session_key, "client_session_key")
    name = canonical_json_bytes([principal, client_session_key]).decode("utf-8")
    return str(uuid.uuid5(SESSION_ID_NAMESPACE, name))


def _method_request(method: str, payload: Mapping[str, Any]) -> bytes:
    if method not in {"start", "poll", "wait", "cancel", "steer", "respond"}:
        raise SessionValidationError("method")
    validate_json_value(dict(payload))
    return canonical_json_bytes({"v": CONTRACT_VERSION, "method": method, "payload": dict(payload)})


@dataclass(frozen=True)
class Cursor:
    """V27-compatible public cursor; all values are authoritative copies."""

    v: int
    session_id: str
    run_id: str
    binding_generation: int
    registration_generation: int
    epoch_no: int
    after_event_seq: int
    after_revision: int
    incarnation_id: str

    def __post_init__(self) -> None:
        if self.v != CONTRACT_VERSION:
            raise SessionValidationError("cursor.v")
        object.__setattr__(self, "session_id", _uuid_text(self.session_id, "cursor.session_id"))
        object.__setattr__(self, "run_id", _uuid_text(self.run_id, "cursor.run_id"))
        for name in ("binding_generation", "registration_generation", "epoch_no",
                     "after_event_seq", "after_revision"):
            object.__setattr__(self, name, _int(getattr(self, name), name))
        object.__setattr__(self, "incarnation_id", _text(self.incarnation_id, "cursor.incarnation_id"))

    def to_mapping(self) -> dict[str, Any]:
        return {
            "v": self.v,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "registration_generation": self.registration_generation,
            "epoch_no": self.epoch_no,
            "after_event_seq": self.after_event_seq,
            "after_revision": self.after_revision,
            "incarnation_id": self.incarnation_id,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "Cursor":
        if not isinstance(value, Mapping) or set(value) != CURSOR_KEYS:
            raise SessionValidationError("cursor keys")
        return cls(**dict(value))


@dataclass(frozen=True)
class CursorEvidence:
    """Minimal authoritative evidence for pure V27 cursor evaluation."""

    session_id: str
    run_id: str
    binding_generation: int
    registration_generation: int
    epoch_no: int
    revision: int
    snapshot: Mapping[str, Any]
    window_start: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "session_id", _uuid_text(self.session_id, "session_id"))
        object.__setattr__(self, "run_id", _uuid_text(self.run_id, "run_id"))
        for name in ("binding_generation", "registration_generation", "epoch_no", "revision"):
            object.__setattr__(self, name, _int(getattr(self, name), name))
        if self.window_start is not None:
            _int(self.window_start, "window_start")


def construct_cursor(evidence: CursorEvidence, after_event_seq: int, incarnation_id: str) -> Cursor:
    return Cursor(
        v=CONTRACT_VERSION, session_id=evidence.session_id, run_id=evidence.run_id,
        binding_generation=evidence.binding_generation,
        registration_generation=evidence.registration_generation,
        epoch_no=evidence.epoch_no, after_event_seq=_int(after_event_seq, "after_event_seq"),
        after_revision=evidence.revision, incarnation_id=incarnation_id,
    )


def evaluate_cursor(evidence: CursorEvidence, presented: Cursor | None, *,
                    incarnation_id: str) -> tuple[str, Cursor, str | None]:
    """Return (evaluation, cursor, error_code), matching the V27 decision table."""
    if presented is None:
        return "accepted", construct_cursor(evidence, 0, incarnation_id), None
    if (presented.session_id != evidence.session_id
            or presented.run_id != evidence.run_id
            or presented.binding_generation != evidence.binding_generation):
        return "redirected", construct_cursor(evidence, 0, incarnation_id), "redirected"
    if (presented.registration_generation != evidence.registration_generation
            or presented.epoch_no != evidence.epoch_no
            or presented.incarnation_id != incarnation_id):
        return "cursor_stale", construct_cursor(evidence, 0, incarnation_id), "cursor_stale"
    if evidence.window_start is not None and presented.after_event_seq < evidence.window_start:
        return "cursor_expired", construct_cursor(evidence, evidence.window_start, incarnation_id), "cursor_expired"
    return "accepted", construct_cursor(evidence, presented.after_event_seq, incarnation_id), None


def advance_cursor(evidence: CursorEvidence, after_event_seq: int,
                   event_seqs: tuple[int, ...], *, incarnation_id: str) -> Cursor:
    """Advance only on delivered authoritative events; notifications never move it."""
    if len(event_seqs) > EVENT_WINDOW_CAP:
        raise SessionValidationError("event window cap")
    if any(type(seq) is not int or seq <= after_event_seq for seq in event_seqs):
        raise SessionValidationError("event suffix")
    if tuple(sorted(event_seqs)) != tuple(event_seqs) or len(set(event_seqs)) != len(event_seqs):
        raise SessionValidationError("event order")
    return construct_cursor(evidence, event_seqs[-1] if event_seqs else after_event_seq, incarnation_id)


def _validate_snapshot(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != SNAPSHOT_KEYS:
        raise SessionValidationError("snapshot keys")
    if value["status"] not in SNAPSHOT_STATUSES:
        raise SessionValidationError("snapshot.status")
    _uuid_text(value["scope_id"], "snapshot.scope_id")
    _int(value["driving_generation"], "snapshot.driving_generation")
    if value["waiting_interaction_id"] is not None:
        _uuid_text(value["waiting_interaction_id"], "snapshot.waiting_interaction_id")
    digest = _hex64(value["digest"], "snapshot.digest")
    without = {key: value[key] for key in SNAPSHOT_KEYS if key != "digest"}
    expected = hashlib.sha256(
        b"v29.snapshot.v1\x00" + canonical_json_bytes(without)
    ).hexdigest()
    if digest != expected:
        raise SessionValidationError("snapshot.digest")
    return dict(value)


def _validate_cursor(value: Any) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != CURSOR_KEYS:
        raise SessionValidationError("cursor keys")
    Cursor.from_mapping(value)
    return dict(value)


def _validate_events(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, list) or len(value) > EVENT_WINDOW_CAP:
        raise SessionValidationError("events")
    seqs: list[int] = []
    for item in value:
        if not isinstance(item, Mapping) or set(item) != EVENT_KEYS:
            raise SessionValidationError("event keys")
        global_seq = _int(item["global_seq"], "event.global_seq", 1)
        seq = _int(item["seq"], "event.seq", 1)
        _text(item["entity_type"], "event.entity_type")
        _uuid_text(item["entity_id"], "event.entity_id")
        _text(item["kind"], "event.kind")
        _hex64(item["payload_digest"], "event.payload_digest")
        seqs.append(global_seq)
    if seqs != sorted(seqs) or len(set(seqs)) != len(seqs):
        raise SessionValidationError("event order")
    return [dict(item) for item in value]


def _validate_error(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise SessionValidationError("error")
    if set(value) - {"code", "retryable", "detail"} or "code" not in value or "retryable" not in value:
        raise SessionValidationError("error keys")
    if value["code"] not in ERROR_CODES or type(value["retryable"]) is not bool:
        raise SessionValidationError("error shape")
    if "detail" in value and not isinstance(value["detail"], Mapping):
        raise SessionValidationError("error.detail")
    return dict(value)


def validate_response_envelope(value: Any) -> dict[str, Any]:
    """Validate the closed v29-session-api/v1 response envelope."""
    if not isinstance(value, Mapping):
        raise SessionValidationError("response")
    if set(value) - RESPONSE_KEYS:
        raise SessionValidationError("response unknown field")
    if not {"v", "ok", "disposition", "error"} <= set(value):
        raise SessionValidationError("response required field")
    if value["v"] != CONTRACT_VERSION or type(value["ok"]) is not bool:
        raise SessionValidationError("response v/ok")
    if value["disposition"] not in DISPOSITIONS:
        raise SessionValidationError("response disposition")
    error = _validate_error(value["error"])
    if value["ok"] and error is not None:
        raise SessionValidationError("ok requires null error")
    if not value["ok"] and error is None:
        raise SessionValidationError("failure requires error")
    if value["disposition"] in {"conflict", "stale", "invalid", "unknown"} and value["ok"]:
        raise SessionValidationError("non-committed disposition must be ok=false")
    if "session_id" in value:
        _uuid_text(value["session_id"], "session_id")
    if "run_id" in value:
        _uuid_text(value["run_id"], "run_id")
    if "binding_generation" in value:
        _int(value["binding_generation"], "binding_generation", 1)
    if "snapshot" in value:
        _validate_snapshot(value["snapshot"])
    if "cursor" in value:
        _validate_cursor(value["cursor"])
    if "events" in value:
        _validate_events(value["events"])
    if "window_start" in value:
        _int(value["window_start"], "window_start")
    if "wake" in value:
        wake = value["wake"]
        if not isinstance(wake, Mapping) or set(wake) != {"ready", "reason"}:
            raise SessionValidationError("wake keys")
        if type(wake["ready"]) is not bool or wake["reason"] not in WAKE_REASONS:
            raise SessionValidationError("wake shape")
    if "delivery" in value and value["delivery"] not in DELIVERY_STATES:
        raise SessionValidationError("delivery")
    if "control" in value:
        control = value["control"]
        allowed = {"cancel_requested", "cancel_accepted", "provider_interrupted",
                   "run_terminal", "operator_action_required"}
        if not isinstance(control, Mapping) or set(control) - allowed:
            raise SessionValidationError("control keys")
        for name in ("cancel_requested", "cancel_accepted", "provider_interrupted", "run_terminal"):
            if name not in control or type(control[name]) is not bool:
                raise SessionValidationError("control booleans")
        if "operator_action_required" in control and control["operator_action_required"] not in CONTROL_ACTIONS:
            raise SessionValidationError("control action")
    if "debt" in value:
        debt = value["debt"]
        if not isinstance(debt, Mapping) or set(debt) != {"open_debt_ids", "summary"}:
            raise SessionValidationError("debt keys")
        if not isinstance(debt["open_debt_ids"], list) or any(
                _uuid_text(item, "debt id") is None for item in debt["open_debt_ids"]):
            raise SessionValidationError("debt ids")
        summary = debt["summary"]
        if not isinstance(summary, Mapping) or set(summary) != set(DEBT_KINDS):
            raise SessionValidationError("debt summary")
        if any(type(summary[name]) is not int or summary[name] < 0 for name in DEBT_KINDS):
            raise SessionValidationError("debt summary count")
    return dict(value)


class SessionAPI:
    """Six-verb facade over the Cordis session command port.

    The port accepts exact canonical request bytes and returns canonical
    response bytes.  No database driver, network socket, or provider object is
    owned by this module.
    """

    def __init__(self, port: SessionPort | Any, *, incarnation_id: str | None = None,
                 clock=time.monotonic, sleep=time.sleep) -> None:
        self.port = port
        self.incarnation_id = incarnation_id or uuid.uuid4().hex
        self.clock = clock
        self.sleep = sleep

    def _send(self, request_canonical: bytes) -> dict[str, Any]:
        raw = self.port.send(request_canonical) if hasattr(self.port, "send") else self.port(request_canonical)
        if not isinstance(raw, (bytes, bytearray)):
            raise SessionValidationError("port did not return canonical bytes")
        parsed = parse_canonical_json(bytes(raw))
        return validate_response_envelope(parsed)

    def start(self, *, principal: str, client_session_key: str, request_key: str,
              input: Mapping[str, Any], budget: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> dict[str, Any]:
        session_id = derive_session_id(principal, client_session_key)
        payload = {
            "request_key": _text(request_key, "request_key"),
            "session_id": session_id,
            "client_session_key": _text(client_session_key, "client_session_key"),
            "input": dict(input),
            "budget": dict(budget),
            "catalog": dict(catalog),
        }
        return self._send(_method_request("start", payload))

    def poll(self, session_id: str, cursor: Cursor | Mapping[str, Any] | None = None) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "session_id": _uuid_text(session_id, "session_id"),
            "incarnation_id": self.incarnation_id,
        }
        if cursor is not None:
            payload["cursor"] = cursor.to_mapping() if isinstance(cursor, Cursor) else dict(cursor)
        return self._send(_method_request("poll", payload))

    def wait(self, session_id: str, cursor: Cursor | Mapping[str, Any],
             timeout_ms: int, *, poll_interval_ms: int = 50) -> dict[str, Any]:
        _int(timeout_ms, "timeout_ms")
        _int(poll_interval_ms, "poll_interval_ms", 1)
        current = cursor.to_mapping() if isinstance(cursor, Cursor) else dict(cursor)
        deadline = self.clock() + timeout_ms / 1000.0
        last: dict[str, Any] | None = None
        while True:
            payload = {"session_id": _uuid_text(session_id, "session_id"),
                       "incarnation_id": self.incarnation_id,
                       "cursor": current, "timeout_ms": timeout_ms}
            last = self._send(_method_request("wait", payload))
            if not last.get("ok"):
                return last
            wake = last.get("wake")
            if wake and wake.get("ready"):
                return last
            if self.clock() >= deadline:
                return last
            if "cursor" in last:
                current = last["cursor"]
            self.sleep(min(poll_interval_ms / 1000.0, max(0.0, deadline - self.clock())))
        return last if last is not None else {}

    def cancel(self, *, session_id: str, expected_run_id: str, expected_generation: int,
               request_key: str) -> dict[str, Any]:
        return self._send(_method_request("cancel", {
            "request_key": _text(request_key, "request_key"),
            "session_id": _uuid_text(session_id, "session_id"),
            "expected_run_id": _uuid_text(expected_run_id, "expected_run_id"),
            "expected_generation": _int(expected_generation, "expected_generation"),
        }))

    def steer(self, *, session_id: str, instruction: str, expected_run_id: str,
              expected_generation: int, successor_input: Mapping[str, Any],
              successor_budget: Mapping[str, Any], request_key: str) -> dict[str, Any]:
        return self._send(_method_request("steer", {
            "request_key": _text(request_key, "request_key"),
            "session_id": _uuid_text(session_id, "session_id"),
            "instruction": _text(instruction, "instruction"),
            "expected_run_id": _uuid_text(expected_run_id, "expected_run_id"),
            "expected_generation": _int(expected_generation, "expected_generation"),
            "successor_input": dict(successor_input),
            "successor_budget": dict(successor_budget),
        }))

    def respond(self, *, session_id: str, interaction_id: str, response: Mapping[str, Any],
                expected_run_id: str, expected_generation: int, request_key: str) -> dict[str, Any]:
        return self._send(_method_request("respond", {
            "request_key": _text(request_key, "request_key"),
            "session_id": _uuid_text(session_id, "session_id"),
            "interaction_id": _uuid_text(interaction_id, "interaction_id"),
            "response": dict(response),
            "expected_run_id": _uuid_text(expected_run_id, "expected_run_id"),
            "expected_generation": _int(expected_generation, "expected_generation"),
        }))


__all__ = [
    "CONTRACT_VERSION", "EVENT_WINDOW_CAP", "DISPOSITIONS", "DELIVERY_STATES",
    "WAKE_REASONS", "ERROR_CODES", "SNAPSHOT_STATUSES", "TERMINAL_STATUSES",
    "CURSOR_KEYS", "RESPONSE_KEYS", "REQUEST_KEYS", "EVENT_KEYS",
    "SessionValidationError", "SessionPort", "SessionAPI", "Cursor",
    "CursorEvidence", "derive_session_id", "construct_cursor", "evaluate_cursor",
    "advance_cursor", "validate_response_envelope", "canonical_json_bytes",
]
