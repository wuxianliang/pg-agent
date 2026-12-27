"""V29 G5H H3-02: closed-op inverse coordinator.

This module is the pure-Python coordinator for the first closed-op inverse
surface described by HC section 11.1.  It deliberately owns **no authority**:

* :func:`plan_inverse` reads caller-supplied episode, contribution and pin
  snapshots and returns an ordered plan (``contribution.seq DESC``).  It never
  reads or writes PostgreSQL.
* :func:`run_inverse` drives an ordered plan through three injected ports:
  ``event_append(request_bytes)`` (migration 18's
  ``v29_cordis.harness_event_append(bytea)`` semantics), ``apply_inverse(item)``
  (the Cordis-authorized writer) and ``record_debt(item, reason)``.  It never
  writes SQL and never treats an unverified apply as success.
* :func:`verify_postcondition` is a pure postcondition-description check.  It
  does not query the database.

Only the closed ops are admitted:

===========================  ===================  =====================================
contribution kind            inverse              required descriptor
===========================  ===================  =====================================
``service`` / ``listener``   ``delete_row``       any object (no inverse extra fields)
``child``                    ``dispose_child``    exactly ``{"child_fiber_id": uuid}``
===========================  ===================  =====================================

A live pin that still points at a contribution blocks that contribution.  The
plan keeps items ordered by ``seq DESC``; ``run_inverse`` stops at the first
blocked or refused position and never skips ahead.  An exact event replay
(``disposition == "replay"``) from the append port means the operation was
already recorded: the coordinator neither applies it again nor writes a second
event.  ``conflict`` / ``stale`` / ``refused`` stop the run and are reported in
the result.

Teardown (H3-03), debt writers, attempt preparation, snapshot CAS, SQL and
migrations are intentionally out of scope.  The module imports only the
repository canonical-JSON helpers and the standard library.
"""
from __future__ import annotations

import dataclasses
import json
import re
import uuid
from dataclasses import dataclass
from collections.abc import Iterable
from typing import Any, Mapping, NamedTuple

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

RUN_STATUS_COMPLETE = "complete"
RUN_STATUS_NOOP = "noop"
RUN_STATUS_BLOCKED = "blocked"
RUN_STATUS_REFUSED = "refused"
RUN_STATUS_FAILED = "failed"
RUN_STATUSES = frozenset({
    RUN_STATUS_COMPLETE,
    RUN_STATUS_NOOP,
    RUN_STATUS_BLOCKED,
    RUN_STATUS_REFUSED,
    RUN_STATUS_FAILED,
})

OP_DELETE_ROW = "delete_row"
OP_DISPOSE_CHILD = "dispose_child"
SUPPORTED_OPS = frozenset({OP_DELETE_ROW, OP_DISPOSE_CHILD})
KIND_OPS = {
    "service": OP_DELETE_ROW,
    "listener": OP_DELETE_ROW,
    "child": OP_DISPOSE_CHILD,
}
SUPPORTED_KINDS = frozenset(KIND_OPS)
CHILD_DESCRIPTOR_KEYS = frozenset({"child_fiber_id"})

EVENT_INVERSE_STARTED = "harness.inverse_started"
EVENT_INVERSE_DONE = "harness.inverse_done"
EVENT_APPEND_OPERATION = "append"
EVENT_APPEND_DISPOSITIONS = frozenset({
    "committed", "replay", "conflict", "stale", "refused",
})
EVENT_SUCCESS_DISPOSITIONS = frozenset({"committed", "replay"})
EVENT_FAILED_REASON_CODE = "inverse_failed"
DEFAULT_START_EXPECTED_ENTITY_SEQ = 2
DEFAULT_DONE_EXPECTED_ENTITY_SEQ = 3
MAX_EVENT_PAYLOAD_BYTES = 65_536
MAX_REQUEST_BYTES = 1_048_576
UINT53_MAX = 9_007_199_254_740_991
EPISODE_EPOCH_MAX = 2_147_483_647
CONTRIBUTION_SEQ_MAX = 2_147_483_647

# Planning refusal / stop reasons.
REASON_EPISODE_NOT_CLOSING = "episode_not_closing"
REASON_INVALID_EPISODE = "invalid_episode"
REASON_INVALID_CONTRIBUTIONS = "invalid_contributions"
REASON_INVALID_CONTRIBUTION = "invalid_contribution"
REASON_UNSUPPORTED_INVERSE = "unsupported_inverse"
REASON_FIBER_MISMATCH = "fiber_mismatch"
REASON_EPISODE_MISMATCH = "episode_mismatch"
REASON_EPOCH_MISMATCH = "epoch_mismatch"
REASON_DESCRIPTOR_DIGEST_MISMATCH = "descriptor_digest_mismatch"
REASON_INVERSE_DIGEST_MISMATCH = "inverse_digest_mismatch"
REASON_CONTRACT_DIGEST_MISMATCH = "contract_digest_mismatch"
REASON_DUPLICATE_SEQ = "duplicate_seq"
REASON_DUPLICATE_CONTRIBUTION = "duplicate_contribution"
REASON_INVALID_PIN = "invalid_pin"
REASON_BLOCKED_BY_PIN = "blocked_by_pin"
REASON_INVALID_EVENT_BINDING = "invalid_event_binding"
REASON_MISSING_EVENT_BINDING = "missing_event_binding"
REASON_MISSING_ORIGIN_EFFECT = "missing_origin_effect_id"
REASON_INVALID_PLAN = "invalid_plan"
REASON_INVALID_PLAN_ITEM = "invalid_plan_item"
REASON_INVALID_PORT = "invalid_port"
REASON_INVALID_EVENT_REQUEST = "invalid_event_request"
REASON_INVALID_EVENT_RESPONSE = "invalid_event_response"
REASON_INVALID_EPISODE_EPOCH = "invalid_episode_epoch"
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

# verify_postcondition reasons (None means the postcondition holds).
POSTCONDITION_INVALID_ITEM = "invalid_item"
POSTCONDITION_UNSUPPORTED_OP = "unsupported_op"
POSTCONDITION_KIND_OP_MISMATCH = "kind_op_mismatch"
POSTCONDITION_INVALID_SNAPSHOT = "invalid_snapshot"
POSTCONDITION_CONTRIBUTION_IDENTITY_MISMATCH = "contribution_identity_mismatch"
POSTCONDITION_FIBER_IDENTITY_MISMATCH = "fiber_identity_mismatch"
POSTCONDITION_EPISODE_IDENTITY_MISMATCH = "episode_identity_mismatch"
POSTCONDITION_LIVE_PINS_UNKNOWN = "live_pins_unknown"
POSTCONDITION_LIVE_PIN_PRESENT = "live_pin_present"
POSTCONDITION_STATE_MISSING = "state_missing"
POSTCONDITION_NOT_RELEASED = "contribution_not_released"
POSTCONDITION_CHILD_TOMBSTONE_MISSING = "child_tombstone_missing"
POSTCONDITION_CHILD_IDENTITY_MISSING = "child_identity_missing"
POSTCONDITION_CHILD_IDENTITY_MISMATCH = "child_identity_mismatch"

_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_MISSING = object()
_NO_DEFAULT = object()


