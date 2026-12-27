"""V29 G5H H3-03: teardown coordinator, debt port and barrier readiness.

This module is the pure-Python H3-03 coordinator.  It deliberately owns **no
authority** and performs **no I/O**:

* :func:`plan_teardown` resolves teardown targets only along caller-supplied
  frozen pins.  A pin must carry its provider identity
  (``pin_id``/``fiber_id``/``episode_id``/``episode_epoch``) and the frozen
  ``contract_digest``/``descriptor_digest``.  A caller that supplies only a
  lookup key cannot trigger a "latest" re-resolution; the plan is refused with
  ``pin_required`` instead.  One pin produces one teardown item, ordered by the
  pin's optional ``seq`` descending.
* :func:`run_teardown` drives an ordered plan through three injected ports:
  ``event_append(request_bytes)`` (migration 18's
  ``v29_cordis.harness_event_append(bytea)`` semantics),
  ``apply_teardown(item) -> bool`` (the Cordis-authorized writer) and a debt
  recorder (``record_debt(item, reason) -> debt_id`` or a :class:`DebtPort`
  exposing ``record(item, reason)``).  For every item it appends
  ``harness.prepared`` (``request_kind=teardown``), ``harness.dispatched``,
  applies the teardown, and on success appends ``harness.torn_down`` with
  ``result=applied``.  A failed apply records a debt through the port and
  appends ``harness.torn_down`` with ``result=failed``, ``reason_code`` and the
  authoritative ``debt_id``.  The coordinator never invents a debt id.
* :func:`evaluate_readiness` is a pure barrier-readiness evaluator over a
  caller-supplied episode snapshot, debt list and cleanup state.  It never
  queries the database and refuses to default a missing debt list to "no
  debt".
* :class:`DebtPort` is the protocol for the authoritative debt writer.  This
  module does **not** implement a SQL debt writer.

Only migration 18 event shapes are produced; the module imports only the
repository canonical-JSON helpers and the standard library.  SQL writers,
migrations, snapshot CAS, and attempt preparation are out of scope.
"""
from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Mapping, Protocol, runtime_checkable

from v29.contracts.envelope import (
    canonical_digest,
    canonical_json_bytes,
    parse_canonical_json,
)

# ---------------------------------------------------------------------------
# Closed vocabulary
# ---------------------------------------------------------------------------

STATUS_READY = "ready"
STATUS_BLOCKED = "blocked"
STATUS_REFUSED = "refused"
STATUS_NOOP = "noop"
PLAN_STATUSES = frozenset({STATUS_READY, STATUS_BLOCKED, STATUS_REFUSED, STATUS_NOOP})
ITEM_STATUSES = frozenset({STATUS_READY, STATUS_BLOCKED})

RUN_STATUS_COMPLETE = "complete"
RUN_STATUS_NOOP = "noop"
RUN_STATUS_FAILED = "failed"
RUN_STATUS_BLOCKED = "blocked"
RUN_STATUS_REFUSED = "refused"
RUN_STATUSES = frozenset({
    RUN_STATUS_COMPLETE,
    RUN_STATUS_NOOP,
    RUN_STATUS_FAILED,
    RUN_STATUS_BLOCKED,
    RUN_STATUS_REFUSED,
})

EVENT_PREPARED = "harness.prepared"
EVENT_DISPATCHED = "harness.dispatched"
EVENT_TORN_DOWN = "harness.torn_down"
EVENT_APPEND_OPERATION = "append"
EVENT_APPEND_DISPOSITIONS = frozenset({
    "committed", "replay", "conflict", "stale", "refused",
})
EVENT_SUCCESS_DISPOSITIONS = frozenset({"committed", "replay"})
EVENT_FAILED_REASON_CODE = "teardown_failed"
DEFAULT_PREPARED_ENTITY_SEQ = 0
DEFAULT_DISPATCHED_ENTITY_SEQ = 1
DEFAULT_TORN_DOWN_ENTITY_SEQ = 2
MAX_EVENT_PAYLOAD_BYTES = 65_536
MAX_REQUEST_BYTES = 1_048_576

PROFILE_S1_WASM = "s1_wasm"
PROFILE_S3_PROCESS = "s3_process"
S1_ABI_VERSION = "pgagent:fiber-core@1.0.0#fiber"
S3_ABI_VERSION = "v25-process-invoke-v1"
PROFILE_ABI_VERSIONS = {
    PROFILE_S1_WASM: S1_ABI_VERSION,
    PROFILE_S3_PROCESS: S3_ABI_VERSION,
}
SUPPORTED_PROFILES = frozenset(PROFILE_ABI_VERSIONS)
EXECUTION_LANES = frozenset({"g5", "v25"})
UINT53_MAX = 9_007_199_254_740_991
EPISODE_EPOCH_MAX = 2_147_483_647
PIN_SEQ_MAX = 2_147_483_647

DEBT_STATES = frozenset({"open", "reconciling", "resolved", "accepted_unknown"})
BLOCKING_DEBT_STATES = frozenset({"open", "reconciling", "accepted_unknown"})
DEBT_KINDS = frozenset({
    "delivery", "dispatch", "inverse", "compensation", "execution",
    "cleanup", "settlement",
})

CLEANUP_STATE_CLEAN = "clean"
CLEANUP_STATE_PENDING = "pending"
CLEANUP_STATE_UNKNOWN = "unknown"
CLEANUP_STATES = frozenset({
    CLEANUP_STATE_CLEAN, CLEANUP_STATE_PENDING, CLEANUP_STATE_UNKNOWN,
})
CLEANUP_CLEAN_TEXT = frozenset({
    "complete", "completed", "clean", "cleaned", "done", "ok", "none",
    "resolved", "success", "succeeded", "ready", "idle",
})
CLEANUP_PENDING_TEXT = frozenset({
    "pending", "in_progress", "inprogress", "running", "open", "active",
    "queued", "waiting", "incomplete", "deferred",
})
CLEANUP_UNKNOWN_TEXT = frozenset({
    "unknown", "uncertain", "ambiguous", "reconciling", "blocked",
})

# Planning refusal / stop reasons.
REASON_PIN_REQUIRED = "pin_required"
REASON_INVALID_PINS = "invalid_pins"
REASON_INVALID_PIN = "invalid_pin"
REASON_INVALID_CONTRIBUTIONS = "invalid_contributions"
REASON_INVALID_CONTRIBUTION = "invalid_contribution"
REASON_INVALID_EPISODE = "invalid_episode"
REASON_EPISODE_NOT_CLOSING = "episode_not_closing"
REASON_EPISODE_NOT_CLOSED = "episode_not_closed"
REASON_MISSING_CONTRIBUTION = "missing_contribution"
REASON_AMBIGUOUS_CONTRIBUTION = "ambiguous_contribution"
REASON_FIBER_MISMATCH = "fiber_mismatch"
REASON_EPISODE_MISMATCH = "episode_mismatch"
REASON_EPOCH_MISMATCH = "epoch_mismatch"
REASON_CONTRACT_DIGEST_MISMATCH = "contract_digest_mismatch"
REASON_DESCRIPTOR_DIGEST_MISMATCH = "descriptor_digest_mismatch"
REASON_PIN_RELEASED = "pin_released"
REASON_CONTRIBUTION_RELEASED = "contribution_released"
REASON_NOT_TEARDOWN_SAFE = "not_teardown_safe"
REASON_DUPLICATE_PIN = "duplicate_pin"
REASON_DUPLICATE_CONTRIBUTION = "duplicate_contribution"
REASON_BLOCKED = "blocked"

# Run refusal / stop reasons.
REASON_INVALID_PLAN = "invalid_plan"
REASON_INVALID_PLAN_ITEM = "invalid_plan_item"
REASON_INVALID_PORT = "invalid_port"
REASON_MISSING_EVENT_BINDING = "missing_event_binding"
REASON_INVALID_EVENT_BINDING = "invalid_event_binding"
REASON_MISSING_ORIGIN_EFFECT = "missing_origin_effect_id"
REASON_INVALID_EPISODE_EPOCH = "invalid_episode_epoch"
REASON_INVALID_EVENT_REQUEST = "invalid_event_request"
REASON_INVALID_EVENT_RESPONSE = "invalid_event_response"
REASON_EVENT_CONFLICT = "event_conflict"
REASON_EVENT_STALE = "event_stale"
REASON_EVENT_REFUSED = "event_refused"
REASON_EVENT_APPEND_FAILED = "event_append_failed"
REASON_APPLY_FAILED = "apply_failed"
REASON_POSTCONDITION_FAILED = "postcondition_failed"
REASON_DEBT_RECORD_FAILED = "debt_record_failed"
REASON_DEBT_ID_MISSING = "debt_id_missing"
REASON_INVALID_DEBT_ID = "invalid_debt_id"

EVENT_DISPOSITION_REASONS = {
    "conflict": REASON_EVENT_CONFLICT,
    "stale": REASON_EVENT_STALE,
    "refused": REASON_EVENT_REFUSED,
}

# Readiness reasons.
REASON_DEBTS_REQUIRED = "debts_required"
REASON_INVALID_DEBTS = "invalid_debts"
REASON_INVALID_DEBT = "invalid_debt"
REASON_DEBT_OPEN = "debt_open"
REASON_CLEANUP_REQUIRED = "cleanup_required"
REASON_INVALID_CLEANUP = "invalid_cleanup"
REASON_CLEANUP_PENDING = "cleanup_pending"
REASON_SUCCESSOR_NOT_READY = "successor_not_ready"
REASON_INVALID_SUCCESSOR = "invalid_successor"

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_MISSING = object()
_NO_DEFAULT = object()

_PIN_RECORD_KEYS = frozenset({
    "pin_id", "id", "key", "fiber_id", "provider_fiber_id",
    "episode_id", "provider_episode_id", "episode_epoch", "provider_epoch",
    "epoch", "contract_digest", "descriptor_digest", "contribution_id",
    "target_contribution_id", "seq", "pin_seq",
})
_CONTRIBUTION_RECORD_KEYS = frozenset({
    "contribution_id", "id", "fiber_id", "episode_id", "epoch",
    "episode_epoch", "contract_digest", "descriptor_digest", "descriptor",
    "contract_version", "state", "released_at", "released", "seq", "key",
})
_BINDING_KEYS = (
    "harness_attempt_id", "effect_id", "attempt", "fence", "binding_digest",
    "request_digest", "input_digest", "origin_effect_id", "profile",
    "logical_artifact_id", "abi_version", "budget_digest", "state_revision",
    "build_id", "external_execution_id", "external_obligation_id", "run_id",
    "driving_generation", "state_digest", "supersedes_attempt_id",
    "execution_lane", "boundary_digest", "step_execution_id",
    "receipt_digest", "response_digest", "prepared_expected_entity_seq",
    "prepare_expected_entity_seq", "dispatched_expected_entity_seq",
    "start_expected_entity_seq", "torn_down_expected_entity_seq",
    "done_expected_entity_seq",
)


