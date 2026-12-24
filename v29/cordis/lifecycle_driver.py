"""Bounded production driver for local Cordis lifecycle/recovery work.

The driver consumes scanner candidates, revalidates them in the same Cordis G
transaction as the write, and executes at most one frozen ``advance`` per step.
It contains no reducer and performs no direct domain DML.  Debt rows are
observational inputs only: operator ``debt_resolve`` remains the sole resolution
authority and the driver never auto-resolves, redispatches, or replays unknown
external work.
"""
from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any

from v29.contracts.envelope import SAFE_INTEGER_MAX, canonical_digest, canonical_json_bytes
from v29.contracts.errors import CanonicalJSONError
from v29.cordis.dispose_driver import CordisDisposeDriver
from v29.cordis.dispose_scanner import CordisDisposeScanner
from v29.cordis.lifecycle_scanner import (
    LifecycleCandidate,
    derive_lifecycle_control_anchor,
)
from v29.cordis.sql_command_port import (
    COMMAND_ERROR_CODES,
    COMMAND_EXECUTE_SQL,
    CORDIS_G_LOCK_ACQUIRE_SQL,
    CORDIS_G_LOCK_PROOF_SQL,
    SqlCommandPort,
    _LockedCommandExecution,
    command_effect_id,
    validate_command_response,
)
from v29.cordis.sql_port_boundary import (
    MAX_WIRE_BYTES,
    TRANSACTION_STATUS_IDLE,
    PortError,
    classify_precommit_error,
    ensure_idle_connection,
    parse_wire_bytes,
    require_uuid_text,
    transaction_status,
)
from v29.cordis.sql_query_port import SET_TRANSACTION_READ_ONLY_SQL, verify_query_observer
from v29.cordis.upgrade_switch import UpgradeSwitchDriver

LIFECYCLE_DRIVER_CONSTRUCT_OPERATION = "lifecycle_driver.construct"
LIFECYCLE_DRIVER_STEP_OPERATION = "lifecycle_driver.step"
LIFECYCLE_DRIVER_RUN_OPERATION = "lifecycle_driver.run_once"
LIFECYCLE_DRIVER_OBSERVE_OPERATION = "lifecycle_driver.observe"
LIFECYCLE_KEY_PREFIX = "cordis/g2-lifecycle/v1"

STEP_OUTCOMES = frozenset({"idle", "progressed", "replay", "deferred", "refused", "unknown", "observed", "complete"})
RUN_OUTCOMES = frozenset({"idle", "progressed", "replay", "deferred", "refused", "unknown", "blocked"})
RECOVERABLE_MODES = frozenset({"emit", "parallel", "serial", "bail", "waterfall"})
BLOCKING_DEBT_STATES = frozenset({"open", "reconciling", "accepted_unknown"})
LISTENER_RECOVERY_PROOFS = frozenset({"worker_crash", "lost_result", "unacknowledged_outcome"})
HEX64_LOWER = re.compile(r"^[0-9a-f]{64}$")

COMMAND_EFFECT_SQL = (
    "SELECT kind,status,parent_effect_id::text,ordinal,input,input_digest,request_actor,"
    "attempt,fence,claim_owner,(lease_until IS NOT NULL),(settled_at IS NOT NULL),outcome_digest "
    "FROM v29_cordis.effects WHERE effect_id=%s::uuid"
)
COMMAND_RECEIPT_SQL = (
    "SELECT verb,effect_id::text,request_canonical_bytes,request_digest,response_envelope,request_state "
    "FROM v29_cordis.requests WHERE principal=%s AND request_key=%s"
)
CONTROL_REVALIDATE_SQL = (
    "SELECT f.install_id::text,f.scope_id::text,f.want_on,f.control_seq,f.current_episode_id::text,"
    "(f.retire_started_at IS NOT NULL),(f.dispose_requested_at IS NOT NULL),(f.disposed_at IS NOT NULL),"
    "i.state,ep.state,(ep.closed_at IS NOT NULL),"
    "f.failure->'control_seq',(SELECT count(*) FROM v29_cordis.effects x WHERE x.fiber_id=f.fiber_id AND x.kind='command_reconcile' "
    "AND x.status IN ('ready','claimed')) "
    "FROM v29_cordis.fibers f JOIN v29_cordis.installs i ON i.install_id=f.install_id "
    "LEFT JOIN v29_cordis.episodes ep ON ep.fiber_id=f.fiber_id AND ep.episode_id=f.current_episode_id "
    "WHERE f.fiber_id=%s::uuid"
)
RECOVERY_REVALIDATE_SQL = (
    "SELECT e.kind,e.status,e.parent_effect_id::text,e.ordinal,e.fiber_id::text,e.episode_id::text,e.run_id::text,"
    "e.input_digest,e.request_actor,e.claim_owner,e.attempt,e.fence,(e.lease_until<=clock_timestamp()),"
    "(e.settled_at IS NOT NULL),e.outcome_digest,e.input->'descriptor'->'exec'->>'type',d.input->>'mode',d.status "
    "FROM v29_cordis.effects e JOIN v29_cordis.effects d ON d.effect_id=e.parent_effect_id AND d.kind='dispatch' "
    "WHERE e.effect_id=%s::uuid"
)
RECOVERY_POSTCOMMIT_SQL = (
    "SELECT e.status,e.outcome,e.outcome_digest,(e.settled_at IS NOT NULL),e.claim_owner,(e.lease_until IS NOT NULL),"
    "(SELECT count(*) FROM v29_cordis.debts d WHERE d.effect_id=e.effect_id AND d.kind='dispatch' AND d.state='open'),"
    "(SELECT count(*) FROM v29_cordis.events ev WHERE ev.effect_id=e.effect_id AND ev.event_kind='dispatch_progress') "
    "FROM v29_cordis.effects e WHERE e.effect_id=%s::uuid"
)


