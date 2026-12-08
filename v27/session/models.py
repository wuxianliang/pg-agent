"""Frozen transport-neutral value types for the V27 session control API.

These types describe wire shape only.  They are not authority: durable
receipts, run transitions, bindings, and replay/conflict decisions remain in
V24.  No database or network types appear here.
"""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, ClassVar

CONTRACT_VERSION = 1
SESSION_ID_PREFIX = "pg-agent/v27/session/client/"
EVENT_WINDOW_CAP = 64

DISPOSITIONS = frozenset({"committed", "replay", "conflict", "stale", "invalid", "unknown"})
DELIVERY_STATES = frozenset({"accepted", "not_dispatched", "delivery_uncertain"})
WAKE_REASONS = frozenset({"terminal", "interaction", "epoch", "event", "none"})
ERROR_CODES = frozenset({
    "invalid_args", "request_conflict", "session_exists", "not_found_or_denied",
    "stale_generation", "already_terminal", "interaction_pending", "interaction_mismatch",
    "blocked_unknown", "session_busy", "setup_incomplete", "successor_template_required",
    "redirected", "cursor_stale", "cursor_expired", "registration_stale", "config_unknown",
    "provider_unavailable", "teardown_uncertain", "unknown",
})


def _check_text(value: Any, field: str, *, nonempty: bool = True) -> str:
    if not isinstance(value, str) or (nonempty and not value):
        raise ValueError(field)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(field) from exc
    return value


def _check_int(value: Any, field: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(field)
    return value


def _check_uuid_text(value: Any, field: str) -> str:
    text = _check_text(value, field)
    try:
        uuid.UUID(text)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(field) from exc
    return text


class FrozenMap(Mapping):
    """Small immutable JSON-object value used inside frozen contracts."""

    __slots__ = ("_data", "_hash")

    def __init__(self, value: Mapping[str, Any]):
        if not isinstance(value, Mapping):
            raise TypeError("JSON object expected")
        data: dict[str, Any] = {}
        for key, item in value.items():
            _check_text(key, "object_key")
            data[key] = freeze_json(item)
        object.__setattr__(self, "_data", data)
        object.__setattr__(self, "_hash", None)

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(sorted(self._data))

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        body = ", ".join(f"{k!r}: {self._data[k]!r}" for k in sorted(self._data))
        return "FrozenMap({" + body + "})"

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, FrozenMap):
            return self._data == other._data
        if isinstance(other, Mapping):
            return dict(self.items()) == dict(other.items())
        return NotImplemented

    def __hash__(self) -> int:
        cached = self._hash
        if cached is None:
            cached = hash(tuple((key, self._data[key]) for key in sorted(self._data)))
            object.__setattr__(self, "_hash", cached)
        return cached


def freeze_json(value: Any) -> Any:
    """Validate and deeply freeze a JSON value without Unicode normalization."""
    if isinstance(value, FrozenMap):
        return value
    if value is None or isinstance(value, bool):
        return value
    if type(value) is int:
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return value
    if isinstance(value, str):
        return _check_text(value, "json_string", nonempty=False)
    if isinstance(value, Mapping):
        return FrozenMap(value)
    if isinstance(value, (list, tuple)):
        return tuple(freeze_json(item) for item in value)
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def thaw_json(value: Any) -> Any:
    """Return a deep mutable JSON copy of a value produced by freeze_json."""
    if isinstance(value, FrozenMap):
        return {key: thaw_json(value[key]) for key in value}
    if isinstance(value, tuple):
        return [thaw_json(item) for item in value]
    return value