class HarnessInverseError(ValueError):
    """Programmer/configuration error with a stable machine-readable reason."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}: {detail}")


# ---------------------------------------------------------------------------
# Public value types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InverseEventBinding:
    """Frozen event identity for one inverse attempt.

    The coordinator does not create or prepare attempts.  A caller that already
    holds the authoritative inverse-attempt binding supplies it here.  The
    fields mirror the common fields of migration 18's Harness event payload.
    """

    harness_attempt_id: str
    effect_id: str
    attempt: int
    fence: int
    binding_digest: str
    request_digest: str
    input_digest: str
    origin_effect_id: str | None = None
    run_id: str | None = None
    driving_generation: int | None = None
    build_id: str | None = None
    external_execution_id: str | None = None
    external_obligation_id: str | None = None
    pin_id: str | None = None
    step_execution_id: str | None = None
    receipt_digest: str | None = None
    response_digest: str | None = None
    start_expected_entity_seq: int = DEFAULT_START_EXPECTED_ENTITY_SEQ
    done_expected_entity_seq: int = DEFAULT_DONE_EXPECTED_ENTITY_SEQ


@dataclass(frozen=True)
class InverseItem:
    """One validated closed-op inverse plan item."""

    seq: int
    contribution_id: str
    kind: str
    op: str
    inverse_digest: str
    fiber_id: str
    episode_id: str
    episode_epoch: int
    descriptor_digest: str | None = None
    contract_digest: str | None = None
    origin_effect_id: str | None = None
    child_fiber_id: str | None = None
    event_binding: InverseEventBinding | None = None
    status: str = STATUS_READY
    blocked_by_pin: tuple[str, ...] = ()

    @property
    def contribution_seq(self) -> int:
        return self.seq

    @property
    def executable(self) -> bool:
        return self.status == STATUS_READY and not self.blocked_by_pin

    @property
    def blocked(self) -> bool:
        return bool(self.blocked_by_pin) or self.status == STATUS_BLOCKED


@dataclass(frozen=True)
class InverseRefusal:
    """The first refused contribution (or an episode/pin-level refusal)."""

    seq: int | None
    contribution_id: str | None
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class InversePlan:
    """Ordered inverse plan, always in strict ``seq DESC`` order."""

    episode_id: str | None
    status: str
    reason: str | None
    items: tuple[InverseItem, ...] = ()
    refused: InverseRefusal | None = None
    blocked_item: InverseItem | None = None
    blocked_by_pin: tuple[str, ...] = ()
    detail: str = ""

    @property
    def ready(self) -> bool:
        return self.status == STATUS_READY

    @property
    def executable_items(self) -> tuple[InverseItem, ...]:
        refused_seq = self.refused.seq if self.refused is not None else None
        executable: list[InverseItem] = []
        for item in self.items:
            if refused_seq is not None and type(item.seq) is int and item.seq <= refused_seq:
                break
            if not item.executable:
                break
            executable.append(item)
        return tuple(executable)


@dataclass(frozen=True)
class InverseRunResult:
    """Outcome of one ``run_inverse`` pass."""

    status: str
    completed: tuple[InverseItem, ...] = ()
    applied: tuple[InverseItem, ...] = ()
    replayed: tuple[InverseItem, ...] = ()
    failed: tuple[InverseItem, ...] = ()
    pending: tuple[InverseItem, ...] = ()
    debt_ids: tuple[str, ...] = ()
    reason: str | None = None
    detail: str = ""
    blocked_by_pin: tuple[str, ...] = ()
    refused: InverseRefusal | None = None

    @property
    def ok(self) -> bool:
        return self.status in (RUN_STATUS_COMPLETE, RUN_STATUS_NOOP)

    @property
    def unfinished(self) -> tuple[InverseItem, ...]:
        return self.pending


class PostconditionResult(NamedTuple):
    """Boolean postcondition result plus a stable reason."""

    ok: bool
    reason: str | None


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


def _safe_uuid_field(value: Any, names: Iterable[str]) -> str | None:
    candidate = _field(value, names, default=None)
    return candidate if _is_uuid(candidate) else None


# ---------------------------------------------------------------------------
# Event binding normalization
# ---------------------------------------------------------------------------


def _binding_from_raw(raw: Any, default_origin: str | None) -> InverseEventBinding | None:
    if isinstance(raw, InverseEventBinding):
        return raw
    if not _is_record(raw):
        return None
    try:
        origin_effect_id = _field(raw, ("origin_effect_id",), default=None)
        return InverseEventBinding(
            harness_attempt_id=_field(raw, ("harness_attempt_id",), default=None),
            effect_id=_field(raw, ("effect_id",), default=None),
            attempt=_field(raw, ("attempt",), default=None),
            fence=_field(raw, ("fence",), default=None),
            binding_digest=_field(raw, ("binding_digest",), default=None),
            request_digest=_field(raw, ("request_digest",), default=None),
            input_digest=_field(raw, ("input_digest",), default=None),
            origin_effect_id=origin_effect_id if origin_effect_id is not None else default_origin,
            run_id=_field(raw, ("run_id",), default=None),
            driving_generation=_field(
                raw, ("driving_generation", "generation"), default=None,
            ),
            build_id=_field(raw, ("build_id",), default=None),
            external_execution_id=_field(raw, ("external_execution_id",), default=None),
            external_obligation_id=_field(raw, ("external_obligation_id",), default=None),
            pin_id=_field(raw, ("pin_id",), default=None),
            step_execution_id=_field(raw, ("step_execution_id",), default=None),
            receipt_digest=_field(raw, ("receipt_digest",), default=None),
            response_digest=_field(raw, ("response_digest",), default=None),
            start_expected_entity_seq=_field(
                raw, ("start_expected_entity_seq",), default=DEFAULT_START_EXPECTED_ENTITY_SEQ,
            ),
            done_expected_entity_seq=_field(
                raw, ("done_expected_entity_seq",), default=DEFAULT_DONE_EXPECTED_ENTITY_SEQ,
            ),
        )
    except KeyError:
        return None


def _binding_error(binding: InverseEventBinding) -> str | None:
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
    if binding.origin_effect_id is not None and not _is_uuid(binding.origin_effect_id):
        return "origin_effect_id must be a lowercase UUID"
    if (binding.run_id is None) != (binding.driving_generation is None):
        return "run_id and driving_generation must appear together"
    if binding.run_id is not None:
        if not _is_uuid(binding.run_id):
            return "run_id must be a lowercase UUID"
        if not _is_int(binding.driving_generation, 0):
            return "driving_generation must be a nonnegative Uint53"
    has_build = binding.build_id is not None
    has_external = (
        binding.external_execution_id is not None
        or binding.external_obligation_id is not None
    )
    if has_build == has_external:
        return "exactly one of build_id or external execution identity is required"
    if has_build:
        if not _is_uuid(binding.build_id):
            return "build_id must be a lowercase UUID"
    else:
        if not _is_nonempty_text(binding.external_execution_id):
            return "external_execution_id must be nonempty text"
        if not _is_uuid(binding.external_obligation_id):
            return "external_obligation_id must be a lowercase UUID"
    if binding.pin_id is not None and not _is_uuid(binding.pin_id):
        return "pin_id must be a lowercase UUID"
    if binding.step_execution_id is not None and not _is_uuid(binding.step_execution_id):
        return "step_execution_id must be a lowercase UUID"
    if binding.receipt_digest is not None and not _is_digest(binding.receipt_digest):
        return "receipt_digest must be a lowercase sha256 digest"
    if binding.response_digest is not None and not _is_digest(binding.response_digest):
        return "response_digest must be a lowercase sha256 digest"
    if not _is_int(binding.start_expected_entity_seq, 0):
        return "start_expected_entity_seq must be a nonnegative Uint53"
    if not _is_int(binding.done_expected_entity_seq, 0):
        return "done_expected_entity_seq must be a nonnegative Uint53"
    if binding.done_expected_entity_seq != binding.start_expected_entity_seq + 1:
        return "done_expected_entity_seq must immediately follow start_expected_entity_seq"
    return None


def _normalize_event_binding(
    raw: Any,
    default_origin: str | None = None,
) -> tuple[InverseEventBinding | None, str | None]:
    binding = _binding_from_raw(raw, default_origin)
    if binding is None:
        return None, "event binding is not a record"
    if binding.origin_effect_id is None and default_origin is not None:
        binding = dataclasses.replace(binding, origin_effect_id=default_origin)
    if binding.start_expected_entity_seq is None:
        binding = dataclasses.replace(
            binding, start_expected_entity_seq=DEFAULT_START_EXPECTED_ENTITY_SEQ,
        )
    if binding.done_expected_entity_seq is None:
        binding = dataclasses.replace(
            binding, done_expected_entity_seq=DEFAULT_DONE_EXPECTED_ENTITY_SEQ,
        )
    error = _binding_error(binding)
    if error is not None:
        return None, error
    if (
        default_origin is not None
        and binding.origin_effect_id is not None
        and binding.origin_effect_id != default_origin
    ):
        return None, "origin_effect_id disagrees with the contribution"
    return binding, None


# ---------------------------------------------------------------------------
# Episode / contribution / pin normalization
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _Episode:
    episode_id: str
    fiber_id: str
    epoch: int


def _validate_episode(raw: Any) -> tuple[_Episode | None, str | None, str]:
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
    if state is not None and type(state) is not str:
        return None, REASON_INVALID_EPISODE, "episode state must be text"
    declared_closing = any(
        _field(raw, (name,), default=False) is True
        for name in ("closing", "declared_closing", "is_closing")
    )
    if state == "closed":
        return None, REASON_EPISODE_NOT_CLOSING, "episode is closed"
    if state != "closing" and not declared_closing:
        return None, REASON_EPISODE_NOT_CLOSING, "episode is not closing"
    return _Episode(episode_id=episode_id, fiber_id=fiber_id, epoch=epoch), None, ""


def _refusal(
    seq: int | None,
    contribution_id: str | None,
    reason: str,
    detail: str = "",
) -> InverseRefusal:
    return InverseRefusal(
        seq=seq,
        contribution_id=contribution_id,
        reason=reason,
        detail=detail,
    )


def _normalize_live_pins(
    raw: Any,
) -> tuple[dict[str, tuple[str, ...]] | None, InverseRefusal | None]:
    if raw is None:
        return {}, None
    if isinstance(raw, Mapping):
        if "contribution_id" in raw:
            records: list[Any] = [raw]
        else:
            records = list(raw.values())
    elif _is_record(raw):
        records = [raw]
    elif type(raw) is str:
        records = [raw]
    elif isinstance(raw, (bytes, bytearray)):
        return None, _refusal(None, None, REASON_INVALID_PIN, "live_pins must be a collection")
    else:
        try:
            records = list(raw)
        except TypeError:
            return None, _refusal(None, None, REASON_INVALID_PIN, "live_pins must be a collection")
    by_contribution: dict[str, list[str]] = {}
    for index, pin in enumerate(records):
        if type(pin) is str:
            contribution_id = pin
            released_at = None
            pin_id = pin
        elif _is_record(pin):
            contribution_id = _field(pin, ("contribution_id",), default=None)
            released_at = _field(pin, ("released_at",), default=None)
            pin_id = _field(pin, ("pin_id", "id"), default=None)
            if pin_id is None:
                pin_id = contribution_id
            if not _is_nonempty_text(pin_id):
                return None, _refusal(
                    None, None, REASON_INVALID_PIN, f"pin[{index}] pin_id must be nonempty text",
                )
        else:
            return None, _refusal(
                None, None, REASON_INVALID_PIN, f"pin[{index}] is not a record",
            )
        if not _is_uuid(contribution_id):
            return None, _refusal(
                None, None, REASON_INVALID_PIN,
                f"pin[{index}] contribution_id must be a lowercase UUID",
            )
        if released_at is not None:
            continue
        bucket = by_contribution.setdefault(contribution_id, [])
        if pin_id not in bucket:
            bucket.append(pin_id)
    return {key: tuple(value) for key, value in by_contribution.items()}, None


def _normalize_contribution_records(
    raw: Any,
) -> tuple[list[Any] | None, str]:
    if raw is None:
        return None, "contributions is None"
    if isinstance(raw, Mapping):
        if "contribution_id" in raw or "seq" in raw:
            return [raw], ""
        return list(raw.values()), ""
    if isinstance(raw, (str, bytes, bytearray)):
        return None, "contributions must be a collection"
    if _is_record(raw):
        return [raw], ""
    try:
        return list(raw), ""
    except TypeError:
        return None, "contributions must be a collection"


def _validate_contribution(
    episode: _Episode,
    raw: Any,
    pin_ids: tuple[str, ...],
) -> tuple[InverseItem | None, InverseRefusal | None]:
    seq = _field(raw, ("seq",), default=None)
    if not _is_int(seq, 0, CONTRIBUTION_SEQ_MAX):
        return None, _refusal(None, None, REASON_INVALID_CONTRIBUTION, "seq must be a nonnegative int32")
    seq = int(seq)
    contribution_id = _field(raw, ("contribution_id", "id"), default=None)
    if not _is_uuid(contribution_id):
        return None, _refusal(seq, None, REASON_INVALID_CONTRIBUTION, "contribution_id must be a lowercase UUID")
    fiber_id = _field(raw, ("fiber_id",), default=None)
    if not _is_uuid(fiber_id):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "fiber_id must be a lowercase UUID")
    episode_id = _field(raw, ("episode_id",), default=None)
    if not _is_uuid(episode_id):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "episode_id must be a lowercase UUID")
    epoch = _field(raw, ("epoch", "episode_epoch"), default=None)
    if not _is_int(epoch, 0, EPISODE_EPOCH_MAX):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "epoch must be a nonnegative int32")
    if fiber_id != episode.fiber_id:
        return None, _refusal(seq, contribution_id, REASON_FIBER_MISMATCH, "contribution fiber_id differs from episode")
    if episode_id != episode.episode_id:
        return None, _refusal(seq, contribution_id, REASON_EPISODE_MISMATCH, "contribution episode_id differs from episode")
    if epoch != episode.epoch:
        return None, _refusal(seq, contribution_id, REASON_EPOCH_MISMATCH, "contribution epoch differs from episode")

    kind = _field(raw, ("kind",), default=None)
    if kind not in SUPPORTED_KINDS:
        return None, _refusal(seq, contribution_id, REASON_UNSUPPORTED_INVERSE, f"kind {kind!r} is outside the closed set")
    expected_op = KIND_OPS[kind]
    inverse = _field(raw, ("inverse",), default=None)
    if not isinstance(inverse, Mapping):
        return None, _refusal(seq, contribution_id, REASON_UNSUPPORTED_INVERSE, "inverse is missing or not an object")
    if set(inverse.keys()) != {"op"} or inverse.get("op") != expected_op:
        return None, _refusal(
            seq, contribution_id, REASON_UNSUPPORTED_INVERSE,
            f"inverse must be exactly {{'op': {expected_op!r}}} for {kind}",
        )
    descriptor = _field(raw, ("descriptor",), default=None)
    if not isinstance(descriptor, Mapping):
        return None, _refusal(seq, contribution_id, REASON_UNSUPPORTED_INVERSE, "descriptor is missing or not an object")
    child_fiber_id: str | None = None
    if kind == "child":
        if set(descriptor.keys()) != CHILD_DESCRIPTOR_KEYS:
            return None, _refusal(
                seq, contribution_id, REASON_UNSUPPORTED_INVERSE,
                "child descriptor must be exactly {child_fiber_id}",
            )
        child_fiber_id = descriptor.get("child_fiber_id")
        if not _is_uuid(child_fiber_id):
            return None, _refusal(
                seq, contribution_id, REASON_UNSUPPORTED_INVERSE,
                "child_fiber_id must be a lowercase UUID",
            )

    descriptor_digest = _field(raw, ("descriptor_digest",), default=None)
    if not _is_digest(descriptor_digest):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "descriptor_digest must be a lowercase sha256 digest")
    computed_descriptor_digest = _digest_or_none(dict(descriptor))
    if computed_descriptor_digest is None:
        return None, _refusal(seq, contribution_id, REASON_UNSUPPORTED_INVERSE, "descriptor is not canonical JSON")
    if descriptor_digest != computed_descriptor_digest:
        return None, _refusal(seq, contribution_id, REASON_DESCRIPTOR_DIGEST_MISMATCH, "descriptor_digest does not match descriptor")

    inverse_digest = _field(raw, ("inverse_digest",), default=None)
    if not _is_digest(inverse_digest):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "inverse_digest must be a lowercase sha256 digest")
    computed_inverse_digest = _digest_or_none(dict(inverse))
    if computed_inverse_digest is None:
        return None, _refusal(seq, contribution_id, REASON_UNSUPPORTED_INVERSE, "inverse is not canonical JSON")
    if inverse_digest != computed_inverse_digest:
        return None, _refusal(seq, contribution_id, REASON_INVERSE_DIGEST_MISMATCH, "inverse_digest does not match inverse")

    contract_version = _field(raw, ("contract_version",), default=None)
    if not _is_nonempty_text(contract_version):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "contract_version must be nonempty text")
    contract_digest = _field(raw, ("contract_digest",), default=None)
    if not _is_digest(contract_digest):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "contract_digest must be a lowercase sha256 digest")
    computed_contract_digest = _digest_or_none(contract_version)
    if contract_digest != computed_contract_digest:
        return None, _refusal(seq, contribution_id, REASON_CONTRACT_DIGEST_MISMATCH, "contract_digest does not match contract_version")

    origin_effect_id = _field(raw, ("origin_effect_id",), default=None)
    if origin_effect_id is not None and not _is_uuid(origin_effect_id):
        return None, _refusal(seq, contribution_id, REASON_INVALID_CONTRIBUTION, "origin_effect_id must be a lowercase UUID")

    binding: InverseEventBinding | None = None
    raw_binding = _field(raw, ("event_binding", "inverse_event_binding"), default=None)
    if raw_binding is not None:
        binding, binding_error = _normalize_event_binding(raw_binding, origin_effect_id)
        if binding is None:
            return None, _refusal(
                seq, contribution_id, REASON_INVALID_EVENT_BINDING,
                binding_error or "event binding is invalid",
            )
        if origin_effect_id is None:
            origin_effect_id = binding.origin_effect_id
    status = STATUS_BLOCKED if pin_ids else STATUS_READY
    item = InverseItem(
        seq=seq,
        contribution_id=contribution_id,
        kind=kind,
        op=expected_op,
        inverse_digest=inverse_digest,
        fiber_id=fiber_id,
        episode_id=episode_id,
        episode_epoch=epoch,
        descriptor_digest=descriptor_digest,
        contract_digest=contract_digest,
        origin_effect_id=origin_effect_id,
        child_fiber_id=child_fiber_id,
        event_binding=binding,
        status=status,
        blocked_by_pin=pin_ids,
    )
    return item, None


def _refusal_priority(refusal: InverseRefusal) -> tuple[int, int]:
    if refusal.seq is None:
        return (1, 0)
    return (0, refusal.seq)


def plan_inverse(
    episode: Any,
    contributions: Any,
    live_pins: Any,
) -> InversePlan:
    """Return the ordered closed-op inverse plan for a closing episode.

    The returned plan never contains an unsupported inverse, a digest mismatch
    or a contribution owned by another episode.  Live pins do not remove an
    item from the plan: they mark it blocked so the caller can see exactly
    which position must stop.  A non-closing episode and every invalid
    contribution produce a ``refused`` plan; an empty contribution set is a
    ``noop`` plan.
    """

    episode_record, episode_reason, episode_detail = _validate_episode(episode)
    if episode_record is None:
        episode_id = None
        if _is_record(episode):
            candidate = _field(episode, ("episode_id",), default=None)
            if _is_uuid(candidate):
                episode_id = candidate
        refusal = _refusal(None, None, episode_reason or REASON_INVALID_EPISODE, episode_detail)
        return InversePlan(
            episode_id=episode_id,
            status=STATUS_REFUSED,
            reason=refusal.reason,
            refused=refusal,
            detail=episode_detail,
        )

    pins, pin_refusal = _normalize_live_pins(live_pins)
    if pin_refusal is not None:
        return InversePlan(
            episode_id=episode_record.episode_id,
            status=STATUS_REFUSED,
            reason=pin_refusal.reason,
            refused=pin_refusal,
            detail=pin_refusal.detail,
        )

    records, records_error = _normalize_contribution_records(contributions)
    if records is None:
        refusal = _refusal(None, None, REASON_INVALID_CONTRIBUTIONS, records_error)
        return InversePlan(
            episode_id=episode_record.episode_id,
            status=STATUS_REFUSED,
            reason=refusal.reason,
            refused=refusal,
            detail=refusal.detail,
        )

    refusals: list[InverseRefusal] = []
    entries: list[tuple[int, int, Any, str | None]] = []
    for index, raw in enumerate(records):
        if not _is_record(raw):
            refusals.append(_refusal(None, None, REASON_INVALID_CONTRIBUTION, "contribution is not a record"))
            continue
        seq = _field(raw, ("seq",), default=None)
        contribution_id = _safe_uuid_field(raw, ("contribution_id", "id"))
        if not _is_int(seq, 0, CONTRIBUTION_SEQ_MAX):
            refusals.append(_refusal(None, contribution_id, REASON_INVALID_CONTRIBUTION, "seq must be a nonnegative int32"))
            continue
        entries.append((int(seq), index, raw, contribution_id))

    seq_counts: dict[int, int] = {}
    for seq, _index, _raw, _contribution_id in entries:
        seq_counts[seq] = seq_counts.get(seq, 0) + 1
    duplicate_seqs = {seq for seq, count in seq_counts.items() if count > 1}
    for seq in sorted(duplicate_seqs, reverse=True):
        first = next(entry for entry in entries if entry[0] == seq)
        refusals.append(
            _refusal(seq, first[3], REASON_DUPLICATE_SEQ, f"seq {seq} appears more than once"),
        )

    contribution_counts: dict[str, int] = {}
    for _seq, _index, _raw, contribution_id in entries:
        if contribution_id is not None:
            contribution_counts[contribution_id] = contribution_counts.get(contribution_id, 0) + 1
    duplicate_contributions = {
        contribution_id for contribution_id, count in contribution_counts.items() if count > 1
    }
    for contribution_id in sorted(duplicate_contributions):
        seq = max(
            entry[0] for entry in entries if entry[3] == contribution_id
        )
        refusals.append(
            _refusal(seq, contribution_id, REASON_DUPLICATE_CONTRIBUTION, "contribution_id appears more than once"),
        )

    items: list[InverseItem] = []
    ordered_entries = sorted(entries, key=lambda entry: (-entry[0], entry[1]))
    for seq, _index, raw, contribution_id in ordered_entries:
        if seq in duplicate_seqs:
            continue
        if contribution_id is not None and contribution_id in duplicate_contributions:
            continue
        item, refusal = _validate_contribution(
            episode_record,
            raw,
            pins.get(contribution_id, ()) if contribution_id is not None else (),
        )
        if refusal is not None:
            refusals.append(refusal)
        elif item is not None:
            items.append(item)

    if not records and not refusals:
        return InversePlan(
            episode_id=episode_record.episode_id,
            status=STATUS_NOOP,
            reason=None,
            items=(),
        )

    first_refusal = max(refusals, key=_refusal_priority) if refusals else None
    blocked_item = next((item for item in items if item.blocked_by_pin), None)
    if first_refusal is not None and (
        first_refusal.seq is None
        or blocked_item is None
        or first_refusal.seq > blocked_item.seq
    ):
        status = STATUS_REFUSED
        reason = first_refusal.reason
        detail = first_refusal.detail
    elif blocked_item is not None:
        status = STATUS_BLOCKED
        reason = REASON_BLOCKED_BY_PIN
        detail = f"live pin(s) block contribution {blocked_item.contribution_id}"
    else:
        status = STATUS_READY
        reason = None
        detail = ""

    return InversePlan(
        episode_id=episode_record.episode_id,
        status=status,
        reason=reason,
        items=tuple(items),
        refused=first_refusal,
        blocked_item=blocked_item,
        blocked_by_pin=blocked_item.blocked_by_pin if blocked_item is not None else (),
        detail=detail,
    )


# ---------------------------------------------------------------------------
# Event request construction (migration 18 shape)
# ---------------------------------------------------------------------------


def _resolved_origin(item: InverseItem, binding: InverseEventBinding) -> str | None:
    if item.origin_effect_id is not None:
        if binding.origin_effect_id is not None and binding.origin_effect_id != item.origin_effect_id:
            return None
        return item.origin_effect_id
    return binding.origin_effect_id


def _validate_event_item(item: InverseItem) -> str | None:
    if not _is_int(item.seq, 0, UINT53_MAX):
        return "seq must be a nonnegative Uint53"
    if not _is_uuid(item.contribution_id):
        return "contribution_id must be a lowercase UUID"
    if not _is_uuid(item.fiber_id):
        return "fiber_id must be a lowercase UUID"
    if not _is_uuid(item.episode_id):
        return "episode_id must be a lowercase UUID"
    if not _is_int(item.episode_epoch, 0, EPISODE_EPOCH_MAX):
        return "episode_epoch must be a nonnegative int32"
    if item.kind not in SUPPORTED_KINDS:
        return "kind is outside the closed set"
    if item.op not in SUPPORTED_OPS:
        return "op is outside the closed set"
    if KIND_OPS[item.kind] != item.op:
        return "op does not match kind"
    if not _is_digest(item.inverse_digest):
        return "inverse_digest must be a lowercase sha256 digest"
    if item.origin_effect_id is not None and not _is_uuid(item.origin_effect_id):
        return "origin_effect_id must be a lowercase UUID"
    if item.kind == "child" and not _is_uuid(item.child_fiber_id):
        return "child item requires child_fiber_id"
    return None


def _build_event_request(
    item: InverseItem,
    binding: InverseEventBinding,
    phase: str,
    *,
    reason_code: str | None = None,
    debt_id: str | None = None,
) -> bytes:
    item_error = _validate_event_item(item)
    if item_error is not None:
        raise HarnessInverseError(REASON_INVALID_PLAN_ITEM, item_error)
    binding_error = _binding_error(binding)
    if binding_error is not None:
        raise HarnessInverseError(REASON_INVALID_EVENT_BINDING, binding_error)
    if item.episode_epoch < 1:
        raise HarnessInverseError(
            REASON_INVALID_EPISODE_EPOCH,
            "migration 18 requires episode_epoch >= 1",
        )
    origin_effect_id = _resolved_origin(item, binding)
    if origin_effect_id is None:
        raise HarnessInverseError(REASON_MISSING_ORIGIN_EFFECT, "inverse payload requires origin_effect_id")
    if phase not in ("started", "done"):
        raise HarnessInverseError(REASON_INVALID_EVENT_REQUEST, f"unknown phase {phase!r}")
    if phase == "done" and reason_code is not None:
        if reason_code != EVENT_FAILED_REASON_CODE:
            raise HarnessInverseError(REASON_INVALID_EVENT_REQUEST, "failed inverse reason_code is outside the closed set")
        if not _is_uuid(debt_id):
            raise HarnessInverseError(REASON_INVALID_DEBT_ID, "failed inverse requires a lowercase UUID debt_id")

    payload: dict[str, Any] = {
        "v": 1,
        "harness_attempt_id": binding.harness_attempt_id,
        "effect_id": binding.effect_id,
        "request_kind": "inverse",
        "fiber_id": item.fiber_id,
        "episode_id": item.episode_id,
        "episode_epoch": item.episode_epoch,
        "attempt": binding.attempt,
        "fence": binding.fence,
        "binding_digest": binding.binding_digest,
        "request_digest": binding.request_digest,
        "input_digest": binding.input_digest,
        "origin_effect_id": origin_effect_id,
        "contribution_id": item.contribution_id,
        "contribution_seq": item.seq,
    }
    if binding.run_id is not None:
        payload["run_id"] = binding.run_id
        payload["driving_generation"] = binding.driving_generation
    if binding.build_id is not None:
        payload["build_id"] = binding.build_id
    else:
        payload["external_execution_id"] = binding.external_execution_id
        payload["external_obligation_id"] = binding.external_obligation_id
    if binding.pin_id is not None:
        payload["pin_id"] = binding.pin_id

    if phase == "started":
        payload["inverse_op"] = item.op
        payload["inverse_digest"] = item.inverse_digest
        event_kind = EVENT_INVERSE_STARTED
        expected_entity_seq = binding.start_expected_entity_seq
    else:
        payload["inverse_op"] = item.op
        payload["result"] = "failed" if reason_code is not None else "applied"
        payload["audit_only"] = False
        if reason_code is not None:
            payload["reason_code"] = reason_code
            payload["debt_id"] = debt_id
        for name in ("step_execution_id", "receipt_digest", "response_digest"):
            value = getattr(binding, name)
            if value is not None:
                payload[name] = value
        event_kind = EVENT_INVERSE_DONE
        expected_entity_seq = binding.done_expected_entity_seq

    try:
        payload_bytes = canonical_json_bytes(payload)
    except Exception as exc:  # noqa: BLE001 - canonical JSON is the wire contract
        raise HarnessInverseError(REASON_INVALID_EVENT_REQUEST, f"payload is not canonical JSON: {exc}") from exc
    if len(payload_bytes) > MAX_EVENT_PAYLOAD_BYTES:
        raise HarnessInverseError(REASON_INVALID_EVENT_REQUEST, "event payload exceeds 65,536 bytes")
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
        raise HarnessInverseError(REASON_INVALID_EVENT_REQUEST, f"request is not canonical JSON: {exc}") from exc
    if len(request_bytes) > MAX_REQUEST_BYTES:
        raise HarnessInverseError(REASON_INVALID_EVENT_REQUEST, "event request exceeds 1 MiB")
    return request_bytes


# ---------------------------------------------------------------------------
# Port resolution / event response parsing
# ---------------------------------------------------------------------------


def _resolve_ports(ports: Any) -> dict[str, Any]:
    resolved: dict[str, Any] = {}
    for name in ("event_append", "apply_inverse", "record_debt"):
        if isinstance(ports, Mapping):
            value = ports.get(name)
        else:
            value = getattr(ports, name, None)
        if not callable(value):
            raise HarnessInverseError(REASON_INVALID_PORT, f"ports.{name} must be callable")
        resolved[name] = value
    return resolved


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


# ---------------------------------------------------------------------------
# Plan normalization for run_inverse
# ---------------------------------------------------------------------------


def _coerce_item(raw: Any) -> InverseItem:
    if isinstance(raw, InverseItem):
        return raw
    if not _is_record(raw):
        raise HarnessInverseError(REASON_INVALID_PLAN, "plan item is not a record")
    try:
        seq = _field(raw, ("seq",), default=None)
        contribution_id = _field(raw, ("contribution_id",), default=None)
        op = _field(raw, ("op",), default=None)
        kind = _field(raw, ("kind",), default=None)
        inverse_digest = _field(raw, ("inverse_digest",), default=None)
        fiber_id = _field(raw, ("fiber_id",), default=None)
        episode_id = _field(raw, ("episode_id",), default=None)
        episode_epoch = _field(raw, ("episode_epoch", "epoch"), default=None)
        if kind is None:
            kind = "child" if op == OP_DISPOSE_CHILD else "service"
        blocked_by_pin = _field(raw, ("blocked_by_pin",), default=())
        if blocked_by_pin is None:
            blocked_by_pin = ()
        if type(blocked_by_pin) is str or not isinstance(blocked_by_pin, (list, tuple)):
            raise HarnessInverseError(REASON_INVALID_PLAN, "blocked_by_pin must be a sequence")
        status = _field(raw, ("status",), default=STATUS_READY)
        if status not in (STATUS_READY, STATUS_BLOCKED):
            raise HarnessInverseError(REASON_INVALID_PLAN, "plan item status is outside the closed set")
        return InverseItem(
            seq=seq,
            contribution_id=contribution_id,
            kind=kind,
            op=op,
            inverse_digest=inverse_digest,
            fiber_id=fiber_id,
            episode_id=episode_id,
            episode_epoch=episode_epoch,
            descriptor_digest=_field(raw, ("descriptor_digest",), default=None),
            contract_digest=_field(raw, ("contract_digest",), default=None),
            origin_effect_id=_field(raw, ("origin_effect_id",), default=None),
            child_fiber_id=_field(raw, ("child_fiber_id",), default=None),
            event_binding=_field(raw, ("event_binding", "inverse_event_binding"), default=None),
            status=status,
            blocked_by_pin=tuple(blocked_by_pin),
        )
    except KeyError as exc:
        raise HarnessInverseError(REASON_INVALID_PLAN, f"plan item missing field {exc}") from exc


def _coerce_refusal(raw: Any) -> InverseRefusal | None:
    if raw is None:
        return None
    if isinstance(raw, InverseRefusal):
        return raw
    if not _is_record(raw):
        raise HarnessInverseError(REASON_INVALID_PLAN, "refused entry is not a record")
    try:
        seq = _field(raw, ("seq",), default=None)
        contribution_id = _field(raw, ("contribution_id",), default=None)
        reason = _field(raw, ("reason",), default=None)
        detail = _field(raw, ("detail",), default="")
    except KeyError as exc:
        raise HarnessInverseError(REASON_INVALID_PLAN, f"refused entry missing field {exc}") from exc
    if reason is None or type(reason) is not str:
        raise HarnessInverseError(REASON_INVALID_PLAN, "refused entry requires a reason")
    if seq is not None and not _is_int(seq, 0, CONTRIBUTION_SEQ_MAX):
        raise HarnessInverseError(REASON_INVALID_PLAN, "refused seq must be a nonnegative int32 or null")
    if contribution_id is not None and not _is_uuid(contribution_id):
        raise HarnessInverseError(REASON_INVALID_PLAN, "refused contribution_id must be a lowercase UUID or null")
    return InverseRefusal(seq=seq, contribution_id=contribution_id, reason=reason, detail=str(detail))


def _check_item_order(items: tuple[InverseItem, ...]) -> None:
    seqs = [item.seq for item in items if type(item.seq) is int]
    if len(seqs) != len(items):
        return
    for left, right in zip(seqs, seqs[1:]):
        if left <= right:
            raise HarnessInverseError(
                REASON_INVALID_PLAN, "plan items must be in strict seq DESC order",
            )


def _normalize_plan(plan: Any) -> InversePlan:
    if isinstance(plan, InversePlan):
        if plan.status not in PLAN_STATUSES:
            raise HarnessInverseError(REASON_INVALID_PLAN, f"plan status {plan.status!r} is outside the closed set")
        _check_item_order(tuple(plan.items))
        if plan.status == STATUS_REFUSED and plan.refused is None:
            return dataclasses.replace(
                plan,
                refused=InverseRefusal(
                    seq=None,
                    contribution_id=None,
                    reason=plan.reason or REASON_INVALID_PLAN,
                    detail=plan.detail,
                ),
            )
        return plan
    if isinstance(plan, Mapping):
        raw_items = plan.get("items", ())
        if raw_items is None:
            raw_items = ()
        if isinstance(raw_items, (str, bytes, bytearray)):
            raise HarnessInverseError(REASON_INVALID_PLAN, "plan items must be a collection")
        try:
            items = tuple(_coerce_item(item) for item in raw_items)
        except TypeError as exc:
            raise HarnessInverseError(REASON_INVALID_PLAN, "plan items must be a collection") from exc
        status = plan.get("status", STATUS_READY)
        if status not in PLAN_STATUSES:
            raise HarnessInverseError(REASON_INVALID_PLAN, f"plan status {status!r} is outside the closed set")
        reason = plan.get("reason")
        if reason is not None and type(reason) is not str:
            raise HarnessInverseError(REASON_INVALID_PLAN, "plan reason must be text or null")
        refused = _coerce_refusal(plan.get("refused"))
        if status == STATUS_REFUSED and refused is None:
            refused = InverseRefusal(
                seq=None,
                contribution_id=None,
                reason=reason or REASON_INVALID_PLAN,
                detail=str(plan.get("detail", "")),
            )
        if status == STATUS_REFUSED and reason is None:
            reason = refused.reason
        blocked_raw = plan.get("blocked_item")
        blocked_item = _coerce_item(blocked_raw) if blocked_raw is not None else None
        blocked_by_pin = plan.get("blocked_by_pin", ())
        if blocked_by_pin is None:
            blocked_by_pin = ()
        if type(blocked_by_pin) is str or not isinstance(blocked_by_pin, (list, tuple)):
            raise HarnessInverseError(REASON_INVALID_PLAN, "blocked_by_pin must be a sequence")
        if blocked_item is not None and not blocked_by_pin:
            blocked_by_pin = blocked_item.blocked_by_pin
        episode_id = plan.get("episode_id")
        if episode_id is not None and not _is_uuid(episode_id):
            raise HarnessInverseError(REASON_INVALID_PLAN, "episode_id must be a lowercase UUID or null")
        _check_item_order(items)
        return InversePlan(
            episode_id=episode_id,
            status=status,
            reason=reason,
            items=items,
            refused=refused,
            blocked_item=blocked_item,
            blocked_by_pin=tuple(blocked_by_pin),
            detail=str(plan.get("detail", "")),
        )
    if isinstance(plan, (str, bytes, bytearray)) or not isinstance(plan, Iterable):
        raise HarnessInverseError(REASON_INVALID_PLAN, "plan is not an InversePlan, mapping or item sequence")
    items = tuple(_coerce_item(item) for item in plan)
    if any(item.status == STATUS_BLOCKED or item.blocked_by_pin for item in items):
        status = STATUS_BLOCKED
    elif items:
        status = STATUS_READY
    else:
        status = STATUS_NOOP
    blocked_item = next((item for item in items if item.status == STATUS_BLOCKED or item.blocked_by_pin), None)
    _check_item_order(items)
    return InversePlan(
        episode_id=None,
        status=status,
        reason=REASON_BLOCKED_BY_PIN if status == STATUS_BLOCKED else None,
        items=items,
        blocked_item=blocked_item,
        blocked_by_pin=blocked_item.blocked_by_pin if blocked_item is not None else (),
    )


def _same_plan_item(left: InverseItem, right: InverseItem) -> bool:
    return left.seq == right.seq and left.contribution_id == right.contribution_id


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _ItemOutcome:
    completed: bool
    applied: bool = False
    replayed: bool = False
    failed: bool = False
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


def _debt_id_from_result(raw: Any) -> tuple[str | None, str | None, str]:
    if raw is None:
        return None, REASON_DEBT_ID_MISSING, "record_debt returned no debt id"
    if type(raw) is str:
        candidate = raw
    elif isinstance(raw, Mapping):
        candidate = raw.get("debt_id") or raw.get("id")
    elif isinstance(raw, (tuple, list)) and raw:
        candidate = raw[0]
    else:
        candidate = getattr(raw, "debt_id", None) or getattr(raw, "id", None)
    if candidate is None:
        return None, REASON_DEBT_ID_MISSING, "record_debt result has no debt_id"
    if not _is_uuid(candidate):
        return None, REASON_INVALID_DEBT_ID, "debt_id must be a lowercase UUID"
    return candidate, None, ""


def _fail_after_apply(
    item: InverseItem,
    binding: InverseEventBinding,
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
            "done",
            reason_code=EVENT_FAILED_REASON_CODE,
            debt_id=debt_id,
        )
    except HarnessInverseError as exc:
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


def _execute_item(item: InverseItem, ports: Mapping[str, Any]) -> _ItemOutcome:
    item_error = _validate_event_item(item)
    if item_error is not None:
        return _ItemOutcome(
            completed=False, failed=True, reason=REASON_INVALID_PLAN_ITEM, detail=item_error,
        )
    raw_binding = item.event_binding
    if raw_binding is None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=REASON_MISSING_EVENT_BINDING,
            detail="plan item has no inverse attempt event binding",
        )
    binding, binding_error = _normalize_event_binding(raw_binding, item.origin_effect_id)
    if binding is None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=REASON_INVALID_EVENT_BINDING,
            detail=binding_error or "event binding is invalid",
        )
    origin = _resolved_origin(item, binding)
    if origin is None:
        return _ItemOutcome(
            completed=False,
            failed=True,
            reason=REASON_MISSING_ORIGIN_EFFECT,
            detail="inverse payload requires origin_effect_id",
        )
    try:
        started_request = _build_event_request(item, binding, "started")
    except HarnessInverseError as exc:
        return _ItemOutcome(
            completed=False, failed=True, reason=exc.reason, detail=exc.detail,
        )
    response, event_error, event_detail = _call_event_append(
        ports["event_append"], started_request,
    )
    if event_error is not None:
        return _ItemOutcome(
            completed=False, failed=True, reason=event_error, detail=event_detail,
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
            detail=f"inverse_started disposition={disposition}",
        )

    try:
        applied = ports["apply_inverse"](item)
    except Exception as exc:  # noqa: BLE001 - writer failure becomes a debt outcome
        return _fail_after_apply(
            item,
            binding,
            ports,
            REASON_APPLY_FAILED,
            f"{type(exc).__name__}: {exc}",
        )
    if applied is not True:
        return _fail_after_apply(
            item,
            binding,
            ports,
            REASON_POSTCONDITION_FAILED,
            "apply_inverse did not return an explicit postcondition_ok=True",
        )

    try:
        done_request = _build_event_request(item, binding, "done")
    except HarnessInverseError as exc:
        return _ItemOutcome(
            completed=False,
            applied=True,
            failed=True,
            reason=exc.reason,
            detail=exc.detail,
        )
    response, event_error, event_detail = _call_event_append(
        ports["event_append"], done_request,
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
        return _ItemOutcome(completed=True, applied=True)
    if disposition == "replay":
        return _ItemOutcome(completed=True, applied=True, replayed=True)
    return _ItemOutcome(
        completed=False,
        applied=True,
        failed=True,
        reason=EVENT_DISPOSITION_REASONS.get(disposition, REASON_INVALID_EVENT_RESPONSE),
        detail=f"inverse_done disposition={disposition}",
    )


def run_inverse(plan: Any, ports: Any) -> InverseRunResult:
    """Execute a closed-op inverse plan through injected authority ports.

    Items are processed in plan order (``seq DESC``) without skipping.  The run
    stops at the first blocked or refused position and at the first failed
    apply, postcondition, debt record or append conflict.  The result always
    reports completed, applied, replayed, failed and pending items.
    """

    resolved = _resolve_ports(ports)
    normalized = _normalize_plan(plan)
    items = normalized.items

    if not items and normalized.status in (STATUS_NOOP, STATUS_READY):
        return InverseRunResult(
            status=RUN_STATUS_NOOP,
            pending=(),
            reason=None,
            detail="",
            refused=normalized.refused,
        )

    has_blocked_item = any(
        item.blocked_by_pin or item.status != STATUS_READY for item in items
    ) or (
        normalized.blocked_item is not None
        and any(_same_plan_item(normalized.blocked_item, item) for item in items)
    )
    if normalized.status == STATUS_BLOCKED and not has_blocked_item:
        return InverseRunResult(
            status=RUN_STATUS_BLOCKED,
            pending=items,
            reason=REASON_BLOCKED_BY_PIN,
            detail=normalized.detail,
            blocked_by_pin=normalized.blocked_by_pin,
            refused=normalized.refused,
        )

    completed: list[InverseItem] = []
    applied: list[InverseItem] = []
    replayed: list[InverseItem] = []
    failed: list[InverseItem] = []
    debt_ids: list[str] = []
    pending: tuple[InverseItem, ...] = ()
    stop_status: str | None = None
    stop_reason: str | None = None
    stop_detail = ""
    blocked_pins: tuple[str, ...] = ()

    for index, item in enumerate(items):
        refusal = normalized.refused
        if refusal is not None and (
            refusal.seq is None
            or not _is_int(item.seq, 0, CONTRIBUTION_SEQ_MAX)
            or item.seq <= refusal.seq
        ):
            stop_status = RUN_STATUS_REFUSED
            stop_reason = normalized.reason or refusal.reason
            stop_detail = normalized.detail
            pending = tuple(items[index:])
            break
        if item.status != STATUS_READY or item.blocked_by_pin:
            stop_status = RUN_STATUS_BLOCKED
            stop_reason = REASON_BLOCKED_BY_PIN
            stop_detail = f"live pin(s) block contribution {item.contribution_id}"
            blocked_pins = item.blocked_by_pin
            pending = tuple(items[index:])
            break
        if (
            normalized.status == STATUS_BLOCKED
            and normalized.blocked_item is not None
            and _same_plan_item(normalized.blocked_item, item)
        ):
            stop_status = RUN_STATUS_BLOCKED
            stop_reason = REASON_BLOCKED_BY_PIN
            stop_detail = normalized.detail or f"live pin(s) block contribution {item.contribution_id}"
            blocked_pins = normalized.blocked_by_pin or item.blocked_by_pin
            pending = tuple(items[index:])
            break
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
        failed.append(item)
        pending = tuple(items[index:])
        stop_status = RUN_STATUS_FAILED
        stop_reason = outcome.reason or RUN_STATUS_FAILED
        stop_detail = outcome.detail
        break
    else:
        if normalized.status == STATUS_REFUSED or (
            normalized.refused is not None and normalized.status == STATUS_READY
        ):
            stop_status = RUN_STATUS_REFUSED
            stop_reason = normalized.reason or (
                normalized.refused.reason if normalized.refused is not None else REASON_INVALID_PLAN
            )
            stop_detail = normalized.detail
            pending = ()
        elif normalized.status == STATUS_BLOCKED:
            stop_status = RUN_STATUS_BLOCKED
            stop_reason = REASON_BLOCKED_BY_PIN
            stop_detail = normalized.detail
            blocked_pins = normalized.blocked_by_pin
            pending = ()
        else:
            stop_status = RUN_STATUS_COMPLETE
            stop_reason = None
            stop_detail = ""
            pending = ()

    return InverseRunResult(
        status=stop_status or RUN_STATUS_COMPLETE,
        completed=tuple(completed),
        applied=tuple(applied),
        replayed=tuple(replayed),
        failed=tuple(failed),
        pending=pending,
        debt_ids=tuple(debt_ids),
        reason=stop_reason,
        detail=stop_detail,
        blocked_by_pin=blocked_pins,
        refused=normalized.refused,
    )


# ---------------------------------------------------------------------------
# Pure postcondition verification
# ---------------------------------------------------------------------------


def _snapshot_field(snapshot: Any, names: Iterable[str], default: Any = _MISSING) -> Any:
    return _field(snapshot, names, default=default)


def _live_pins_ok(snapshot: Any) -> PostconditionResult | None:
    if not _is_record(snapshot):
        return PostconditionResult(False, POSTCONDITION_INVALID_SNAPSHOT)
    if _field(snapshot, ("live_pins",), default=_MISSING) is not _MISSING:
        value = _field(snapshot, ("live_pins",))
    elif _field(snapshot, ("live_pin_ids",), default=_MISSING) is not _MISSING:
        value = _field(snapshot, ("live_pin_ids",))
    elif _field(snapshot, ("live_pin_count",), default=_MISSING) is not _MISSING:
        value = _field(snapshot, ("live_pin_count",))
    else:
        return PostconditionResult(False, POSTCONDITION_LIVE_PINS_UNKNOWN)
    if type(value) is bool or value is None:
        return PostconditionResult(False, POSTCONDITION_INVALID_SNAPSHOT)
    if type(value) is int:
        if value < 0:
            return PostconditionResult(False, POSTCONDITION_INVALID_SNAPSHOT)
        if value > 0:
            return PostconditionResult(False, POSTCONDITION_LIVE_PIN_PRESENT)
        return None
    if isinstance(value, (list, tuple, set, frozenset, Mapping)):
        if len(value) > 0:
            return PostconditionResult(False, POSTCONDITION_LIVE_PIN_PRESENT)
        return None
    return PostconditionResult(False, POSTCONDITION_INVALID_SNAPSHOT)


def verify_postcondition(item: Any, snapshot: Any) -> PostconditionResult:
    """Verify a postcondition description without touching the database.

    For ``delete_row`` the snapshot must show the contribution in
    ``released``/``withdrawn`` (or explicitly ``released=True`` /
    ``withdrawn=True``) and no live pin.  For ``dispose_child`` the snapshot
    must show the exact child tombstone and no live pin.  A snapshot may carry
    ``live_pins`` (sequence/mapping/count), ``live_pin_ids`` or
    ``live_pin_count``; a missing pin field is *not* assumed to be empty.
    Optional identity fields (``contribution_id``, ``fiber_id``, ``episode_id``)
    must match when present.  For child disposal the snapshot must name the
    exact ``child_fiber_id``.
    """

    if not _is_record(item):
        return PostconditionResult(False, POSTCONDITION_INVALID_ITEM)
    op = _field(item, ("op",), default=None)
    kind = _field(item, ("kind",), default=None)
    contribution_id = _field(item, ("contribution_id",), default=None)
    fiber_id = _field(item, ("fiber_id",), default=None)
    episode_id = _field(item, ("episode_id",), default=None)
    child_fiber_id = _field(item, ("child_fiber_id",), default=None)
    if op not in SUPPORTED_OPS:
        return PostconditionResult(False, POSTCONDITION_UNSUPPORTED_OP)
    if kind is not None and kind in SUPPORTED_KINDS and KIND_OPS[kind] != op:
        return PostconditionResult(False, POSTCONDITION_KIND_OP_MISMATCH)
    if kind is not None and kind not in SUPPORTED_KINDS:
        return PostconditionResult(False, POSTCONDITION_KIND_OP_MISMATCH)
    if not _is_record(snapshot):
        return PostconditionResult(False, POSTCONDITION_INVALID_SNAPSHOT)

    snapshot_contribution = _snapshot_field(snapshot, ("contribution_id",), default=_MISSING)
    if snapshot_contribution is not _MISSING:
        if contribution_id is None or snapshot_contribution != contribution_id:
            return PostconditionResult(False, POSTCONDITION_CONTRIBUTION_IDENTITY_MISMATCH)
    snapshot_fiber = _snapshot_field(snapshot, ("fiber_id",), default=_MISSING)
    if snapshot_fiber is not _MISSING and fiber_id is not None and snapshot_fiber != fiber_id:
        return PostconditionResult(False, POSTCONDITION_FIBER_IDENTITY_MISMATCH)
    snapshot_episode = _snapshot_field(snapshot, ("episode_id",), default=_MISSING)
    if snapshot_episode is not _MISSING and episode_id is not None and snapshot_episode != episode_id:
        return PostconditionResult(False, POSTCONDITION_EPISODE_IDENTITY_MISMATCH)

    pins_result = _live_pins_ok(snapshot)
    if pins_result is not None:
        return pins_result

    if op == OP_DELETE_ROW:
        state = _snapshot_field(snapshot, ("contribution_state", "state"), default=_MISSING)
        if state is _MISSING:
            if (
                _snapshot_field(snapshot, ("released",), default=False) is True
                or _snapshot_field(snapshot, ("withdrawn",), default=False) is True
            ):
                return PostconditionResult(True, None)
            return PostconditionResult(False, POSTCONDITION_STATE_MISSING)
        if state not in ("released", "withdrawn"):
            return PostconditionResult(False, POSTCONDITION_NOT_RELEASED)
        return PostconditionResult(True, None)

    # dispose_child
    tombstone = _snapshot_field(
        snapshot, ("child_tombstone", "tombstone", "child_tombstoned"), default=_MISSING,
    )
    if tombstone is not True:
        return PostconditionResult(False, POSTCONDITION_CHILD_TOMBSTONE_MISSING)
    if not _is_uuid(child_fiber_id):
        return PostconditionResult(False, POSTCONDITION_INVALID_ITEM)
    snapshot_child = _snapshot_field(snapshot, ("child_fiber_id", "child_id"), default=_MISSING)
    if snapshot_child is _MISSING:
        return PostconditionResult(False, POSTCONDITION_CHILD_IDENTITY_MISSING)
    if snapshot_child != child_fiber_id:
        return PostconditionResult(False, POSTCONDITION_CHILD_IDENTITY_MISMATCH)
    return PostconditionResult(True, None)


__all__ = [
    "STATUS_READY",
    "STATUS_BLOCKED",
    "STATUS_REFUSED",
    "STATUS_NOOP",
    "PLAN_STATUSES",
    "RUN_STATUS_COMPLETE",
    "RUN_STATUS_NOOP",
    "RUN_STATUS_BLOCKED",
    "RUN_STATUS_REFUSED",
    "RUN_STATUS_FAILED",
    "RUN_STATUSES",
    "OP_DELETE_ROW",
    "OP_DISPOSE_CHILD",
    "SUPPORTED_OPS",
    "KIND_OPS",
    "SUPPORTED_KINDS",
    "CHILD_DESCRIPTOR_KEYS",
    "EVENT_INVERSE_STARTED",
    "EVENT_INVERSE_DONE",
    "EVENT_APPEND_OPERATION",
    "EVENT_APPEND_DISPOSITIONS",
    "EVENT_SUCCESS_DISPOSITIONS",
    "EVENT_FAILED_REASON_CODE",
    "DEFAULT_START_EXPECTED_ENTITY_SEQ",
    "DEFAULT_DONE_EXPECTED_ENTITY_SEQ",
    "MAX_EVENT_PAYLOAD_BYTES",
    "MAX_REQUEST_BYTES",
    "UINT53_MAX",
    "EPISODE_EPOCH_MAX",
    "CONTRIBUTION_SEQ_MAX",
    "REASON_EPISODE_NOT_CLOSING",
    "REASON_INVALID_EPISODE",
    "REASON_INVALID_CONTRIBUTIONS",
    "REASON_INVALID_CONTRIBUTION",
    "REASON_UNSUPPORTED_INVERSE",
    "REASON_FIBER_MISMATCH",
    "REASON_EPISODE_MISMATCH",
    "REASON_EPOCH_MISMATCH",
    "REASON_DESCRIPTOR_DIGEST_MISMATCH",
    "REASON_INVERSE_DIGEST_MISMATCH",
    "REASON_CONTRACT_DIGEST_MISMATCH",
    "REASON_DUPLICATE_SEQ",
    "REASON_DUPLICATE_CONTRIBUTION",
    "REASON_INVALID_PIN",
    "REASON_BLOCKED_BY_PIN",
    "REASON_INVALID_EVENT_BINDING",
    "REASON_MISSING_EVENT_BINDING",
    "REASON_MISSING_ORIGIN_EFFECT",
    "REASON_INVALID_PLAN",
    "REASON_INVALID_PLAN_ITEM",
    "REASON_INVALID_PORT",
    "REASON_INVALID_EVENT_REQUEST",
    "REASON_INVALID_EVENT_RESPONSE",
    "REASON_INVALID_EPISODE_EPOCH",
    "REASON_EVENT_CONFLICT",
    "REASON_EVENT_STALE",
    "REASON_EVENT_REFUSED",
    "REASON_EVENT_APPEND_FAILED",
    "REASON_APPLY_FAILED",
    "REASON_POSTCONDITION_FAILED",
    "REASON_DEBT_RECORD_FAILED",
    "REASON_DEBT_ID_MISSING",
    "REASON_INVALID_DEBT_ID",
    "EVENT_DISPOSITION_REASONS",
    "POSTCONDITION_INVALID_ITEM",
    "POSTCONDITION_UNSUPPORTED_OP",
    "POSTCONDITION_KIND_OP_MISMATCH",
    "POSTCONDITION_INVALID_SNAPSHOT",
    "POSTCONDITION_CONTRIBUTION_IDENTITY_MISMATCH",
    "POSTCONDITION_FIBER_IDENTITY_MISMATCH",
    "POSTCONDITION_EPISODE_IDENTITY_MISMATCH",
    "POSTCONDITION_LIVE_PINS_UNKNOWN",
    "POSTCONDITION_LIVE_PIN_PRESENT",
    "POSTCONDITION_STATE_MISSING",
    "POSTCONDITION_NOT_RELEASED",
    "POSTCONDITION_CHILD_TOMBSTONE_MISSING",
    "POSTCONDITION_CHILD_IDENTITY_MISSING",
    "POSTCONDITION_CHILD_IDENTITY_MISMATCH",
    "HarnessInverseError",
    "InverseEventBinding",
    "InverseItem",
    "InverseRefusal",
    "InversePlan",
    "InverseRunResult",
    "PostconditionResult",
    "plan_inverse",
    "run_inverse",
    "verify_postcondition",
]