@dataclass(frozen=True)
class LifecycleStepSelection:
    kind: str
    request_key: str
    effect_id: str
    payload: dict[str, Any]


@dataclass(frozen=True)
class LifecycleStepResult:
    outcome: str
    work_kind: str | None
    work_id: str | None
    reason: str | None = None
    response: dict[str, Any] | None = None
    advance_called: bool = False
    receipt_state: str | None = None
    receipt_exact: bool | None = None


@dataclass(frozen=True)
class LifecycleRunResult:
    outcome: str
    step: LifecycleStepResult | None
    scanned: int
    pages: int
    blocked_debt_ids: tuple[str, ...]
    next_cursor_position: tuple[str, str] | None = None


@dataclass(frozen=True)
class ListenerRecoveryEvidence:
    """Explicit same-owner loss witness required before recovery settlement.

    This object is evidence input from the trusted local owner/integration
    boundary, not data inferred by the scanner.  ``proof`` is closed to a
    worker crash, a lost result, or another explicitly unacknowledged outcome.
    The driver accepts it only when effect id, owner, attempt and fence exactly
    match the durable claimed row re-read under G; lease expiry remains only a
    conservative investigation trigger and never substitutes for this witness.
    """

    effect_id: str
    claim_owner: str
    attempt: int
    fence: int
    proof: str
    evidence_ref: str


def lifecycle_ensure_key(fiber_id: str, control_seq: int, anchor: str) -> str:
    require_uuid_text(fiber_id, operation=LIFECYCLE_DRIVER_STEP_OPERATION)
    if (
        type(control_seq) is not int
        or control_seq < 0
        or type(anchor) is not str
        or HEX64_LOWER.fullmatch(anchor) is None
    ):
        raise PortError("invalid_request", LIFECYCLE_DRIVER_STEP_OPERATION)
    return f"{LIFECYCLE_KEY_PREFIX}/ensure/{fiber_id}/{control_seq}/{anchor}"


def _invalid_reply(operation: str = LIFECYCLE_DRIVER_STEP_OPERATION) -> PortError:
    return PortError("invalid_reply", operation)


def validate_listener_recovery_evidence(value: ListenerRecoveryEvidence) -> ListenerRecoveryEvidence:
    """Fail-closed lexical validation for the closed recovery evidence input."""

    if type(value) is not ListenerRecoveryEvidence:
        raise PortError("invalid_request", LIFECYCLE_DRIVER_STEP_OPERATION)
    require_uuid_text(value.effect_id, operation=LIFECYCLE_DRIVER_STEP_OPERATION, error_code="invalid_request")
    if type(value.claim_owner) is not str or not 1 <= len(value.claim_owner) <= 128:
        raise PortError("invalid_request", LIFECYCLE_DRIVER_STEP_OPERATION)
    if (
        type(value.attempt) is not int
        or type(value.fence) is not int
        or not 1 <= value.attempt <= SAFE_INTEGER_MAX
        or not 1 <= value.fence <= value.attempt
        or value.proof not in LISTENER_RECOVERY_PROOFS
        or type(value.evidence_ref) is not str
        or not 1 <= len(value.evidence_ref) <= 128
        or not value.evidence_ref.strip()
    ):
        raise PortError("invalid_request", LIFECYCLE_DRIVER_STEP_OPERATION)
    return value


def _validated_recovery_evidence(values: Any) -> frozenset[ListenerRecoveryEvidence]:
    if values is None:
        return frozenset()
    if type(values) is not tuple:
        raise PortError("invalid_request", LIFECYCLE_DRIVER_STEP_OPERATION)
    return frozenset(validate_listener_recovery_evidence(item) for item in values)


def _one(cursor: Any, sql: str, params: tuple[Any, ...]) -> Any:
    cursor.execute(sql, params)
    row = cursor.fetchone()
    extra = cursor.fetchone()
    if extra is not None:
        raise _invalid_reply()
    return row