class HarnessTeardownError(ValueError):
    """Programmer/configuration error with a stable machine-readable reason."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}: {detail}")


# ---------------------------------------------------------------------------
# Public value types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TeardownEventBinding:
    """Frozen event identity for one teardown attempt.

    The coordinator does not create or prepare attempts.  A caller that already
    holds the authoritative teardown-attempt binding supplies it here (or as a
    mapping on the pin).  Fields mirror the common fields of migration 18's
    Harness event payload plus the teardown prepared/dispatched fields.
    """

    harness_attempt_id: str | None = None
    effect_id: str | None = None
    attempt: int | None = None
    fence: int | None = None
    binding_digest: str | None = None
    request_digest: str | None = None
    input_digest: str | None = None
    origin_effect_id: str | None = None
    profile: str | None = None
    logical_artifact_id: str | None = None
    abi_version: str | None = None
    budget_digest: str | None = None
    state_revision: int | None = None
    build_id: str | None = None
    external_execution_id: str | None = None
    external_obligation_id: str | None = None
    run_id: str | None = None
    driving_generation: int | None = None
    state_digest: str | None = None
    supersedes_attempt_id: str | None = None
    execution_lane: str = "g5"
    boundary_digest: str | None = None
    pin_id: str | None = None
    contract_digest: str | None = None
    descriptor_digest: str | None = None
    step_execution_id: str | None = None
    receipt_digest: str | None = None
    response_digest: str | None = None
    prepared_expected_entity_seq: int = DEFAULT_PREPARED_ENTITY_SEQ
    dispatched_expected_entity_seq: int = DEFAULT_DISPATCHED_ENTITY_SEQ
    torn_down_expected_entity_seq: int = DEFAULT_TORN_DOWN_ENTITY_SEQ


@dataclass(frozen=True)
class TeardownItem:
    """One validated teardown target resolved along a frozen pin."""

    pin_id: str
    contribution_id: str
    fiber_id: str
    episode_id: str
    episode_epoch: int
    contract_digest: str
    descriptor_digest: str
    seq: int | None = None
    key: str | None = None
    origin_effect_id: str | None = None
    event_binding: Any = None
    status: str = STATUS_READY
    blocked_by: tuple[str, ...] = ()
    blocked_reason: str | None = None
    detail: str = ""

    @property
    def pin_seq(self) -> int | None:
        return self.seq

    @property
    def executable(self) -> bool:
        return self.status == STATUS_READY and not self.blocked_by

    @property
    def blocked(self) -> bool:
        return self.status != STATUS_READY or bool(self.blocked_by)


@dataclass(frozen=True)
class TeardownRefusal:
    """The first refused target (or an episode/pin-level refusal)."""

    pin_id: str | None
    contribution_id: str | None
    reason: str
    detail: str = ""
    index: int | None = None
    seq: int | None = None


@dataclass(frozen=True)
class TeardownPlan:
    """Ordered teardown plan, ordered by pin ``seq`` DESC when present."""

    episode_id: str | None
    status: str
    reason: str | None = None
    items: tuple[TeardownItem, ...] = ()
    refused: TeardownRefusal | None = None
    blocked: tuple[TeardownItem, ...] = ()
    refusals: tuple[TeardownRefusal, ...] = ()
    detail: str = ""

    @property
    def ready(self) -> bool:
        return self.status == STATUS_READY

    @property
    def blocked_item(self) -> TeardownItem | None:
        return self.blocked[0] if self.blocked else None

    @property
    def executable_items(self) -> tuple[TeardownItem, ...]:
        if self.status != STATUS_READY:
            return ()
        executable: list[TeardownItem] = []
        for item in self.items:
            if not item.executable:
                break
            executable.append(item)
        return tuple(executable)


@dataclass(frozen=True)
class TeardownRunResult:
    """Outcome of one ``run_teardown`` pass."""

    status: str
    completed: tuple[TeardownItem, ...] = ()
    applied: tuple[TeardownItem, ...] = ()
    replayed: tuple[TeardownItem, ...] = ()
    failed: tuple[TeardownItem, ...] = ()
    pending: tuple[TeardownItem, ...] = ()
    debt_ids: tuple[str, ...] = ()
    reason: str | None = None
    detail: str = ""
    refused: TeardownRefusal | None = None

    @property
    def ok(self) -> bool:
        return self.status in (RUN_STATUS_COMPLETE, RUN_STATUS_NOOP)

    @property
    def unfinished(self) -> tuple[TeardownItem, ...]:
        return self.pending


@dataclass(frozen=True)
class ReadinessResult:
    """Pure barrier-readiness result for dispose and successor decisions."""

    status: str
    reason: str | None = None
    detail: str = ""
    episode_id: str | None = None
    episode_closed: bool = False
    dispose_ready: bool = False
    successor_ready: bool = False
    successor_requested: bool = False
    blocking_debt_ids: tuple[str, ...] = ()
    accepted_unknown_debt_ids: tuple[str, ...] = ()
    blocking_debt_count: int = 0
    cleanup_state: str | None = None

    @property
    def ready(self) -> bool:
        return self.status == STATUS_READY

    @property
    def dispose_allowed(self) -> bool:
        return self.dispose_ready

    @property
    def successor_allowed(self) -> bool:
        return self.successor_ready

    @property
    def debt_ids(self) -> tuple[str, ...]:
        return self.blocking_debt_ids


@runtime_checkable
class DebtPort(Protocol):
    """Authoritative debt writer port.

    The coordinator only calls ``record(item, reason)`` and treats the returned
    value as the authoritative debt id.  It never generates a debt id and never
    writes SQL itself.
    """

    def record(self, item: Any, reason: str) -> str:
        ...


# ---------------------------------------------------------------------------
# Generic validation helpers
# ---------------------------------------------------------------------------


def _is_record(value: Any) -> bool:
    if isinstance(value, Mapping):
        return True
    if value is None or isinstance(
        value, (str, bytes, bytearray, int, float, bool, list, tuple, set, frozenset)
    ):
        return False
    return dataclasses.is_dataclass(value) or hasattr(value, "__dict__") or hasattr(value, "__slots__")


def _field(value: Any, names: Iterable[str], default: Any = _NO_DEFAULT) -> Any:
    names = tuple(names)
    if isinstance(value, Mapping):
        for name in names:
            if name in value:
                return value[name]
    else:
        for name in names:
            if hasattr(value, name):
                return getattr(value, name)
    if default is _NO_DEFAULT:
        raise KeyError(names[0])
    return default


def _has_field(value: Any, names: Iterable[str]) -> bool:
    return _field(value, names, default=_MISSING) is not _MISSING


def _is_uuid(value: Any) -> bool:
    return type(value) is str and _UUID_RE.fullmatch(value) is not None


def _is_digest(value: Any) -> bool:
    return type(value) is str and _DIGEST_RE.fullmatch(value) is not None


def _is_int(value: Any, minimum: int = 0, maximum: int = UINT53_MAX) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _is_nonempty_text(value: Any) -> bool:
    return type(value) is str and bool(value)


def _digest_or_none(value: Any) -> str | None:
    try:
        return canonical_digest(value)
    except Exception:  # noqa: BLE001 - fail closed on any non-canonical input
        return None


def _refusal(
    pin_id: str | None,
    contribution_id: str | None,
    reason: str,
    detail: str = "",
    *,
    index: int | None = None,
    seq: int | None = None,
) -> TeardownRefusal:
    return TeardownRefusal(
        pin_id=pin_id,
        contribution_id=contribution_id,
        reason=reason,
        detail=detail,
        index=index,
        seq=seq,
    )


# ---------------------------------------------------------------------------
# Episode / pin / contribution normalization for plan_teardown
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _TeardownEpisode:
    episode_id: str
    fiber_id: str
    epoch: int
    state: str


def _validate_teardown_episode(raw: Any) -> tuple[_TeardownEpisode | None, str | None, str]:
    if not _is_record(raw):
        return None, REASON_INVALID_EPISODE, "episode is not a record"
    episode_id = _field(raw, ("episode_id",), default=None)
    fiber_id = _field(raw, ("fiber_id",), default=None)
    epoch = _field(raw, ("epoch", "episode_epoch"), default=None)
    if not _is_uuid(episode_id):
        return None, REASON_INVALID_EPISODE, "episode_id must be a lowercase UUID"
    if not _is_uuid(fiber_id):
        return None, REASON_INVALID_EPISODE, "fiber_id must be a lowercase UUID"
    if not _is_int(epoch, 0, EPISODE_EPOCH_MAX):
        return None, REASON_INVALID_EPISODE, "epoch must be a nonnegative int32"
    state = _field(raw, ("state", "episode_state"), default=None)
    if state is None:
        closed_flag = any(
            _field(raw, (name,), default=False) is True
            for name in ("closed", "is_closed")
        ) or _field(raw, ("closed_at",), default=None) is not None
        closing_flag = any(
            _field(raw, (name,), default=False) is True
            for name in ("closing", "is_closing", "declared_closing")
        )
        if closed_flag:
            state = "closed"
        elif closing_flag:
            state = "closing"
        else:
            return None, REASON_INVALID_EPISODE, "episode state is missing"
    elif type(state) is not str:
        return None, REASON_INVALID_EPISODE, "episode state must be text"
    if state not in ("closing", "closed"):
        return None, REASON_EPISODE_NOT_CLOSING, "episode must be closing or closed"
    return _TeardownEpisode(
        episode_id=episode_id,
        fiber_id=fiber_id,
        epoch=epoch,
        state=state,
    ), None, ""


def _normalize_pin_records(raw: Any) -> tuple[list[Any] | None, TeardownRefusal | None]:
    if raw is None:
        return None, _refusal(
            None, None, REASON_PIN_REQUIRED,
            "pins are required; teardown never re-resolves latest",
        )
    if isinstance(raw, Mapping):
        if any(name in raw for name in _PIN_RECORD_KEYS):
            return [raw], None
        records: list[Any] = []
        for key, value in raw.items():
            if _is_record(value) and isinstance(value, Mapping):
                record = dict(value)
                if "pin_id" not in record and "id" not in record and _is_uuid(key):
                    record["pin_id"] = key
                records.append(record)
            else:
                records.append(value)
        return records, None
    if isinstance(raw, (str, bytes, bytearray)):
        return None, _refusal(
            None, None, REASON_PIN_REQUIRED,
            "pins must be frozen pin records, not lookup keys",
        )
    if _is_record(raw):
        return [raw], None
    try:
        return list(raw), None
    except TypeError:
        return None, _refusal(None, None, REASON_INVALID_PINS, "pins must be a collection")


def _normalize_contribution_records(
    raw: Any,
) -> tuple[list[tuple[Any, Any]] | None, TeardownRefusal | None]:
    if raw is None:
        return [], None
    if isinstance(raw, Mapping):
        if any(name in raw for name in _CONTRIBUTION_RECORD_KEYS):
            return [(None, raw)], None
        return list(raw.items()), None
    if isinstance(raw, (str, bytes, bytearray)):
        return None, _refusal(
            None, None, REASON_INVALID_CONTRIBUTIONS,
            "contributions must be records, not lookup keys",
        )
    if _is_record(raw):
        return [(None, raw)], None
    try:
        return [(None, item) for item in raw], None
    except TypeError:
        return None, _refusal(
            None, None, REASON_INVALID_CONTRIBUTIONS,
            "contributions must be a collection",
        )


@dataclass(frozen=True)
class _Contribution:
    contribution_id: str
    fiber_id: str
    episode_id: str
    epoch: int
    contract_digest: str
    descriptor_digest: str
    seq: int | None
    key: str | None
    state: str | None
    released: bool

    @property
    def identity(self) -> tuple[str, str, int, str, str]:
        return (
            self.fiber_id,
            self.episode_id,
            self.epoch,
            self.contract_digest,
            self.descriptor_digest,
        )


def _validate_contribution(
    episode: _TeardownEpisode,
    raw: Any,
    mapping_key: Any,
) -> tuple[_Contribution | None, TeardownRefusal | None]:
    if not _is_record(raw):
        return None, _refusal(
            None, None, REASON_INVALID_CONTRIBUTION,
            "contribution is not a record",
        )
    contribution_id = _field(raw, ("contribution_id", "id"), default=None)
    if contribution_id is None and _is_uuid(mapping_key):
        contribution_id = mapping_key
    if not _is_uuid(contribution_id):
        return None, _refusal(
            None, None, REASON_INVALID_CONTRIBUTION,
            "contribution_id must be a lowercase UUID",
        )
    fiber_id = _field(raw, ("fiber_id",), default=None)
    episode_id = _field(raw, ("episode_id",), default=None)
    epoch = _field(raw, ("epoch", "episode_epoch"), default=None)
    contract_digest = _field(raw, ("contract_digest",), default=None)
    descriptor_digest = _field(raw, ("descriptor_digest",), default=None)
    if not _is_uuid(fiber_id):
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "fiber_id must be a lowercase UUID",
        )
    if not _is_uuid(episode_id):
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "episode_id must be a lowercase UUID",
        )
    if not _is_int(epoch, 0, EPISODE_EPOCH_MAX):
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "epoch must be a nonnegative int32",
        )
    if not _is_digest(contract_digest):
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "contract_digest must be a lowercase sha256 digest",
        )
    if not _is_digest(descriptor_digest):
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "descriptor_digest must be a lowercase sha256 digest",
        )
    seq = _field(raw, ("seq",), default=None)
    if seq is not None and not _is_int(seq, 0, PIN_SEQ_MAX):
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "seq must be a nonnegative int32 or null",
        )
    key = _field(raw, ("key",), default=None)
    if key is not None and not _is_nonempty_text(key):
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "key must be nonempty text or null",
        )
    state = _field(raw, ("state",), default=None)
    if state is not None:
        if type(state) is not str or state not in ("active", "withdrawn", "released"):
            return None, _refusal(
                None, contribution_id, REASON_INVALID_CONTRIBUTION,
                "contribution state is outside the closed set",
            )
    released_at = _field(raw, ("released_at",), default=None)
    released_flag = _field(raw, ("released",), default=None)
    if released_flag is not None and type(released_flag) is not bool:
        return None, _refusal(
            None, contribution_id, REASON_INVALID_CONTRIBUTION,
            "released must be a boolean or null",
        )
    released = (
        released_at is not None
        or released_flag is True
        or state == "released"
    )
    descriptor = _field(raw, ("descriptor",), default=None)
    if descriptor is not None:
        if not isinstance(descriptor, Mapping):
            return None, _refusal(
                None, contribution_id, REASON_INVALID_CONTRIBUTION,
                "descriptor must be an object",
            )
        computed = _digest_or_none(dict(descriptor))
        if computed is None:
            return None, _refusal(
                None, contribution_id, REASON_INVALID_CONTRIBUTION,
                "descriptor is not canonical JSON",
            )
        if computed != descriptor_digest:
            return None, _refusal(
                None, contribution_id, REASON_DESCRIPTOR_DIGEST_MISMATCH,
                "descriptor_digest does not match descriptor",
            )
    contract_version = _field(raw, ("contract_version",), default=None)
    if contract_version is not None:
        if not _is_nonempty_text(contract_version):
            return None, _refusal(
                None, contribution_id, REASON_INVALID_CONTRIBUTION,
                "contract_version must be nonempty text",
            )
        if canonical_digest(contract_version) != contract_digest:
            return None, _refusal(
                None, contribution_id, REASON_CONTRACT_DIGEST_MISMATCH,
                "contract_digest does not match contract_version",
            )
    if fiber_id != episode.fiber_id:
        return None, _refusal(
            None, contribution_id, REASON_FIBER_MISMATCH,
            "contribution fiber_id differs from episode",
        )
    if episode_id != episode.episode_id:
        return None, _refusal(
            None, contribution_id, REASON_EPISODE_MISMATCH,
            "contribution episode_id differs from episode",
        )
    if epoch != episode.epoch:
        return None, _refusal(
            None, contribution_id, REASON_EPOCH_MISMATCH,
            "contribution epoch differs from episode",
        )
    return _Contribution(
        contribution_id=contribution_id,
        fiber_id=fiber_id,
        episode_id=episode_id,
        epoch=epoch,
        contract_digest=contract_digest,
        descriptor_digest=descriptor_digest,
        seq=seq,
        key=key,
        state=state,
        released=released,
    ), None


def _extract_flattened_binding(raw: Any) -> Any:
    if isinstance(raw, Mapping):
        data = {
            name: raw[name]
            for name in _BINDING_KEYS
            if name in raw and raw[name] is not None
        }
        return data or None
    data = {}
    for name in _BINDING_KEYS:
        value = _field(raw, (name,), default=None)
        if value is not None:
            data[name] = value
    return data or None


@dataclass(frozen=True)
class _Pin:
    index: int
    pin_id: str
    contribution_id: str | None
    fiber_id: str
    episode_id: str
    epoch: int
    contract_digest: str
    descriptor_digest: str
    seq: int | None
    key: str | None
    origin_effect_id: str | None
    event_binding: Any
    blocked_by: tuple[str, ...]
    blocked_reason: str | None

    @property
    def blocked(self) -> bool:
        return bool(self.blocked_by) or self.blocked_reason is not None


def _validate_pin(
    raw: Any,
    index: int,
    episode: _TeardownEpisode,
    by_id: Mapping[str, _Contribution],
    by_identity: Mapping[tuple[str, str, int, str, str], list[_Contribution]],
) -> tuple[_Pin | None, TeardownRefusal | None]:
    if not _is_record(raw):
        if type(raw) is str:
            return None, _refusal(
                None, None, REASON_PIN_REQUIRED,
                f"pin[{index}] is a lookup key, not a frozen pin",
                index=index,
            )
        return None, _refusal(
            None, None, REASON_INVALID_PIN,
            f"pin[{index}] is not a record",
            index=index,
        )
    pin_id = _field(raw, ("pin_id", "id"), default=None)
    if pin_id is None:
        return None, _refusal(
            None, None, REASON_PIN_REQUIRED,
            f"pin[{index}] has no pin_id; key-only targets must not re-resolve latest",
            index=index,
        )
    if not _is_uuid(pin_id):
        return None, _refusal(
            None, None, REASON_INVALID_PIN,
            f"pin[{index}] pin_id must be a lowercase UUID",
            index=index,
        )
    contribution_hint = _field(
        raw, ("contribution_id", "target_contribution_id"), default=None,
    )
    if contribution_hint is not None and not _is_uuid(contribution_hint):
        return None, _refusal(
            pin_id, None, REASON_INVALID_PIN,
            f"pin[{index}] contribution_id must be a lowercase UUID",
            index=index,
        )
    fiber_id = _field(raw, ("fiber_id", "provider_fiber_id"), default=None)
    if not _is_uuid(fiber_id):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] fiber_id must be a lowercase UUID",
            index=index,
        )
    episode_id = _field(raw, ("episode_id", "provider_episode_id"), default=None)
    if not _is_uuid(episode_id):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] episode_id must be a lowercase UUID",
            index=index,
        )
    epoch = _field(raw, ("episode_epoch", "provider_epoch", "epoch"), default=None)
    if not _is_int(epoch, 0, EPISODE_EPOCH_MAX):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] episode_epoch must be a nonnegative int32",
            index=index,
        )
    contract_digest = _field(raw, ("contract_digest",), default=None)
    if not _is_digest(contract_digest):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] contract_digest must be a lowercase sha256 digest",
            index=index,
        )
    descriptor_digest = _field(raw, ("descriptor_digest",), default=None)
    if not _is_digest(descriptor_digest):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] descriptor_digest must be a lowercase sha256 digest",
            index=index,
        )
    seq = _field(raw, ("seq", "pin_seq"), default=None)
    if seq is not None and not _is_int(seq, 0, PIN_SEQ_MAX):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] seq must be a nonnegative int32 or null",
            index=index,
        )
    key = _field(raw, ("key",), default=None)
    if key is not None and not _is_nonempty_text(key):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] key must be nonempty text or null",
            index=index,
        )
    origin_effect_id = _field(raw, ("origin_effect_id",), default=None)
    if origin_effect_id is not None and not _is_uuid(origin_effect_id):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] origin_effect_id must be a lowercase UUID",
            index=index,
        )
    event_binding = _field(
        raw, ("event_binding", "teardown_event_binding"), default=None,
    )
    if event_binding is not None and not (
        _is_record(event_binding) or isinstance(event_binding, TeardownEventBinding)
    ):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] event_binding must be a record",
            index=index,
        )
    if event_binding is None:
        event_binding = _extract_flattened_binding(raw)
    released_at = _field(raw, ("released_at",), default=None)
    released_flag = _field(raw, ("released",), default=None)
    if released_flag is not None and type(released_flag) is not bool:
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] released must be a boolean or null",
            index=index,
        )
    pin_state = _field(raw, ("state",), default=None)
    if pin_state is not None and type(pin_state) is not str:
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] state must be text or null",
            index=index,
        )
    if released_at is not None or released_flag is True or pin_state == "released":
        return None, _refusal(
            pin_id, contribution_hint, REASON_PIN_RELEASED,
            f"pin[{index}] is already released",
            index=index,
        )
    teardown_safe = _field(raw, ("teardown_safe",), default=None)
    if teardown_safe is not None:
        if type(teardown_safe) is not bool:
            return None, _refusal(
                pin_id, contribution_hint, REASON_INVALID_PIN,
                f"pin[{index}] teardown_safe must be a boolean or null",
                index=index,
            )
        if teardown_safe is False:
            return None, _refusal(
                pin_id, contribution_hint, REASON_NOT_TEARDOWN_SAFE,
                f"pin[{index}] target is not teardown_safe",
                index=index,
            )
    blocked_flag = _field(raw, ("blocked",), default=None)
    if blocked_flag is not None and type(blocked_flag) is not bool:
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] blocked must be a boolean or null",
            index=index,
        )
    blocked_reason = _field(raw, ("blocked_reason",), default=None)
    if blocked_reason is not None and not _is_nonempty_text(blocked_reason):
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] blocked_reason must be nonempty text or null",
            index=index,
        )
    blocked_by_raw = _field(raw, ("blocked_by",), default=())
    if blocked_by_raw is None:
        blocked_by_raw = ()
    if type(blocked_by_raw) is str:
        blocked_by = (blocked_by_raw,)
    elif isinstance(blocked_by_raw, (list, tuple)) and all(
        _is_nonempty_text(value) for value in blocked_by_raw
    ):
        blocked_by = tuple(blocked_by_raw)
    else:
        return None, _refusal(
            pin_id, contribution_hint, REASON_INVALID_PIN,
            f"pin[{index}] blocked_by must be a sequence of nonempty text",
            index=index,
        )
    if blocked_flag is True or blocked_reason is not None or blocked_by:
        if blocked_reason is None:
            blocked_reason = "pin_blocked"
    frozen_descriptor = _field(raw, ("frozen_descriptor",), default=None)
    if frozen_descriptor is not None:
        if not isinstance(frozen_descriptor, Mapping):
            return None, _refusal(
                pin_id, contribution_hint, REASON_INVALID_PIN,
                f"pin[{index}] frozen_descriptor must be an object",
                index=index,
            )
        computed = _digest_or_none(dict(frozen_descriptor))
        if computed is None:
            return None, _refusal(
                pin_id, contribution_hint, REASON_INVALID_PIN,
                f"pin[{index}] frozen_descriptor is not canonical JSON",
                index=index,
            )
        if computed != descriptor_digest:
            return None, _refusal(
                pin_id, contribution_hint, REASON_DESCRIPTOR_DIGEST_MISMATCH,
                f"pin[{index}] frozen_descriptor does not match descriptor_digest",
                index=index,
            )
    pin_descriptor = _field(raw, ("descriptor",), default=None)
    if pin_descriptor is not None:
        if not isinstance(pin_descriptor, Mapping):
            return None, _refusal(
                pin_id, contribution_hint, REASON_INVALID_PIN,
                f"pin[{index}] descriptor must be an object",
                index=index,
            )
        computed = _digest_or_none(dict(pin_descriptor))
        if computed is None:
            return None, _refusal(
                pin_id, contribution_hint, REASON_INVALID_PIN,
                f"pin[{index}] descriptor is not canonical JSON",
                index=index,
            )
        if computed != descriptor_digest:
            return None, _refusal(
                pin_id, contribution_hint, REASON_DESCRIPTOR_DIGEST_MISMATCH,
                f"pin[{index}] descriptor does not match descriptor_digest",
                index=index,
            )
    contract_version = _field(raw, ("contract_version",), default=None)
    if contract_version is not None:
        if not _is_nonempty_text(contract_version):
            return None, _refusal(
                pin_id, contribution_hint, REASON_INVALID_PIN,
                f"pin[{index}] contract_version must be nonempty text or null",
                index=index,
            )
        if canonical_digest(contract_version) != contract_digest:
            return None, _refusal(
                pin_id, contribution_hint, REASON_CONTRACT_DIGEST_MISMATCH,
                f"pin[{index}] contract_digest does not match contract_version",
                index=index,
            )
    if fiber_id != episode.fiber_id:
        return None, _refusal(
            pin_id, contribution_hint, REASON_FIBER_MISMATCH,
            f"pin[{index}] fiber_id differs from episode",
            index=index, seq=seq,
        )
    if episode_id != episode.episode_id:
        return None, _refusal(
            pin_id, contribution_hint, REASON_EPISODE_MISMATCH,
            f"pin[{index}] episode_id differs from episode",
            index=index, seq=seq,
        )
    if epoch != episode.epoch:
        return None, _refusal(
            pin_id, contribution_hint, REASON_EPOCH_MISMATCH,
            f"pin[{index}] episode_epoch differs from episode",
            index=index, seq=seq,
        )

    contribution: _Contribution | None = None
    if contribution_hint is not None:
        contribution = by_id.get(contribution_hint)
        if contribution is None:
            return None, _refusal(
                pin_id, contribution_hint, REASON_MISSING_CONTRIBUTION,
                f"pin[{index}] contribution_id is not in contributions",
                index=index, seq=seq,
            )
        if contribution.fiber_id != fiber_id:
            return None, _refusal(
                pin_id, contribution.contribution_id, REASON_FIBER_MISMATCH,
                f"pin[{index}] fiber_id differs from contribution",
                index=index, seq=seq,
            )
        if contribution.episode_id != episode_id:
            return None, _refusal(
                pin_id, contribution.contribution_id, REASON_EPISODE_MISMATCH,
                f"pin[{index}] episode_id differs from contribution",
                index=index, seq=seq,
            )
        if contribution.epoch != epoch:
            return None, _refusal(
                pin_id, contribution.contribution_id, REASON_EPOCH_MISMATCH,
                f"pin[{index}] episode_epoch differs from contribution",
                index=index, seq=seq,
            )
        if contribution.contract_digest != contract_digest:
            return None, _refusal(
                pin_id, contribution.contribution_id, REASON_CONTRACT_DIGEST_MISMATCH,
                f"pin[{index}] contract_digest differs from contribution",
                index=index, seq=seq,
            )
        if contribution.descriptor_digest != descriptor_digest:
            return None, _refusal(
                pin_id, contribution.contribution_id, REASON_DESCRIPTOR_DIGEST_MISMATCH,
                f"pin[{index}] descriptor_digest differs from contribution",
                index=index, seq=seq,
            )
    else:
        identity = (
            fiber_id, episode_id, epoch, contract_digest, descriptor_digest,
        )
        matches = by_identity.get(identity, ())
        if not matches:
            return None, _refusal(
                pin_id, None, REASON_MISSING_CONTRIBUTION,
                f"pin[{index}] has no matching contribution",
                index=index, seq=seq,
            )
        if len(matches) > 1:
            return None, _refusal(
                pin_id, None, REASON_AMBIGUOUS_CONTRIBUTION,
                f"pin[{index}] matches more than one contribution",
                index=index, seq=seq,
            )
        contribution = matches[0]
    if contribution.released:
        return None, _refusal(
            pin_id, contribution.contribution_id, REASON_CONTRIBUTION_RELEASED,
            f"pin[{index}] target contribution is already released",
            index=index, seq=seq,
        )
    return _Pin(
        index=index,
        pin_id=pin_id,
        contribution_id=contribution.contribution_id,
        fiber_id=fiber_id,
        episode_id=episode_id,
        epoch=epoch,
        contract_digest=contract_digest,
        descriptor_digest=descriptor_digest,
        seq=seq,
        key=key,
        origin_effect_id=origin_effect_id,
        event_binding=event_binding,
        blocked_by=blocked_by,
        blocked_reason=blocked_reason,
    ), None


def _pin_sort_key(entry: tuple[int, _Pin]) -> tuple[int, int, int]:
    index, pin = entry
    if pin.seq is None:
        return (1, 0, index)
    return (0, -pin.seq, index)


def plan_teardown(episode: Any, pins: Any, contributions: Any) -> TeardownPlan:
    """Resolve teardown targets only along caller-supplied frozen pins.

    ``episode`` must be ``closing`` or ``closed``.  Every pin must carry its
    frozen provider identity and digests; a pin that carries only a lookup
    ``key`` (or a bare key string) is refused with ``pin_required``.  One pin
    produces one :class:`TeardownItem`, ordered by the pin's ``seq`` descending
    when present.  Missing pins, pin/contribution mismatches and released
    targets are refusals.  The returned plan never contains an item that
    re-resolved a latest contribution.
    """

    episode_record, episode_reason, episode_detail = _validate_teardown_episode(episode)
    if episode_record is None:
        episode_id = None
        if _is_record(episode):
            candidate = _field(episode, ("episode_id",), default=None)
            if _is_uuid(candidate):
                episode_id = candidate
        refusal = _refusal(None, None, episode_reason or REASON_INVALID_EPISODE, episode_detail)
        return TeardownPlan(
            episode_id=episode_id,
            status=STATUS_REFUSED,
            reason=refusal.reason,
            refused=refusal,
            refusals=(refusal,),
            detail=episode_detail,
        )

    pin_records, pin_error = _normalize_pin_records(pins)
    if pin_records is None:
        refusal = pin_error or _refusal(None, None, REASON_PIN_REQUIRED, "pins are required")
        return TeardownPlan(
            episode_id=episode_record.episode_id,
            status=STATUS_REFUSED,
            reason=refusal.reason,
            refused=refusal,
            refusals=(refusal,),
            detail=refusal.detail,
        )

    contribution_entries, contribution_error = _normalize_contribution_records(contributions)
    if contribution_entries is None:
        refusal = contribution_error or _refusal(
            None, None, REASON_INVALID_CONTRIBUTIONS, "contributions are invalid",
        )
        return TeardownPlan(
            episode_id=episode_record.episode_id,
            status=STATUS_REFUSED,
            reason=refusal.reason,
            refused=refusal,
            refusals=(refusal,),
            detail=refusal.detail,
        )

    if not pin_records:
        if not contribution_entries:
            return TeardownPlan(
                episode_id=episode_record.episode_id,
                status=STATUS_NOOP,
                reason=None,
                items=(),
            )
        refusal = _refusal(
            None, None, REASON_PIN_REQUIRED,
            "contributions require frozen pins; teardown never re-resolves latest",
        )
        return TeardownPlan(
            episode_id=episode_record.episode_id,
            status=STATUS_REFUSED,
            reason=refusal.reason,
            refused=refusal,
            refusals=(refusal,),
            detail=refusal.detail,
        )

    refusals: list[TeardownRefusal] = []
    by_id: dict[str, _Contribution] = {}
    by_identity: dict[tuple[str, str, int, str, str], list[_Contribution]] = {}
    for mapping_key, raw in contribution_entries:
        contribution, refusal = _validate_contribution(
            episode_record, raw, mapping_key,
        )
        if refusal is not None:
            refusals.append(refusal)
            continue
        assert contribution is not None
        if contribution.contribution_id in by_id:
            refusals.append(_refusal(
                None, contribution.contribution_id, REASON_DUPLICATE_CONTRIBUTION,
                "contribution_id appears more than once",
            ))
            continue
        by_id[contribution.contribution_id] = contribution
        by_identity.setdefault(contribution.identity, []).append(contribution)
    if refusals:
        first = refusals[0]
        return TeardownPlan(
            episode_id=episode_record.episode_id,
            status=STATUS_REFUSED,
            reason=first.reason,
            refused=first,
            refusals=tuple(refusals),
            detail=first.detail,
        )

    pins_parsed: list[_Pin] = []
    seen_pins: set[str] = set()
    for index, raw in enumerate(pin_records):
        pin, refusal = _validate_pin(
            raw, index, episode_record, by_id, by_identity,
        )
        if refusal is not None:
            refusals.append(refusal)
            continue
        assert pin is not None
        if pin.pin_id in seen_pins:
            refusals.append(_refusal(
                pin.pin_id, pin.contribution_id, REASON_DUPLICATE_PIN,
                "pin_id appears more than once",
                index=index, seq=pin.seq,
            ))
            continue
        seen_pins.add(pin.pin_id)
        pins_parsed.append(pin)
    if refusals:
        first = refusals[0]
        return TeardownPlan(
            episode_id=episode_record.episode_id,
            status=STATUS_REFUSED,
            reason=first.reason,
            refused=first,
            refusals=tuple(refusals),
            detail=first.detail,
        )

    ordered = sorted(
        ((pin.index, pin) for pin in pins_parsed),
        key=_pin_sort_key,
    )
    items: list[TeardownItem] = []
    blocked: list[TeardownItem] = []
    for _index, pin in ordered:
        item = TeardownItem(
            pin_id=pin.pin_id,
            contribution_id=pin.contribution_id or "",
            fiber_id=pin.fiber_id,
            episode_id=pin.episode_id,
            episode_epoch=pin.epoch,
            contract_digest=pin.contract_digest,
            descriptor_digest=pin.descriptor_digest,
            seq=pin.seq,
            key=pin.key,
            origin_effect_id=pin.origin_effect_id,
            event_binding=pin.event_binding,
            status=STATUS_BLOCKED if pin.blocked else STATUS_READY,
            blocked_by=pin.blocked_by,
            blocked_reason=pin.blocked_reason,
            detail="pin blocked" if pin.blocked else "",
        )
        items.append(item)
        if pin.blocked:
            blocked.append(item)
    if not items:
        return TeardownPlan(
            episode_id=episode_record.episode_id,
            status=STATUS_NOOP,
            reason=None,
            items=(),
        )
    if blocked:
        first = blocked[0]
        return TeardownPlan(
            episode_id=episode_record.episode_id,
            status=STATUS_BLOCKED,
            reason=first.blocked_reason or REASON_BLOCKED,
            items=tuple(items),
            blocked=tuple(blocked),
            detail=first.blocked_reason or "one or more pins are blocked",
        )
    return TeardownPlan(
        episode_id=episode_record.episode_id,
        status=STATUS_READY,
        reason=None,
        items=tuple(items),
    )


# ---------------------------------------------------------------------------
# Event binding / request construction (migration 18 shape)
# ---------------------------------------------------------------------------


def _binding_from_raw(raw: Any) -> TeardownEventBinding | None:
    if isinstance(raw, TeardownEventBinding):
        return raw
    if not _is_record(raw):
        return None

    def get(names: tuple[str, ...], default: Any = None) -> Any:
        return _field(raw, names, default=default)

    return TeardownEventBinding(
        harness_attempt_id=get(("harness_attempt_id",)),
        effect_id=get(("effect_id",)),
        attempt=get(("attempt",)),
        fence=get(("fence",)),
        binding_digest=get(("binding_digest",)),
        request_digest=get(("request_digest",)),
        input_digest=get(("input_digest",)),
        origin_effect_id=get(("origin_effect_id",)),
        profile=get(("profile",)),
        logical_artifact_id=get(("logical_artifact_id",)),
        abi_version=get(("abi_version",)),
        budget_digest=get(("budget_digest",)),
        state_revision=get(("state_revision",)),
        build_id=get(("build_id",)),
        external_execution_id=get(("external_execution_id",)),
        external_obligation_id=get(("external_obligation_id",)),
        run_id=get(("run_id",)),
        driving_generation=get(("driving_generation", "generation")),
        state_digest=get(("state_digest",)),
        supersedes_attempt_id=get(("supersedes_attempt_id",)),
        execution_lane=get(("execution_lane",), default="g5"),
        boundary_digest=get(("boundary_digest",)),
        pin_id=get(("pin_id",)),
        contract_digest=get(("contract_digest",)),
        descriptor_digest=get(("descriptor_digest",)),
        step_execution_id=get(("step_execution_id",)),
        receipt_digest=get(("receipt_digest",)),
        response_digest=get(("response_digest",)),
        prepared_expected_entity_seq=get(
            ("prepared_expected_entity_seq", "prepare_expected_entity_seq"),
            default=DEFAULT_PREPARED_ENTITY_SEQ,
        ),
        dispatched_expected_entity_seq=get(
            ("dispatched_expected_entity_seq", "start_expected_entity_seq"),
            default=DEFAULT_DISPATCHED_ENTITY_SEQ,
        ),
        torn_down_expected_entity_seq=get(
            ("torn_down_expected_entity_seq", "done_expected_entity_seq"),
            default=DEFAULT_TORN_DOWN_ENTITY_SEQ,
        ),
    )


def _binding_error(binding: TeardownEventBinding) -> str | None:
    if not _is_uuid(binding.harness_attempt_id):
        return "harness_attempt_id must be a lowercase UUID"
    if not _is_uuid(binding.effect_id):
        return "effect_id must be a lowercase UUID"
    if not _is_int(binding.attempt, 1):
        return "attempt must be a positive Uint53"
    if not _is_int(binding.fence, 0):
        return "fence must be a nonnegative Uint53"
    if binding.fence > binding.attempt:
        return "fence must not exceed attempt"
    for name in ("binding_digest", "request_digest", "input_digest"):
        if not _is_digest(getattr(binding, name)):
            return f"{name} must be a lowercase sha256 digest"
    if not _is_uuid(binding.origin_effect_id):
        return "origin_effect_id must be a lowercase UUID"
    if binding.profile not in SUPPORTED_PROFILES:
        return "profile must be s1_wasm or s3_process"
    if binding.profile == PROFILE_S1_WASM:
        if not _is_uuid(binding.logical_artifact_id):
            return "s1_wasm logical_artifact_id must be a lowercase UUID"
        if binding.abi_version != S1_ABI_VERSION:
            return "s1_wasm abi_version must be the S1 ABI"
        if binding.build_id is None or not _is_uuid(binding.build_id):
            return "s1_wasm requires a lowercase UUID build_id"
        if binding.external_execution_id is not None or binding.external_obligation_id is not None:
            return "s1_wasm forbids external execution fields"
    else:
        if binding.logical_artifact_id is None or not (
            _is_digest(binding.logical_artifact_id) or _is_uuid(binding.logical_artifact_id)
        ):
            return "s3_process logical_artifact_id must be a sha256 digest or lowercase UUID"
        if binding.abi_version != S3_ABI_VERSION:
            return "s3_process abi_version must be the S3 ABI"
        if binding.build_id is not None:
            return "s3_process forbids build_id"
        if not _is_nonempty_text(binding.external_execution_id):
            return "s3_process requires nonempty external_execution_id"
        if not _is_uuid(binding.external_obligation_id):
            return "s3_process requires a lowercase UUID external_obligation_id"
    if not _is_digest(binding.budget_digest):
        return "budget_digest must be a lowercase sha256 digest"
    if not _is_int(binding.state_revision, 0):
        return "state_revision must be a nonnegative Uint53"
    if binding.state_digest is not None and not _is_digest(binding.state_digest):
        return "state_digest must be a lowercase sha256 digest"
    if binding.supersedes_attempt_id is not None and not _is_uuid(binding.supersedes_attempt_id):
        return "supersedes_attempt_id must be a lowercase UUID"
    if (binding.run_id is None) != (binding.driving_generation is None):
        return "run_id and driving_generation must appear together"
    if binding.run_id is not None:
        if not _is_uuid(binding.run_id):
            return "run_id must be a lowercase UUID"
        if not _is_int(binding.driving_generation, 0):
            return "driving_generation must be a nonnegative Uint53"
    if binding.execution_lane not in EXECUTION_LANES:
        return "execution_lane must be g5 or v25"
    if binding.boundary_digest is not None:
        if not _is_digest(binding.boundary_digest):
            return "boundary_digest must be a lowercase sha256 digest"
        if binding.execution_lane != "v25":
            return "boundary_digest is only allowed for the v25 execution lane"
    if not _is_uuid(binding.pin_id):
        return "pin_id must be a lowercase UUID"
    if not _is_digest(binding.contract_digest):
        return "contract_digest must be a lowercase sha256 digest"
    if not _is_digest(binding.descriptor_digest):
        return "descriptor_digest must be a lowercase sha256 digest"
    if binding.step_execution_id is not None and not _is_uuid(binding.step_execution_id):
        return "step_execution_id must be a lowercase UUID"
    if binding.receipt_digest is not None and not _is_digest(binding.receipt_digest):
        return "receipt_digest must be a lowercase sha256 digest"
    if binding.response_digest is not None and not _is_digest(binding.response_digest):
        return "response_digest must be a lowercase sha256 digest"
    for name in (
        "prepared_expected_entity_seq",
        "dispatched_expected_entity_seq",
        "torn_down_expected_entity_seq",
    ):
        if not _is_int(getattr(binding, name), 0):
            return f"{name} must be a nonnegative Uint53"
    return None


def _normalize_binding(
    raw: Any,
    item: TeardownItem,
) -> tuple[TeardownEventBinding | None, str | None, str]:
    if raw is None:
        return None, REASON_MISSING_EVENT_BINDING, "plan item has no teardown event binding"
    binding = _binding_from_raw(raw)
    if binding is None:
        return None, REASON_INVALID_EVENT_BINDING, "event binding is not a record"
    if binding.origin_effect_id is None:
        origin = item.origin_effect_id
    else:
        origin = binding.origin_effect_id
        if item.origin_effect_id is not None and item.origin_effect_id != origin:
            return None, REASON_INVALID_EVENT_BINDING, "origin_effect_id disagrees with the item"
    if origin is None:
        return None, REASON_MISSING_ORIGIN_EFFECT, "teardown payload requires origin_effect_id"
    pin_id = binding.pin_id if binding.pin_id is not None else item.pin_id
    if binding.pin_id is not None and binding.pin_id != item.pin_id:
        return None, REASON_INVALID_EVENT_BINDING, "pin_id disagrees with the item"
    for name in ("contract_digest", "descriptor_digest"):
        binding_value = getattr(binding, name)
        item_value = getattr(item, name)
        if binding_value is not None and binding_value != item_value:
            return None, REASON_INVALID_EVENT_BINDING, f"{name} disagrees with the item"
    binding = dataclasses.replace(
        binding,
        origin_effect_id=origin,
        pin_id=pin_id,
        contract_digest=item.contract_digest,
        descriptor_digest=item.descriptor_digest,
    )
    error = _binding_error(binding)
    if error is not None:
        return None, REASON_INVALID_EVENT_BINDING, error
    return binding, None, ""


def _validate_event_item(item: TeardownItem) -> str | None:
    if not _is_uuid(item.pin_id):
        return "pin_id must be a lowercase UUID"
    if not _is_uuid(item.contribution_id):
        return "contribution_id must be a lowercase UUID"
    if not _is_uuid(item.fiber_id):
        return "fiber_id must be a lowercase UUID"
    if not _is_uuid(item.episode_id):
        return "episode_id must be a lowercase UUID"
    if not _is_int(item.episode_epoch, 0, EPISODE_EPOCH_MAX):
        return "episode_epoch must be a nonnegative int32"
    if not _is_digest(item.contract_digest):
        return "contract_digest must be a lowercase sha256 digest"
    if not _is_digest(item.descriptor_digest):
        return "descriptor_digest must be a lowercase sha256 digest"
    if item.seq is not None and not _is_int(item.seq, 0, PIN_SEQ_MAX):
        return "seq must be a nonnegative int32 or null"
    if item.key is not None and not _is_nonempty_text(item.key):
        return "key must be nonempty text or null"
    if item.origin_effect_id is not None and not _is_uuid(item.origin_effect_id):
        return "origin_effect_id must be a lowercase UUID"
    return None


def _build_event_request(
    item: TeardownItem,
    binding: TeardownEventBinding,
    phase: str,
    *,
    debt_id: str | None = None,
) -> bytes:
    item_error = _validate_event_item(item)
    if item_error is not None:
        raise HarnessTeardownError(REASON_INVALID_PLAN_ITEM, item_error)
    binding_error = _binding_error(binding)
    if binding_error is not None:
        raise HarnessTeardownError(REASON_INVALID_EVENT_BINDING, binding_error)
    if item.episode_epoch < 1:
        raise HarnessTeardownError(
            REASON_INVALID_EPISODE_EPOCH,
            "migration 18 requires episode_epoch >= 1",
        )
    if phase not in ("prepared", "dispatched", "torn_down"):
        raise HarnessTeardownError(REASON_INVALID_EVENT_REQUEST, f"unknown phase {phase!r}")
    if phase == "torn_down":
        if debt_id is not None and not _is_uuid(debt_id):
            raise HarnessTeardownError(REASON_INVALID_DEBT_ID, "failed teardown requires a lowercase UUID debt_id")

    payload: dict[str, Any] = {
        "v": 1,
        "harness_attempt_id": binding.harness_attempt_id,
        "effect_id": binding.effect_id,
        "request_kind": "teardown",
        "fiber_id": item.fiber_id,
        "episode_id": item.episode_id,
        "episode_epoch": item.episode_epoch,
        "attempt": binding.attempt,
        "fence": binding.fence,
        "binding_digest": binding.binding_digest,
        "request_digest": binding.request_digest,
        "input_digest": binding.input_digest,
        "origin_effect_id": binding.origin_effect_id,
        "pin_id": binding.pin_id,
    }
    if binding.run_id is not None:
        payload["run_id"] = binding.run_id
        payload["driving_generation"] = binding.driving_generation
    if binding.profile == PROFILE_S1_WASM:
        payload["build_id"] = binding.build_id
    else:
        payload["external_execution_id"] = binding.external_execution_id
        payload["external_obligation_id"] = binding.external_obligation_id

    if phase == "prepared":
        payload.update({
            "profile": binding.profile,
            "logical_artifact_id": binding.logical_artifact_id,
            "abi_version": binding.abi_version,
            "contract_digest": item.contract_digest,
            "descriptor_digest": item.descriptor_digest,
            "budget_digest": binding.budget_digest,
            "state_revision": binding.state_revision,
        })
        if binding.state_digest is not None:
            payload["state_digest"] = binding.state_digest
        if binding.supersedes_attempt_id is not None:
            payload["supersedes_attempt_id"] = binding.supersedes_attempt_id
        event_kind = EVENT_PREPARED
        expected_entity_seq = binding.prepared_expected_entity_seq
    elif phase == "dispatched":
        payload["execution_lane"] = binding.execution_lane
        if binding.boundary_digest is not None:
            payload["boundary_digest"] = binding.boundary_digest
        event_kind = EVENT_DISPATCHED
        expected_entity_seq = binding.dispatched_expected_entity_seq
    else:
        payload["result"] = "failed" if debt_id is not None else "applied"
        payload["audit_only"] = False
        if debt_id is not None:
            payload["reason_code"] = EVENT_FAILED_REASON_CODE
            payload["debt_id"] = debt_id
        for name in ("step_execution_id", "receipt_digest", "response_digest"):
            value = getattr(binding, name)
            if value is not None:
                payload[name] = value
        event_kind = EVENT_TORN_DOWN
        expected_entity_seq = binding.torn_down_expected_entity_seq

    try:
        payload_bytes = canonical_json_bytes(payload)
    except Exception as exc:  # noqa: BLE001 - canonical JSON is the wire contract
        raise HarnessTeardownError(
            REASON_INVALID_EVENT_REQUEST, f"payload is not canonical JSON: {exc}",
        ) from exc
    if len(payload_bytes) > MAX_EVENT_PAYLOAD_BYTES:
        raise HarnessTeardownError(REASON_INVALID_EVENT_REQUEST, "event payload exceeds 65,536 bytes")
    request = {
        "v": 1,
        "operation": EVENT_APPEND_OPERATION,
        "effect_id": binding.effect_id,
        "harness_attempt_id": binding.harness_attempt_id,
        "expected_entity_seq": expected_entity_seq,
        "event_kind": event_kind,
        "payload": payload,
        "binding_digest": binding.binding_digest,
    }
    try:
        request_bytes = canonical_json_bytes(request)
    except Exception as exc:  # noqa: BLE001
        raise HarnessTeardownError(
            REASON_INVALID_EVENT_REQUEST, f"request is not canonical JSON: {exc}",
        ) from exc
    if len(request_bytes) > MAX_REQUEST_BYTES:
        raise HarnessTeardownError(REASON_INVALID_EVENT_REQUEST, "event request exceeds 1 MiB")
    return request_bytes


# ---------------------------------------------------------------------------
# Port resolution / response parsing / debt port
# ---------------------------------------------------------------------------


def _as_recorder(value: Any) -> Any:
    if callable(value):
        return value
    record = getattr(value, "record", None)
    if callable(record):
        return record
    return None


def _resolve_ports(ports: Any) -> dict[str, Any]:
    def get(name: str) -> Any:
        if isinstance(ports, Mapping):
            return ports.get(name)
        return getattr(ports, name, None)

    event_append = get("event_append")
    if not callable(event_append):
        raise HarnessTeardownError(REASON_INVALID_PORT, "ports.event_append must be callable")
    apply_teardown = get("apply_teardown")
    if not callable(apply_teardown):
        raise HarnessTeardownError(REASON_INVALID_PORT, "ports.apply_teardown must be callable")
    recorder = None
    for name in ("record_debt", "debt", "debt_port", "record"):
        recorder = _as_recorder(get(name))
        if recorder is not None:
            break
    if recorder is None:
        recorder = _as_recorder(ports)
    if recorder is None:
        raise HarnessTeardownError(
            REASON_INVALID_PORT,
            "ports must provide record_debt(item, reason) or a DebtPort record(item, reason)",
        )
    return {
        "event_append": event_append,
        "apply_teardown": apply_teardown,
        "record_debt": recorder,
    }


def _parse_event_response(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, Mapping):
        response: Any = dict(raw)
    elif isinstance(raw, (bytes, bytearray, memoryview)):
        try:
            response = parse_canonical_json(bytes(raw))
        except Exception:  # noqa: BLE001
            return None
    elif type(raw) is str:
        try:
            response = json.loads(raw)
        except Exception:  # noqa: BLE001
            return None
    else:
        return None
    if not isinstance(response, Mapping):
        return None
    disposition = response.get("disposition")
    if type(disposition) is not str or disposition not in EVENT_APPEND_DISPOSITIONS:
        return None
    if "v" in response and response.get("v") != 1:
        return None
    reason = response.get("reason")
    if reason is not None and type(reason) is not str:
        return None
    return dict(response)


def _debt_id_from_result(raw: Any) -> tuple[str | None, str | None, str]:
    if raw is None:
        return None, REASON_DEBT_ID_MISSING, "record_debt returned no debt id"
    if type(raw) is str:
        candidate = raw
    elif isinstance(raw, Mapping):
        candidate = raw.get("debt_id") or raw.get("id")
    elif isinstance(raw, (tuple, list)) and raw:
        candidate = raw[0]
    elif isinstance(raw, (int, float, bool)):
        candidate = raw
    else:
        candidate = getattr(raw, "debt_id", None) or getattr(raw, "id", None)
    if candidate is None:
        return None, REASON_DEBT_ID_MISSING, "record_debt result has no debt_id"
    if not _is_uuid(candidate):
        return None, REASON_INVALID_DEBT_ID, "debt_id must be a lowercase UUID"
    return candidate, None, ""


# ---------------------------------------------------------------------------
# Plan normalization for run_teardown
# ---------------------------------------------------------------------------


def _coerce_item(raw: Any) -> TeardownItem:
    if isinstance(raw, TeardownItem):
        return raw
    if not _is_record(raw):
        raise HarnessTeardownError(REASON_INVALID_PLAN, "plan item is not a record")
    try:
        seq = _field(raw, ("seq", "pin_seq"), default=None)
        if seq is not None and not _is_int(seq, 0, PIN_SEQ_MAX):
            raise HarnessTeardownError(REASON_INVALID_PLAN, "plan item seq must be a nonnegative int32 or null")
        status = _field(raw, ("status",), default=STATUS_READY)
        if status not in ITEM_STATUSES:
            raise HarnessTeardownError(REASON_INVALID_PLAN, "plan item status is outside the closed set")
        blocked_by_raw = _field(raw, ("blocked_by",), default=())
        if blocked_by_raw is None:
            blocked_by_raw = ()
        if type(blocked_by_raw) is str:
            blocked_by = (blocked_by_raw,)
        elif isinstance(blocked_by_raw, (list, tuple)) and all(
            type(value) is str for value in blocked_by_raw
        ):
            blocked_by = tuple(blocked_by_raw)
        else:
            raise HarnessTeardownError(REASON_INVALID_PLAN, "blocked_by must be a sequence")
        blocked_reason = _field(raw, ("blocked_reason",), default=None)
        if blocked_reason is not None and type(blocked_reason) is not str:
            raise HarnessTeardownError(REASON_INVALID_PLAN, "blocked_reason must be text or null")
        return TeardownItem(
            pin_id=_field(raw, ("pin_id",), default=None),
            contribution_id=_field(raw, ("contribution_id",), default=None),
            fiber_id=_field(raw, ("fiber_id",), default=None),
            episode_id=_field(raw, ("episode_id",), default=None),
            episode_epoch=_field(raw, ("episode_epoch", "epoch"), default=None),
            contract_digest=_field(raw, ("contract_digest",), default=None),
            descriptor_digest=_field(raw, ("descriptor_digest",), default=None),
            seq=seq,
            key=_field(raw, ("key",), default=None),
            origin_effect_id=_field(raw, ("origin_effect_id",), default=None),
            event_binding=_field(raw, ("event_binding", "teardown_event_binding"), default=None),
            status=status,
            blocked_by=blocked_by,
            blocked_reason=blocked_reason,
        )
    except HarnessTeardownError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HarnessTeardownError(REASON_INVALID_PLAN, str(exc)) from exc


def _coerce_item_collection(raw: Any) -> tuple[TeardownItem, ...]:
    if raw is None:
        return ()
    if _is_record(raw):
        return (_coerce_item(raw),)
    if isinstance(raw, (str, bytes, bytearray)):
        raise HarnessTeardownError(REASON_INVALID_PLAN, "plan items must be a collection")
    try:
        return tuple(_coerce_item(item) for item in raw)
    except HarnessTeardownError:
        raise
    except TypeError as exc:
        raise HarnessTeardownError(REASON_INVALID_PLAN, "plan items must be a collection") from exc


def _coerce_refusal(raw: Any) -> TeardownRefusal | None:
    if raw is None:
        return None
    if isinstance(raw, TeardownRefusal):
        return raw
    if not _is_record(raw):
        raise HarnessTeardownError(REASON_INVALID_PLAN, "refused entry is not a record")
    reason = _field(raw, ("reason",), default=None)
    if type(reason) is not str or not reason:
        raise HarnessTeardownError(REASON_INVALID_PLAN, "refused entry requires a reason")
    pin_id = _field(raw, ("pin_id",), default=None)
    contribution_id = _field(raw, ("contribution_id",), default=None)
    detail = _field(raw, ("detail",), default="")
    index = _field(raw, ("index",), default=None)
    seq = _field(raw, ("seq",), default=None)
    if pin_id is not None and not _is_uuid(pin_id):
        raise HarnessTeardownError(REASON_INVALID_PLAN, "refused pin_id must be a lowercase UUID or null")
    if contribution_id is not None and not _is_uuid(contribution_id):
        raise HarnessTeardownError(REASON_INVALID_PLAN, "refused contribution_id must be a lowercase UUID or null")
    if detail is None or type(detail) is not str:
        raise HarnessTeardownError(REASON_INVALID_PLAN, "refused detail must be text")
    if index is not None and not _is_int(index, 0):
        raise HarnessTeardownError(REASON_INVALID_PLAN, "refused index must be a nonnegative int or null")
    if seq is not None and not _is_int(seq, 0, PIN_SEQ_MAX):
        raise HarnessTeardownError(REASON_INVALID_PLAN, "refused seq must be a nonnegative int32 or null")
    return TeardownRefusal(
        pin_id=pin_id,
        contribution_id=contribution_id,
        reason=reason,
        detail=detail,
        index=index,
        seq=seq,
    )


def _check_item_order(items: tuple[TeardownItem, ...]) -> None:
    seen_none = False
    previous: int | None = None
    for item in items:
        if item.seq is None:
            seen_none = True
            continue
        if seen_none:
            raise HarnessTeardownError(
                REASON_INVALID_PLAN, "items without seq must follow items with seq",
            )
        if previous is not None and item.seq > previous:
            raise HarnessTeardownError(
                REASON_INVALID_PLAN, "plan items must be in seq DESC order",
            )
        previous = item.seq


def _normalize_plan(plan: Any) -> TeardownPlan:
    if isinstance(plan, TeardownPlan):
        if plan.status not in PLAN_STATUSES:
            raise HarnessTeardownError(
                REASON_INVALID_PLAN, f"plan status {plan.status!r} is outside the closed set",
            )
        _check_item_order(plan.items)
        if plan.status == STATUS_REFUSED and plan.refused is None:
            refusal = TeardownRefusal(
                pin_id=None,
                contribution_id=None,
                reason=plan.reason or REASON_INVALID_PLAN,
                detail=plan.detail,
            )
            return dataclasses.replace(plan, refused=refusal, refusals=(refusal,))
        return plan
    if isinstance(plan, Mapping):
        raw_items = plan.get("items", ())
        if raw_items is None:
            raw_items = ()
        items = _coerce_item_collection(raw_items)
        status = plan.get("status", STATUS_READY)
        if status not in PLAN_STATUSES:
            raise HarnessTeardownError(
                REASON_INVALID_PLAN, f"plan status {status!r} is outside the closed set",
            )
        reason = plan.get("reason")
        if reason is not None and type(reason) is not str:
            raise HarnessTeardownError(REASON_INVALID_PLAN, "plan reason must be text or null")
        refused = _coerce_refusal(plan.get("refused"))
        detail = plan.get("detail", "")
        if detail is None or type(detail) is not str:
            raise HarnessTeardownError(REASON_INVALID_PLAN, "plan detail must be text")
        episode_id = plan.get("episode_id")
        if episode_id is not None and not _is_uuid(episode_id):
            raise HarnessTeardownError(REASON_INVALID_PLAN, "episode_id must be a lowercase UUID or null")
        blocked = _coerce_item_collection(plan.get("blocked", ()))
        if status == STATUS_REFUSED and refused is None:
            refused = TeardownRefusal(
                pin_id=None,
                contribution_id=None,
                reason=reason or REASON_INVALID_PLAN,
                detail=detail,
            )
        if status == STATUS_READY and (
            blocked or any(not item.executable for item in items)
        ):
            status = STATUS_BLOCKED
            if not blocked:
                blocked = tuple(item for item in items if not item.executable)
            if reason is None:
                reason = (blocked[0].blocked_reason if blocked else None) or REASON_BLOCKED
        _check_item_order(items)
        return TeardownPlan(
            episode_id=episode_id,
            status=status,
            reason=reason,
            items=items,
            refused=refused,
            blocked=blocked,
            refusals=(refused,) if refused is not None else (),
            detail=detail,
        )
    if isinstance(plan, (str, bytes, bytearray)) or not isinstance(plan, Iterable):
        raise HarnessTeardownError(
            REASON_INVALID_PLAN, "plan is not a TeardownPlan, mapping or item sequence",
        )
    items = _coerce_item_collection(plan)
    _check_item_order(items)
    if any(not item.executable for item in items):
        blocked = tuple(item for item in items if not item.executable)
        return TeardownPlan(
            episode_id=None,
            status=STATUS_BLOCKED,
            reason=blocked[0].blocked_reason or REASON_BLOCKED,
            items=items,
            blocked=blocked,
            detail="one or more items are blocked",
        )
    if not items:
        return TeardownPlan(episode_id=None, status=STATUS_NOOP, reason=None, items=())
    return TeardownPlan(episode_id=None, status=STATUS_READY, reason=None, items=items)


# ---------------------------------------------------------------------------
# Teardown execution
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ItemOutcome:
    completed: bool
    applied: bool = False
    replayed: bool = False
    failed: bool = False
    blocked: bool = False
    reason: str | None = None
    detail: str = ""
    debt_id: str | None = None


def _call_event_append(port: Any, request: bytes) -> tuple[dict[str, Any] | None, str | None, str]:
    try:
        raw_response = port(request)
    except Exception as exc:  # noqa: BLE001 - a port failure stops the run
        return None, REASON_EVENT_APPEND_FAILED, f"{type(exc).__name__}: {exc}"
    response = _parse_event_response(raw_response)
    if response is None:
        return None, REASON_INVALID_EVENT_RESPONSE, "append port returned an invalid response"
    return response, None, ""


def _fail_with_debt(
    item: TeardownItem,
    binding: TeardownEventBinding,
    ports: Mapping[str, Any],
    reason: str,
    detail: str,
) -> _ItemOutcome:
    try:
        raw_debt = ports["record_debt"](item, reason)
    except Exception as exc:  # noqa: BLE001
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=REASON_DEBT_RECORD_FAILED,
            detail=f"{type(exc).__name__}: {exc}",
        )
    debt_id, debt_reason, debt_detail = _debt_id_from_result(raw_debt)
    if debt_id is None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=debt_reason,
            detail=debt_detail,
        )
    try:
        failed_request = _build_event_request(
            item,
            binding,
            "torn_down",
            debt_id=debt_id,
        )
    except HarnessTeardownError as exc:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=exc.reason,
            detail=exc.detail,
            debt_id=debt_id,
        )
    response, event_error, event_detail = _call_event_append(
        ports["event_append"], failed_request,
    )
    if event_error is not None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=event_error,
            detail=f"{detail}; failed-event append failed: {event_detail}".strip("; "),
            debt_id=debt_id,
        )
    assert response is not None
    disposition = response["disposition"]
    if disposition in EVENT_SUCCESS_DISPOSITIONS:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=reason,
            detail=detail,
            debt_id=debt_id,
        )
    return _ItemOutcome(
        completed=False,
        failed=True,
        reason=EVENT_DISPOSITION_REASONS.get(disposition, REASON_INVALID_EVENT_RESPONSE),
        detail=f"{detail}; failed-event disposition={disposition}",
        debt_id=debt_id,
    )


def _execute_item(item: TeardownItem, ports: Mapping[str, Any]) -> _ItemOutcome:
    if not item.executable:
        return _ItemOutcome(
            completed=False,
            blocked=True,
            reason=item.blocked_reason or REASON_BLOCKED,
            detail=item.detail or "teardown item is blocked",
        )
    item_error = _validate_event_item(item)
    if item_error is not None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=REASON_INVALID_PLAN_ITEM,
            detail=item_error,
        )
    binding, binding_error, binding_detail = _normalize_binding(item.event_binding, item)
    if binding is None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=binding_error or REASON_INVALID_EVENT_BINDING,
            detail=binding_detail,
        )
    try:
        prepared_request = _build_event_request(item, binding, "prepared")
    except HarnessTeardownError as exc:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=exc.reason,
            detail=exc.detail,
        )
    response, event_error, event_detail = _call_event_append(
        ports["event_append"], prepared_request,
    )
    if event_error is not None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=event_error,
            detail=event_detail,
        )
    assert response is not None
    disposition = response["disposition"]
    replayed = disposition == "replay"
    if disposition not in EVENT_SUCCESS_DISPOSITIONS:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=EVENT_DISPOSITION_REASONS.get(disposition, REASON_INVALID_EVENT_RESPONSE),
            detail=f"harness.prepared disposition={disposition}",
        )
    try:
        dispatched_request = _build_event_request(item, binding, "dispatched")
    except HarnessTeardownError as exc:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=exc.reason,
            detail=exc.detail,
        )
    response, event_error, event_detail = _call_event_append(
        ports["event_append"], dispatched_request,
    )
    if event_error is not None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=event_error,
            detail=event_detail,
        )
    assert response is not None
    disposition = response["disposition"]
    if disposition == "replay":
        return _ItemOutcome(completed=True, replayed=True)
    if disposition != "committed":
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=EVENT_DISPOSITION_REASONS.get(disposition, REASON_INVALID_EVENT_RESPONSE),
            detail=f"harness.dispatched disposition={disposition}",
        )
    try:
        applied = ports["apply_teardown"](item)
    except Exception as exc:  # noqa: BLE001 - writer failure becomes a debt outcome
        return _fail_with_debt(
            item,
            binding,
            ports,
            REASON_APPLY_FAILED,
            f"{type(exc).__name__}: {exc}",
        )
    if applied is not True:
        return _fail_with_debt(
            item,
            binding,
            ports,
            REASON_POSTCONDITION_FAILED,
            "apply_teardown did not return an explicit True postcondition",
        )
    try:
        torn_down_request = _build_event_request(item, binding, "torn_down")
    except HarnessTeardownError as exc:
        return _ItemOutcome(
            completed=False,
            applied=True,
            failed=True,
            reason=exc.reason,
            detail=exc.detail,
        )
    response, event_error, event_detail = _call_event_append(
        ports["event_append"], torn_down_request,
    )
    if event_error is not None:
        return _ItemOutcome(
            completed=False,
            applied=True,
            failed=True,
            reason=event_error,
            detail=event_detail,
        )
    assert response is not None
    disposition = response["disposition"]
    if disposition == "committed":
        return _ItemOutcome(completed=True, applied=True, replayed=replayed)
    if disposition == "replay":
        return _ItemOutcome(completed=True, applied=True, replayed=True)
    return _ItemOutcome(
        completed=False,
        applied=True,
        failed=True,
        reason=EVENT_DISPOSITION_REASONS.get(disposition, REASON_INVALID_EVENT_RESPONSE),
        detail=f"harness.torn_down disposition={disposition}",
    )


def run_teardown(plan: Any, ports: Any) -> TeardownRunResult:
    """Execute a teardown plan through injected authority ports.

    Items are processed in plan order without skipping.  ``replay`` from the
    event append port skips the apply for that item.  ``conflict``, ``stale``
    and ``refused`` stop the run.  An apply failure records a debt through the
    injected port and appends ``harness.torn_down(result=failed)`` with the
    authoritative ``debt_id``; a missing or invalid debt id is never replaced
    by a generated value.
    """

    resolved = _resolve_ports(ports)
    normalized = _normalize_plan(plan)
    items = normalized.items

    if normalized.status == STATUS_REFUSED:
        return TeardownRunResult(
            status=RUN_STATUS_REFUSED,
            pending=items,
            reason=normalized.reason,
            detail=normalized.detail,
            refused=normalized.refused,
        )
    if normalized.status == STATUS_BLOCKED:
        return TeardownRunResult(
            status=RUN_STATUS_BLOCKED,
            pending=items,
            reason=normalized.reason or REASON_BLOCKED,
            detail=normalized.detail,
            refused=normalized.refused,
        )
    if normalized.status == STATUS_NOOP or not items:
        return TeardownRunResult(
            status=RUN_STATUS_NOOP,
            pending=(),
            reason=None,
            detail="",
            refused=normalized.refused,
        )

    completed: list[TeardownItem] = []
    applied: list[TeardownItem] = []
    replayed: list[TeardownItem] = []
    failed: list[TeardownItem] = []
    debt_ids: list[str] = []
    pending: tuple[TeardownItem, ...] = ()
    stop_status: str | None = None
    stop_reason: str | None = None
    stop_detail = ""

    for index, item in enumerate(items):
        outcome = _execute_item(item, resolved)
        if outcome.completed:
            completed.append(item)
            if outcome.applied:
                applied.append(item)
            if outcome.replayed:
                replayed.append(item)
            continue
        if outcome.applied:
            applied.append(item)
        if outcome.debt_id is not None:
            debt_ids.append(outcome.debt_id)
        pending = tuple(items[index:])
        stop_detail = outcome.detail
        if outcome.blocked:
            stop_status = RUN_STATUS_BLOCKED
            stop_reason = outcome.reason or REASON_BLOCKED
            break
        failed.append(item)
        stop_status = RUN_STATUS_FAILED
        stop_reason = outcome.reason or RUN_STATUS_FAILED
        break
    else:
        stop_status = RUN_STATUS_COMPLETE
        stop_reason = None
        stop_detail = ""
        pending = ()

    return TeardownRunResult(
        status=stop_status or RUN_STATUS_COMPLETE,
        completed=tuple(completed),
        applied=tuple(applied),
        replayed=tuple(replayed),
        failed=tuple(failed),
        pending=pending,
        debt_ids=tuple(debt_ids),
        reason=stop_reason,
        detail=stop_detail,
        refused=normalized.refused,
    )


# ---------------------------------------------------------------------------
# Barrier readiness
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ReadinessEpisode:
    episode_id: str | None
    closed: bool


def _validate_readiness_episode(raw: Any) -> tuple[_ReadinessEpisode | None, str | None]:
    if not _is_record(raw):
        return None, REASON_INVALID_EPISODE
    episode_id = _field(raw, ("episode_id",), default=None)
    if episode_id is not None and not _is_uuid(episode_id):
        return None, REASON_INVALID_EPISODE
    state = _field(raw, ("state", "episode_state"), default=None)
    if state is not None:
        if type(state) is not str:
            return None, REASON_INVALID_EPISODE
        closed = state == "closed"
    else:
        closed_value = _field(raw, ("closed",), default=_MISSING)
        is_closed_value = _field(raw, ("is_closed",), default=_MISSING)
        closed_at = _field(raw, ("closed_at",), default=_MISSING)
        if (
            closed_value is _MISSING
            and is_closed_value is _MISSING
            and closed_at is _MISSING
        ):
            return None, REASON_INVALID_EPISODE
        for value in (closed_value, is_closed_value):
            if value is not _MISSING and value is not None and type(value) is not bool:
                return None, REASON_INVALID_EPISODE
        closed = (
            closed_value is True
            or is_closed_value is True
            or (closed_at is not _MISSING and closed_at is not None)
        )
    return _ReadinessEpisode(episode_id=episode_id, closed=closed), None


@dataclass(frozen=True)
class _Debt:
    debt_id: str | None
    state: str


def _normalize_debts(raw: Any) -> tuple[list[_Debt] | None, str | None]:
    if raw is None:
        return None, REASON_DEBTS_REQUIRED
    if isinstance(raw, Mapping):
        if "state" in raw or "debt_state" in raw or "debt_id" in raw or "id" in raw:
            entries: list[tuple[Any, Any]] = [(None, raw)]
        else:
            entries = list(raw.items())
    elif isinstance(raw, (str, bytes, bytearray)):
        return None, REASON_INVALID_DEBTS
    elif _is_record(raw):
        entries = [(None, raw)]
    else:
        try:
            entries = [(None, item) for item in raw]
        except TypeError:
            return None, REASON_INVALID_DEBTS
    debts: list[_Debt] = []
    for mapping_key, entry in entries:
        if type(entry) is str and _is_uuid(mapping_key) and entry in DEBT_STATES:
            debts.append(_Debt(debt_id=mapping_key, state=entry))
            continue
        if not _is_record(entry):
            return None, REASON_INVALID_DEBT
        state = _field(entry, ("state", "debt_state"), default=None)
        if type(state) is not str or state not in DEBT_STATES:
            return None, REASON_INVALID_DEBT
        debt_id = _field(entry, ("debt_id", "id"), default=None)
        if debt_id is None and _is_uuid(mapping_key):
            debt_id = mapping_key
        if debt_id is not None and not _is_uuid(debt_id):
            return None, REASON_INVALID_DEBT
        kind = _field(entry, ("kind",), default=None)
        if kind is not None and type(kind) is not str:
            return None, REASON_INVALID_DEBT
        debts.append(_Debt(debt_id=debt_id, state=state))
    return debts, None


def _cleanup_state_from_text(value: Any) -> str | None:
    if type(value) is not str:
        return None
    text = value.strip().lower()
    if not text:
        return None
    if text in CLEANUP_CLEAN_TEXT:
        return CLEANUP_STATE_CLEAN
    if text in CLEANUP_PENDING_TEXT:
        return CLEANUP_STATE_PENDING
    if text in CLEANUP_UNKNOWN_TEXT:
        return CLEANUP_STATE_UNKNOWN
    return None


def _combine_cleanup_states(states: list[str]) -> str | None:
    if not states:
        return None
    if any(state == CLEANUP_STATE_UNKNOWN for state in states):
        return CLEANUP_STATE_UNKNOWN
    if any(state == CLEANUP_STATE_PENDING for state in states):
        return CLEANUP_STATE_PENDING
    return CLEANUP_STATE_CLEAN


def _cleanup_item_state(item: Any) -> str | None:
    if type(item) is str:
        return _cleanup_state_from_text(item)
    if _is_record(item):
        return _cleanup_mapping_state(item)
    return None


def _cleanup_mapping_state(record: Any) -> str | None:
    states: list[str] = []
    for name in ("state", "status", "cleanup_state"):
        value = _field(record, (name,), default=_MISSING)
        if value is _MISSING or value is None:
            continue
        parsed = _cleanup_state_from_text(value)
        if parsed is None:
            return None
        states.append(parsed)
    for name in ("unknown",):
        value = _field(record, (name,), default=_MISSING)
        if value is _MISSING or value is None:
            continue
        if type(value) is not bool:
            return None
        states.append(CLEANUP_STATE_UNKNOWN if value else CLEANUP_STATE_CLEAN)
    for name in ("pending", "in_progress", "inprogress", "active", "queued", "waiting"):
        value = _field(record, (name,), default=_MISSING)
        if value is _MISSING or value is None:
            continue
        if type(value) is bool:
            states.append(CLEANUP_STATE_PENDING if value else CLEANUP_STATE_CLEAN)
        elif type(value) is int and value >= 0:
            states.append(CLEANUP_STATE_PENDING if value > 0 else CLEANUP_STATE_CLEAN)
        else:
            return None
    for name in ("complete", "completed", "clean", "done", "resolved", "ok", "ready", "idle"):
        value = _field(record, (name,), default=_MISSING)
        if value is _MISSING or value is None:
            continue
        if type(value) is not bool:
            return None
        states.append(CLEANUP_STATE_CLEAN if value else CLEANUP_STATE_PENDING)
    remaining = _field(record, ("remaining",), default=_MISSING)
    if remaining is not _MISSING and remaining is not None:
        if type(remaining) is not int or remaining < 0:
            return None
        states.append(CLEANUP_STATE_PENDING if remaining > 0 else CLEANUP_STATE_CLEAN)
    items = _field(record, ("items", "entries"), default=_MISSING)
    if items is not _MISSING and items is not None:
        if not isinstance(items, (list, tuple)):
            return None
        if not items:
            states.append(CLEANUP_STATE_CLEAN)
        for item in items:
            parsed = _cleanup_item_state(item)
            if parsed is None:
                return None
            states.append(parsed)
    return _combine_cleanup_states(states)


def _normalize_cleanup(raw: Any) -> tuple[str | None, str | None]:
    if raw is None:
        return None, REASON_CLEANUP_REQUIRED
    if type(raw) is str:
        parsed = _cleanup_state_from_text(raw)
        if parsed is None:
            return None, REASON_INVALID_CLEANUP
        return parsed, None
    if type(raw) is bool:
        return None, REASON_INVALID_CLEANUP
    if isinstance(raw, (list, tuple)):
        if not raw:
            return CLEANUP_STATE_CLEAN, None
        states: list[str] = []
        for item in raw:
            parsed = _cleanup_item_state(item)
            if parsed is None:
                return None, REASON_INVALID_CLEANUP
            states.append(parsed)
        return _combine_cleanup_states(states), None
    if _is_record(raw):
        parsed = _cleanup_mapping_state(raw)
        if parsed is None:
            return None, REASON_INVALID_CLEANUP
        return parsed, None
    return None, REASON_INVALID_CLEANUP


def _normalize_successor(raw: Any) -> tuple[bool, bool, str | None]:
    if raw is None or raw is False:
        return False, False, None
    if raw is True:
        return True, True, None
    if type(raw) is str:
        text = raw.strip().lower()
        if not text:
            return True, False, None
        return True, text in ("ready", "ready_for_successor"), None
    if _is_record(raw):
        requested = _field(raw, ("requested", "request"), default=_MISSING)
        if requested is not _MISSING and requested is not None:
            if type(requested) is not bool:
                return True, False, REASON_INVALID_SUCCESSOR
            if requested is False:
                return False, False, None
        ready_value = _field(raw, ("ready",), default=_MISSING)
        if ready_value is not _MISSING and ready_value is not None:
            if type(ready_value) is not bool:
                return True, False, REASON_INVALID_SUCCESSOR
            return True, ready_value, None
        state = _field(raw, ("state", "status"), default=None)
        if state is not None and type(state) is not str:
            return True, False, REASON_INVALID_SUCCESSOR
        stage = _field(raw, ("stage",), default=None)
        if stage is not None and type(stage) is not str:
            return True, False, REASON_INVALID_SUCCESSOR
        if type(state) is str:
            return True, state.strip().lower() in ("ready", "ready_for_successor"), None
        if type(stage) is str:
            return True, stage.strip().lower() == "ready_for_successor", None
        return True, False, None
    return True, False, REASON_INVALID_SUCCESSOR


def _readiness_refused(
    reason: str,
    detail: str = "",
    *,
    episode_id: str | None = None,
) -> ReadinessResult:
    return ReadinessResult(
        status=STATUS_REFUSED,
        reason=reason,
        detail=detail,
        episode_id=episode_id,
    )


def evaluate_readiness(
    episode: Any,
    debts: Any,
    cleanup: Any,
    successor: Any = None,
) -> ReadinessResult:
    """Evaluate pure dispose/successor readiness from caller-supplied facts.

    ``debts`` is mandatory: a missing debt list is refused rather than being
    treated as an empty list.  Blocking debt states are ``open``,
    ``reconciling`` and ``accepted_unknown``; the last one never becomes a
    success and still blocks both dispose and successor.  Pending or unknown
    cleanup blocks readiness.  A non-closed episode blocks readiness.  When a
    successor is requested but its own readiness is not proven, the result is
    ``blocked/successor_not_ready``.  No database access is performed.
    """

    episode_record, episode_error = _validate_readiness_episode(episode)
    if episode_record is None:
        return _readiness_refused(episode_error or REASON_INVALID_EPISODE)
    episode_id = episode_record.episode_id

    debt_list, debt_error = _normalize_debts(debts)
    if debt_list is None:
        return _readiness_refused(
            debt_error or REASON_INVALID_DEBTS,
            "debts list is required; a missing list is never treated as no debt",
            episode_id=episode_id,
        )
    cleanup_state, cleanup_error = _normalize_cleanup(cleanup)
    if cleanup_state is None:
        return _readiness_refused(
            cleanup_error or REASON_INVALID_CLEANUP,
            "cleanup state is required and must be clean, pending or unknown",
            episode_id=episode_id,
        )
    successor_requested, successor_proven, successor_error = _normalize_successor(successor)
    if successor_error is not None:
        return _readiness_refused(
            successor_error,
            "successor record is invalid",
            episode_id=episode_id,
        )

    blocking = [debt for debt in debt_list if debt.state in BLOCKING_DEBT_STATES]
    blocking_ids = tuple(sorted({
        debt.debt_id for debt in blocking if debt.debt_id is not None
    }))
    accepted_unknown_ids = tuple(sorted({
        debt.debt_id for debt in blocking
        if debt.state == "accepted_unknown" and debt.debt_id is not None
    }))
    debt_blocked = bool(blocking)
    cleanup_ok = cleanup_state == CLEANUP_STATE_CLEAN
    episode_closed = episode_record.closed
    dispose_ready = episode_closed and not debt_blocked

    if debt_blocked:
        status = STATUS_BLOCKED
        reason: str | None = REASON_DEBT_OPEN
        if accepted_unknown_ids and len(accepted_unknown_ids) == len(blocking):
            detail = "accepted_unknown debt blocks dispose and successor"
        else:
            detail = f"{len(blocking)} blocking debt(s)"
    elif not cleanup_ok:
        status = STATUS_BLOCKED
        reason = REASON_CLEANUP_PENDING
        detail = f"cleanup state is {cleanup_state}"
    elif not episode_closed:
        status = STATUS_BLOCKED
        reason = REASON_EPISODE_NOT_CLOSED
        detail = "episode is not closed"
    elif successor_requested and not successor_proven:
        status = STATUS_BLOCKED
        reason = REASON_SUCCESSOR_NOT_READY
        detail = "successor requested but successor readiness is not proven"
    else:
        status = STATUS_READY
        reason = None
        detail = ""

    return ReadinessResult(
        status=status,
        reason=reason,
        detail=detail,
        episode_id=episode_id,
        episode_closed=episode_closed,
        dispose_ready=dispose_ready,
        successor_ready=status == STATUS_READY,
        successor_requested=successor_requested,
        blocking_debt_ids=blocking_ids,
        accepted_unknown_debt_ids=accepted_unknown_ids,
        blocking_debt_count=len(blocking),
        cleanup_state=cleanup_state,
    )


__all__ = [
    "STATUS_READY", "STATUS_BLOCKED", "STATUS_REFUSED", "STATUS_NOOP",
    "PLAN_STATUSES", "ITEM_STATUSES",
    "RUN_STATUS_COMPLETE", "RUN_STATUS_NOOP", "RUN_STATUS_FAILED",
    "RUN_STATUS_BLOCKED", "RUN_STATUS_REFUSED", "RUN_STATUSES",
    "EVENT_PREPARED", "EVENT_DISPATCHED", "EVENT_TORN_DOWN",
    "EVENT_APPEND_OPERATION", "EVENT_APPEND_DISPOSITIONS",
    "EVENT_SUCCESS_DISPOSITIONS", "EVENT_FAILED_REASON_CODE",
    "DEFAULT_PREPARED_ENTITY_SEQ", "DEFAULT_DISPATCHED_ENTITY_SEQ",
    "DEFAULT_TORN_DOWN_ENTITY_SEQ", "MAX_EVENT_PAYLOAD_BYTES",
    "MAX_REQUEST_BYTES", "PROFILE_S1_WASM", "PROFILE_S3_PROCESS",
    "S1_ABI_VERSION", "S3_ABI_VERSION", "PROFILE_ABI_VERSIONS",
    "SUPPORTED_PROFILES", "EXECUTION_LANES", "DEBT_STATES",
    "BLOCKING_DEBT_STATES", "DEBT_KINDS", "CLEANUP_STATE_CLEAN",
    "CLEANUP_STATE_PENDING", "CLEANUP_STATE_UNKNOWN", "CLEANUP_STATES",
    "HarnessTeardownError", "TeardownEventBinding", "TeardownItem",
    "TeardownRefusal", "TeardownPlan", "TeardownRunResult",
    "ReadinessResult", "DebtPort", "plan_teardown", "run_teardown",
    "evaluate_readiness",
]
