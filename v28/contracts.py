"""Closed, immutable V28 M1 wire contracts and canonical encoding.

This module is deliberately transport- and storage-neutral.  It performs no
I/O and grants no authority: trusted callers must resolve principals, agent
bindings, workspace attestations, and execution identities outside these DTOs.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import re
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, fields
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType
from typing import Any, ClassVar

from v27.session.models import ERROR_CODES as V27_ERROR_CODES
from v27.session.models import canonical_json_bytes as _v27_canonical_json_bytes
from v27.session.models import derive_session_id

CONTRACT_VERSION = 1
INTERNAL_PRINCIPAL = "00000000-0000-0000-0000-000000000028"
DEFAULT_LEASE_MS = 2_700_000
MAX_LEASE_MS = 86_400_000
MAX_BLOB_BYTES = 1_048_576
INT32_MAX = 2**31 - 1
INT64_MAX = 2**63 - 1

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_COMMIT_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")


class V28Enum(str, Enum):
    """A closed string enum whose wire value is ``value``."""

    def __str__(self) -> str:
        return self.value


class EpicState(V28Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class CardState(V28Enum):
    PROPOSED = "proposed"
    READY = "ready"
    CLAIMED = "claimed"
    IN_PROGRESS = "in_progress"
    REVIEW = "review"
    DONE = "done"
    BLOCKED = "blocked"
    DEFERRED = "deferred"
    DROPPED = "dropped"
    MOVED = "moved"


class ClaimState(V28Enum):
    ACTIVE = "active"
    QUIESCING = "quiescing"
    RELEASED = "released"
    EXPIRED = "expired"
    REVOKED = "revoked"


class GateStatus(V28Enum):
    PENDING = "pending"
    PASSED = "passed"
    FAILED = "failed"
    WAIVED = "waived"
    STALE = "stale"


class IntentState(V28Enum):
    CREATED = "created"
    SUBMITTING = "submitting"
    SUBMITTED = "submitted"
    OBSERVED = "observed"
    CLOSED = "closed"
    UNKNOWN = "unknown"
    CANCELLED = "cancelled"


class QuotaState(V28Enum):
    HELD = "held"
    SPENT = "spent"
    RELEASED = "released"
    EXPIRED = "expired"


class QuotaEventKind(V28Enum):
    HOLD = "hold"
    SPEND = "spend"
    RELEASE = "release"


class EvidenceKind(V28Enum):
    COMMAND = "command"
    TEST = "test"
    REVIEW = "review"
    GIT_MERGE = "git_merge"
    SNAPSHOT = "snapshot"
    DISPATCH = "dispatch"
    QUIESCENCE = "quiescence"


class PathKind(V28Enum):
    EXACT = "exact"
    PREFIX = "prefix"


class ApplicationRole(V28Enum):
    AGENT = "agent"
    COORDINATOR = "coordinator"
    ADMIN = "admin"


class Disposition(V28Enum):
    COMMITTED = "committed"
    REPLAY = "replay"
    CONFLICT = "conflict"
    STALE = "stale"
    INVALID = "invalid"
    REJECTED = "rejected"
    UNKNOWN = "unknown"


class Delivery(V28Enum):
    ACCEPTED = "accepted"
    NOT_DISPATCHED = "not_dispatched"
    DELIVERY_UNCERTAIN = "delivery_uncertain"


class SnapshotStatus(V28Enum):
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    BLOCKED_UNKNOWN = "blocked_unknown"


class WakeReason(V28Enum):
    TERMINAL = "terminal"
    INTERACTION = "interaction"
    EPOCH = "epoch"
    EVENT = "event"
    NONE = "none"


class DebtState(V28Enum):
    CLEAR = "clear"
    PENDING = "pending"
    UNKNOWN = "unknown"


class UnknownKind(V28Enum):
    DELIVERY = "delivery"
    EXECUTION = "execution"
    SETTLEMENT = "settlement"


class AttemptKind(V28Enum):
    START = "start"
    DRIVE = "drive"
    CANCEL = "cancel"


class AttemptState(V28Enum):
    PERMITTED = "permitted"
    UNKNOWN = "unknown"
    RECORDED = "recorded"
    RECONCILED = "reconciled"


class ExecutionDisposition(V28Enum):
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    KNOWN_NOT_SENT = "known_not_sent"


class ProofSource(V28Enum):
    V28_PG_NO_SEND = "v28_pg_no_send"
    M3_FIXTURE = "m3_fixture"


class ProofOutcome(V28Enum):
    EXECUTED = "executed"
    KNOWN_NOT_SENT = "known_not_sent"


class CleanupState(V28Enum):
    COMPLETE = "complete"


class AdapterOutcomeKind(V28Enum):
    OBSERVED = "observed"
    UNCERTAIN = "uncertain"
    NOT_SENT = "not_sent"
    STALE_RUN_FENCE = "stale_run_fence"


class ErrorCode(V28Enum):
    INVALID_ARGS = "invalid_args"
    ARTIFACT_TOO_LARGE = "artifact_too_large"
    REQUEST_KEY_CONFLICT = "request_key_conflict"
    CARD_CLAIMED = "card_claimed"
    PATH_CONFLICT = "path_conflict"
    DISPATCH_ACTIVE = "dispatch_active"
    DISPATCH_IN_FLIGHT = "dispatch_in_flight"
    ALREADY_EXISTS = "already_exists"
    SETTLEMENT_CONFLICT = "settlement_conflict"
    STALE_REVISION = "stale_revision"
    STALE_EPOCH = "stale_epoch"
    STALE_OWNER_FENCE = "stale_owner_fence"
    STALE_RUN_FENCE = "stale_run_fence"
    EVIDENCE_STALE = "evidence_stale"
    CURSOR_STALE = "cursor_stale"
    PERMISSION_DENIED = "permission_denied"
    NOT_FOUND_OR_DENIED = "not_found_or_denied"
    INVALID_STATE = "invalid_state"
    EPIC_PAUSED = "epic_paused"
    EPIC_NOT_ACTIVE = "epic_not_active"
    CARD_NOT_READY = "card_not_ready"
    QUIESCENCE_REQUIRED = "quiescence_required"
    DISPATCH_UNKNOWN = "dispatch_unknown"
    QUOTA_EXCEEDED = "quota_exceeded"
    ARTIFACT_HASH_MISMATCH = "artifact_hash_mismatch"
    GATE_UNSATISFIED = "gate_unsatisfied"
    WAIVER_INVALID = "waiver_invalid"
    MIGRATION_MISMATCH = "migration_mismatch"
    CONFIG_UNKNOWN = "config_unknown"
    CANCEL_FENCE_UNAVAILABLE = "cancel_fence_unavailable"
    MILESTONE_UNAVAILABLE = "milestone_unavailable"
    SESSION_MISSING = "session_missing"
    UNKNOWN = "unknown"


# Public wire aliases.  Runtime checks are intentionally stricter than NewType.
U = str
S = str
N = int
P = int
I = int
B = bool
H = str
Bytes = str
Key = str
Time = str
Commit = str
Principal = str
Lease = int


def _fail(field: str, expected: str) -> None:
    raise ValueError(f"{field}: expected {expected}")


def check_text(value: Any, field: str = "value", *, maximum: int | None = None) -> str:
    if not isinstance(value, str) or not value or "\x00" in value:
        _fail(field, "nonempty UTF-8 string without NUL")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError(field) from exc
    if maximum is not None and len(value) > maximum:
        _fail(field, f"at most {maximum} characters")
    return value


def check_int(value: Any, field: str = "value", *, minimum: int = 0,
              maximum: int = INT64_MAX) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        _fail(field, f"integer in [{minimum}, {maximum}]")
    return value


def check_positive(value: Any, field: str = "value", *, maximum: int = INT64_MAX) -> int:
    return check_int(value, field, minimum=1, maximum=maximum)


def check_signed_int32(value: Any, field: str = "value") -> int:
    return check_int(value, field, minimum=-(2**31), maximum=INT32_MAX)


def check_bool(value: Any, field: str = "value") -> bool:
    if type(value) is not bool:
        _fail(field, "boolean")
    return value


def check_uuid(value: Any, field: str = "value") -> str:
    if not isinstance(value, str) or _UUID_RE.fullmatch(value) is None:
        _fail(field, "canonical lowercase UUID")
    try:
        uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(field) from exc
    return value


def check_principal(value: Any, field: str = "principal", *, public: bool = True) -> str:
    principal = check_uuid(value, field)
    if public and principal == INTERNAL_PRINCIPAL:
        _fail(field, "application principal (reserved internal principal forbidden)")
    return principal


def check_hash(value: Any, field: str = "value") -> str:
    if not isinstance(value, str) or _HASH_RE.fullmatch(value) is None:
        _fail(field, "64 lowercase hexadecimal characters")
    return value


def check_commit(value: Any, field: str = "value") -> str:
    if not isinstance(value, str) or _COMMIT_RE.fullmatch(value) is None:
        _fail(field, "lowercase 40- or 64-digit Git object ID")
    return value


def check_key(value: Any, field: str = "request_key") -> str:
    return check_text(value, field, maximum=512)


def check_time(value: Any, field: str = "time") -> str:
    if not isinstance(value, str) or _TIME_RE.fullmatch(value) is None:
        _fail(field, "UTC RFC 3339 timestamp with six fractional digits and Z")
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError(field) from exc
    # Reject leap-second-like or platform-normalized inputs.
    if parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ") != value:
        _fail(field, "canonical UTC timestamp")
    return value


def check_lease(value: Any, field: str = "lease_ms") -> int:
    if value is None:
        return DEFAULT_LEASE_MS
    return check_int(value, field, minimum=1, maximum=MAX_LEASE_MS)


def check_bytes(value: Any, field: str = "bytes") -> str:
    if not isinstance(value, str) or "\x00" in value:
        _fail(field, "padded RFC 4648 Base64")
    try:
        raw = base64.b64decode(value.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise ValueError(field) from exc
    if base64.b64encode(raw).decode("ascii") != value:
        _fail(field, "canonical padded RFC 4648 Base64")
    return value


def decode_bytes(value: Any, field: str = "bytes") -> bytes:
    return base64.b64decode(check_bytes(value, field).encode("ascii"), validate=True)


def check_json_object(value: Any, field: str = "value") -> FrozenMap:
    if not isinstance(value, Mapping):
        _fail(field, "JSON object")
    frozen = freeze_json(value)
    if not isinstance(frozen, FrozenMap):
        _fail(field, "JSON object")
    return frozen


def check_enum(enum_type: type[V28Enum], value: Any, field: str) -> V28Enum:
    if isinstance(value, enum_type):
        return value
    if not isinstance(value, str):
        _fail(field, f"one of {sorted(item.value for item in enum_type)}")
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ValueError(field) from exc


def check_sequence(value: Any, field: str, validator, *, nonempty: bool = False) -> tuple:
    if not isinstance(value, (list, tuple)):
        _fail(field, "ordered array")
    result = tuple(validator(item, f"{field}[{index}]") for index, item in enumerate(value))
    if nonempty and not result:
        _fail(field, "nonempty ordered array")
    return result


class FrozenMap(Mapping[str, Any]):
    """Deeply immutable, validated JSON object."""

    __slots__ = ("_data", "_hash")

    def __init__(self, value: Mapping[str, Any]):
        if not isinstance(value, Mapping):
            raise TypeError("JSON object expected")
        data: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str) or not key or "\x00" in key:
                raise ValueError("object key must be nonempty and NUL-free")
            try:
                key.encode("utf-8", errors="strict")
            except UnicodeEncodeError as exc:
                raise ValueError("object key") from exc
            if key in data:
                raise ValueError("duplicate object key")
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
        return f"FrozenMap({self._data!r})"

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, FrozenMap):
            return self._data == other._data
        if isinstance(other, Mapping):
            return self._data == dict(other)
        return NotImplemented

    def __hash__(self) -> int:
        cached = self._hash
        if cached is None:
            cached = hash(tuple((key, self._data[key]) for key in sorted(self._data)))
            object.__setattr__(self, "_hash", cached)
        return cached


def freeze_json(value: Any) -> Any:
    if isinstance(value, FrozenMap):
        return value
    if value is None or type(value) is bool:
        return value
    if type(value) is int:
        return value
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError("non-finite JSON number")
        return value
    if isinstance(value, Enum):
        return freeze_json(value.value)
    if isinstance(value, str):
        return check_text(value, "json_string", maximum=None) if value else _allow_empty_string(value)
    if isinstance(value, Mapping):
        return FrozenMap(value)
    if isinstance(value, (list, tuple)):
        return tuple(freeze_json(item) for item in value)
    raise TypeError(f"unsupported JSON value: {type(value).__name__}")


def _allow_empty_string(value: str) -> str:
    if "\x00" in value:
        raise ValueError("json_string")
    try:
        value.encode("utf-8", errors="strict")
    except UnicodeEncodeError as exc:
        raise ValueError("json_string") from exc
    return value


def thaw_json(value: Any) -> Any:
    if isinstance(value, ClosedDTO):
        return value.to_mapping()
    if isinstance(value, FrozenMap):
        return {key: thaw_json(value[key]) for key in value}
    if isinstance(value, tuple):
        return [thaw_json(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    return value


def canonical_json_bytes(value: Any) -> bytes:
    """UTF-8 sorted-key JSON, explicit nulls, ordered arrays, no normalization."""
    # Validate with V28's stricter rules first, then preserve V27 byte encoding.
    return _v27_canonical_json_bytes(freeze_json(value))


def decode_canonical_json(data: bytes | bytearray | str) -> Any:
    """Strict JSON parser: duplicate/empty keys, NUL, UTF-8 and NaN are rejected."""
    if isinstance(data, (bytes, bytearray)):
        try:
            text = bytes(data).decode("utf-8", errors="strict")
        except UnicodeDecodeError as exc:
            raise ValueError("invalid UTF-8") from exc
    elif isinstance(data, str):
        text = data
        if "\x00" in text:
            raise ValueError("NUL")
    else:
        raise TypeError("JSON text or UTF-8 bytes expected")

    def pairs(items):
        result = {}
        for key, item in items:
            if not key or "\x00" in key:
                raise ValueError("empty or NUL object key")
            if key in result:
                raise ValueError("duplicate object key")
            result[key] = item
        return result

    def constant(_value):
        raise ValueError("non-finite JSON number")

    try:
        parsed = json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except (json.JSONDecodeError, UnicodeError) as exc:
        raise ValueError("invalid JSON") from exc
    return freeze_json(parsed)


def canonical_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def sha256_bytes(value: bytes) -> str:
    if not isinstance(value, bytes):
        raise TypeError("bytes expected")
    return hashlib.sha256(value).hexdigest()


def dto_canonical_bytes(value: Any) -> bytes:
    if not isinstance(value, ClosedDTO):
        raise TypeError("closed V28 DTO expected")
    return canonical_json_bytes(value.to_mapping())


def dto_digest(value: Any) -> str:
    return sha256_bytes(dto_canonical_bytes(value))


def normalize_path(value: Any, field: str = "path") -> str:
    path = check_text(value, field)
    if path.startswith("/") or "\\" in path or any(char in path for char in "*?[]"):
        _fail(field, "repo-relative POSIX path without glob/backslash")
    if any(segment == ".." for segment in path.split("/")):
        _fail(field, "path without parent traversal")
    segments = [segment for segment in path.split("/") if segment not in ("", ".")]
    normalized = "/".join(segments)
    if not normalized:
        _fail(field, "nonempty normalized path")
    return normalized


def paths_conflict(left: PathSpec | Mapping[str, Any], right: PathSpec | Mapping[str, Any]) -> bool:
    """Segment-aware path conflict; glob syntax has already been rejected."""
    if not isinstance(left, PathSpec):
        left = PathSpec.from_mapping(left)
    if not isinstance(right, PathSpec):
        right = PathSpec.from_mapping(right)
    if left.repo_id != right.repo_id:
        return False
    a, b = left.path, right.path
    if a == b:
        return True
    if left.path_kind is PathKind.PREFIX and b.startswith(a + "/"):
        return True
    if right.path_kind is PathKind.PREFIX and a.startswith(b + "/"):
        return True
    return False


def _exact_keys(mapping: Mapping[str, Any], expected: set[str], name: str) -> None:
    if not isinstance(mapping, Mapping) or set(mapping) != expected:
        raise ValueError(f"{name}: closed object keys mismatch")


def _optional_uuid(value: Any, field: str) -> str | None:
    return None if value is None else check_uuid(value, field)


def _optional_hash(value: Any, field: str) -> str | None:
    return None if value is None else check_hash(value, field)


def _optional_text(value: Any, field: str) -> str | None:
    return None if value is None else check_text(value, field)


def _optional_commit(value: Any, field: str) -> str | None:
    return None if value is None else check_commit(value, field)


class ClosedDTO:
    """Base for closed dataclasses; ``from_mapping`` requires every wire key."""

    @classmethod
    def field_names(cls) -> tuple[str, ...]:
        return tuple(item.name for item in fields(cls))  # type: ignore[arg-type]

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]):
        _exact_keys(value, set(cls.field_names()), cls.__name__)
        return cls(**dict(value))

    def to_mapping(self) -> dict[str, Any]:
        return {name: thaw_json(getattr(self, name)) for name in self.field_names()}

    def __repr__(self) -> str:
        body = ", ".join(f"{name}={getattr(self, name)!r}" for name in self.field_names())
        return f"{type(self).__name__}({body})"


@dataclass(frozen=True, slots=True)
class PathSpec(ClosedDTO):
    repo_id: str
    path: str
    path_kind: PathKind | str

    def __post_init__(self):
        object.__setattr__(self, "repo_id", check_uuid(self.repo_id, "repo_id"))
        object.__setattr__(self, "path", normalize_path(self.path))
        object.__setattr__(self, "path_kind", check_enum(PathKind, self.path_kind, "path_kind"))


@dataclass(frozen=True, slots=True)
class GateRef(ClosedDTO):
    gate_definition_id: str
    version: int

    def __post_init__(self):
        object.__setattr__(self, "gate_definition_id", check_uuid(self.gate_definition_id, "gate_definition_id"))
        object.__setattr__(self, "version", check_positive(self.version, "version"))


@dataclass(frozen=True, slots=True)
class AcceptanceCommand(ClosedDTO):
    argv: tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "argv", check_sequence(self.argv, "argv", check_text, nonempty=True))


@dataclass(frozen=True, slots=True)
class ApprovalRef(ClosedDTO):
    uri: str
    artifact_hash: str
    git_commit: str | None

    def __post_init__(self):
        object.__setattr__(self, "uri", check_text(self.uri, "uri"))
        object.__setattr__(self, "artifact_hash", check_hash(self.artifact_hash, "artifact_hash"))
        object.__setattr__(self, "git_commit", _optional_commit(self.git_commit, "git_commit"))


@dataclass(frozen=True, slots=True)
class AcceptancePolicy(ClosedDTO):
    require_review_evidence: bool

    def __post_init__(self):
        object.__setattr__(self, "require_review_evidence", check_bool(self.require_review_evidence, "require_review_evidence"))


@dataclass(frozen=True, slots=True)
class ResumeCondition(ClosedDTO):
    decision_id: str | None

    def __post_init__(self):
        object.__setattr__(self, "decision_id", _optional_uuid(self.decision_id, "decision_id"))


@dataclass(frozen=True, slots=True)
class PredicateSpec(ClosedDTO):
    required_evidence_kinds: tuple[EvidenceKind, ...]
    require_command_success: bool

    def __post_init__(self):
        object.__setattr__(self, "required_evidence_kinds", check_sequence(
            self.required_evidence_kinds, "required_evidence_kinds",
            lambda value, field: check_enum(EvidenceKind, value, field)))
        object.__setattr__(self, "require_command_success", check_bool(self.require_command_success, "require_command_success"))


@dataclass(frozen=True, slots=True)
class Workspace(ClosedDTO):
    repo_id: str
    worktree_ref: str
    base_commit: str
    head_commit: str

    def __post_init__(self):
        object.__setattr__(self, "repo_id", check_uuid(self.repo_id, "repo_id"))
        object.__setattr__(self, "worktree_ref", check_text(self.worktree_ref, "worktree_ref"))
        object.__setattr__(self, "base_commit", check_commit(self.base_commit, "base_commit"))
        object.__setattr__(self, "head_commit", check_commit(self.head_commit, "head_commit"))


@dataclass(frozen=True, slots=True)
class StartMessage(ClosedDTO):
    role: str
    content: str

    def __post_init__(self):
        if self.role != "user":
            raise ValueError("role")
        object.__setattr__(self, "content", check_text(self.content, "content"))


@dataclass(frozen=True, slots=True)
class DispatchInput(ClosedDTO):
    messages: tuple[StartMessage, ...]

    def __post_init__(self):
        object.__setattr__(self, "messages", check_sequence(self.messages, "messages", _start_message, nonempty=True))


def _start_message(value: Any, field: str) -> StartMessage:
    if isinstance(value, StartMessage):
        return value
    return StartMessage.from_mapping(value)


@dataclass(frozen=True, slots=True)
class Budget(ClosedDTO):
    steps: int
    tokens: int
    tool_calls: int
    wall_ms: int

    def __post_init__(self):
        object.__setattr__(self, "steps", check_positive(self.steps, "steps", maximum=INT32_MAX))
        object.__setattr__(self, "tokens", check_int(self.tokens, "tokens"))
        object.__setattr__(self, "tool_calls", check_int(self.tool_calls, "tool_calls", maximum=INT32_MAX))
        object.__setattr__(self, "wall_ms", check_positive(self.wall_ms, "wall_ms"))


@dataclass(frozen=True, slots=True)
class StartConfig(ClosedDTO):
    endpoint: str
    input: DispatchInput
    budget: Budget
    catalog: FrozenMap

    def __post_init__(self):
        object.__setattr__(self, "endpoint", check_text(self.endpoint, "endpoint"))
        if not isinstance(self.input, DispatchInput):
            object.__setattr__(self, "input", DispatchInput.from_mapping(self.input))
        if not isinstance(self.budget, Budget):
            object.__setattr__(self, "budget", Budget.from_mapping(self.budget))
        object.__setattr__(self, "catalog", check_json_object(self.catalog, "catalog"))


@dataclass(frozen=True, slots=True)
class StoredStart(ClosedDTO):
    v: int
    principal: str
    client_session_key: str
    session_id: str
    request_key: str
    endpoint: str
    input: DispatchInput
    budget: Budget
    catalog: FrozenMap
    scope_id: str
    owner_fiber_id: str | None
    catalog_digest: str
    start_request_digest: str

    def __post_init__(self):
        if type(self.v) is not int or self.v != 1:
            raise ValueError("v")
        object.__setattr__(self, "principal", check_uuid(self.principal, "principal",))
        object.__setattr__(self, "client_session_key", check_text(self.client_session_key, "client_session_key"))
        object.__setattr__(self, "session_id", check_uuid(self.session_id, "session_id"))
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "endpoint", check_text(self.endpoint, "endpoint"))
        if not isinstance(self.input, DispatchInput):
            object.__setattr__(self, "input", DispatchInput.from_mapping(self.input))
        if not isinstance(self.budget, Budget):
            object.__setattr__(self, "budget", Budget.from_mapping(self.budget))
        object.__setattr__(self, "catalog", check_json_object(self.catalog, "catalog"))
        object.__setattr__(self, "scope_id", check_uuid(self.scope_id, "scope_id"))
        object.__setattr__(self, "owner_fiber_id", _optional_uuid(self.owner_fiber_id, "owner_fiber_id"))
        object.__setattr__(self, "catalog_digest", check_hash(self.catalog_digest, "catalog_digest"))
        object.__setattr__(self, "start_request_digest", check_hash(self.start_request_digest, "start_request_digest"))
        if self.session_id != derive_session_id(self.client_session_key):
            raise ValueError("session_id")
        if self.catalog_digest != canonical_digest(self.catalog):
            raise ValueError("catalog_digest")
        if self.start_request_digest != start_request_digest(self):
            raise ValueError("start_request_digest")


def start_request_value(stored: StoredStart) -> dict[str, Any]:
    if not isinstance(stored, StoredStart):
        raise TypeError("StoredStart expected")
    return {
        "principal": stored.principal,
        "client_session_key": stored.client_session_key,
        "input": stored.input.to_mapping(),
        "budget": stored.budget.to_mapping(),
        "request_key": stored.request_key,
        "endpoint": stored.endpoint,
        "catalog": thaw_json(stored.catalog),
    }


def start_request_digest(stored: StoredStart) -> str:
    return canonical_digest(start_request_value(stored))


def input_digest(value: DispatchInput) -> str:
    return canonical_digest(value)


@dataclass(frozen=True, slots=True)
class EvidencePair(ClosedDTO):
    evidence_id: str
    artifact_hash: str

    def __post_init__(self):
        object.__setattr__(self, "evidence_id", check_uuid(self.evidence_id, "evidence_id"))
        object.__setattr__(self, "artifact_hash", check_hash(self.artifact_hash, "artifact_hash"))


@dataclass(frozen=True, slots=True)
class EvidenceInput(ClosedDTO):
    evidence_id: str
    card_id: str
    kind: EvidenceKind | str
    artifact_hash: str
    artifact_blob_hash: str | None
    external_uri: str | None
    producer_dispatch_id: str | None
    producer_run_id: str | None
    producer_effect_id: str | None
    command_digest: str | None
    worktree_ref: str | None
    base_commit: str | None
    head_commit: str | None
    exit_code: int | None
    output_hash: str | None
    git_head: str | None
    quiescence_payload: QuiescencePayload | None

    def __post_init__(self):
        object.__setattr__(self, "evidence_id", check_uuid(self.evidence_id, "evidence_id"))
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "kind", check_enum(EvidenceKind, self.kind, "kind"))
        object.__setattr__(self, "artifact_hash", check_hash(self.artifact_hash, "artifact_hash"))
        object.__setattr__(self, "artifact_blob_hash", _optional_hash(self.artifact_blob_hash, "artifact_blob_hash"))
        object.__setattr__(self, "external_uri", _optional_text(self.external_uri, "external_uri"))
        if (self.artifact_blob_hash is None) == (self.external_uri is None):
            raise ValueError("exactly one evidence storage locator required")
        if self.artifact_blob_hash is not None and self.artifact_blob_hash != self.artifact_hash:
            raise ValueError("artifact_blob_hash")
        object.__setattr__(self, "producer_dispatch_id", _optional_uuid(self.producer_dispatch_id, "producer_dispatch_id"))
        object.__setattr__(self, "producer_run_id", _optional_uuid(self.producer_run_id, "producer_run_id"))
        object.__setattr__(self, "producer_effect_id", _optional_uuid(self.producer_effect_id, "producer_effect_id"))
        object.__setattr__(self, "command_digest", _optional_hash(self.command_digest, "command_digest"))
        object.__setattr__(self, "worktree_ref", _optional_text(self.worktree_ref, "worktree_ref"))
        object.__setattr__(self, "base_commit", _optional_commit(self.base_commit, "base_commit"))
        object.__setattr__(self, "head_commit", _optional_commit(self.head_commit, "head_commit"))
        object.__setattr__(self, "exit_code", None if self.exit_code is None else check_signed_int32(self.exit_code, "exit_code"))
        object.__setattr__(self, "output_hash", _optional_hash(self.output_hash, "output_hash"))
        object.__setattr__(self, "git_head", _optional_commit(self.git_head, "git_head"))
        if self.quiescence_payload is not None and not isinstance(self.quiescence_payload, QuiescencePayload):
            object.__setattr__(self, "quiescence_payload", QuiescencePayload.from_mapping(self.quiescence_payload))
        if self.kind in (EvidenceKind.COMMAND, EvidenceKind.TEST):
            required = (self.command_digest, self.worktree_ref, self.base_commit,
                        self.head_commit, self.git_head, self.exit_code, self.output_hash)
            if any(item is None for item in required):
                raise ValueError("command/test evidence requires complete execution facts")
        if self.kind is EvidenceKind.QUIESCENCE and self.quiescence_payload is None:
            raise ValueError("quiescence_payload")
        if self.kind is not EvidenceKind.QUIESCENCE and self.quiescence_payload is not None:
            raise ValueError("quiescence_payload")


@dataclass(frozen=True, slots=True)
class GateInput(ClosedDTO):
    card_id: str
    card_revision: int
    spec_revision_id: str
    spec_content_hash: str
    repo_id: str
    base_commit: str
    head_commit: str
    acceptance_commands_digest: str
    evidence: tuple[EvidencePair, ...]
    gate_definition_id: str
    gate_version: int
    predicate_digest: str

    def __post_init__(self):
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "card_revision", check_positive(self.card_revision, "card_revision"))
        object.__setattr__(self, "spec_revision_id", check_uuid(self.spec_revision_id, "spec_revision_id"))
        object.__setattr__(self, "spec_content_hash", check_hash(self.spec_content_hash, "spec_content_hash"))
        object.__setattr__(self, "repo_id", check_uuid(self.repo_id, "repo_id"))
        object.__setattr__(self, "base_commit", check_commit(self.base_commit, "base_commit"))
        object.__setattr__(self, "head_commit", check_commit(self.head_commit, "head_commit"))
        object.__setattr__(self, "acceptance_commands_digest", check_hash(self.acceptance_commands_digest, "acceptance_commands_digest"))
        object.__setattr__(self, "evidence", check_sequence(self.evidence, "evidence", _evidence_pair))
        object.__setattr__(self, "gate_definition_id", check_uuid(self.gate_definition_id, "gate_definition_id"))
        object.__setattr__(self, "gate_version", check_positive(self.gate_version, "gate_version"))
        object.__setattr__(self, "predicate_digest", check_hash(self.predicate_digest, "predicate_digest"))


def _evidence_pair(value: Any, field: str) -> EvidencePair:
    return value if isinstance(value, EvidencePair) else EvidencePair.from_mapping(value)


def acceptance_commands_digest(commands: tuple[AcceptanceCommand, ...] | list[AcceptanceCommand]) -> str:
    return canonical_digest([item.to_mapping() for item in commands])


@dataclass(frozen=True, slots=True)
class Cursor(ClosedDTO):
    v: int
    session_id: str
    run_id: str
    binding_generation: int
    registration_generation: int
    epoch_no: int
    after_event_seq: int
    after_revision: int
    incarnation_id: str

    def __post_init__(self):
        if type(self.v) is not int or self.v != 1:
            raise ValueError("v")
        object.__setattr__(self, "session_id", check_uuid(self.session_id, "session_id"))
        object.__setattr__(self, "run_id", check_uuid(self.run_id, "run_id"))
        for field in ("binding_generation", "registration_generation", "epoch_no", "after_event_seq", "after_revision"):
            object.__setattr__(self, field, check_int(getattr(self, field), field))
        object.__setattr__(self, "incarnation_id", check_text(self.incarnation_id, "incarnation_id"))


@dataclass(frozen=True, slots=True)
class Wake(ClosedDTO):
    ready: bool
    reason: WakeReason | str

    def __post_init__(self):
        object.__setattr__(self, "ready", check_bool(self.ready, "ready"))
        object.__setattr__(self, "reason", check_enum(WakeReason, self.reason, "reason"))
        if self.ready != (self.reason is not WakeReason.NONE):
            raise ValueError("wake readiness")


@dataclass(frozen=True, slots=True)
class Snapshot(ClosedDTO):
    status: SnapshotStatus | str
    scope_id: str | None
    driving_generation: int | None
    waiting_interaction_id: str | None
    snapshot_digest: str

    def __post_init__(self):
        object.__setattr__(self, "status", check_enum(SnapshotStatus, self.status, "status"))
        object.__setattr__(self, "scope_id", _optional_uuid(self.scope_id, "scope_id"))
        object.__setattr__(self, "driving_generation", None if self.driving_generation is None else check_int(self.driving_generation, "driving_generation"))
        object.__setattr__(self, "waiting_interaction_id", _optional_text(self.waiting_interaction_id, "waiting_interaction_id"))
        object.__setattr__(self, "snapshot_digest", check_hash(self.snapshot_digest, "snapshot_digest"))


@dataclass(frozen=True, slots=True)
class Observation(ClosedDTO):
    dispatch_id: str
    state: IntentState | str
    session_id: str
    run_id: str
    binding_generation: int
    snapshot: Snapshot
    cursor: Cursor
    wake: Wake | None
    cursor_reset: bool

    def __post_init__(self):
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        object.__setattr__(self, "state", check_enum(IntentState, self.state, "state"))
        object.__setattr__(self, "session_id", check_uuid(self.session_id, "session_id"))
        object.__setattr__(self, "run_id", check_uuid(self.run_id, "run_id"))
        object.__setattr__(self, "binding_generation", check_positive(self.binding_generation, "binding_generation"))
        for field, cls in (("snapshot", Snapshot), ("cursor", Cursor)):
            value = getattr(self, field)
            if not isinstance(value, cls):
                object.__setattr__(self, field, cls.from_mapping(value))
        if self.wake is not None and not isinstance(self.wake, Wake):
            object.__setattr__(self, "wake", Wake.from_mapping(self.wake))
        object.__setattr__(self, "cursor_reset", check_bool(self.cursor_reset, "cursor_reset"))
        if self.cursor.session_id != self.session_id or self.cursor.run_id != self.run_id or self.cursor.binding_generation != self.binding_generation:
            raise ValueError("observation identity")


@dataclass(frozen=True, slots=True)
class V27Error(ClosedDTO):
    code: str
    retryable: bool

    def __post_init__(self):
        if self.code not in V27_ERROR_CODES:
            raise ValueError("V27 error code")
        object.__setattr__(self, "code", self.code)
        object.__setattr__(self, "retryable", check_bool(self.retryable, "retryable"))


@dataclass(frozen=True, slots=True)
class NormalizedV27Envelope(ClosedDTO):
    v: int
    ok: bool
    disposition: Disposition | str
    session_id: str
    run_id: str | None
    binding_generation: int | None
    snapshot: FrozenMap | None
    cursor: Cursor | None
    wake: Wake | None
    delivery: Delivery | str | None
    error: V27Error | None

    def __post_init__(self):
        if type(self.v) is not int or self.v != 1:
            raise ValueError("v")
        object.__setattr__(self, "ok", check_bool(self.ok, "ok"))
        if self.disposition not in {"committed", "replay", "conflict", "stale", "invalid", "unknown"}:
            raise ValueError("disposition")
        object.__setattr__(self, "session_id", check_uuid(self.session_id, "session_id"))
        object.__setattr__(self, "run_id", _optional_uuid(self.run_id, "run_id"))
        object.__setattr__(self, "binding_generation", None if self.binding_generation is None else check_int(self.binding_generation, "binding_generation"))
        object.__setattr__(self, "snapshot", None if self.snapshot is None else check_json_object(self.snapshot, "snapshot"))
        if self.cursor is not None and not isinstance(self.cursor, Cursor):
            object.__setattr__(self, "cursor", Cursor.from_mapping(self.cursor))
        if self.wake is not None and not isinstance(self.wake, Wake):
            object.__setattr__(self, "wake", Wake.from_mapping(self.wake))
        if self.delivery is not None:
            object.__setattr__(self, "delivery", check_enum(Delivery, self.delivery, "delivery"))
        if self.error is not None and not isinstance(self.error, V27Error):
            object.__setattr__(self, "error", V27Error.from_mapping(self.error))
        if self.ok != (self.error is None) or self.ok != (self.disposition in {"committed", "replay"}):
            raise ValueError("ok/disposition/error mismatch")
        if self.cursor is not None and (self.cursor.session_id != self.session_id or self.cursor.run_id != self.run_id or self.cursor.binding_generation != self.binding_generation):
            raise ValueError("envelope/cursor identity")


@dataclass(frozen=True, slots=True)
class DebtFacts(ClosedDTO):
    pending_work: bool
    recovery_has_more: bool
    open_effect_ids: tuple[str, ...]
    residual_debt_ids: tuple[str, ...]

    def __post_init__(self):
        for field in ("pending_work", "recovery_has_more"):
            object.__setattr__(self, field, check_bool(getattr(self, field), field))
        object.__setattr__(self, "open_effect_ids", check_sequence(self.open_effect_ids, "open_effect_ids", check_uuid))
        object.__setattr__(self, "residual_debt_ids", check_sequence(self.residual_debt_ids, "residual_debt_ids", check_text))


@dataclass(frozen=True, slots=True)
class DebtProof(ClosedDTO):
    pending_work: bool
    recovery_has_more: bool
    open_effect_ids: tuple[str, ...]
    residual_debt_ids: tuple[str, ...]
    proof_digest: str

    def __post_init__(self):
        object.__setattr__(self, "pending_work", check_bool(self.pending_work, "pending_work"))
        object.__setattr__(self, "recovery_has_more", check_bool(self.recovery_has_more, "recovery_has_more"))
        object.__setattr__(self, "open_effect_ids", check_sequence(self.open_effect_ids, "open_effect_ids", check_uuid))
        object.__setattr__(self, "residual_debt_ids", check_sequence(self.residual_debt_ids, "residual_debt_ids", check_text))
        object.__setattr__(self, "proof_digest", check_hash(self.proof_digest, "proof_digest"))


@dataclass(frozen=True, slots=True)
class DispatchProof(ClosedDTO):
    dispatch_id: str
    session_id: str
    outcome: ProofOutcome | str
    run_id: str | None
    binding_generation: int | None
    execution_receipt_id: str
    terminal_digest: str
    cleanup: CleanupState | str
    debt: DebtProof

    def __post_init__(self):
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        object.__setattr__(self, "session_id", check_uuid(self.session_id, "session_id"))
        object.__setattr__(self, "outcome", check_enum(ProofOutcome, self.outcome, "outcome"))
        object.__setattr__(self, "run_id", _optional_uuid(self.run_id, "run_id"))
        object.__setattr__(self, "binding_generation", None if self.binding_generation is None else check_positive(self.binding_generation, "binding_generation"))
        object.__setattr__(self, "execution_receipt_id", check_uuid(self.execution_receipt_id, "execution_receipt_id"))
        object.__setattr__(self, "terminal_digest", check_hash(self.terminal_digest, "terminal_digest"))
        object.__setattr__(self, "cleanup", check_enum(CleanupState, self.cleanup, "cleanup"))
        if not isinstance(self.debt, DebtProof):
            object.__setattr__(self, "debt", DebtProof.from_mapping(self.debt))
        if self.outcome is ProofOutcome.EXECUTED and (self.run_id is None or self.binding_generation is None):
            raise ValueError("executed proof requires run/binding")
        if self.outcome is ProofOutcome.KNOWN_NOT_SENT and (self.run_id is not None or self.binding_generation is not None):
            raise ValueError("known_not_sent proof requires null run/binding")


@dataclass(frozen=True, slots=True)
class QuiescencePayload(ClosedDTO):
    v: int
    card_id: str
    card_revision: int
    claim_id: str
    claim_epoch: int
    transfer_id: str | None
    dispatches: tuple[DispatchProof, ...]
    producer_principal: str
    producer_agent: str
    issued_at: str
    content_hash: str

    def __post_init__(self):
        if type(self.v) is not int or self.v != 1:
            raise ValueError("v")
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "card_revision", check_positive(self.card_revision, "card_revision"))
        object.__setattr__(self, "claim_id", check_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "claim_epoch", check_positive(self.claim_epoch, "claim_epoch"))
        object.__setattr__(self, "transfer_id", _optional_uuid(self.transfer_id, "transfer_id"))
        object.__setattr__(self, "dispatches", check_sequence(self.dispatches, "dispatches", _dispatch_proof))
        ids = [item.dispatch_id for item in self.dispatches]
        if ids != sorted(ids) or len(ids) != len(set(ids)):
            raise ValueError("dispatches must be unique ascending UUIDs")
        object.__setattr__(self, "producer_principal", check_principal(self.producer_principal, "producer_principal"))
        object.__setattr__(self, "producer_agent", check_text(self.producer_agent, "producer_agent"))
        object.__setattr__(self, "issued_at", check_time(self.issued_at, "issued_at"))
        object.__setattr__(self, "content_hash", check_hash(self.content_hash, "content_hash"))
        if self.content_hash != quiescence_payload_digest(self):
            raise ValueError("content_hash")


def _dispatch_proof(value: Any, field: str) -> DispatchProof:
    return value if isinstance(value, DispatchProof) else DispatchProof.from_mapping(value)


def quiescence_payload_digest(payload: QuiescencePayload) -> str:
    body = payload.to_mapping()
    del body["content_hash"]
    return canonical_digest(body)


@dataclass(frozen=True, slots=True)
class TrustedDebtRecord(ClosedDTO):
    v: int
    source: ProofSource | str
    card_id: str
    card_revision: int
    claim_id: str
    claim_epoch: int
    transfer_id: str | None
    dispatch_id: str
    owner_fence: int
    session_id: str
    outcome: ProofOutcome | str
    run_id: str | None
    binding_generation: int | None
    execution_receipt_id: str
    terminal_digest: str
    cleanup: CleanupState | str
    debt: DebtFacts
    producer_principal: str
    producer_agent: str
    observed_at: str

    def __post_init__(self):
        if type(self.v) is not int or self.v != 1:
            raise ValueError("v")
        object.__setattr__(self, "source", check_enum(ProofSource, self.source, "source"))
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "card_revision", check_positive(self.card_revision, "card_revision"))
        object.__setattr__(self, "claim_id", check_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "claim_epoch", check_positive(self.claim_epoch, "claim_epoch"))
        object.__setattr__(self, "transfer_id", _optional_uuid(self.transfer_id, "transfer_id"))
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        object.__setattr__(self, "owner_fence", check_positive(self.owner_fence, "owner_fence"))
        object.__setattr__(self, "session_id", check_uuid(self.session_id, "session_id"))
        object.__setattr__(self, "outcome", check_enum(ProofOutcome, self.outcome, "outcome"))
        object.__setattr__(self, "run_id", _optional_uuid(self.run_id, "run_id"))
        object.__setattr__(self, "binding_generation", None if self.binding_generation is None else check_positive(self.binding_generation, "binding_generation"))
        object.__setattr__(self, "execution_receipt_id", check_uuid(self.execution_receipt_id, "execution_receipt_id"))
        object.__setattr__(self, "terminal_digest", check_hash(self.terminal_digest, "terminal_digest"))
        object.__setattr__(self, "cleanup", check_enum(CleanupState, self.cleanup, "cleanup"))
        if not isinstance(self.debt, DebtFacts):
            object.__setattr__(self, "debt", DebtFacts.from_mapping(self.debt))
        object.__setattr__(self, "producer_principal", check_principal(self.producer_principal, "producer_principal", public=False))
        object.__setattr__(self, "producer_agent", check_text(self.producer_agent, "producer_agent"))
        object.__setattr__(self, "observed_at", check_time(self.observed_at, "observed_at"))
        if self.outcome is ProofOutcome.EXECUTED and (self.run_id is None or self.binding_generation is None):
            raise ValueError("executed record requires run/binding")
        if self.outcome is ProofOutcome.KNOWN_NOT_SENT and (self.run_id is not None or self.binding_generation is not None):
            raise ValueError("known_not_sent record requires null run/binding")


def debt_proof_preimage(record: TrustedDebtRecord) -> bytes:
    return canonical_json_bytes({"v": 1, "kind": "v28.debt_proof", "record": record.to_mapping()})


def debt_proof_digest(record: TrustedDebtRecord) -> str:
    return sha256_bytes(debt_proof_preimage(record))


@dataclass(frozen=True, slots=True)
class DebtRecordInput(ClosedDTO):
    kind: str
    card_id: str | None
    expected_card_revision: int | None
    claim_id: str | None
    expected_claim_epoch: int | None
    transfer_id: str | None
    dispatch_id: str | None
    expected_dispatch_owner_fence: int | None
    record: TrustedDebtRecord | None

    def __post_init__(self):
        if self.kind == "pg_no_send":
            for field in ("card_id", "claim_id", "dispatch_id"):
                object.__setattr__(self, field, check_uuid(getattr(self, field), field))
            object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
            object.__setattr__(self, "expected_claim_epoch", check_positive(self.expected_claim_epoch, "expected_claim_epoch"))
            object.__setattr__(self, "expected_dispatch_owner_fence", check_positive(self.expected_dispatch_owner_fence, "expected_dispatch_owner_fence"))
            object.__setattr__(self, "transfer_id", _optional_uuid(self.transfer_id, "transfer_id"))
            if self.record is not None:
                raise ValueError("record")
        elif self.kind == "fixture":
            if not isinstance(self.record, TrustedDebtRecord):
                object.__setattr__(self, "record", TrustedDebtRecord.from_mapping(self.record))
            for field in ("card_id", "expected_card_revision", "claim_id", "expected_claim_epoch",
                          "transfer_id", "dispatch_id", "expected_dispatch_owner_fence"):
                if getattr(self, field) is not None:
                    raise ValueError(field)
        else:
            raise ValueError("kind")


@dataclass(frozen=True, slots=True)
class AdapterOutcome(ClosedDTO):
    kind: AdapterOutcomeKind | str
    response: NormalizedV27Envelope | None
    observed: Observation | None
    reason: UnknownKind | None
    code: str | None
    basis: str | None

    def __post_init__(self):
        object.__setattr__(self, "kind", check_enum(AdapterOutcomeKind, self.kind, "kind"))
        if self.response is not None and not isinstance(self.response, NormalizedV27Envelope):
            object.__setattr__(self, "response", NormalizedV27Envelope.from_mapping(self.response))
        if self.observed is not None and not isinstance(self.observed, Observation):
            object.__setattr__(self, "observed", Observation.from_mapping(self.observed))
        if self.reason is not None:
            object.__setattr__(self, "reason", check_enum(UnknownKind, self.reason, "reason"))
        if self.code is not None:
            object.__setattr__(self, "code", check_text(self.code, "code"))
        if self.basis is not None:
            object.__setattr__(self, "basis", check_text(self.basis, "basis"))
        if self.kind is AdapterOutcomeKind.OBSERVED and self.observed is None:
            raise ValueError("observed")
        if self.kind is AdapterOutcomeKind.UNCERTAIN and self.reason is None:
            raise ValueError("reason")
        if self.kind is AdapterOutcomeKind.NOT_SENT and (self.code not in {"config_unknown", "invalid_args"} or self.basis not in {"pre_invocation", "scope_resolution_rejected"}):
            raise ValueError("not_sent basis")
        if self.kind is AdapterOutcomeKind.STALE_RUN_FENCE and self.response is None:
            raise ValueError("response")


@dataclass(frozen=True, slots=True)
class Epic(ClosedDTO):
    epic_id: str
    revision: int
    status: EpicState | str

    def __post_init__(self):
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "revision", check_positive(self.revision, "revision"))
        object.__setattr__(self, "status", check_enum(EpicState, self.status, "status"))


@dataclass(frozen=True, slots=True)
class Card(ClosedDTO):
    card_id: str
    epic_id: str
    revision: int
    status: CardState | str

    def __post_init__(self):
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "revision", check_positive(self.revision, "revision"))
        object.__setattr__(self, "status", check_enum(CardState, self.status, "status"))


@dataclass(frozen=True, slots=True)
class Claim(ClosedDTO):
    card_id: str
    claim_id: str
    claim_epoch: int
    lease_expires_at: str
    card_revision: int

    def __post_init__(self):
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "claim_id", check_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "claim_epoch", check_positive(self.claim_epoch, "claim_epoch"))
        object.__setattr__(self, "lease_expires_at", check_time(self.lease_expires_at, "lease_expires_at"))
        object.__setattr__(self, "card_revision", check_positive(self.card_revision, "card_revision"))


@dataclass(frozen=True, slots=True)
class GateResult(ClosedDTO):
    gate_result_id: str
    input_digest: str
    status: GateStatus | str
    evidence_ids: tuple[str, ...]

    def __post_init__(self):
        object.__setattr__(self, "gate_result_id", check_uuid(self.gate_result_id, "gate_result_id"))
        object.__setattr__(self, "input_digest", check_hash(self.input_digest, "input_digest"))
        object.__setattr__(self, "status", check_enum(GateStatus, self.status, "status"))
        object.__setattr__(self, "evidence_ids", check_sequence(self.evidence_ids, "evidence_ids", check_uuid))


@dataclass(frozen=True, slots=True)
class QuotaPolicy(ClosedDTO):
    epic_id: str
    version: int
    limit_units: int

    def __post_init__(self):
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "version", check_positive(self.version, "version"))
        object.__setattr__(self, "limit_units", check_int(self.limit_units, "limit_units"))


@dataclass(frozen=True, slots=True)
class DispatchRecord(ClosedDTO):
    dispatch_id: str
    state: IntentState | str
    owner_fence: int
    run_id: str | None
    binding_generation: int | None
    driving_generation: int | None
    execution_receipt_id: str | None
    debt_state: DebtState | str

    def __post_init__(self):
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        object.__setattr__(self, "state", check_enum(IntentState, self.state, "state"))
        object.__setattr__(self, "owner_fence", check_positive(self.owner_fence, "owner_fence"))
        object.__setattr__(self, "run_id", _optional_uuid(self.run_id, "run_id"))
        object.__setattr__(self, "binding_generation", None if self.binding_generation is None else check_positive(self.binding_generation, "binding_generation"))
        object.__setattr__(self, "driving_generation", None if self.driving_generation is None else check_int(self.driving_generation, "driving_generation"))
        object.__setattr__(self, "execution_receipt_id", _optional_uuid(self.execution_receipt_id, "execution_receipt_id"))
        object.__setattr__(self, "debt_state", check_enum(DebtState, self.debt_state, "debt_state"))
        if (self.run_id is None) != (self.binding_generation is None):
            raise ValueError("run/binding pair")


@dataclass(frozen=True, slots=True)
class AttemptAuthorization(ClosedDTO):
    dispatch_id: str
    attempt_id: str
    session_id: str
    owner_fence: int

    def __post_init__(self):
        for field in ("dispatch_id", "attempt_id", "session_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        object.__setattr__(self, "owner_fence", check_positive(self.owner_fence, "owner_fence"))


@dataclass(frozen=True, slots=True)
class ScanCursor(ClosedDTO):
    updated_at: str
    dispatch_id: str

    def __post_init__(self):
        object.__setattr__(self, "updated_at", check_time(self.updated_at, "updated_at"))
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))


@dataclass(frozen=True, slots=True)
class ScanItem(ClosedDTO):
    updated_at: str
    dispatch: DispatchRecord

    def __post_init__(self):
        object.__setattr__(self, "updated_at", check_time(self.updated_at, "updated_at"))
        if not isinstance(self.dispatch, DispatchRecord):
            object.__setattr__(self, "dispatch", DispatchRecord.from_mapping(self.dispatch))


# Public write requests.  Every write carries request_key; reads never do.
@dataclass(frozen=True, slots=True)
class EpicOpenRequest(ClosedDTO):
    request_key: str
    epic_id: str
    title: str
    scope: FrozenMap
    non_goals: tuple[str, ...]
    acceptance_policy: AcceptancePolicy
    verb: ClassVar[str] = "epic_open"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "title", check_text(self.title, "title"))
        object.__setattr__(self, "scope", check_json_object(self.scope, "scope"))
        object.__setattr__(self, "non_goals", check_sequence(self.non_goals, "non_goals", check_text))
        if not isinstance(self.acceptance_policy, AcceptancePolicy):
            object.__setattr__(self, "acceptance_policy", AcceptancePolicy.from_mapping(self.acceptance_policy))


@dataclass(frozen=True, slots=True)
class _EpicCASRequest(ClosedDTO):
    request_key: str
    epic_id: str
    expected_epic_revision: int

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "expected_epic_revision", check_positive(self.expected_epic_revision, "expected_epic_revision"))


@dataclass(frozen=True, slots=True)
class EpicPauseRequest(_EpicCASRequest):
    reason: str
    verb: ClassVar[str] = "epic_pause"

    def __post_init__(self):
        _EpicCASRequest.__post_init__(self)
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))


@dataclass(frozen=True, slots=True)
class EpicResumeRequest(_EpicCASRequest):
    reason: str
    verb: ClassVar[str] = "epic_resume"

    def __post_init__(self):
        _EpicCASRequest.__post_init__(self)
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))


@dataclass(frozen=True, slots=True)
class EpicCloseRequest(_EpicCASRequest):
    disposition: str
    reason: str
    verb: ClassVar[str] = "epic_close"

    def __post_init__(self):
        _EpicCASRequest.__post_init__(self)
        if self.disposition not in {"completed", "cancelled"}:
            raise ValueError("disposition")
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))


@dataclass(frozen=True, slots=True)
class SpecRevisionCreateRequest(ClosedDTO):
    request_key: str
    epic_id: str
    expected_epic_revision: int
    spec_revision_id: str
    parent_revision_id: str | None
    brief_bytes_base64: str
    media_type: str
    git_uri: str | None
    git_commit: str | None
    verb: ClassVar[str] = "spec_revision_create"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "expected_epic_revision", check_positive(self.expected_epic_revision, "expected_epic_revision"))
        object.__setattr__(self, "spec_revision_id", check_uuid(self.spec_revision_id, "spec_revision_id"))
        object.__setattr__(self, "parent_revision_id", _optional_uuid(self.parent_revision_id, "parent_revision_id"))
        check_bytes(self.brief_bytes_base64, "brief_bytes_base64")
        if len(decode_bytes(self.brief_bytes_base64, "brief_bytes_base64")) > MAX_BLOB_BYTES:
            raise ValueError("artifact_too_large")
        object.__setattr__(self, "media_type", check_text(self.media_type, "media_type", maximum=255))
        object.__setattr__(self, "git_uri", _optional_text(self.git_uri, "git_uri"))
        object.__setattr__(self, "git_commit", _optional_commit(self.git_commit, "git_commit"))
        if (self.git_uri is None) != (self.git_commit is None):
            raise ValueError("git_uri/git_commit pair")


@dataclass(frozen=True, slots=True)
class SpecApproveRequest(ClosedDTO):
    request_key: str
    epic_id: str
    expected_epic_revision: int
    spec_revision_id: str
    approval_ref: ApprovalRef
    review_evidence_ids: tuple[str, ...]
    verb: ClassVar[str] = "spec_approve"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "expected_epic_revision", check_positive(self.expected_epic_revision, "expected_epic_revision"))
        object.__setattr__(self, "spec_revision_id", check_uuid(self.spec_revision_id, "spec_revision_id"))
        if not isinstance(self.approval_ref, ApprovalRef):
            object.__setattr__(self, "approval_ref", ApprovalRef.from_mapping(self.approval_ref))
        object.__setattr__(self, "review_evidence_ids", check_sequence(self.review_evidence_ids, "review_evidence_ids", check_uuid))


@dataclass(frozen=True, slots=True)
class ArtifactImportRequest(ClosedDTO):
    request_key: str
    artifact_hash: str
    media_type: str
    bytes_base64: str
    purpose: str
    provenance: ApprovalRef
    verb: ClassVar[str] = "artifact_import"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "artifact_hash", check_hash(self.artifact_hash, "artifact_hash"))
        object.__setattr__(self, "media_type", check_text(self.media_type, "media_type", maximum=255))
        check_bytes(self.bytes_base64, "bytes_base64")
        raw = decode_bytes(self.bytes_base64, "bytes_base64")
        if len(raw) > MAX_BLOB_BYTES or sha256_bytes(raw) != self.artifact_hash:
            raise ValueError("artifact_hash_mismatch or artifact_too_large")
        if self.purpose not in {"brief", "trusted_receipt"}:
            raise ValueError("purpose")
        if not isinstance(self.provenance, ApprovalRef):
            object.__setattr__(self, "provenance", ApprovalRef.from_mapping(self.provenance))


@dataclass(frozen=True, slots=True)
class ArtifactVerifyRequest(ClosedDTO):
    artifact_hash: str
    expected_size_bytes: int | None
    verb: ClassVar[str] = "artifact_verify"

    def __post_init__(self):
        object.__setattr__(self, "artifact_hash", check_hash(self.artifact_hash, "artifact_hash"))
        object.__setattr__(self, "expected_size_bytes", None if self.expected_size_bytes is None else check_int(self.expected_size_bytes, "expected_size_bytes", maximum=MAX_BLOB_BYTES))


@dataclass(frozen=True, slots=True)
class DecisionAppendRequest(ClosedDTO):
    request_key: str
    decision_id: str
    epic_id: str
    expected_epic_revision: int
    supersedes_id: str | None
    reason: str
    scope: FrozenMap
    content_bytes_base64: str
    media_type: str
    verb: ClassVar[str] = "decision_append"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "decision_id", check_uuid(self.decision_id, "decision_id"))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "expected_epic_revision", check_positive(self.expected_epic_revision, "expected_epic_revision"))
        object.__setattr__(self, "supersedes_id", _optional_uuid(self.supersedes_id, "supersedes_id"))
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))
        object.__setattr__(self, "scope", check_json_object(self.scope, "scope"))
        check_bytes(self.content_bytes_base64, "content_bytes_base64")
        object.__setattr__(self, "media_type", check_text(self.media_type, "media_type", maximum=255))


@dataclass(frozen=True, slots=True)
class CardCreateRequest(ClosedDTO):
    request_key: str
    card_id: str
    epic_id: str
    expected_epic_revision: int
    spec_revision_id: str
    title: str
    stage: str
    lane: str
    kind: str
    severity: str
    priority: int
    acceptance_commands: tuple[AcceptanceCommand, ...]
    owns_paths: tuple[PathSpec, ...]
    required_gates: tuple[GateRef, ...]
    verb: ClassVar[str] = "card_create"

    def __post_init__(self):
        for field in ("request_key", "title", "stage", "lane", "kind", "severity"):
            object.__setattr__(self, field, check_text(getattr(self, field), field, maximum=512 if field == "request_key" else None))
        for field in ("card_id", "epic_id", "spec_revision_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        object.__setattr__(self, "expected_epic_revision", check_positive(self.expected_epic_revision, "expected_epic_revision"))
        object.__setattr__(self, "priority", check_signed_int32(self.priority, "priority"))
        object.__setattr__(self, "acceptance_commands", check_sequence(self.acceptance_commands, "acceptance_commands", _acceptance_command))
        object.__setattr__(self, "owns_paths", check_sequence(self.owns_paths, "owns_paths", _path_spec))
        object.__setattr__(self, "required_gates", check_sequence(self.required_gates, "required_gates", _gate_ref))
        path_pairs = [(item.repo_id, item.path) for item in self.owns_paths]
        gate_ids = [item.gate_definition_id for item in self.required_gates]
        if len(path_pairs) != len(set(path_pairs)) or len(gate_ids) != len(set(gate_ids)):
            raise ValueError("duplicate owned path or required gate")


def _path_spec(value: Any, field: str) -> PathSpec:
    return value if isinstance(value, PathSpec) else PathSpec.from_mapping(value)


def _gate_ref(value: Any, field: str) -> GateRef:
    return value if isinstance(value, GateRef) else GateRef.from_mapping(value)


def _acceptance_command(value: Any, field: str) -> AcceptanceCommand:
    return value if isinstance(value, AcceptanceCommand) else AcceptanceCommand.from_mapping(value)


@dataclass(frozen=True, slots=True)
class CardReadyRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    verb: ClassVar[str] = "card_ready"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))


@dataclass(frozen=True, slots=True)
class CardClaimRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    claim_id: str
    owner_agent: str
    lease_ms: int | None
    verb: ClassVar[str] = "card_claim"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        object.__setattr__(self, "claim_id", check_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "owner_agent", check_text(self.owner_agent, "owner_agent"))
        object.__setattr__(self, "lease_ms", check_lease(self.lease_ms))


@dataclass(frozen=True, slots=True)
class _ClaimCASRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    claim_id: str
    expected_claim_epoch: int

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        object.__setattr__(self, "claim_id", check_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "expected_claim_epoch", check_positive(self.expected_claim_epoch, "expected_claim_epoch"))


@dataclass(frozen=True, slots=True)
class CardRenewRequest(_ClaimCASRequest):
    lease_ms: int | None
    verb: ClassVar[str] = "card_renew"

    def __post_init__(self):
        _ClaimCASRequest.__post_init__(self)
        object.__setattr__(self, "lease_ms", check_lease(self.lease_ms))


@dataclass(frozen=True, slots=True)
class CardSubmitRequest(_ClaimCASRequest):
    evidence_ids: tuple[str, ...]
    verb: ClassVar[str] = "card_submit"

    def __post_init__(self):
        _ClaimCASRequest.__post_init__(self)
        object.__setattr__(self, "evidence_ids", check_sequence(self.evidence_ids, "evidence_ids", check_uuid))


@dataclass(frozen=True, slots=True)
class CardAcceptRequest(_ClaimCASRequest):
    workspace: Workspace
    gate_result_ids: tuple[str, ...]
    quiescence_evidence_id: str
    verb: ClassVar[str] = "card_accept"

    def __post_init__(self):
        _ClaimCASRequest.__post_init__(self)
        if not isinstance(self.workspace, Workspace):
            object.__setattr__(self, "workspace", Workspace.from_mapping(self.workspace))
        object.__setattr__(self, "gate_result_ids", check_sequence(self.gate_result_ids, "gate_result_ids", check_uuid))
        object.__setattr__(self, "quiescence_evidence_id", check_uuid(self.quiescence_evidence_id, "quiescence_evidence_id"))


@dataclass(frozen=True, slots=True)
class CardRejectRequest(_ClaimCASRequest):
    reason: str
    verb: ClassVar[str] = "card_reject"

    def __post_init__(self):
        _ClaimCASRequest.__post_init__(self)
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))


@dataclass(frozen=True, slots=True)
class CardBlockRequest(_ClaimCASRequest):
    reason: str
    release_claim: bool
    quiescence_evidence_id: str | None
    verb: ClassVar[str] = "card_block"

    def __post_init__(self):
        _ClaimCASRequest.__post_init__(self)
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))
        object.__setattr__(self, "release_claim", check_bool(self.release_claim, "release_claim"))
        object.__setattr__(self, "quiescence_evidence_id", _optional_uuid(self.quiescence_evidence_id, "quiescence_evidence_id"))
        if self.release_claim and self.quiescence_evidence_id is None:
            raise ValueError("quiescence_evidence_id")
        if not self.release_claim and self.quiescence_evidence_id is not None:
            raise ValueError("quiescence_evidence_id")


@dataclass(frozen=True, slots=True)
class CardDeferRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    reason: str
    resume_condition: ResumeCondition
    verb: ClassVar[str] = "card_defer"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))
        if not isinstance(self.resume_condition, ResumeCondition):
            object.__setattr__(self, "resume_condition", ResumeCondition.from_mapping(self.resume_condition))


@dataclass(frozen=True, slots=True)
class CardResumeRequest(CardReadyRequest):
    verb: ClassVar[str] = "card_resume"


@dataclass(frozen=True, slots=True)
class CardReleaseRequest(_ClaimCASRequest):
    quiescence_evidence_id: str
    verb: ClassVar[str] = "card_release"

    def __post_init__(self):
        _ClaimCASRequest.__post_init__(self)
        object.__setattr__(self, "quiescence_evidence_id", check_uuid(self.quiescence_evidence_id, "quiescence_evidence_id"))


@dataclass(frozen=True, slots=True)
class CardReclaimBeginRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    transfer_id: str
    old_claim_id: str
    expected_claim_epoch: int
    new_claim_id: str
    new_owner_agent: str
    lease_ms: int | None
    verb: ClassVar[str] = "card_reclaim_begin"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        for field in ("card_id", "transfer_id", "old_claim_id", "new_claim_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        object.__setattr__(self, "expected_claim_epoch", check_positive(self.expected_claim_epoch, "expected_claim_epoch"))
        object.__setattr__(self, "new_owner_agent", check_text(self.new_owner_agent, "new_owner_agent"))
        object.__setattr__(self, "lease_ms", check_lease(self.lease_ms))


@dataclass(frozen=True, slots=True)
class CardReclaimFinishRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    transfer_id: str
    expected_claim_epoch: int
    quiescence_evidence_id: str
    verb: ClassVar[str] = "card_reclaim_finish"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        for field in ("card_id", "transfer_id", "quiescence_evidence_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        object.__setattr__(self, "expected_claim_epoch", check_positive(self.expected_claim_epoch, "expected_claim_epoch"))


@dataclass(frozen=True, slots=True)
class CardDropRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    reason: str
    decision_id: str
    claim_id: str | None
    expected_claim_epoch: int | None
    quiescence_evidence_id: str | None
    verb: ClassVar[str] = "card_drop"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        for field in ("card_id", "decision_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))
        object.__setattr__(self, "claim_id", _optional_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "expected_claim_epoch", None if self.expected_claim_epoch is None else check_positive(self.expected_claim_epoch, "expected_claim_epoch"))
        object.__setattr__(self, "quiescence_evidence_id", _optional_uuid(self.quiescence_evidence_id, "quiescence_evidence_id"))
        if (self.claim_id is None) != (self.expected_claim_epoch is None):
            raise ValueError("claim_id/epoch pair")


@dataclass(frozen=True, slots=True)
class CardMoveRequest(ClosedDTO):
    request_key: str
    move_id: str
    card_id: str
    expected_card_revision: int
    expected_source_epic_revision: int
    target_epic_id: str
    expected_target_epic_revision: int
    target_card_id: str
    target_spec_revision_id: str
    reason: str
    decision_id: str
    claim_id: str | None
    expected_claim_epoch: int | None
    quiescence_evidence_id: str | None
    verb: ClassVar[str] = "card_move"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        for field in ("move_id", "card_id", "target_epic_id", "target_card_id", "target_spec_revision_id", "decision_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        for field in ("expected_card_revision", "expected_source_epic_revision", "expected_target_epic_revision"):
            object.__setattr__(self, field, check_positive(getattr(self, field), field))
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))
        object.__setattr__(self, "claim_id", _optional_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "expected_claim_epoch", None if self.expected_claim_epoch is None else check_positive(self.expected_claim_epoch, "expected_claim_epoch"))
        object.__setattr__(self, "quiescence_evidence_id", _optional_uuid(self.quiescence_evidence_id, "quiescence_evidence_id"))
        if (self.claim_id is None) != (self.expected_claim_epoch is None):
            raise ValueError("claim_id/epoch pair")


@dataclass(frozen=True, slots=True)
class GateDefinitionCreateRequest(ClosedDTO):
    request_key: str
    gate_definition_id: str
    version: int
    expected_previous_version: int | None
    predicate_spec: PredicateSpec
    evaluator_digest: str
    verb: ClassVar[str] = "gate_definition_create"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "gate_definition_id", check_uuid(self.gate_definition_id, "gate_definition_id"))
        object.__setattr__(self, "version", check_positive(self.version, "version"))
        object.__setattr__(self, "expected_previous_version", None if self.expected_previous_version is None else check_positive(self.expected_previous_version, "expected_previous_version"))
        if (self.version == 1) != (self.expected_previous_version is None):
            raise ValueError("version/expected_previous_version")
        if self.expected_previous_version is not None and self.version != self.expected_previous_version + 1:
            raise ValueError("version/expected_previous_version")
        if not isinstance(self.predicate_spec, PredicateSpec):
            object.__setattr__(self, "predicate_spec", PredicateSpec.from_mapping(self.predicate_spec))
        object.__setattr__(self, "evaluator_digest", check_hash(self.evaluator_digest, "evaluator_digest"))


@dataclass(frozen=True, slots=True)
class GateEvaluateRequest(ClosedDTO):
    request_key: str
    card_id: str
    expected_card_revision: int
    gate: GateRef
    workspace: Workspace
    gate_result_id: str
    ordered_evidence_ids: tuple[str, ...]
    verb: ClassVar[str] = "gate_evaluate"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        if not isinstance(self.gate, GateRef):
            object.__setattr__(self, "gate", GateRef.from_mapping(self.gate))
        if not isinstance(self.workspace, Workspace):
            object.__setattr__(self, "workspace", Workspace.from_mapping(self.workspace))
        object.__setattr__(self, "gate_result_id", check_uuid(self.gate_result_id, "gate_result_id"))
        object.__setattr__(self, "ordered_evidence_ids", check_sequence(self.ordered_evidence_ids, "ordered_evidence_ids", check_uuid))


@dataclass(frozen=True, slots=True)
class GateWaiveRequest(GateEvaluateRequest):
    waiver_decision_id: str
    verb: ClassVar[str] = "gate_waive"

    def __post_init__(self):
        GateEvaluateRequest.__post_init__(self)
        object.__setattr__(self, "waiver_decision_id", check_uuid(self.waiver_decision_id, "waiver_decision_id"))


@dataclass(frozen=True, slots=True)
class EvidenceAttachRequest(ClosedDTO):
    request_key: str
    evidence: EvidenceInput
    expected_card_revision: int
    claim_id: str | None
    expected_claim_epoch: int | None
    verb: ClassVar[str] = "evidence_attach"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        if not isinstance(self.evidence, EvidenceInput):
            object.__setattr__(self, "evidence", EvidenceInput.from_mapping(self.evidence))
        object.__setattr__(self, "expected_card_revision", check_positive(self.expected_card_revision, "expected_card_revision"))
        object.__setattr__(self, "claim_id", _optional_uuid(self.claim_id, "claim_id"))
        object.__setattr__(self, "expected_claim_epoch", None if self.expected_claim_epoch is None else check_positive(self.expected_claim_epoch, "expected_claim_epoch"))
        if (self.claim_id is None) != (self.expected_claim_epoch is None):
            raise ValueError("claim_id/epoch pair")


@dataclass(frozen=True, slots=True)
class QuotaSetPolicyRequest(ClosedDTO):
    request_key: str
    epic_id: str
    expected_epic_revision: int
    expected_quota_version: int | None
    limit_units: int
    verb: ClassVar[str] = "quota_set_policy"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "expected_epic_revision", check_positive(self.expected_epic_revision, "expected_epic_revision"))
        object.__setattr__(self, "expected_quota_version", None if self.expected_quota_version is None else check_positive(self.expected_quota_version, "expected_quota_version"))
        object.__setattr__(self, "limit_units", check_int(self.limit_units, "limit_units"))


@dataclass(frozen=True, slots=True)
class QuotaOverrideRequest(QuotaSetPolicyRequest):
    reason: str
    decision_id: str
    verb: ClassVar[str] = "quota_override"

    def __post_init__(self):
        QuotaSetPolicyRequest.__post_init__(self)
        if self.expected_quota_version is None:
            raise ValueError("expected_quota_version")
        object.__setattr__(self, "reason", check_text(self.reason, "reason"))
        object.__setattr__(self, "decision_id", check_uuid(self.decision_id, "decision_id"))


@dataclass(frozen=True, slots=True)
class EvaluateDispatchRequest(ClosedDTO):
    card_id: str
    required_capabilities: tuple[str, ...]
    workspace: Workspace
    verb: ClassVar[str] = "evaluate_dispatch"

    def __post_init__(self):
        object.__setattr__(self, "card_id", check_uuid(self.card_id, "card_id"))
        object.__setattr__(self, "required_capabilities", check_sequence(self.required_capabilities, "required_capabilities", check_text))
        if not isinstance(self.workspace, Workspace):
            object.__setattr__(self, "workspace", Workspace.from_mapping(self.workspace))


@dataclass(frozen=True, slots=True)
class DispatchCreateRequest(ClosedDTO):
    request_key: str
    dispatch_id: str
    card_id: str
    claim_id: str
    expected_card_revision: int
    expected_claim_epoch: int
    expected_epic_revision: int
    workspace: Workspace
    required_capabilities: tuple[str, ...]
    start: StartConfig
    request_key_v27: str
    verb: ClassVar[str] = "dispatch_create"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        for field in ("dispatch_id", "card_id", "claim_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        for field in ("expected_card_revision", "expected_claim_epoch", "expected_epic_revision"):
            object.__setattr__(self, field, check_positive(getattr(self, field), field))
        if not isinstance(self.workspace, Workspace):
            object.__setattr__(self, "workspace", Workspace.from_mapping(self.workspace))
        object.__setattr__(self, "required_capabilities", check_sequence(self.required_capabilities, "required_capabilities", check_text))
        if not isinstance(self.start, StartConfig):
            object.__setattr__(self, "start", StartConfig.from_mapping(self.start))
        object.__setattr__(self, "request_key_v27", check_key(self.request_key_v27, "request_key_v27"))
        if self.request_key_v27.startswith("v28:cancel:"):
            raise ValueError("reserved V27 request key prefix")


@dataclass(frozen=True, slots=True)
class DispatchFenceRequest(ClosedDTO):
    request_key: str
    dispatch_id: str
    expected_dispatch_owner_fence: int

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        object.__setattr__(self, "expected_dispatch_owner_fence", check_positive(self.expected_dispatch_owner_fence, "expected_dispatch_owner_fence"))


@dataclass(frozen=True, slots=True)
class DispatchSubmitRequest(DispatchFenceRequest):
    verb: ClassVar[str] = "dispatch_submit"


@dataclass(frozen=True, slots=True)
class DispatchStartRequest(DispatchFenceRequest):
    verb: ClassVar[str] = "dispatch_start"


@dataclass(frozen=True, slots=True)
class DispatchDriveRequest(DispatchFenceRequest):
    verb: ClassVar[str] = "dispatch_drive"


@dataclass(frozen=True, slots=True)
class DispatchObserveRequest(ClosedDTO):
    dispatch_id: str
    cursor: Cursor | None
    wait_timeout_ms: int
    verb: ClassVar[str] = "dispatch_observe"

    def __post_init__(self):
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        if self.cursor is not None and not isinstance(self.cursor, Cursor):
            object.__setattr__(self, "cursor", Cursor.from_mapping(self.cursor))
        object.__setattr__(self, "wait_timeout_ms", check_int(self.wait_timeout_ms, "wait_timeout_ms", maximum=5000))
        if self.cursor is None and self.wait_timeout_ms != 0:
            raise ValueError("null cursor requires zero timeout")


@dataclass(frozen=True, slots=True)
class DispatchReconcileRequest(DispatchFenceRequest):
    operator_evidence_id: str | None
    verb: ClassVar[str] = "dispatch_reconcile"

    def __post_init__(self):
        DispatchFenceRequest.__post_init__(self)
        object.__setattr__(self, "operator_evidence_id", _optional_uuid(self.operator_evidence_id, "operator_evidence_id"))


@dataclass(frozen=True, slots=True)
class DispatchCancelRequest(DispatchFenceRequest):
    verb: ClassVar[str] = "dispatch_cancel"


@dataclass(frozen=True, slots=True)
class DispatchResumeRequest(DispatchFenceRequest):
    verb: ClassVar[str] = "dispatch_resume"


@dataclass(frozen=True, slots=True)
class DispatchScanRequest(ClosedDTO):
    after: ScanCursor | None
    limit: int
    verb: ClassVar[str] = "dispatch_scan"

    def __post_init__(self):
        if self.after is not None and not isinstance(self.after, ScanCursor):
            object.__setattr__(self, "after", ScanCursor.from_mapping(self.after))
        object.__setattr__(self, "limit", check_positive(self.limit, "limit", maximum=128))


@dataclass(frozen=True, slots=True)
class DispatchSettleRequest(ClosedDTO):
    request_key: str
    dispatch_id: str
    expected_dispatch_owner_fence: int
    expected_claim_epoch: int
    terminal_evidence_id: str | None
    usage: str
    verb: ClassVar[str] = "dispatch_settle"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        object.__setattr__(self, "expected_dispatch_owner_fence", check_positive(self.expected_dispatch_owner_fence, "expected_dispatch_owner_fence"))
        object.__setattr__(self, "expected_claim_epoch", check_positive(self.expected_claim_epoch, "expected_claim_epoch"))
        object.__setattr__(self, "terminal_evidence_id", _optional_uuid(self.terminal_evidence_id, "terminal_evidence_id"))
        if self.usage not in {"spent", "released"}:
            raise ValueError("usage")


@dataclass(frozen=True, slots=True)
class ExportEosRequest(ClosedDTO):
    request_key: str
    epic_id: str
    expected_epic_revision: int
    target_repo: str
    target_worktree: str
    verb: ClassVar[str] = "export_eos"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "epic_id", check_uuid(self.epic_id, "epic_id"))
        object.__setattr__(self, "expected_epic_revision", check_positive(self.expected_epic_revision, "expected_epic_revision"))
        object.__setattr__(self, "target_repo", check_text(self.target_repo, "target_repo"))
        object.__setattr__(self, "target_worktree", check_text(self.target_worktree, "target_worktree"))


# Internal requests are not part of the public dispatch registry.
@dataclass(frozen=True, slots=True)
class DispatchResultRequest(ClosedDTO):
    request_key: str
    dispatch_id: str
    attempt_id: str
    expected_dispatch_owner_fence: int
    outcome: AdapterOutcome

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        for field in ("dispatch_id", "attempt_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        object.__setattr__(self, "expected_dispatch_owner_fence", check_positive(self.expected_dispatch_owner_fence, "expected_dispatch_owner_fence"))
        if not isinstance(self.outcome, AdapterOutcome):
            object.__setattr__(self, "outcome", AdapterOutcome.from_mapping(self.outcome))


@dataclass(frozen=True, slots=True)
class DispatchStartResultRequest(DispatchResultRequest):
    verb: ClassVar[str] = "dispatch_start_result"


@dataclass(frozen=True, slots=True)
class DispatchDriveResultRequest(DispatchResultRequest):
    verb: ClassVar[str] = "dispatch_drive_result"


@dataclass(frozen=True, slots=True)
class DispatchCancelResultRequest(DispatchResultRequest):
    verb: ClassVar[str] = "dispatch_cancel_result"


@dataclass(frozen=True, slots=True)
class DispatchRecordObservationRequest(ClosedDTO):
    request_key: str
    dispatch_id: str
    expected_dispatch_owner_fence: int
    observed: Observation
    source: str
    verb: ClassVar[str] = "dispatch_record_observation"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        object.__setattr__(self, "dispatch_id", check_uuid(self.dispatch_id, "dispatch_id"))
        object.__setattr__(self, "expected_dispatch_owner_fence", check_positive(self.expected_dispatch_owner_fence, "expected_dispatch_owner_fence"))
        if not isinstance(self.observed, Observation):
            object.__setattr__(self, "observed", Observation.from_mapping(self.observed))
        if self.source not in {"reconcile", "resume"}:
            raise ValueError("source")


@dataclass(frozen=True, slots=True)
class DebtProofRecordRequest(ClosedDTO):
    request_key: str
    input: DebtRecordInput
    verb: ClassVar[str] = "debt_proof_record"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        if not isinstance(self.input, DebtRecordInput):
            object.__setattr__(self, "input", DebtRecordInput.from_mapping(self.input))


@dataclass(frozen=True, slots=True)
class ExportEosResultRequest(ClosedDTO):
    request_key: str
    export_id: str
    epic_id: str
    target_repo: str
    target_worktree: str
    content_hash: str
    verb: ClassVar[str] = "export_eos_result"

    def __post_init__(self):
        object.__setattr__(self, "request_key", check_key(self.request_key))
        for field in ("export_id", "epic_id"):
            object.__setattr__(self, field, check_uuid(getattr(self, field), field))
        object.__setattr__(self, "target_repo", check_text(self.target_repo, "target_repo"))
        object.__setattr__(self, "target_worktree", check_text(self.target_worktree, "target_worktree"))
        object.__setattr__(self, "content_hash", check_hash(self.content_hash, "content_hash"))


PUBLIC_VERBS = frozenset({
    "epic_open", "epic_pause", "epic_resume", "epic_close",
    "spec_revision_create", "spec_approve", "artifact_import", "artifact_verify",
    "decision_append", "card_create", "card_ready", "card_claim", "card_renew",
    "card_submit", "card_accept", "card_reject", "card_block", "card_defer",
    "card_resume", "card_release", "card_reclaim_begin", "card_reclaim_finish",
    "card_drop", "card_move", "gate_definition_create", "gate_evaluate", "gate_waive",
    "evidence_attach", "quota_set_policy", "quota_override", "evaluate_dispatch",
    "dispatch_create", "dispatch_submit", "dispatch_start", "dispatch_drive",
    "dispatch_observe", "dispatch_reconcile", "dispatch_cancel", "dispatch_resume",
    "dispatch_scan", "dispatch_settle", "export_eos",
})
READ_VERBS = frozenset({"artifact_verify", "evaluate_dispatch", "dispatch_observe", "dispatch_scan"})
WRITE_VERBS = PUBLIC_VERBS - READ_VERBS
INTERNAL_VERBS = frozenset({
    "dispatch_start_result", "dispatch_drive_result", "dispatch_cancel_result",
    "dispatch_record_observation", "debt_proof_record", "export_eos_result",
})

PUBLIC_REQUEST_TYPES = MappingProxyType({
    "epic_open": EpicOpenRequest, "epic_pause": EpicPauseRequest,
    "epic_resume": EpicResumeRequest, "epic_close": EpicCloseRequest,
    "spec_revision_create": SpecRevisionCreateRequest, "spec_approve": SpecApproveRequest,
    "artifact_import": ArtifactImportRequest, "artifact_verify": ArtifactVerifyRequest,
    "decision_append": DecisionAppendRequest, "card_create": CardCreateRequest,
    "card_ready": CardReadyRequest, "card_claim": CardClaimRequest,
    "card_renew": CardRenewRequest, "card_submit": CardSubmitRequest,
    "card_accept": CardAcceptRequest, "card_reject": CardRejectRequest,
    "card_block": CardBlockRequest, "card_defer": CardDeferRequest,
    "card_resume": CardResumeRequest, "card_release": CardReleaseRequest,
    "card_reclaim_begin": CardReclaimBeginRequest, "card_reclaim_finish": CardReclaimFinishRequest,
    "card_drop": CardDropRequest, "card_move": CardMoveRequest,
    "gate_definition_create": GateDefinitionCreateRequest, "gate_evaluate": GateEvaluateRequest,
    "gate_waive": GateWaiveRequest, "evidence_attach": EvidenceAttachRequest,
    "quota_set_policy": QuotaSetPolicyRequest, "quota_override": QuotaOverrideRequest,
    "evaluate_dispatch": EvaluateDispatchRequest, "dispatch_create": DispatchCreateRequest,
    "dispatch_submit": DispatchSubmitRequest, "dispatch_start": DispatchStartRequest,
    "dispatch_drive": DispatchDriveRequest, "dispatch_observe": DispatchObserveRequest,
    "dispatch_reconcile": DispatchReconcileRequest, "dispatch_cancel": DispatchCancelRequest,
    "dispatch_resume": DispatchResumeRequest, "dispatch_scan": DispatchScanRequest,
    "dispatch_settle": DispatchSettleRequest, "export_eos": ExportEosRequest,
})
INTERNAL_REQUEST_TYPES = MappingProxyType({
    "dispatch_start_result": DispatchStartResultRequest,
    "dispatch_drive_result": DispatchDriveResultRequest,
    "dispatch_cancel_result": DispatchCancelResultRequest,
    "dispatch_record_observation": DispatchRecordObservationRequest,
    "debt_proof_record": DebtProofRecordRequest,
    "export_eos_result": ExportEosResultRequest,
})

MINIMUM_ROLES = MappingProxyType({
    "epic_open": ApplicationRole.COORDINATOR, "epic_pause": ApplicationRole.COORDINATOR,
    "epic_resume": ApplicationRole.COORDINATOR, "epic_close": ApplicationRole.COORDINATOR,
    "spec_revision_create": ApplicationRole.COORDINATOR, "spec_approve": ApplicationRole.ADMIN,
    "artifact_import": ApplicationRole.COORDINATOR, "artifact_verify": ApplicationRole.AGENT,
    "decision_append": ApplicationRole.COORDINATOR, "card_create": ApplicationRole.COORDINATOR,
    "card_ready": ApplicationRole.COORDINATOR, "card_claim": ApplicationRole.AGENT,
    "card_renew": ApplicationRole.AGENT, "card_submit": ApplicationRole.AGENT,
    "card_accept": ApplicationRole.COORDINATOR, "card_reject": ApplicationRole.COORDINATOR,
    "card_block": ApplicationRole.AGENT, "card_defer": ApplicationRole.COORDINATOR,
    "card_resume": ApplicationRole.COORDINATOR, "card_release": ApplicationRole.AGENT,
    "card_reclaim_begin": ApplicationRole.COORDINATOR, "card_reclaim_finish": ApplicationRole.COORDINATOR,
    "card_drop": ApplicationRole.COORDINATOR, "card_move": ApplicationRole.COORDINATOR,
    "gate_definition_create": ApplicationRole.COORDINATOR, "gate_evaluate": ApplicationRole.COORDINATOR,
    "gate_waive": ApplicationRole.ADMIN, "evidence_attach": ApplicationRole.AGENT,
    "quota_set_policy": ApplicationRole.ADMIN, "quota_override": ApplicationRole.ADMIN,
    "evaluate_dispatch": ApplicationRole.AGENT, "dispatch_create": ApplicationRole.AGENT,
    "dispatch_submit": ApplicationRole.AGENT, "dispatch_start": ApplicationRole.AGENT,
    "dispatch_drive": ApplicationRole.AGENT, "dispatch_observe": ApplicationRole.AGENT,
    "dispatch_reconcile": ApplicationRole.COORDINATOR, "dispatch_cancel": ApplicationRole.AGENT,
    "dispatch_resume": ApplicationRole.COORDINATOR, "dispatch_scan": ApplicationRole.COORDINATOR,
    "dispatch_settle": ApplicationRole.COORDINATOR, "export_eos": ApplicationRole.COORDINATOR,
})

_EPIC_RESULT_KEYS = frozenset({"epic_id", "revision", "status"})
_CARD_RESULT_KEYS = frozenset({"card_id", "epic_id", "revision", "status"})
_CLAIM_RESULT_KEYS = frozenset({"card_id", "claim_id", "claim_epoch", "lease_expires_at", "card_revision"})
_GATE_RESULT_KEYS = frozenset({"gate_result_id", "input_digest", "status", "evidence_ids"})
_DISPATCH_RECORD_KEYS = frozenset({
    "dispatch_id", "state", "owner_fence", "run_id", "binding_generation",
    "driving_generation", "execution_receipt_id", "debt_state",
})
_EXPORT_RESULT_KEYS = frozenset({
    "export_id", "epic_id", "epic_revision", "export_revision",
    "event_watermark", "content_hash", "target_ref",
})

# Closed top-level result keys for every public verb and internal phase in
# plan §§3.4–3.5.  Nested values retain their own DTO validation contracts.
RESULT_KEYS = MappingProxyType({
    "epic_open": _EPIC_RESULT_KEYS,
    "epic_pause": _EPIC_RESULT_KEYS,
    "epic_resume": _EPIC_RESULT_KEYS,
    "epic_close": _EPIC_RESULT_KEYS,
    "spec_revision_create": frozenset({"spec_revision_id", "content_hash", "artifact_hash", "approved", "epic_revision"}),
    "spec_approve": frozenset({"spec_revision_id", "approved", "epic_revision"}),
    "artifact_import": frozenset({"artifact_hash", "size_bytes", "inserted"}),
    "artifact_verify": frozenset({"artifact_hash", "valid", "size_bytes"}),
    "decision_append": frozenset({"decision_id", "epic_id", "content_hash", "epic_revision"}),
    "card_create": _CARD_RESULT_KEYS,
    "card_ready": _CARD_RESULT_KEYS,
    "card_claim": _CLAIM_RESULT_KEYS,
    "card_renew": _CLAIM_RESULT_KEYS,
    "card_submit": _CARD_RESULT_KEYS,
    "card_accept": frozenset({
        "card_id", "epic_id", "revision", "status", "released_claim_id",
        "released_claim_epoch", "gate_result_ids", "quiescence_evidence_id",
    }),
    "card_reject": frozenset({"card_id", "epic_id", "revision", "status", "claim_id", "claim_epoch"}),
    "card_block": frozenset({"card_id", "epic_id", "revision", "status", "claim_retained"}),
    "card_defer": _CARD_RESULT_KEYS,
    "card_resume": _CARD_RESULT_KEYS,
    "card_release": frozenset({"card_id", "released_claim_id", "claim_epoch", "card_revision"}),
    "card_reclaim_begin": frozenset({"transfer_id", "state", "captured_dispatch_ids", "card_revision"}),
    "card_reclaim_finish": frozenset({"transfer_id", "state", "claim_id", "claim_epoch", "lease_expires_at", "card_revision"}),
    "card_drop": _CARD_RESULT_KEYS,
    "card_move": frozenset({"move_id", "source_card_id", "target_card_id", "source_revision", "target_revision"}),
    "gate_definition_create": frozenset({"gate_definition_id", "version", "predicate_digest"}),
    "gate_evaluate": _GATE_RESULT_KEYS,
    "gate_waive": _GATE_RESULT_KEYS,
    "evidence_attach": frozenset({"evidence_id", "artifact_hash", "fresh"}),
    "quota_set_policy": frozenset({"epic_id", "version", "limit_units"}),
    "quota_override": frozenset({"epic_id", "version", "limit_units"}),
    "evaluate_dispatch": frozenset({
        "eligible", "reason_code", "selected_card", "required_capabilities",
        "reservation_amount", "expected_evidence", "next_action",
    }),
    "dispatch_create": frozenset({
        "dispatch_id", "state", "reservation_id", "session_id",
        "client_session_key", "owner_fence",
    }),
    "dispatch_submit": frozenset({"dispatch_id", "state", "owner_fence"}),
    "dispatch_start": frozenset({"dispatch_id", "attempt_id", "session_id", "owner_fence"}),
    "dispatch_drive": frozenset({"dispatch_id", "attempt_id", "session_id", "owner_fence"}),
    "dispatch_observe": frozenset({
        "dispatch_id", "state", "session_id", "run_id", "binding_generation",
        "snapshot", "cursor", "wake", "cursor_reset",
    }),
    "dispatch_reconcile": _DISPATCH_RECORD_KEYS,
    "dispatch_cancel": frozenset({
        "dispatch_id", "attempt_id", "state", "owner_fence",
        "cancel_request_key", "v27_authorized",
    }),
    "dispatch_resume": _DISPATCH_RECORD_KEYS,
    "dispatch_scan": frozenset({"items", "next"}),
    "dispatch_settle": frozenset({"dispatch_id", "state", "reservation_state", "execution_receipt_id"}),
    "export_eos": _EXPORT_RESULT_KEYS,
    "dispatch_start_result": _DISPATCH_RECORD_KEYS,
    "dispatch_drive_result": _DISPATCH_RECORD_KEYS,
    "dispatch_cancel_result": _DISPATCH_RECORD_KEYS,
    "dispatch_record_observation": _DISPATCH_RECORD_KEYS,
    "debt_proof_record": frozenset({"proof_digest", "observed_at"}),
    "export_eos_result": _EXPORT_RESULT_KEYS,
})


def result_key_set(verb: str) -> frozenset[str]:
    try:
        return RESULT_KEYS[verb]
    except (KeyError, TypeError) as exc:
        raise ValueError("unknown result verb") from exc


def validate_result(verb: str, value: Mapping[str, Any]) -> FrozenMap:
    """Validate a result's closed top-level key set and freeze its JSON value."""
    expected = result_key_set(verb)
    result = check_json_object(value, "result")
    if set(result) != expected:
        raise ValueError(f"{verb}: closed result keys mismatch")
    return result