def validate_advance_response(raw: bytes, *, expected_effect_id: str) -> dict[str, Any]:
    """Strictly validate the common frozen advance response used by settlements."""

    value = parse_wire_bytes(raw, operation=LIFECYCLE_DRIVER_STEP_OPERATION, error_code="invalid_reply", correlation=expected_effect_id)
    if type(value) is not dict or type(value.get("v")) is not int or value["v"] != 1:
        raise _invalid_reply()
    try:
        if canonical_json_bytes(value) != raw:
            raise _invalid_reply()
    except (CanonicalJSONError, TypeError, ValueError, RecursionError):
        raise _invalid_reply() from None
    if set(value) == {"v", "error"}:
        error = value["error"]
        if type(error) is not dict or set(error) != {"code", "detail"} or error["code"] not in COMMAND_ERROR_CODES:
            raise _invalid_reply()
        detail = error["detail"]
        valid_detail = type(detail) is dict and (
            detail == {}
            or (set(detail) == {"reason"} and type(detail["reason"]) is str)
        )
        if not valid_detail:
            raise _invalid_reply()
        return value
    required = {"v", "disposition", "effect_id", "emitted", "revision", "claim"}
    if not required.issubset(value) or not set(value).issubset(required | {"reason", "ready_effects"}):
        raise _invalid_reply()
    if value["v"] != 1 or value["disposition"] not in {"committed", "replay", "deferred"} or value["effect_id"] != expected_effect_id:
        raise _invalid_reply()
    emitted = value["emitted"]
    if type(emitted) is not list or type(value["revision"]) is not int or not 0 <= value["revision"] <= SAFE_INTEGER_MAX or value["claim"] is not None:
        raise _invalid_reply()
    emitted_ids = set()
    for emitted_id in emitted:
        emitted_ids.add(require_uuid_text(emitted_id, operation=LIFECYCLE_DRIVER_STEP_OPERATION, error_code="invalid_reply"))
    if len(emitted_ids) != len(emitted):
        raise _invalid_reply()
    if "ready_effects" in value:
        if type(value["ready_effects"]) is not list:
            raise _invalid_reply()
        ready_ids = set()
        for item in value["ready_effects"]:
            if type(item) is not dict or set(item) != {"effect_id", "kind"} or item["kind"] != "listener_call":
                raise _invalid_reply()
            ready_id = require_uuid_text(item["effect_id"], operation=LIFECYCLE_DRIVER_STEP_OPERATION, error_code="invalid_reply")
            if ready_id in ready_ids or ready_id not in emitted_ids:
                raise _invalid_reply()
            ready_ids.add(ready_id)
    if "reason" in value and type(value["reason"]) is not str:
        raise _invalid_reply()
    return value


