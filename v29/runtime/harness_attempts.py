"""V29 G5H-R1-01: durable pre-execution attempt admission (T1).

This module is the single pre-execution admission authority for the S1 Harness
``tool_call`` dispatch path.  It reuses migration 18's existing authority --
``v29_cordis.harness_event_append(bytea)`` for the ``harness.prepared`` insert
and ``v29_cordis.harness_attempt_fold(uuid)`` for the read-only fold -- and adds
no table, column, migration, or SQL file.

Contract
--------

* The admission decision is a closed set (:class:`AttemptDecision`):
  ``fresh / replay / pending / unknown / conflict / stale / refused /
  integrity_error``.  Only ``fresh`` may proceed to execution; every other
  decision ends the dispatch before G5.  This module never imports, wraps, or
  calls ``pgagent_wasm.execute_step``.
* :class:`AttemptIdentity` is the frozen authorization identity.  The caller
  cannot override ``harness_attempt_id``: it must be exactly the Host-derived
  ``uuid5("v29-harness-attempt:{effect_id}:{attempt}:{fence}")`` value, else
  ``refused(attempt_conflict)`` with zero database traffic.
* :func:`build_attempt_record` produces the one common attempt record.  The
  pre-execution record, and the later dispatched/terminal records of R1-02, all
  come from this function; there is no second field set.
* :class:`SqlAttemptAdmission.admit` appends ``harness.prepared`` (no commit),
  reads the effect claim state in the *same* transaction, re-checks it, and
  then commits or rolls back:
    - ``committed`` + effect ``claimed`` for this token -> ``fresh``;
    - ``committed`` + effect terminal/other token -> rollback -> ``refused``
      (``effect_terminal``) or ``stale``;
    - ``replay`` -> fold in the same transaction, commit, classify;
    - ``conflict`` / ``stale`` / ``refused`` -> rollback, map by disposition.
  Any exception rolls back, discards the connection, and returns
  ``refused(admission_error)``.  Nothing is retried.
* ``pre_boundary_not_sent`` is answered *before* admission: no cursor is
  opened and no prepared event is written.  The result carries
  ``pre_boundary_not_sent=True`` so the caller can return ``known_not_sent``
  (plan D2 step 3); the boolean, not the decision, is the signal.
* Replay never synthesizes a response.  :meth:`SqlAttemptAdmission.
  read_committed_outcome` reads the already committed ``effects.outcome`` and
  binds it to the terminal event's ``output_digest`` / ``receipt_digest``; when
  the binding cannot be proven the method returns ``None`` with
  ``REASON_REPLAY_UNAVAILABLE`` and the exact rejection detail.

Concurrency
-----------

``harness_event_append`` takes ``pg_advisory_xact_lock(24,1)`` before the
``effects`` row lock, so concurrent admissions serialize on the prepared slot.
Exactly one transaction returns ``committed`` for one attempt id; every other
caller gets ``replay`` (fold -> pending/unknown/replay) or ``stale``.  Because
the caller cannot override the attempt id, one ``(effect_id, attempt, fence)``
can produce at most one ``fresh``.

Transaction ownership
---------------------

``SqlAttemptAdmission`` owns its writer connection.  The caller must hand it an
idle connection; admission commits or rolls back the transaction itself.  On
any exception the connection is rolled back, closed, and marked discarded --
never reused and never retried.
"""
from __future__ import annotations