def public_request_type(verb: str) -> type[ClosedDTO]:
    try:
        return PUBLIC_REQUEST_TYPES[verb]
    except (KeyError, TypeError) as exc:
        raise ValueError("unknown public verb") from exc


def decode_public_request(verb: str, value: Mapping[str, Any]) -> ClosedDTO:
    if verb in INTERNAL_VERBS:
        raise ValueError("internal verb is not publicly dispatchable")
    request_type = public_request_type(verb)
    result = request_type.from_mapping(value)
    if verb in READ_VERBS and "request_key" in result.to_mapping():
        raise ValueError("reads omit request_key")
    if verb in WRITE_VERBS and "request_key" not in result.to_mapping():
        raise ValueError("writes require request_key")
    return result


def canonical_write_bytes(verb: str, request: ClosedDTO) -> bytes:
    if verb not in WRITE_VERBS or not isinstance(request, PUBLIC_REQUEST_TYPES[verb]):
        raise ValueError("public write verb/request mismatch")
    mapping = request.to_mapping()
    request_key = mapping.pop("request_key")
    check_key(request_key)
    return canonical_json_bytes({"v": 1, "verb": verb, "request": mapping})


def canonical_write_digest(verb: str, request: ClosedDTO) -> str:
    return sha256_bytes(canonical_write_bytes(verb, request))