class _LockedSettlementExecution:
    """One G-locked settlement advance aligned with ``_LockedCommandExecution``.

    The authoritative command primitive cannot parse a settlement wire, so this
    internal settlement variant deliberately mirrors its transaction boundary
    rather than weakening it: the port runner is the sole discard authority,
    the bytea cursor type is verified, G is re-proven in the same transaction
    immediately before the single ``advance`` call, precommit failures roll
    back, commit failure/non-idle is ``commit_unknown``, and the runner is
    discarded exactly as in the M3 primitive.  Python never commits around it.
    """

    def __init__(self, connection: Any, effect_id: str, request_bytes: bytes, runner: Any) -> None:
        self._connection = connection
        self._runner = runner
        self._effect_id = effect_id
        self._request_bytes = request_bytes
        self._correlation = effect_id
        self._entered = False
        self._finished = False
        self._executed = False
        self._discarded = False
        self._lock_txid: int | None = None

    @property
    def connection(self) -> Any:
        return self._connection

    @property
    def discarded(self) -> bool:
        return self._discarded or self._runner.discarded

    def _discard(self) -> None:
        self._discarded = True
        self._runner.discard()

    def _rollback_to_idle(self) -> bool:
        try:
            self._connection.rollback()
        except BaseException:
            self._discard()
            return False
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discard()
            return False
        return True

    def _raise_precommit(self, error: PortError) -> None:
        self._entered = False
        self._finished = True
        if not self._rollback_to_idle():
            raise PortError(
                "db_failure",
                LIFECYCLE_DRIVER_STEP_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            ) from None
        raise PortError(error.code, error.operation, correlation=error.correlation) from None

    def _prove_g_lock(self) -> int:
        with self._connection.cursor() as cursor:
            cursor.execute(CORDIS_G_LOCK_PROOF_SQL)
            row = cursor.fetchone()
            extra = cursor.fetchone()
        if row is None or extra is not None or not isinstance(row, (tuple, list)) or len(row) != 2:
            raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
        txid, held = row
        if type(txid) is not int or txid <= 0 or type(held) is not bool:
            raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
        if not held:
            raise PortError("db_failure", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
        return txid

    def __enter__(self) -> "_LockedSettlementExecution":
        if self._entered or self._finished:
            raise PortError(
                "authority_unavailable",
                LIFECYCLE_DRIVER_STEP_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            )
        ensure_idle_connection(
            self._connection,
            operation=LIFECYCLE_DRIVER_STEP_OPERATION,
            discarded=self._discarded or self._runner.discarded,
        )
        try:
            with self._connection.cursor() as cursor:
                cursor.execute(CORDIS_G_LOCK_ACQUIRE_SQL)
            self._lock_txid = self._prove_g_lock()
        except PortError as exc:
            self._raise_precommit(exc)
        except BaseException as exc:
            self._raise_precommit(
                PortError(classify_precommit_error(exc), LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
            )
        self._entered = True
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        if self._finished:
            return False
        self._entered = False
        self._finished = True
        if not self._rollback_to_idle():
            raise PortError(
                "db_failure",
                LIFECYCLE_DRIVER_STEP_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            ) from None
        return False

    def _require_active_execution(self) -> None:
        if (
            not self._entered
            or self._finished
            or self._executed
            or self._discarded
            or self._runner.discarded
            or self._lock_txid is None
        ):
            raise PortError(
                "authority_unavailable",
                LIFECYCLE_DRIVER_STEP_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            )

    def execute(self) -> bytes:
        self._require_active_execution()
        self._executed = True
        try:
            if self._prove_g_lock() != self._lock_txid:
                raise PortError("db_failure", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
            with self._connection.cursor() as cursor:
                cursor.execute(COMMAND_EXECUTE_SQL, (self._effect_id, self._request_bytes))
                description = getattr(cursor, "description", None)
                if not isinstance(description, (tuple, list)) or len(description) != 1:
                    raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
                column = description[0]
                type_code = getattr(column, "type_code", column[1] if len(column) > 1 else None)
                if type_code != 17:
                    raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
                row = cursor.fetchone()
                if row is None or not isinstance(row, (tuple, list)) or len(row) != 1:
                    raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
                if cursor.fetchone() is not None:
                    raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
            raw_value = row[0]
            if type(raw_value) is bytes:
                raw = raw_value
            elif isinstance(raw_value, memoryview):
                raw = raw_value.tobytes()
            else:
                raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
            if not raw or len(raw) > MAX_WIRE_BYTES:
                raise PortError("invalid_reply", LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
            validate_advance_response(raw, expected_effect_id=self._effect_id)
        except PortError as exc:
            self._raise_precommit(exc)
        except BaseException as exc:
            self._raise_precommit(
                PortError(classify_precommit_error(exc), LIFECYCLE_DRIVER_STEP_OPERATION, correlation=self._correlation)
            )
        self._entered = False
        self._finished = True
        try:
            self._connection.commit()
        except BaseException:
            self._discard()
            raise PortError(
                "commit_unknown",
                LIFECYCLE_DRIVER_STEP_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            ) from None
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discard()
            raise PortError(
                "commit_unknown",
                LIFECYCLE_DRIVER_STEP_OPERATION,
                correlation=self._correlation,
                connection_usable=False,
                terminal=True,
            )
        return raw

class CordisLifecycleDriver:
    """One-step production lifecycle driver bound to a runtime writer."""

    def __init__(
        self,
        command_port: SqlCommandPort,
        observer_connection: Any,
        *,
        max_pages: int = 8,
        recovery_evidence: tuple[ListenerRecoveryEvidence, ...] = (),
    ) -> None:
        if type(command_port) is not SqlCommandPort or command_port._identity.group != "v29_runtime":
            raise PortError("authority_unavailable", LIFECYCLE_DRIVER_CONSTRUCT_OPERATION, terminal=True)
        if type(max_pages) is not int or not 1 <= max_pages <= 64:
            raise ValueError("max_pages must be an integer in [1, 64]")
        if observer_connection is None or observer_connection is command_port._runner._connection:
            raise PortError("authority_unavailable", LIFECYCLE_DRIVER_CONSTRUCT_OPERATION, terminal=True)
        self._observer = verify_query_observer(observer_connection, operation=LIFECYCLE_DRIVER_CONSTRUCT_OPERATION)
        self._port = command_port
        self._writer_connection = command_port._runner._connection
        self._observer_connection = observer_connection
        self._writer_login = command_port.session_user
        self._principal_id = command_port.principal_id
        self._max_pages = max_pages
        self._lock = threading.Lock()
        self._run_lock = threading.Lock()
        self._scan_position: tuple[str, str] | None = None
        self._scan_blocked_debt_ids: tuple[str, ...] = ()
        self._scan_deferred_pending = False
        self._scan_evidence: frozenset[ListenerRecoveryEvidence] | None = None
        self._discarded = False
        self._dispose_scanner: CordisDisposeScanner | None = None
        self._dispose_driver: CordisDisposeDriver | None = None
        self._upgrade_driver: UpgradeSwitchDriver | None = None
        self._recovery_evidence = _validated_recovery_evidence(recovery_evidence)

    @property
    def writer_login(self) -> str:
        return self._writer_login

    @property
    def discarded(self) -> bool:
        return self._discarded or self._port._runner.discarded

    def discard(self) -> None:
        self._discarded = True
        self._port._runner.discard()

    def _result(self, outcome: str, candidate: LifecycleCandidate | None, *, reason: str | None = None,
                response: dict[str, Any] | None = None, advance_called: bool = False,
                receipt_state: str | None = None, receipt_exact: bool | None = None) -> LifecycleStepResult:
        if outcome not in STEP_OUTCOMES:
            raise ValueError("unknown lifecycle step outcome")
        return LifecycleStepResult(
            outcome, candidate.work_kind if candidate else None, candidate.work_id if candidate else None,
            reason, response, advance_called, receipt_state, receipt_exact,
        )

    def _observer_rows(self, sql: str, params: tuple[Any, ...]) -> list[Any]:
        ensure_idle_connection(self._observer_connection, operation=LIFECYCLE_DRIVER_OBSERVE_OPERATION)
        cursor = self._observer_connection.cursor()
        try:
            cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
            cursor.execute(sql, params)
            rows = cursor.fetchall()
        except BaseException:
            try:
                cursor.close()
            finally:
                self._observer_connection.rollback()
            raise PortError("db_failure", LIFECYCLE_DRIVER_OBSERVE_OPERATION) from None
        try:
            cursor.close()
        except BaseException:
            pass
        try:
            self._observer_connection.rollback()
        except BaseException:
            raise PortError("db_failure", LIFECYCLE_DRIVER_OBSERVE_OPERATION) from None
        if transaction_status(self._observer_connection) != TRANSACTION_STATUS_IDLE:
            raise PortError("db_failure", LIFECYCLE_DRIVER_OBSERVE_OPERATION)
        return list(rows) if type(rows) is not list else rows

    def _receipt_exact(self, row: Any, selection: LifecycleStepSelection) -> bool:
        if not isinstance(row, (tuple, list)) or len(row) != 6:
            return False
        verb, effect_id, canonical, digest, response, state = row
        if verb != selection.kind or effect_id != selection.effect_id or state != "committed" or type(response) is not dict:
            return False
        payload_bytes = canonical_json_bytes(selection.payload)
        raw_canonical = bytes(canonical) if isinstance(canonical, memoryview) else canonical
        if raw_canonical != payload_bytes or digest != canonical_digest(selection.payload):
            return False
        try:
            parsed = validate_command_response(canonical_json_bytes(response), expected_effect_id=uuid.UUID(selection.effect_id))
        except (PortError, CanonicalJSONError, TypeError, ValueError, RecursionError):
            return False
        return parsed.get("disposition") == "committed"

    def _fetch_receipt(self, connection: Any, selection: LifecycleStepSelection) -> Any:
        with connection.cursor() as cursor:
            return _one(cursor, COMMAND_RECEIPT_SQL, (str(self._principal_id), selection.request_key))

    def _receipt_decision(self, receipt: Any, candidate: LifecycleCandidate, selection: LifecycleStepSelection) -> LifecycleStepResult | None:
        if receipt is None:
            return None
        state = receipt[5] if isinstance(receipt, (tuple, list)) and len(receipt) == 6 else None
        if state != "committed":
            return self._result("unknown", candidate, reason="receipt_not_committed", receipt_state=state, receipt_exact=False)
        if not self._receipt_exact(receipt, selection):
            return self._result("refused", candidate, reason="receipt_conflict", receipt_state=state, receipt_exact=False)
        return self._result("replay", candidate, response=receipt[4], receipt_state=state, receipt_exact=True)

    def _continuation_selection(self, candidate: LifecycleCandidate) -> LifecycleStepSelection | None:
        f = candidate.facts
        if f["request_actor"] != self._writer_login:
            return None
        key = f"cordis/reconcile/{f['parent_effect_id']}/{f['ordinal']}"
        effect = str(command_effect_id(self._principal_id, "command_reconcile", key))
        if effect != candidate.work_id:
            raise PortError("invalid_request", LIFECYCLE_DRIVER_STEP_OPERATION)
        return LifecycleStepSelection("command_reconcile", key, candidate.work_id, dict(f["input"]))

    def _control_selection(self, candidate: LifecycleCandidate) -> LifecycleStepSelection:
        f = candidate.facts
        payload = {"fiber_id": f["fiber_id"], "action": "ensure", "expected_control_seq": f["control_seq"]}
        key = lifecycle_ensure_key(f["fiber_id"], f["control_seq"], f["control_anchor"])
        effect = str(command_effect_id(self._principal_id, "command_reconcile", key))
        return LifecycleStepSelection("command_reconcile", key, effect, payload)

    def _revalidate_continuation(self, connection: Any, candidate: LifecycleCandidate) -> bool:
        f = candidate.facts
        with connection.cursor() as cursor:
            row = _one(cursor, COMMAND_EFFECT_SQL, (candidate.work_id,))
        if not isinstance(row, (tuple, list)) or len(row) != 13:
            return False
        return (
            row[0] == "command_reconcile" and row[1] == "ready"
            and row[2] == f["parent_effect_id"] and row[3] == f["ordinal"]
            and row[4] == f["input"] and row[5] == f["input_digest"]
            and row[6] == self._writer_login and row[7] == 0 and row[8] == 0
            and row[9] is None and row[10] is False and row[11] is False and row[12] is None
        )

    def _revalidate_control(self, connection: Any, candidate: LifecycleCandidate) -> bool:
        f = candidate.facts
        with connection.cursor() as cursor:
            row = _one(cursor, CONTROL_REVALIDATE_SQL, (candidate.work_id,))
        if not isinstance(row, (tuple, list)) or len(row) != 13:
            return False
        current = {
            "fiber_id": candidate.work_id,
            "install_id": row[0],
            "scope_id": row[1],
            "want_on": row[2],
            "control_seq": row[3],
            "current_episode_id": row[4],
            "retire_started": row[5],
            "dispose_requested": row[6],
            "disposed": row[7],
            "install_state": row[8],
            "episode_state": row[9],
            "episode_closed": row[10],
            "failure_control_seq": row[11],
            "open_reconcile_slots": row[12],
        }
        return (
            current["install_id"] == f["install_id"] and current["scope_id"] == f["scope_id"]
            and current["want_on"] == f["want_on"] and current["control_seq"] == f["control_seq"]
            and current["current_episode_id"] == f["current_episode_id"]
            and current["retire_started"] == f["retire_started"] and current["dispose_requested"] is False
            and current["disposed"] is False and current["install_state"] == "installed"
            and current["episode_state"] == f["episode_state"] and current["episode_closed"] == f["episode_closed"]
            and current["failure_control_seq"] == f["failure_control_seq"] and current["open_reconcile_slots"] == 0
            and derive_lifecycle_control_anchor({**f, **current}) == f["control_anchor"]
        )

    def _zero_write_command(self, selection: LifecycleStepSelection, continuation: bool) -> bool:
        receipts = self._observer_rows(COMMAND_RECEIPT_SQL, (str(self._principal_id), selection.request_key))
        if receipts:
            return False
        rows = self._observer_rows(COMMAND_EFFECT_SQL, (selection.effect_id,))
        if continuation:
            return len(rows) == 1 and rows[0][1] == "ready"
        return len(rows) == 0

    def _postcommit_command(self, selection: LifecycleStepSelection, raw: bytes) -> bool:
        receipts = self._observer_rows(COMMAND_RECEIPT_SQL, (str(self._principal_id), selection.request_key))
        if len(receipts) != 1 or not self._receipt_exact(receipts[0], selection):
            return False
        try:
            if canonical_json_bytes(receipts[0][4]) != raw:
                return False
        except (CanonicalJSONError, TypeError, ValueError, RecursionError):
            return False
        rows = self._observer_rows(COMMAND_EFFECT_SQL, (selection.effect_id,))
        return len(rows) == 1 and rows[0][1] == "succeeded" and rows[0][11] is True

    def _classify_command(self, candidate: LifecycleCandidate, selection: LifecycleStepSelection,
                          raw: bytes, response: dict[str, Any], continuation: bool) -> LifecycleStepResult:
        if "error" in response:
            error = response["error"]
            reason = error["detail"].get("reason") if type(error.get("detail")) is dict else error["code"]
            zero = self._zero_write_command(selection, continuation)
            outcome = "deferred" if error["code"] == "blocked_unknown" and zero else "refused" if zero else "unknown"
            return self._result(outcome, candidate, reason=f"{error['code']}:{reason}", response=response, advance_called=True)
        disposition = response["disposition"]
        if disposition == "deferred":
            zero = self._zero_write_command(selection, continuation)
            return self._result("deferred" if zero else "unknown", candidate, reason="sql_deferred", response=response, advance_called=True)
        if disposition in {"committed", "replay"}:
            if not self._postcommit_command(selection, raw):
                return self._result("unknown", candidate, reason="postcommit_proof", response=response, advance_called=True)
            return self._result("progressed" if disposition == "committed" else "replay", candidate, response=response, advance_called=True)
        raise _invalid_reply()

    def _step_command(self, candidate: LifecycleCandidate, selection: LifecycleStepSelection, *, continuation: bool) -> LifecycleStepResult:
        wire = canonical_json_bytes({"v": 1, "kind": selection.kind, "request_key": selection.request_key, "payload": selection.payload})
        try:
            execution = _LockedCommandExecution(self._port, wire)
        except PortError as exc:
            if exc.code in {"invalid_request", "authority_unavailable"}:
                return self._result("refused", candidate, reason=exc.code)
            raise
        with execution as locked:
            valid = self._revalidate_continuation(locked.connection, candidate) if continuation else self._revalidate_control(locked.connection, candidate)
            if not valid:
                return self._result("deferred", candidate, reason="stale_anchor")
            if str(locked.effect_id) != selection.effect_id:
                return self._result("refused", candidate, reason="effect_identity_mismatch")
            receipt = self._fetch_receipt(locked.connection, selection)
            early = self._receipt_decision(receipt, candidate, selection)
            if early is not None:
                return early
            raw = locked.execute()
        response = validate_command_response(raw, expected_effect_id=uuid.UUID(selection.effect_id))
        return self._classify_command(candidate, selection, raw, response, continuation)

    def _recovery_valid_row(self, row: Any, candidate: LifecycleCandidate) -> bool:
        f = candidate.facts
        return isinstance(row, (tuple, list)) and len(row) == 18 and (
            row[0] == "listener_call" and row[1] == "claimed" and row[2] == f["parent_effect_id"]
            and row[3] == f["ordinal"] and row[4] == f["fiber_id"] and row[5] == f["episode_id"]
            and row[6] == f["run_id"] and row[7] == f["input_digest"] and row[8] == f["request_actor"]
            and row[9] == self._writer_login and row[10] == f["attempt"] and row[11] == f["fence"]
            and row[13] is False and row[14] is None
            and row[15] == "host" and row[16] == f["mode"] and row[17] == f["dispatch_status"]
        )

    def _zero_write_recovery(self, effect_id: str) -> bool:
        rows = self._observer_rows(RECOVERY_POSTCOMMIT_SQL, (effect_id,))
        return len(rows) == 1 and rows[0][0] == "claimed" and int(rows[0][6]) == 0 and int(rows[0][7]) == 0

    def _postcommit_recovery(self, effect_id: str, envelope: dict[str, Any], raw: bytes) -> bool:
        rows = self._observer_rows(RECOVERY_POSTCOMMIT_SQL, (effect_id,))
        if len(rows) != 1:
            return False
        row = rows[0]
        return (
            row[0] == "unknown" and row[1] == envelope and row[2] == canonical_digest(envelope)
            and row[3] is True and row[4] is None and row[5] is False
            and int(row[6]) == 1 and int(row[7]) == 1
        )

    def _matching_recovery_evidence(
        self,
        candidate: LifecycleCandidate,
        evidence: frozenset[ListenerRecoveryEvidence],
    ) -> tuple[ListenerRecoveryEvidence | None, bool]:
        f = candidate.facts
        mismatched = False
        for item in evidence:
            if item.effect_id != candidate.work_id:
                continue
            if (
                item.claim_owner == self._writer_login
                and item.claim_owner == f["claim_owner"]
                and item.attempt == f["attempt"]
                and item.fence == f["fence"]
            ):
                return item, mismatched
            mismatched = True
        return None, mismatched

    def _step_recovery(
        self,
        candidate: LifecycleCandidate,
        evidence: frozenset[ListenerRecoveryEvidence],
    ) -> LifecycleStepResult:
        f = candidate.facts
        if f["mode"] not in RECOVERABLE_MODES:
            return self._result("refused", candidate, reason="invalid_mode")
        if f["claim_owner"] != self._writer_login:
            return self._result("refused", candidate, reason="actor_mismatch")
        token = {"owner": self._writer_login, "attempt": f["attempt"], "fence": f["fence"]}
        envelope = {"v": 1, "class": "unknown", "claim": token, "body": {"kind": "listener_call"}}
        wire = canonical_json_bytes(envelope)
        execution = _LockedSettlementExecution(self._writer_connection, candidate.work_id, wire, self._port._runner)
        with execution as locked:
            with locked.connection.cursor() as cursor:
                row = _one(cursor, RECOVERY_REVALIDATE_SQL, (candidate.work_id,))
            if not self._recovery_valid_row(row, candidate):
                return self._result("deferred", candidate, reason="stale_claim")
            if row[12] is not True:
                return self._result("deferred", candidate, reason="claim_busy")
            witness, mismatched = self._matching_recovery_evidence(candidate, evidence)
            if witness is None:
                reason = "recovery_evidence_mismatch" if mismatched else "recovery_evidence_required"
                outcome = "refused" if mismatched else "deferred"
                return self._result(outcome, candidate, reason=reason)
            raw = locked.execute()
        response = validate_advance_response(raw, expected_effect_id=candidate.work_id)
        if "error" in response:
            zero = self._zero_write_recovery(candidate.work_id)
            code = response["error"]["code"]
            detail = response["error"]["detail"]
            reason = detail.get("reason") if type(detail) is dict and type(detail.get("reason")) is str else code
            return self._result("deferred" if zero and code in {"stale_claim", "blocked_unknown"} else "refused" if zero else "unknown",
                                candidate, reason=f"{code}:{reason}", response=response, advance_called=True)
        if response["disposition"] == "deferred":
            zero = self._zero_write_recovery(candidate.work_id)
            return self._result("deferred" if zero else "unknown", candidate, reason="sql_deferred", response=response, advance_called=True)
        if response["disposition"] in {"committed", "replay"}:
            if not self._postcommit_recovery(candidate.work_id, envelope, raw):
                return self._result("unknown", candidate, reason="postcommit_proof", response=response, advance_called=True)
            return self._result("progressed" if response["disposition"] == "committed" else "replay", candidate, response=response, advance_called=True)
        raise _invalid_reply()

    def _dispose_bundle(self) -> tuple[CordisDisposeScanner, CordisDisposeDriver]:
        if self._dispose_scanner is None:
            self._dispose_scanner = CordisDisposeScanner(self._observer_connection)
        if self._dispose_driver is None:
            self._dispose_driver = CordisDisposeDriver(self._port, self._observer_connection)
        return self._dispose_scanner, self._dispose_driver

    def _step_dispose(self, candidate: LifecycleCandidate) -> LifecycleStepResult:
        scanner, driver = self._dispose_bundle()
        cursor = None
        for _ in range(self._max_pages):
            page = scanner.scan_page(cursor)
            for item in page.candidates:
                if item.install_id == candidate.work_id:
                    result = driver.step(item)
                    return self._result(result.outcome, candidate, reason=result.reason, response=result.response,
                                        advance_called=result.advance_called, receipt_state=result.receipt_state,
                                        receipt_exact=result.receipt_exact)
                if item.install_id > candidate.work_id:
                    return self._result("deferred", candidate, reason="dispose_intent_missing")
            if not page.candidates or page.next_install_id is None or len(page.candidates) < scanner.page_size:
                break
            cursor = page.next_install_id
        return self._result("deferred", candidate, reason="dispose_intent_missing")

    def _step_upgrade(self, candidate: LifecycleCandidate) -> LifecycleStepResult:
        if self._upgrade_driver is None:
            self._upgrade_driver = UpgradeSwitchDriver(self._port, self._observer_connection)
        status = self._upgrade_driver.status(candidate.work_id)
        if status.phase == "complete":
            return self._result("complete", candidate, reason=status.reason)
        if status.candidate is None:
            return self._result("deferred", candidate, reason=status.reason or status.phase)
        result = self._upgrade_driver.step(status.candidate)
        return self._result(result.outcome, candidate, reason=result.reason, response=result.response,
                            advance_called=result.advance_called, receipt_state=result.receipt_state,
                            receipt_exact=result.receipt_exact)

    def step(
        self,
        candidate: LifecycleCandidate | None,
        *,
        recovery_evidence: tuple[ListenerRecoveryEvidence, ...] | None = None,
    ) -> LifecycleStepResult:
        """Revalidate and execute at most one authoritative lifecycle advance."""

        if candidate is None:
            return self._result("idle", None)
        evidence = self._recovery_evidence if recovery_evidence is None else _validated_recovery_evidence(recovery_evidence)
        if not self._lock.acquire(blocking=False):
            raise PortError("connection_not_idle", LIFECYCLE_DRIVER_STEP_OPERATION)
        try:
            if self.discarded:
                raise PortError("authority_unavailable", LIFECYCLE_DRIVER_STEP_OPERATION, connection_usable=False, terminal=True)
            if candidate.work_kind == "debt":
                state = candidate.facts.get("state")
                return self._result("observed", candidate, reason=f"debt_{state}")
            if candidate.work_kind == "continuation":
                selection = self._continuation_selection(candidate)
                if selection is None:
                    return self._result("refused", candidate, reason="actor_mismatch")
                return self._step_command(candidate, selection, continuation=True)
            if candidate.work_kind == "lifecycle_control":
                return self._step_command(candidate, self._control_selection(candidate), continuation=False)
            if candidate.work_kind == "dispose_pending":
                return self._step_dispose(candidate)
            if candidate.work_kind == "upgrade_phase":
                return self._step_upgrade(candidate)
            if candidate.work_kind == "listener_recovery":
                return self._step_recovery(candidate, evidence)
            return self._result("refused", candidate, reason="invalid_candidate")
        except PortError as exc:
            if exc.code == "commit_unknown":
                self._discarded = True
                self._port._runner.discard()
                return self._result("unknown", candidate, reason="commit_unknown", advance_called=True)
            if exc.code in {"invalid_request", "authority_unavailable"}:
                return self._result("refused", candidate, reason=exc.code)
            raise
        finally:
            self._lock.release()

    def run_once(
        self,
        scanner: Any,
        cursor_position: tuple[str, str] | None = None,
        *,
        recovery_evidence: tuple[ListenerRecoveryEvidence, ...] | None = None,
    ) -> LifecycleRunResult:
        """Bounded scan/consume round; scanner pagination is not completion state.

        Resolved debt is terminal audit metadata, not actionable or blocking
        work, so arbitration scans the same real keyset projection with that
        metadata filtered out.  A multi-round sweep carries only ephemeral scan
        position, accumulated blockers, pending-deferred facts, and the evidence
        fingerprint that made those facts valid.  The position never denotes
        completion, authorization, or durable progress; finishing a sweep or
        executing work starts the next sweep anew.
        """

        evidence = self._recovery_evidence if recovery_evidence is None else _validated_recovery_evidence(recovery_evidence)
        if not self._run_lock.acquire(blocking=False):
            raise PortError("connection_not_idle", LIFECYCLE_DRIVER_RUN_OPERATION)
        try:
            scanned = 0
            pages = 0
            if cursor_position is not None:
                position = cursor_position
                blocked_debts: list[str] = []
                deferred_pending = False
            elif self._scan_position is not None and self._scan_evidence == evidence:
                position = self._scan_position
                blocked_debts = list(self._scan_blocked_debt_ids)
                deferred_pending = self._scan_deferred_pending
            else:
                position = None
                blocked_debts = []
                deferred_pending = False
            end_reached = False
            while pages < self._max_pages:
                page = scanner.scan_page(position, include_resolved_debt=False)
                pages += 1
                scanned += len(page.candidates)
                if not page.candidates:
                    end_reached = True
                    position = None
                    break
                for candidate in page.candidates:
                    if candidate.work_kind == "debt":
                        if candidate.facts.get("state") in BLOCKING_DEBT_STATES and candidate.work_id not in blocked_debts:
                            blocked_debts.append(candidate.work_id)
                        continue
                    if candidate.work_kind == "listener_recovery":
                        witness, _mismatched = self._matching_recovery_evidence(candidate, evidence)
                        if candidate.facts.get("claim_owner") != self._writer_login:
                            continue
                        if candidate.facts.get("lease_expired") is not True or witness is None:
                            deferred_pending = True
                            continue
                    if candidate.work_kind == "continuation" and candidate.facts.get("request_actor") != self._writer_login:
                        continue
                    result = self.step(candidate, recovery_evidence=tuple(evidence))
                    if candidate.work_kind == "upgrade_phase" and result.outcome == "complete":
                        continue
                    self._scan_position = None
                    self._scan_blocked_debt_ids = ()
                    self._scan_deferred_pending = False
                    self._scan_evidence = None
                    outcome = result.outcome if result.outcome in RUN_OUTCOMES else "blocked"
                    return LifecycleRunResult(outcome, result, scanned, pages, tuple(blocked_debts))
                if len(page.candidates) < scanner.page_size:
                    end_reached = True
                    position = None
                    break
                next_position = (page.next_work_kind, page.next_work_id) if page.next_work_kind is not None else None
                if next_position is None:
                    end_reached = True
                    position = None
                    break
                position = next_position
            if end_reached:
                continuation = None
                self._scan_position = None
                self._scan_blocked_debt_ids = ()
                self._scan_deferred_pending = False
                self._scan_evidence = None
                if blocked_debts:
                    outcome = "blocked"
                elif deferred_pending:
                    outcome = "deferred"
                else:
                    outcome = "idle"
            else:
                continuation = position
                self._scan_position = continuation
                self._scan_blocked_debt_ids = tuple(blocked_debts)
                self._scan_deferred_pending = deferred_pending
                self._scan_evidence = evidence
                outcome = "deferred"
            return LifecycleRunResult(outcome, None, scanned, pages, tuple(blocked_debts), continuation)
        finally:
            self._run_lock.release()


__all__ = [
    "COMMAND_EFFECT_SQL",
    "COMMAND_RECEIPT_SQL",
    "CONTROL_REVALIDATE_SQL",
    "LIFECYCLE_DRIVER_CONSTRUCT_OPERATION",
    "LIFECYCLE_DRIVER_RUN_OPERATION",
    "LIFECYCLE_DRIVER_STEP_OPERATION",
    "LIFECYCLE_KEY_PREFIX",
    "RECOVERY_POSTCOMMIT_SQL",
    "RECOVERY_REVALIDATE_SQL",
    "RUN_OUTCOMES",
    "STEP_OUTCOMES",
    "BLOCKING_DEBT_STATES",
    "LISTENER_RECOVERY_PROOFS",
    "CordisLifecycleDriver",
    "LifecycleRunResult",
    "LifecycleStepResult",
    "LifecycleStepSelection",
    "ListenerRecoveryEvidence",
    "lifecycle_ensure_key",
    "validate_advance_response",
    "validate_listener_recovery_evidence",
]