import enum
import hashlib
import json
import uuid
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from v29.contracts.envelope import canonical_json_bytes
from v29.cordis.sql_port_boundary import TRANSACTION_STATUS_IDLE, transaction_status
from v29.runtime import harness_protocol as hp
from v29.runtime.harness_composition import (
    EXECUTION_LANES,
    PREPARED_EVENT,
    SETTLEMENT_OUTCOMES,
    SUPPORTED_EVENT_KINDS,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ATTEMPT_ID_NAMESPACE = uuid.NAMESPACE_URL
ATTEMPT_ID_TEMPLATE = "v29-harness-attempt:{effect_id}:{attempt}:{fence}"

APPEND_SQL = "SELECT v29_cordis.harness_event_append(%s::bytea)"
EFFECT_CLAIM_SQL = (
    "SELECT status, attempt, fence, claim_owner, session_user "
    "FROM v29_cordis.effects WHERE effect_id = %s::uuid"
)
EFFECT_OUTCOME_SQL = (
    "SELECT status, attempt, fence, outcome, outcome_digest "
    "FROM v29_cordis.effects WHERE effect_id = %s::uuid"
)
FOLD_SQL = "SELECT v29_cordis.harness_attempt_fold(%s::uuid)"
TERMINAL_PAYLOAD_SQL = """
    SELECT payload FROM v29_cordis.events
     WHERE entity_type = 'harness_attempt'
       AND entity_id = %s::uuid
       AND event_kind IN ('harness.settled', 'harness.unknown')
       AND coalesce(payload->>'audit_only', 'false') <> 'true'
     ORDER BY entity_seq DESC
     LIMIT 1
"""

# ``harness_event_append`` respond dispositions.
APPEND_DISPOSITIONS = frozenset({"committed", "replay", "conflict", "stale", "refused"})
EFFECT_TERMINAL_STATUSES = frozenset(
    {"succeeded", "failed", "not_sent", "unknown", "cancelled"}
)

# Admission-side reasons (stable, machine-checkable).
REASON_PRE_BOUNDARY_NOT_SENT = "pre_boundary_not_sent"
REASON_ATTEMPT_CONFLICT = "attempt_conflict"
REASON_EVENT_CONFLICT = "event_conflict"
REASON_STALE_CLAIM = "stale_claim"
REASON_EFFECT_TERMINAL = "effect_terminal"
REASON_STATE_CONFLICT = "state_conflict"
REASON_INTEGRITY_ERROR = "integrity_error"
REASON_ADMISSION_ERROR = "admission_error"
REASON_COMMIT_UNKNOWN = "commit_unknown"
REASON_ADMISSION_NOT_IDLE = "admission_not_idle"
REASON_ATTEMPT_PENDING = "attempt_pending"
REASON_ATTEMPT_UNKNOWN = "attempt_unknown"
REASON_SETTLED = "settled"
REASON_REPLAY_UNAVAILABLE = "replay_unavailable"
REASON_INVALID_REQUEST = "invalid_request"
REASON_INVALID_TRANSITION = "invalid_transition"
REASON_SEQUENCE_GAP = "sequence_gap"
REASON_TERMINAL_IMMUTABLE = "terminal_immutable"
REASON_STREAM_SEALED = "stream_sealed"
REASON_PROJECTION_UNAVAILABLE = "projection_unavailable"
REASON_OPERATION_NOT_ALLOWED = "operation_not_allowed"
REASON_PROFILE_NOT_ADMITTED = "profile_not_admitted"
REASON_MISSING_EPISODE_EPOCH = "missing_episode_epoch"
REASON_INVALID_EPISODE_EPOCH = "invalid_episode_epoch"
REASON_MISSING_RECORD_FIELD = "missing_record_field"
REASON_INVALID_RECORD_FIELD = "invalid_record_field"
REASON_MISSING_TARGET_FIELD = "missing_target_field"
REASON_INVALID_TARGET_FIELD = "invalid_target_field"

_PREPARED_REQUEST_KEYS = frozenset(
    {
        "v",
        "operation",
        "effect_id",
        "harness_attempt_id",
        "expected_entity_seq",
        "event_kind",
        "payload",
        "binding_digest",
    }
)
# Payload fields that mirror the frozen authorization identity one-for-one.
_PREPARED_IDENTITY_FIELDS = (
    "harness_attempt_id",
    "effect_id",
    "request_kind",
    "fiber_id",
    "episode_id",
    "episode_epoch",
    "attempt",
    "fence",
    "binding_digest",
    "request_digest",
    "input_digest",
)
_PREPARED_TARGET_FIELDS = (
    "profile",
    "build_id",
    "logical_artifact_id",
    "abi_version",
    "contract_digest",
    "descriptor_digest",
    "budget_digest",
)

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class AttemptIdentityError(Exception):
    """A record/identity field is missing, malformed, or not admitted."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        message = reason if not detail else f"{reason}: {detail}"
        super().__init__(message)


class HarnessAttemptError(Exception):
    """A durable admission read/write failed; admission is not retried."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        message = reason if not detail else f"{reason}: {detail}"
        super().__init__(message)


class _ProtocolViolation(Exception):
    """The SQL response is not the canonical closed response shape."""


class _CommitUnknown(Exception):
    """The commit result is unknown; the connection was discarded."""


# ---------------------------------------------------------------------------
# Decision closed set
# ---------------------------------------------------------------------------


class AttemptDecision(enum.StrEnum):
    """Closed admission decision set.  Only ``fresh`` may execute."""

    fresh = "fresh"
    replay = "replay"
    pending = "pending"
    unknown = "unknown"
    conflict = "conflict"
    stale = "stale"
    refused = "refused"
    integrity_error = "integrity_error"


DISPATCH_REQUEST_KIND = "dispatch"
S1_PROFILE = "s1_wasm"
S3_PROFILE = "s3_process"


def derive_attempt_id(effect_id: str, attempt: int, fence: int) -> str:
    """Return the Host-owned attempt id for an exact claim identity.

    This is the frozen derivation already used by
    ``HarnessGateway._extract_claim``; the caller may not override it.
    """

    name = ATTEMPT_ID_TEMPLATE.format(
        effect_id=effect_id, attempt=attempt, fence=fence,
    )
    return str(uuid.uuid5(ATTEMPT_ID_NAMESPACE, name))


# ---------------------------------------------------------------------------
# Frozen target identity
# ---------------------------------------------------------------------------


def _uuid(value: Any, label: str, *, nonzero: bool = False) -> str:
    try:
        return hp.validate_uuid_text(value, label=label, nonzero=nonzero)
    except hp.HarnessProtocolError as exc:
        raise AttemptIdentityError(REASON_INVALID_RECORD_FIELD, f"{label}: {exc}") from exc


def _digest(value: Any, label: str) -> str:
    try:
        return hp.validate_digest_hex(value, label=label)
    except hp.HarnessProtocolError as exc:
        raise AttemptIdentityError(REASON_INVALID_RECORD_FIELD, f"{label}: {exc}") from exc


@dataclass(frozen=True)
class FrozenTarget:
    """Frozen S1 execution target identity carried by every attempt event."""

    profile: str
    build_id: str
    logical_artifact_id: str
    abi_version: str
    contract_digest: str
    descriptor_digest: str
    budget_digest: str
    pin_id: str | None = None
    execution_lane: str = "g5"
    boundary_digest: str | None = None

    def __post_init__(self) -> None:
        if self.profile == S3_PROFILE:
            raise AttemptIdentityError(
                REASON_PROFILE_NOT_ADMITTED, "s3_process is not admitted in R1",
            )
        if self.profile != S1_PROFILE:
            raise AttemptIdentityError(
                REASON_INVALID_TARGET_FIELD, "profile must be s1_wasm",
            )
        _uuid(self.build_id, "build_id")
        _uuid(self.logical_artifact_id, "logical_artifact_id")
        if self.abi_version != hp.S1_ABI_VERSION:
            raise AttemptIdentityError(
                REASON_INVALID_TARGET_FIELD, "abi_version is not the S1 ABI",
            )
        _digest(self.contract_digest, "contract_digest")
        _digest(self.descriptor_digest, "descriptor_digest")
        _digest(self.budget_digest, "budget_digest")
        if self.pin_id is not None:
            _uuid(self.pin_id, "pin_id")
        if self.execution_lane not in EXECUTION_LANES:
            raise AttemptIdentityError(
                REASON_INVALID_TARGET_FIELD, "execution_lane must be g5 or v25",
            )
        if self.boundary_digest is not None:
            if self.execution_lane != "v25":
                raise AttemptIdentityError(
                    REASON_INVALID_TARGET_FIELD,
                    "boundary_digest is only allowed for the v25 execution lane",
                )
            _digest(self.boundary_digest, "boundary_digest")

    def as_record_fields(self) -> dict[str, Any]:
        return {
            "profile": self.profile,
            "build_id": self.build_id,
            "logical_artifact_id": self.logical_artifact_id,
            "abi_version": self.abi_version,
            "contract_digest": self.contract_digest,
            "descriptor_digest": self.descriptor_digest,
            "budget_digest": self.budget_digest,
            "pin_id": self.pin_id,
            "execution_lane": self.execution_lane,
            "boundary_digest": self.boundary_digest,
        }


# ---------------------------------------------------------------------------
# Attempt identity
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AttemptIdentity:
    """Frozen authorization identity of one Harness attempt."""

    harness_attempt_id: str
    effect_id: str
    attempt: int
    fence: int
    request_kind: str
    request_digest: str
    input_digest: str
    binding_digest: str
    fiber_id: str
    episode_id: str
    episode_epoch: int
    run_id: str | None
    generation: int | None
    target: FrozenTarget

    def __post_init__(self) -> None:
        _uuid(self.harness_attempt_id, "harness_attempt_id")
        _uuid(self.effect_id, "effect_id", nonzero=True)
        if type(self.attempt) is not int or not 1 <= self.attempt <= hp.UINT53_MAX:
            raise AttemptIdentityError(
                REASON_INVALID_RECORD_FIELD, "attempt must be a positive Uint53",
            )
        if type(self.fence) is not int or not 0 <= self.fence <= self.attempt:
            raise AttemptIdentityError(
                REASON_INVALID_RECORD_FIELD, "fence must be between 0 and attempt",
            )
        if type(self.request_kind) is not str or self.request_kind not in hp.REQUEST_KINDS:
            raise AttemptIdentityError(
                REASON_INVALID_RECORD_FIELD, "request_kind is not a closed kind",
            )
        _digest(self.request_digest, "request_digest")
        _digest(self.input_digest, "input_digest")
        _digest(self.binding_digest, "binding_digest")
        _uuid(self.fiber_id, "fiber_id")
        _uuid(self.episode_id, "episode_id")
        if type(self.episode_epoch) is not int:
            raise AttemptIdentityError(
                REASON_MISSING_EPISODE_EPOCH, "episode_epoch is required",
            )
        if not 1 <= self.episode_epoch <= hp.UINT53_MAX:
            raise AttemptIdentityError(
                REASON_INVALID_EPISODE_EPOCH, "episode_epoch must be >= 1",
            )
        if (self.run_id is None) != (self.generation is None):
            raise AttemptIdentityError(
                REASON_INVALID_RECORD_FIELD,
                "run_id and generation must appear together",
            )
        if self.run_id is not None:
            _uuid(self.run_id, "run_id")
            if (
                type(self.generation) is not int
                or not 0 <= self.generation <= hp.UINT53_MAX
            ):
                raise AttemptIdentityError(
                    REASON_INVALID_RECORD_FIELD, "generation must be a Uint53",
                )
        if not isinstance(self.target, FrozenTarget):
            raise AttemptIdentityError(
                REASON_INVALID_TARGET_FIELD, "target must be a FrozenTarget",
            )

    @property
    def derived_attempt_id(self) -> str:
        return derive_attempt_id(self.effect_id, self.attempt, self.fence)

    @classmethod
    def from_record(cls, record: Mapping[str, Any]) -> "AttemptIdentity":
        """Re-derive and validate the identity from an attempt record."""

        if not isinstance(record, Mapping):
            raise AttemptIdentityError(
                REASON_INVALID_RECORD_FIELD, "record must be a mapping",
            )

        def field(name: str, reason: str = REASON_MISSING_RECORD_FIELD) -> Any:
            value = record.get(name)
            if value is None:
                raise AttemptIdentityError(reason, name)
            return value

        episode_epoch = record.get("episode_epoch")
        if episode_epoch is None:
            raise AttemptIdentityError(REASON_MISSING_EPISODE_EPOCH, "episode_epoch")
        generation = record.get("generation")
        if generation is None:
            generation = record.get("driving_generation")
        target = FrozenTarget(
            profile=field("profile", REASON_MISSING_TARGET_FIELD),
            build_id=field("build_id", REASON_MISSING_TARGET_FIELD),
            logical_artifact_id=field(
                "logical_artifact_id", REASON_MISSING_TARGET_FIELD,
            ),
            abi_version=field("abi_version", REASON_MISSING_TARGET_FIELD),
            contract_digest=field("contract_digest", REASON_MISSING_TARGET_FIELD),
            descriptor_digest=field("descriptor_digest", REASON_MISSING_TARGET_FIELD),
            budget_digest=field("budget_digest", REASON_MISSING_TARGET_FIELD),
            pin_id=record.get("pin_id"),
            execution_lane=record.get("execution_lane") or "g5",
            boundary_digest=record.get("boundary_digest"),
        )
        return cls(
            harness_attempt_id=field("harness_attempt_id"),
            effect_id=field("effect_id"),
            attempt=field("attempt"),
            fence=field("fence"),
            request_kind=field("request_kind"),
            request_digest=field("request_digest"),
            input_digest=field("input_digest"),
            binding_digest=field("binding_digest"),
            fiber_id=field("fiber_id"),
            episode_id=field("episode_id"),
            episode_epoch=episode_epoch,
            run_id=record.get("run_id"),
            generation=generation,
            target=target,
        )


# ---------------------------------------------------------------------------
# Common attempt record
# ---------------------------------------------------------------------------


def _validate_event_kinds(event_kinds: Sequence[str]) -> tuple[str, ...]:
    if isinstance(event_kinds, str) or not isinstance(event_kinds, Sequence):
        raise AttemptIdentityError(
            REASON_INVALID_RECORD_FIELD, "event_kinds must be a sequence",
        )
    kinds = tuple(event_kinds)
    if not kinds:
        raise AttemptIdentityError(
            REASON_INVALID_RECORD_FIELD, "event_kinds must not be empty",
        )
    if len(set(kinds)) != len(kinds):
        raise AttemptIdentityError(
            REASON_INVALID_RECORD_FIELD, "event_kinds contains a duplicate kind",
        )
    for kind in kinds:
        if type(kind) is not str or kind not in SUPPORTED_EVENT_KINDS:
            raise AttemptIdentityError(
                REASON_INVALID_RECORD_FIELD, f"unsupported event kind {kind!r}",
            )
    return kinds


def build_attempt_record(
    identity: AttemptIdentity,
    *,
    event_kinds: Sequence[str] = (PREPARED_EVENT,),
    state_revision: int = 0,
    state_digest: str | None = None,
    supersedes_attempt_id: str | None = None,
    outcome: str | None = None,
    audit_only: bool | None = None,
    output_digest: str | None = None,
    reason_code: str | None = None,
    debt_id: str | None = None,
    debt_kind: str | None = None,
    step_execution_id: str | None = None,
    response_digest: str | None = None,
    receipt_digest: str | None = None,
    state_revision_after: int | None = None,
    state_digest_after: str | None = None,
) -> dict[str, Any]:
    """Build the one common attempt record for every Harness event stage.

    R1-01 passes only the identity and uses the default ``prepared`` event kind.
    R1-02 adds ``dispatched``/``settled``/``unknown`` through the same function:
    identity and target fields are defined once, and the stage fields are the
    optional keyword arguments below.  ``HarnessAttemptRecorder`` accepts this
    record unchanged.
    """

    if not isinstance(identity, AttemptIdentity):
        raise AttemptIdentityError(
            REASON_INVALID_RECORD_FIELD, "identity must be an AttemptIdentity",
        )
    kinds = _validate_event_kinds(event_kinds)
    if type(state_revision) is not int or state_revision < 0:
        raise AttemptIdentityError(
            REASON_INVALID_RECORD_FIELD, "state_revision must be a non-negative int",
        )
    record: dict[str, Any] = {
        "harness_attempt_id": identity.harness_attempt_id,
        "effect_id": identity.effect_id,
        "request_kind": identity.request_kind,
        "fiber_id": identity.fiber_id,
        "episode_id": identity.episode_id,
        "episode_epoch": identity.episode_epoch,
        "attempt": identity.attempt,
        "fence": identity.fence,
        "binding_digest": identity.binding_digest,
        "request_digest": identity.request_digest,
        "input_digest": identity.input_digest,
        "run_id": identity.run_id,
        "generation": identity.generation,
        "state_revision": state_revision,
        "event_kinds": kinds,
    }
    record.update(identity.target.as_record_fields())
    optional = {
        "state_digest": state_digest,
        "supersedes_attempt_id": supersedes_attempt_id,
        "outcome": outcome,
        "audit_only": audit_only,
        "output_digest": output_digest,
        "reason_code": reason_code,
        "debt_id": debt_id,
        "debt_kind": debt_kind,
        "step_execution_id": step_execution_id,
        "response_digest": response_digest,
        "receipt_digest": receipt_digest,
        "state_revision_after": state_revision_after,
        "state_digest_after": state_digest_after,
    }
    for name, value in optional.items():
        if value is not None:
            record[name] = value
    return record


# ---------------------------------------------------------------------------
# Pure mapping / classification
# ---------------------------------------------------------------------------


def classify_fold(fold: Mapping[str, Any] | None) -> AttemptDecision:
    """Classify a ``harness_attempt_fold`` result.

    ``prepared`` -> pending; ``dispatched`` -> unknown; ``completed`` with a
    settled outcome -> replay; terminal ``unknown`` -> unknown; anything
    inconsistent -> integrity_error.
    """

    if not isinstance(fold, Mapping):
        return AttemptDecision.integrity_error
    if fold.get("integrity_error") is True:
        return AttemptDecision.integrity_error
    state = fold.get("execution_state")
    if state == "prepared":
        return AttemptDecision.pending
    if state in {"dispatched", "inverse_started"}:
        return AttemptDecision.unknown
    if state == "unknown":
        return AttemptDecision.unknown
    if state == "completed":
        outcome = fold.get("outcome")
        if isinstance(outcome, str) and outcome in SETTLEMENT_OUTCOMES:
            return AttemptDecision.replay
    return AttemptDecision.integrity_error


def map_disposition(
    disposition: str,
    reason: str | None = None,
    *,
    fold: Mapping[str, Any] | None = None,
) -> tuple[AttemptDecision, str | None]:
    """Map a ``harness_event_append`` disposition to a decision and reason."""

    if disposition == "committed":
        return AttemptDecision.fresh, None
    if disposition == "replay":
        decision = classify_fold(fold)
        if decision is AttemptDecision.replay:
            return decision, REASON_SETTLED
        if decision is AttemptDecision.pending:
            return decision, REASON_ATTEMPT_PENDING
        if decision is AttemptDecision.unknown:
            return decision, REASON_ATTEMPT_UNKNOWN
        return AttemptDecision.integrity_error, REASON_INTEGRITY_ERROR
    if disposition == "conflict":
        return AttemptDecision.conflict, REASON_EVENT_CONFLICT
    if disposition == "stale":
        return AttemptDecision.stale, REASON_STALE_CLAIM
    if disposition == "refused":
        if reason == REASON_INTEGRITY_ERROR:
            return AttemptDecision.integrity_error, REASON_INTEGRITY_ERROR
        return AttemptDecision.refused, reason or REASON_INVALID_REQUEST
    return AttemptDecision.integrity_error, REASON_INTEGRITY_ERROR


# ---------------------------------------------------------------------------
# Prepared request / record agreement
# ---------------------------------------------------------------------------


def _as_bytes(value: Any) -> bytes | None:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        return bytes(value)
    return None


def _json_document(value: Any) -> Any:
    if isinstance(value, Mapping):
        return dict(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        return json.loads(bytes(value).decode("utf-8"))
    if isinstance(value, str):
        return json.loads(value)
    return value


def verify_prepared_request(
    identity: AttemptIdentity,
    prepared_request: Any,
) -> str | None:
    """Return a refusal reason when the prepared bytes do not match the record.

    The bytes must be canonical ``harness.prepared`` append bytes for exactly
    this identity at ``expected_entity_seq=0``.  A mismatch would let a caller
    admit a different attempt than the one it later executes, so it is refused
    before any database call.
    """

    raw = _as_bytes(prepared_request)
    if raw is None or not raw:
        return REASON_INVALID_REQUEST
    try:
        document = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return REASON_INVALID_REQUEST
    if not isinstance(document, Mapping):
        return REASON_INVALID_REQUEST
    try:
        canonical = canonical_json_bytes(dict(document))
    except Exception:  # noqa: BLE001 - malformed payload is a refusal
        return REASON_INVALID_REQUEST
    if canonical != raw:
        return REASON_INVALID_REQUEST
    if set(document) != _PREPARED_REQUEST_KEYS:
        return REASON_INVALID_REQUEST
    if document.get("v") != 1 or document.get("operation") != "append":
        return REASON_INVALID_REQUEST
    if document.get("event_kind") != PREPARED_EVENT:
        return REASON_INVALID_REQUEST
    if document.get("expected_entity_seq") != 0:
        return REASON_INVALID_REQUEST
    if document.get("effect_id") != identity.effect_id:
        return REASON_INVALID_REQUEST
    if document.get("harness_attempt_id") != identity.harness_attempt_id:
        return REASON_INVALID_REQUEST
    if document.get("binding_digest") != identity.binding_digest:
        return REASON_INVALID_REQUEST
    payload = document.get("payload")
    if not isinstance(payload, Mapping):
        return REASON_INVALID_REQUEST
    for name in _PREPARED_IDENTITY_FIELDS:
        if payload.get(name) != getattr(identity, name):
            return REASON_INVALID_REQUEST
    if payload.get("run_id") != identity.run_id:
        return REASON_INVALID_REQUEST
    if payload.get("driving_generation") != identity.generation:
        return REASON_INVALID_REQUEST
    target_fields = identity.target.as_record_fields()
    for name in _PREPARED_TARGET_FIELDS:
        if payload.get(name) != target_fields[name]:
            return REASON_INVALID_REQUEST
    if payload.get("pin_id") != target_fields["pin_id"]:
        return REASON_INVALID_REQUEST
    return None


# ---------------------------------------------------------------------------
# Admission result
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AdmissionResult:
    """The closed admission verdict plus its durable evidence."""

    decision: AttemptDecision
    reason: str | None
    attempt_id: str | None = None
    disposition: str | None = None
    entity_seq: int | None = None
    global_seq: int | None = None
    event_id: str | None = None
    fold: Mapping[str, Any] | None = None
    effect_state: Mapping[str, Any] | None = None
    pre_boundary_not_sent: bool = False

    @property
    def may_execute(self) -> bool:
        """True only for the single committed writer of the prepared slot."""

        return self.decision is AttemptDecision.fresh


def _refused(
    reason: str,
    *,
    attempt_id: str | None = None,
    pre_boundary_not_sent: bool = False,
    disposition: str | None = None,
    effect_state: Mapping[str, Any] | None = None,
) -> AdmissionResult:
    return AdmissionResult(
        decision=AttemptDecision.refused,
        reason=reason,
        attempt_id=attempt_id,
        disposition=disposition,
        effect_state=effect_state,
        pre_boundary_not_sent=pre_boundary_not_sent,
    )


# ---------------------------------------------------------------------------
# Committed outcome (D5)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CommittedOutcome:
    """The already committed ``effects.outcome`` bound to the terminal event."""

    effect_status: str
    attempt: int
    fence: int
    terminal_outcome: str
    value: Mapping[str, Any] | None
    error_code: str | None
    output_digest: str | None
    receipt_digest: str | None
    outcome_digest: str | None
    outcome: Mapping[str, Any] | None
    reason_code: str | None
    step_execution_id: str | None


def _canonical_digest(value: Any) -> str | None:
    try:
        return hashlib.sha256(canonical_json_bytes(value)).hexdigest()
    except Exception:  # noqa: BLE001 - not canonical JSON
        return None


def _find_error_code(outcome: Any) -> str | None:
    paths = (
        ("body", "result", "output", "error", "code"),
        ("body", "result", "error", "code"),
        ("body", "error", "code"),
        ("output", "error", "code"),
        ("error", "code"),
    )
    for path in paths:
        node: Any = outcome
        for key in path:
            if not isinstance(node, Mapping) or key not in node:
                node = None
                break
            node = node[key]
        if isinstance(node, str) and node:
            return node
    return None


# ---------------------------------------------------------------------------
# SQL admission
# ---------------------------------------------------------------------------


class SqlAttemptAdmission:
    """Durable T1 admission over one writer connection.

    The connection must be idle when a method is called: admission owns its
    transaction and commits or rolls back exactly once per call.
    """

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self._discarded = False
        self._rejection_reason: str | None = None
        self._rejection_detail: str | None = None

    # -- public state -----------------------------------------------------

    @property
    def discarded(self) -> bool:
        """True once an error forced the connection to be dropped."""

        return self._discarded

    @property
    def rejection_reason(self) -> str | None:
        """Diagnostic reason of the most recent committed-outcome read."""

        return self._rejection_reason

    @property
    def rejection_detail(self) -> str | None:
        """Exact non-authoritative detail behind :attr:`rejection_reason`."""

        return self._rejection_detail

    def close(self) -> None:
        if self._discarded:
            return
        self._discarded = True
        try:
            self._connection.close()
        except Exception:  # noqa: BLE001 - closing must never raise
            pass

    # -- transaction helpers ---------------------------------------------

    def _idle(self) -> bool:
        return transaction_status(self._connection) == TRANSACTION_STATUS_IDLE

    def _commit(self) -> None:
        try:
            self._connection.commit()
        except Exception as exc:  # noqa: BLE001 - commit result is unknown
            self._discard()
            raise _CommitUnknown(str(exc)) from exc

    def _rollback(self) -> bool:
        try:
            self._connection.rollback()
        except Exception:  # noqa: BLE001 - discard instead of retrying
            self._discard()
            return False
        return True

    def _discard(self) -> None:
        self._rollback()
        if not self._discarded:
            self._discarded = True
            try:
                self._connection.close()
            except Exception:  # noqa: BLE001 - close must never raise
                pass

    # -- response decoding -----------------------------------------------

    @staticmethod
    def _response(raw: Any) -> dict[str, Any]:
        try:
            document = _json_document(raw)
        except (UnicodeDecodeError, ValueError) as exc:
            raise _ProtocolViolation("response") from exc
        if not isinstance(document, Mapping):
            raise _ProtocolViolation("response")
        disposition = document.get("disposition")
        if disposition not in APPEND_DISPOSITIONS:
            raise _ProtocolViolation("disposition")
        reason = document.get("reason")
        if reason is not None and type(reason) is not str:
            raise _ProtocolViolation("reason")
        for name in ("entity_seq", "global_seq"):
            value = document.get(name)
            if value is not None and type(value) is not int:
                raise _ProtocolViolation(name)
        event_id = document.get("event_id")
        if event_id is not None and type(event_id) is not str:
            raise _ProtocolViolation("event_id")
        return {
            "disposition": disposition,
            "reason": reason,
            "entity_seq": document.get("entity_seq"),
            "global_seq": document.get("global_seq"),
            "event_id": event_id,
        }

    @staticmethod
    def _fold(raw: Any) -> dict[str, Any]:
        try:
            document = _json_document(raw)
        except (UnicodeDecodeError, ValueError) as exc:
            raise _ProtocolViolation("fold") from exc
        if not isinstance(document, Mapping):
            raise _ProtocolViolation("fold")
        return dict(document)

    # -- admission -------------------------------------------------------

    def admit(
        self,
        record: Mapping[str, Any],
        prepared_request: Any,
        *,
        pre_boundary_not_sent: bool = False,
        claim_owner: str | None = None,
    ) -> AdmissionResult:
        """Run T1 for one attempt record; the caller executes only on ``fresh``.

        ``claim_owner`` defaults to ``session_user`` (Cordis claims record
        ``claim_owner = session_user``).  A caller that already holds the
        trusted claim token should pass ``claim["owner"]``; a mismatch is
        ``stale`` and rolls the prepared insert back.
        """

        attempt_id = (
            record.get("harness_attempt_id")
            if isinstance(record, Mapping)
            else None
        )
        pre_boundary = pre_boundary_not_sent is True or (
            isinstance(record, Mapping)
            and record.get("pre_boundary_not_sent") is True
        )
        if pre_boundary:
            # Plan D2 step 3: answer before admission; write no prepared event.
            return _refused(
                REASON_PRE_BOUNDARY_NOT_SENT,
                attempt_id=attempt_id,
                pre_boundary_not_sent=True,
            )
        if self._discarded:
            return _refused(REASON_ADMISSION_ERROR, attempt_id=attempt_id)
        try:
            identity = AttemptIdentity.from_record(record)
        except AttemptIdentityError as exc:
            return _refused(exc.reason, attempt_id=attempt_id)
        if identity.request_kind != DISPATCH_REQUEST_KIND:
            return _refused(
                REASON_OPERATION_NOT_ALLOWED,
                attempt_id=identity.harness_attempt_id,
            )
        if identity.harness_attempt_id != identity.derived_attempt_id:
            # D6: the caller may not replace the Host-derived identity.
            return _refused(
                REASON_ATTEMPT_CONFLICT, attempt_id=identity.harness_attempt_id,
            )
        mismatch = verify_prepared_request(identity, prepared_request)
        if mismatch is not None:
            return _refused(mismatch, attempt_id=identity.harness_attempt_id)
        if not self._idle():
            return _refused(
                REASON_ADMISSION_NOT_IDLE, attempt_id=identity.harness_attempt_id,
            )
        payload = bytes(_as_bytes(prepared_request) or b"")
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(APPEND_SQL, (payload,))
                row = cursor.fetchone()
                response = self._response(row[0] if row else None)
                disposition = response["disposition"]
                if disposition == "committed":
                    return self._fresh(cursor, identity, response, claim_owner)
                if disposition == "replay":
                    cursor.execute(FOLD_SQL, (identity.harness_attempt_id,))
                    fold_row = cursor.fetchone()
                    fold = self._fold(fold_row[0] if fold_row else None)
                    self._commit()
                    decision, reason = map_disposition(
                        "replay", response["reason"], fold=fold,
                    )
                    return AdmissionResult(
                        decision=decision,
                        reason=reason,
                        attempt_id=identity.harness_attempt_id,
                        disposition=disposition,
                        entity_seq=response["entity_seq"],
                        global_seq=response["global_seq"],
                        event_id=response["event_id"],
                        fold=fold,
                    )
                if not self._rollback():
                    return _refused(
                        REASON_ADMISSION_ERROR,
                        attempt_id=identity.harness_attempt_id,
                    )
                decision, reason = map_disposition(
                    disposition, response["reason"], fold=None,
                )
                return AdmissionResult(
                    decision=decision,
                    reason=reason,
                    attempt_id=identity.harness_attempt_id,
                    disposition=disposition,
                    entity_seq=response["entity_seq"],
                    global_seq=response["global_seq"],
                    event_id=response["event_id"],
                )
        except _CommitUnknown:
            return _refused(
                REASON_COMMIT_UNKNOWN, attempt_id=identity.harness_attempt_id,
            )
        except Exception:
            self._discard()
            return _refused(
                REASON_ADMISSION_ERROR, attempt_id=identity.harness_attempt_id,
            )
        except BaseException:
            self._discard()
            raise

    def _fresh(
        self,
        cursor: Any,
        identity: AttemptIdentity,
        response: Mapping[str, Any],
        claim_owner: str | None,
    ) -> AdmissionResult:
        """Re-check the effect claim in the append transaction, then commit."""

        if response["entity_seq"] != 1:
            if not self._rollback():
                return _refused(
                    REASON_ADMISSION_ERROR, attempt_id=identity.harness_attempt_id,
                )
            return AdmissionResult(
                decision=AttemptDecision.integrity_error,
                reason=REASON_INTEGRITY_ERROR,
                attempt_id=identity.harness_attempt_id,
                disposition=response["disposition"],
            )
        cursor.execute(EFFECT_CLAIM_SQL, (identity.effect_id,))
        row = cursor.fetchone()
        state = self._claim_state(row)
        if state is None:
            if not self._rollback():
                return _refused(
                    REASON_ADMISSION_ERROR, attempt_id=identity.harness_attempt_id,
                )
            return _refused(
                REASON_STATE_CONFLICT, attempt_id=identity.harness_attempt_id,
            )
        problem = self._claim_mismatch(state, identity, claim_owner)
        if problem is not None:
            if not self._rollback():
                return _refused(
                    REASON_ADMISSION_ERROR, attempt_id=identity.harness_attempt_id,
                )
            decision, reason = problem
            return AdmissionResult(
                decision=decision,
                reason=reason,
                attempt_id=identity.harness_attempt_id,
                disposition=response["disposition"],
                effect_state=state,
            )
        self._commit()
        return AdmissionResult(
            decision=AttemptDecision.fresh,
            reason=None,
            attempt_id=identity.harness_attempt_id,
            disposition=response["disposition"],
            entity_seq=response["entity_seq"],
            global_seq=response["global_seq"],
            event_id=response["event_id"],
            effect_state=state,
        )

    @staticmethod
    def _claim_state(row: Any) -> dict[str, Any] | None:
        if row is None or len(row) < 5:
            return None
        if row[0] is None or row[4] is None:
            return None
        return {
            "status": row[0],
            "attempt": int(row[1]),
            "fence": int(row[2]),
            "claim_owner": row[3],
            "session_user": row[4],
        }

    @staticmethod
    def _claim_mismatch(
        state: Mapping[str, Any],
        identity: AttemptIdentity,
        claim_owner: str | None,
    ) -> tuple[AttemptDecision, str] | None:
        if state["status"] != "claimed":
            reason = (
                REASON_EFFECT_TERMINAL
                if state["status"] in EFFECT_TERMINAL_STATUSES
                else REASON_STATE_CONFLICT
            )
            return AttemptDecision.refused, reason
        if (
            state["attempt"] != identity.attempt
            or state["fence"] != identity.fence
        ):
            return AttemptDecision.stale, REASON_STALE_CLAIM
        expected_owner = claim_owner if claim_owner is not None else state["session_user"]
        if state["claim_owner"] != expected_owner:
            return AttemptDecision.stale, REASON_STALE_CLAIM
        return None

    # -- read-only fold --------------------------------------------------

    def refold(self, attempt_id: str) -> dict[str, Any]:
        """Read the attempt fold in its own transaction (read-only)."""

        if self._discarded:
            raise HarnessAttemptError(REASON_ADMISSION_ERROR, "connection_discarded")
        if not self._idle():
            raise HarnessAttemptError(REASON_ADMISSION_NOT_IDLE, "refold")
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(FOLD_SQL, (attempt_id,))
                row = cursor.fetchone()
                fold = self._fold(row[0] if row else None)
            self._commit()
            return fold
        except _CommitUnknown:
            raise
        except HarnessAttemptError:
            raise
        except Exception as exc:
            self._discard()
            raise HarnessAttemptError(REASON_ADMISSION_ERROR, str(exc)) from exc
        except BaseException:
            self._discard()
            raise

    def read_terminal_payload(self, attempt_id: str) -> Mapping[str, Any] | None:
        """Read the committed terminal event payload (D5 step 2 input)."""

        if self._discarded:
            raise HarnessAttemptError(REASON_ADMISSION_ERROR, "connection_discarded")
        if not self._idle():
            raise HarnessAttemptError(REASON_ADMISSION_NOT_IDLE, "read_terminal_payload")
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(TERMINAL_PAYLOAD_SQL, (attempt_id,))
                row = cursor.fetchone()
            self._commit()
        except _CommitUnknown:
            raise
        except Exception as exc:
            self._discard()
            raise HarnessAttemptError(REASON_ADMISSION_ERROR, str(exc)) from exc
        except BaseException:
            self._discard()
            raise
        if row is None or row[0] is None:
            return None
        try:
            payload = _json_document(row[0])
        except (UnicodeDecodeError, ValueError):
            return None
        return payload if isinstance(payload, Mapping) else None

    # -- committed outcome (D5) ------------------------------------------

    def read_committed_outcome(
        self,
        effect_id: str,
        attempt: int,
        fence: int,
        terminal_payload: Mapping[str, Any] | None,
    ) -> CommittedOutcome | None:
        """Read the committed effect outcome bound to the terminal event.

        Returns ``None`` -- never a synthesized response -- when the outcome
        cannot be losslessly bound.  :attr:`rejection_reason` is then
        ``replay_unavailable`` and :attr:`rejection_detail` names the exact
        failed binding.
        """

        self._rejection_reason = None
        self._rejection_detail = None

        def unavailable(detail: str) -> None:
            self._rejection_reason = REASON_REPLAY_UNAVAILABLE
            self._rejection_detail = detail

        if self._discarded:
            unavailable("connection_discarded")
            return None
        if not isinstance(terminal_payload, Mapping):
            unavailable("terminal_payload_invalid")
            return None
        terminal_outcome = terminal_payload.get("outcome")
        if (
            not isinstance(terminal_outcome, str)
            or terminal_outcome not in SETTLEMENT_OUTCOMES
        ):
            unavailable("terminal_outcome_invalid")
            return None
        terminal_output_digest = terminal_payload.get("output_digest")
        terminal_receipt_digest = terminal_payload.get("receipt_digest")
        terminal_reason = terminal_payload.get("reason_code")
        step_execution_id = terminal_payload.get("step_execution_id")
        if not self._idle():
            unavailable("connection_not_idle")
            return None
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(EFFECT_OUTCOME_SQL, (effect_id,))
                row = cursor.fetchone()
            self._commit()
        except _CommitUnknown:
            unavailable("commit_unknown")
            return None
        except Exception:
            self._discard()
            unavailable("admission_error")
            return None
        except BaseException:
            self._discard()
            raise
        if row is None or len(row) < 5:
            unavailable("effect_missing")
            return None
        status, row_attempt, row_fence, outcome, outcome_digest = row
        if status != terminal_outcome:
            unavailable("effect_status_mismatch")
            return None
        if int(row_attempt) != int(attempt) or int(row_fence) != int(fence):
            unavailable("authorization_mismatch")
            return None
        if status in {"succeeded", "failed"}:
            if not isinstance(outcome, Mapping):
                unavailable("outcome_missing")
                return None
            digest = _canonical_digest(dict(outcome))
            if digest is None:
                unavailable("outcome_not_canonical")
                return None
            if digest != outcome_digest:
                unavailable("outcome_digest_mismatch")
                return None
        elif outcome is not None or outcome_digest is not None:
            unavailable("unexpected_outcome")
            return None
        if terminal_receipt_digest is not None:
            if terminal_receipt_digest != outcome_digest:
                unavailable("receipt_digest_mismatch")
                return None
        if status == "succeeded":
            body = outcome.get("body") if isinstance(outcome, Mapping) else None
            result = body.get("result") if isinstance(body, Mapping) else None
            if not isinstance(result, Mapping):
                unavailable("result_unavailable")
                return None
            recomputed = _canonical_digest(dict(result))
            if recomputed is None:
                unavailable("output_not_canonical")
                return None
            try:
                recomputed_output = hp.output_digest(
                    canonical_json_bytes(dict(result)),
                )
            except Exception:  # noqa: BLE001 - output bytes are unavailable
                unavailable("output_digest_unavailable")
                return None
            if not isinstance(terminal_output_digest, str):
                unavailable("output_digest_missing")
                return None
            if recomputed_output != terminal_output_digest:
                unavailable("output_digest_mismatch")
                return None
            self._rejection_reason = None
            return CommittedOutcome(
                effect_status=status,
                attempt=int(row_attempt),
                fence=int(row_fence),
                terminal_outcome=terminal_outcome,
                value=dict(result),
                error_code=None,
                output_digest=recomputed_output,
                receipt_digest=terminal_receipt_digest,
                outcome_digest=outcome_digest,
                outcome=dict(outcome),
                reason_code=terminal_reason,
                step_execution_id=step_execution_id,
            )
        if status == "failed":
            if not isinstance(terminal_reason, str):
                unavailable("reason_code_missing")
                return None
            code = _find_error_code(dict(outcome) if isinstance(outcome, Mapping) else None)
            if code is None:
                unavailable("error_code_unavailable")
                return None
            if code != terminal_reason:
                unavailable("reason_code_mismatch")
                return None
            self._rejection_reason = None
            return CommittedOutcome(
                effect_status=status,
                attempt=int(row_attempt),
                fence=int(row_fence),
                terminal_outcome=terminal_outcome,
                value=None,
                error_code=code,
                output_digest=None,
                receipt_digest=terminal_receipt_digest,
                outcome_digest=outcome_digest,
                outcome=dict(outcome),
                reason_code=terminal_reason,
                step_execution_id=step_execution_id,
            )
        # not_sent / cancelled / unknown: the outcome column is NULL by
        # constraint, so only the committed status and identity can bind.
        self._rejection_reason = None
        return CommittedOutcome(
            effect_status=status,
            attempt=int(row_attempt),
            fence=int(row_fence),
            terminal_outcome=terminal_outcome,
            value=None,
            error_code=None,
            output_digest=None,
            receipt_digest=terminal_receipt_digest,
            outcome_digest=outcome_digest,
            outcome=None,
            reason_code=terminal_reason,
            step_execution_id=step_execution_id,
        )


__all__ = [
    "ATTEMPT_ID_NAMESPACE",
    "ATTEMPT_ID_TEMPLATE",
    "APPEND_SQL",
    "EFFECT_CLAIM_SQL",
    "EFFECT_OUTCOME_SQL",
    "FOLD_SQL",
    "TERMINAL_PAYLOAD_SQL",
    "APPEND_DISPOSITIONS",
    "EFFECT_TERMINAL_STATUSES",
    "DISPATCH_REQUEST_KIND",
    "REASON_PRE_BOUNDARY_NOT_SENT",
    "REASON_ATTEMPT_CONFLICT",
    "REASON_EVENT_CONFLICT",
    "REASON_STALE_CLAIM",
    "REASON_EFFECT_TERMINAL",
    "REASON_STATE_CONFLICT",
    "REASON_INTEGRITY_ERROR",
    "REASON_ADMISSION_ERROR",
    "REASON_COMMIT_UNKNOWN",
    "REASON_ADMISSION_NOT_IDLE",
    "REASON_ATTEMPT_PENDING",
    "REASON_ATTEMPT_UNKNOWN",
    "REASON_SETTLED",
    "REASON_REPLAY_UNAVAILABLE",
    "REASON_INVALID_REQUEST",
    "REASON_INVALID_TRANSITION",
    "REASON_SEQUENCE_GAP",
    "REASON_TERMINAL_IMMUTABLE",
    "REASON_STREAM_SEALED",
    "REASON_PROJECTION_UNAVAILABLE",
    "REASON_OPERATION_NOT_ALLOWED",
    "REASON_PROFILE_NOT_ADMITTED",
    "REASON_MISSING_EPISODE_EPOCH",
    "REASON_INVALID_EPISODE_EPOCH",
    "REASON_MISSING_RECORD_FIELD",
    "REASON_INVALID_RECORD_FIELD",
    "REASON_MISSING_TARGET_FIELD",
    "REASON_INVALID_TARGET_FIELD",
    "AttemptDecision",
    "AttemptIdentity",
    "AttemptIdentityError",
    "HarnessAttemptError",
    "FrozenTarget",
    "AdmissionResult",
    "CommittedOutcome",
    "derive_attempt_id",
    "build_attempt_record",
    "classify_fold",
    "map_disposition",
    "verify_prepared_request",
    "SqlAttemptAdmission",
]