def receipt_disposition(saved_bytes: bytes | None, current_bytes: bytes,
                        *, current_visible: bool = True) -> Disposition:
    """Pure locked-receipt lookup classification; visibility always fails closed."""
    if saved_bytes is None or not current_visible:
        return Disposition.COMMITTED
    if not isinstance(saved_bytes, bytes) or not isinstance(current_bytes, bytes):
        raise TypeError("canonical bytes expected")
    return Disposition.REPLAY if saved_bytes == current_bytes else Disposition.CONFLICT


@dataclass(frozen=True, slots=True)
class CommandReceipt(ClosedDTO):
    principal: str
    request_key: str
    verb: str
    request_digest: str
    disposition: Disposition | str
    response: FrozenMap
    canonical_bytes: bytes

    def __post_init__(self):
        object.__setattr__(self, "principal", check_principal(self.principal, "principal", public=False))
        object.__setattr__(self, "request_key", check_key(self.request_key))
        if not isinstance(self.verb, str) or not self.verb:
            raise ValueError("verb")
        if not isinstance(self.canonical_bytes, bytes) or not self.canonical_bytes:
            raise ValueError("canonical_bytes")
        object.__setattr__(self, "request_digest", check_hash(self.request_digest, "request_digest"))
        if sha256_bytes(self.canonical_bytes) != self.request_digest:
            raise ValueError("request_digest")
        object.__setattr__(self, "disposition", check_enum(Disposition, self.disposition, "disposition"))
        object.__setattr__(self, "response", check_json_object(self.response, "response"))