def canonical_json_bytes(value: Any) -> bytes:
    """UTF-8 canonical JSON: sorted object keys and no insignificant whitespace."""
    frozen = freeze_json(value)
    text = json.dumps(
        thaw_json(frozen),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return text.encode("utf-8")


def canonical_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def derive_session_id(client_session_key: str) -> str:
    """Derive the public deterministic session id from the exact Unicode key."""
    key = _check_text(client_session_key, "client_session_key")
    return str(uuid.uuid5(uuid.NAMESPACE_URL, SESSION_ID_PREFIX + key))


def _frozen_object(value: Any, field: str) -> FrozenMap:
    if not isinstance(value, Mapping):
        raise ValueError(field)
    return freeze_json(value)


def _optional_frozen_object(value: Any, field: str) -> FrozenMap | None:
    if value is None:
        return None
    return _frozen_object(value, field)


@dataclass(frozen=True)
class StartRequest:
    principal: str
    client_session_key: str
    input: Mapping[str, Any]
    budget: Mapping[str, Any]
    request_key: str
    endpoint: str | None = None
    catalog: Mapping[str, Any] | None = None
    verb: ClassVar[str] = "start"

    def __post_init__(self) -> None:
        object.__setattr__(self, "principal", _check_text(self.principal, "principal"))
        object.__setattr__(self, "client_session_key", _check_text(self.client_session_key, "client_session_key"))
        object.__setattr__(self, "input", _frozen_object(self.input, "input"))
        object.__setattr__(self, "budget", _frozen_object(self.budget, "budget"))
        object.__setattr__(self, "request_key", _check_text(self.request_key, "request_key"))
        if self.endpoint is not None:
            object.__setattr__(self, "endpoint", _check_text(self.endpoint, "endpoint"))
        object.__setattr__(self, "catalog", _optional_frozen_object(self.catalog, "catalog"))


@dataclass(frozen=True)
class PollRequest:
    session_id: str
    cursor: Cursor | None = None
    verb: ClassVar[str] = "poll"

    def __post_init__(self) -> None:
        object.__setattr__(self, "session_id", _check_uuid_text(self.session_id, "session_id"))
        if self.cursor is not None and not isinstance(self.cursor, Cursor):
            raise ValueError("cursor")


@dataclass(frozen=True)
class WaitRequest:
    session_id: str
    cursor: Cursor
    timeout_ms: int
    verb: ClassVar[str] = "wait"

    def __post_init__(self) -> None:
        object.__setattr__(self, "session_id", _check_uuid_text(self.session_id, "session_id"))
        if not isinstance(self.cursor, Cursor):
            raise ValueError("cursor")
        object.__setattr__(self, "timeout_ms", _check_int(self.timeout_ms, "timeout_ms"))


@dataclass(frozen=True)
class CancelRequest:
    session_id: str
    expected_run_id: str
    expected_generation: int
    request_key: str
    verb: ClassVar[str] = "cancel"

    def __post_init__(self) -> None:
        object.__setattr__(self, "session_id", _check_uuid_text(self.session_id, "session_id"))
        object.__setattr__(self, "expected_run_id", _check_uuid_text(self.expected_run_id, "expected_run_id"))
        object.__setattr__(self, "expected_generation", _check_int(self.expected_generation, "expected_generation"))
        object.__setattr__(self, "request_key", _check_text(self.request_key, "request_key"))


@dataclass(frozen=True)
class SteerRequest:
    session_id: str
    instruction: str
    expected_run_id: str
    expected_generation: int
    successor_input: Mapping[str, Any]
    successor_budget: Mapping[str, Any]
    request_key: str
    verb: ClassVar[str] = "steer"

    def __post_init__(self) -> None:
        object.__setattr__(self, "session_id", _check_uuid_text(self.session_id, "session_id"))
        object.__setattr__(self, "instruction", _check_text(self.instruction, "instruction"))
        object.__setattr__(self, "expected_run_id", _check_uuid_text(self.expected_run_id, "expected_run_id"))
        object.__setattr__(self, "expected_generation", _check_int(self.expected_generation, "expected_generation"))
        object.__setattr__(self, "successor_input", _frozen_object(self.successor_input, "successor_input"))
        object.__setattr__(self, "successor_budget", _frozen_object(self.successor_budget, "successor_budget"))
        object.__setattr__(self, "request_key", _check_text(self.request_key, "request_key"))


@dataclass(frozen=True)
class RespondRequest:
    session_id: str
    interaction_id: str
    response: Mapping[str, Any]
    expected_run_id: str
    expected_generation: int
    request_key: str
    verb: ClassVar[str] = "respond"

    def __post_init__(self) -> None:
        object.__setattr__(self, "session_id", _check_uuid_text(self.session_id, "session_id"))
        object.__setattr__(self, "interaction_id", _check_text(self.interaction_id, "interaction_id"))
        object.__setattr__(self, "response", _frozen_object(self.response, "response"))
        object.__setattr__(self, "expected_run_id", _check_uuid_text(self.expected_run_id, "expected_run_id"))
        object.__setattr__(self, "expected_generation", _check_int(self.expected_generation, "expected_generation"))
        object.__setattr__(self, "request_key", _check_text(self.request_key, "request_key"))


@dataclass(frozen=True)
class Cursor:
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
            raise ValueError("cursor.v")
        object.__setattr__(self, "session_id", _check_uuid_text(self.session_id, "session_id"))
        object.__setattr__(self, "run_id", _check_uuid_text(self.run_id, "run_id"))
        for field in (
            "binding_generation", "registration_generation", "epoch_no",
            "after_event_seq", "after_revision",
        ):
            object.__setattr__(self, field, _check_int(getattr(self, field), field))
        object.__setattr__(self, "incarnation_id", _check_text(self.incarnation_id, "incarnation_id"))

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
    def from_mapping(cls, value: Mapping[str, Any]) -> Cursor:
        if not isinstance(value, Mapping):
            raise ValueError("cursor")
        required = {
            "v", "session_id", "run_id", "binding_generation", "registration_generation",
            "epoch_no", "after_event_seq", "after_revision", "incarnation_id",
        }
        if set(value) != required:
            raise ValueError("cursor keys")
        return cls(**dict(value))


@dataclass(frozen=True)
class Wake:
    ready: bool
    reason: str

    def __post_init__(self) -> None:
        if type(self.ready) is not bool or self.reason not in WAKE_REASONS:
            raise ValueError("wake")
        if self.ready != (self.reason != "none"):
            raise ValueError("wake readiness")

    def to_mapping(self) -> dict[str, Any]:
        return {"ready": self.ready, "reason": self.reason}


@dataclass(frozen=True)
class Error:
    code: str
    retryable: bool

    def __post_init__(self) -> None:
        if self.code not in ERROR_CODES or type(self.retryable) is not bool:
            raise ValueError("error")

    def to_mapping(self) -> dict[str, Any]:
        return {"code": self.code, "retryable": self.retryable}


@dataclass(frozen=True)
class ResponseEnvelope:
    v: int
    ok: bool
    disposition: str
    session_id: str
    run_id: str | None
    binding_generation: int | None
    snapshot: Mapping[str, Any] | None = None
    cursor: Cursor | None = None
    wake: Wake | None = None
    delivery: str | None = None
    error: Error | None = None

    def __post_init__(self) -> None:
        if self.v != CONTRACT_VERSION or type(self.ok) is not bool:
            raise ValueError("envelope")
        if self.disposition not in DISPOSITIONS:
            raise ValueError("disposition")
        object.__setattr__(self, "session_id", _check_uuid_text(self.session_id, "session_id"))
        if self.run_id is not None:
            object.__setattr__(self, "run_id", _check_uuid_text(self.run_id, "run_id"))
        if self.binding_generation is not None:
            object.__setattr__(self, "binding_generation", _check_int(self.binding_generation, "binding_generation"))
        object.__setattr__(self, "snapshot", _optional_frozen_object(self.snapshot, "snapshot"))
        if self.cursor is not None and not isinstance(self.cursor, Cursor):
            raise ValueError("cursor")
        if self.wake is not None and not isinstance(self.wake, Wake):
            raise ValueError("wake")
        if self.delivery is not None and self.delivery not in DELIVERY_STATES:
            raise ValueError("delivery")
        if self.error is not None and not isinstance(self.error, Error):
            raise ValueError("error")
        if self.ok != (self.error is None):
            raise ValueError("ok/error mismatch")
        if self.ok != (self.disposition in {"committed", "replay"}):
            raise ValueError("ok/disposition mismatch")

    def to_mapping(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "v": self.v,
            "ok": self.ok,
            "disposition": self.disposition,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
        }
        if self.snapshot is not None:
            result["snapshot"] = thaw_json(self.snapshot)
        if self.cursor is not None:
            result["cursor"] = self.cursor.to_mapping()
        if self.wake is not None:
            result["wake"] = self.wake.to_mapping()
        if self.delivery is not None:
            result["delivery"] = self.delivery
        if self.error is not None:
            result["error"] = self.error.to_mapping()
        return result


WRITE_REQUEST_TYPES = (StartRequest, CancelRequest, SteerRequest, RespondRequest)
REQUEST_TYPES = (StartRequest, PollRequest, WaitRequest, CancelRequest, SteerRequest, RespondRequest)