@dataclass(frozen=True, slots=True)
class Event(ClosedDTO):
    aggregate_type: str
    aggregate_id: str
    seq: int
    event_kind: str
    payload: FrozenMap
    payload_digest: str
    created_at: str
    actor_principal: str

    def __post_init__(self):
        object.__setattr__(self, "aggregate_type", check_text(self.aggregate_type, "aggregate_type"))
        object.__setattr__(self, "aggregate_id", check_uuid(self.aggregate_id, "aggregate_id"))
        object.__setattr__(self, "seq", check_positive(self.seq, "seq"))
        object.__setattr__(self, "event_kind", check_text(self.event_kind, "event_kind"))
        object.__setattr__(self, "payload", check_json_object(self.payload, "payload"))
        object.__setattr__(self, "payload_digest", check_hash(self.payload_digest, "payload_digest"))
        if canonical_digest(self.payload) != self.payload_digest:
            raise ValueError("payload_digest")
        object.__setattr__(self, "created_at", check_time(self.created_at, "created_at"))
        object.__setattr__(self, "actor_principal", check_principal(self.actor_principal, "actor_principal", public=False))


@dataclass(frozen=True, slots=True)
class Error(ClosedDTO):
    code: ErrorCode | str
    retryable: bool

    def __post_init__(self):
        object.__setattr__(self, "code", check_enum(ErrorCode, self.code, "code"))
        object.__setattr__(self, "retryable", check_bool(self.retryable, "retryable"))


@dataclass(frozen=True, slots=True)
class WireEnvelope(ClosedDTO):
    v: int
    verb: str
    request_key: str | None
    ok: bool
    disposition: Disposition | str
    result: FrozenMap | None
    error: Error | None

    def __post_init__(self):
        if type(self.v) is not int or self.v != 1:
            raise ValueError("v")
        object.__setattr__(self, "verb", check_text(self.verb, "verb"))
        object.__setattr__(self, "request_key", None if self.request_key is None else check_key(self.request_key))
        object.__setattr__(self, "ok", check_bool(self.ok, "ok"))
        object.__setattr__(self, "disposition", check_enum(Disposition, self.disposition, "disposition"))
        object.__setattr__(self, "result", None if self.result is None else validate_result(self.verb, self.result))
        if self.error is not None and not isinstance(self.error, Error):
            object.__setattr__(self, "error", Error.from_mapping(self.error))
        if self.ok != (self.error is None):
            raise ValueError("ok/error mismatch")
        if self.ok and self.result is None:
            raise ValueError("successful result required")
        if not self.ok and self.result is not None:
            raise ValueError("error result must be null")
        # A deterministic rejected write is durable and exact replay preserves
        # its error while exposing disposition=replay (plan §3.6).  The former
        # committed/replay-only check made that required envelope impossible.
        if self.ok and self.disposition not in {Disposition.COMMITTED, Disposition.REPLAY}:
            raise ValueError("ok/disposition mismatch")
        if not self.ok and self.disposition not in {
                Disposition.CONFLICT, Disposition.STALE, Disposition.INVALID,
                Disposition.REJECTED, Disposition.UNKNOWN, Disposition.REPLAY}:
            raise ValueError("ok/disposition mismatch")
