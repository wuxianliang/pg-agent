"""Read-only keyset scanner for committed local Cordis lifecycle work.

The scanner is a discovery projection only.  It uses an already authenticated
readonly observer, never writes, never invokes ``advance``, and always finishes
its repeatable-read transactions with rollback.  Rows are ordered by the stable
``(work_kind, work_id)`` pair; a cursor is a scan position, never completion or
authorization.  The writer must revalidate every fact under the Cordis G lock.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any

from v29.contracts.envelope import SAFE_INTEGER_MAX, canonical_digest
from v29.cordis.sql_port_boundary import (
    PortError,
    TRANSACTION_STATUS_IDLE,
    classify_precommit_error,
    ensure_idle_connection,
    require_uuid_text,
    transaction_status,
)
from v29.cordis.sql_query_port import SET_TRANSACTION_READ_ONLY_SQL, verify_query_observer

LIFECYCLE_SCANNER_CONSTRUCT_OPERATION = "lifecycle_scanner.construct"
LIFECYCLE_SCAN_OPERATION = "lifecycle_scanner.scan"
DEFAULT_PAGE_SIZE = 32
MAX_PAGE_SIZE = 1024

SCANNER_TABLES = (
    "contributions",
    "debt_resolutions",
    "debts",
    "effects",
    "episodes",
    "event_allocator",
    "events",
    "fibers",
    "installs",
    "pins",
    "requests",
    "runs",
    "scopes",
)

SCANNER_TABLE_AUTHORITY_PROBE_SQL = (
    "SELECT t.table_name::text, "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'SELECT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'INSERT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'UPDATE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'DELETE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'TRUNCATE') "
    "FROM (VALUES ('contributions'),('debt_resolutions'),('debts'),('effects'),('episodes'),"
    "('event_allocator'),('events'),('fibers'),('installs'),('pins'),('requests'),('runs'),('scopes')) "
    "AS t(table_name) ORDER BY t.table_name"
)

WORK_KINDS = (
    "continuation",
    "debt",
    "dispose_pending",
    "lifecycle_control",
    "listener_recovery",
    "upgrade_phase",
)
WORK_KIND_SET = frozenset(WORK_KINDS)
SCAN_COLUMNS = ("work_kind", "work_id", "facts")
HEX64_LOWER = re.compile(r"^[0-9a-f]{64}$")

CONTINUATION_SCAN_SQL = """
SELECT 'continuation'::text AS work_kind, e.effect_id::text AS work_id, jsonb_build_object(
 'effect_id', e.effect_id,
 'parent_effect_id', e.parent_effect_id,
 'ordinal', e.ordinal,
 'fiber_id', e.fiber_id,
 'episode_id', e.episode_id,
 'kind', e.kind,
 'status', e.status,
 'input', e.input,
 'input_digest', e.input_digest,
 'request_actor', e.request_actor,
 'attempt', e.attempt,
 'fence', e.fence,
 'claim_owner', e.claim_owner,
 'lease_until_present', (e.lease_until IS NOT NULL),
 'settled_at_present', (e.settled_at IS NOT NULL),
 'outcome_digest', e.outcome_digest
) AS facts
FROM v29_cordis.effects e
WHERE e.kind='command_reconcile' AND e.status='ready' AND e.parent_effect_id IS NOT NULL
  AND (%s::text IS NULL OR e.effect_id::text > %s::text)
ORDER BY e.effect_id::text
LIMIT %s::integer
"""

DEBT_SCAN_SQL = """
SELECT 'debt'::text AS work_kind, d.debt_id::text AS work_id, jsonb_build_object(
 'debt_id', d.debt_id,
 'kind', d.kind,
 'state', d.state,
 'principal', d.principal,
 'fiber_id', d.fiber_id,
 'episode_id', d.episode_id,
 'run_id', d.run_id,
 'effect_id', d.effect_id,
 'external_obligation_id', d.external_obligation_id,
 'evidence_ref', d.evidence_ref,
 'reason_code', d.reason_code,
 'resolved_at_present', (d.resolved_at IS NOT NULL),
 'resolution_ref', d.resolution_ref,
 'effect_kind', e.kind,
 'effect_status', e.status,
 'resolution_count', (SELECT count(*) FROM v29_cordis.debt_resolutions r WHERE r.debt_id=d.debt_id)
) AS facts
FROM v29_cordis.debts d
LEFT JOIN v29_cordis.effects e ON e.effect_id=d.effect_id
WHERE d.kind IN ('dispatch','execution','inverse')
  AND (%s::boolean OR d.state <> 'resolved')
  AND (%s::text IS NULL OR d.debt_id::text > %s::text)
ORDER BY d.debt_id::text
LIMIT %s::integer
"""

DISPOSE_SCAN_SQL = """
SELECT 'dispose_pending'::text AS work_kind, i.install_id::text AS work_id, jsonb_build_object(
 'install_id', i.install_id,
 'state', i.state,
 'scope_id', i.scope_id,
 'identity', i.identity,
 'version', i.version,
 'owner_fiber_id', i.owner_fiber_id,
 'owner_episode_id', i.owner_episode_id
) AS facts
FROM v29_cordis.installs i
WHERE i.state='dispose_pending'
  AND (%s::text IS NULL OR i.install_id::text > %s::text)
ORDER BY i.install_id::text
LIMIT %s::integer
"""

# Durable intent only: the scanner never synthesizes on/off.  It exposes rows
# where SQL's ensure verb is the only legal scheduler action for an already
# committed control generation and no reconcile continuation slot is open.
LIFECYCLE_CONTROL_SCAN_SQL = """
SELECT 'lifecycle_control'::text AS work_kind, f.fiber_id::text AS work_id, jsonb_build_object(
 'fiber_id', f.fiber_id,
 'install_id', f.install_id,
 'scope_id', f.scope_id,
 'want_on', f.want_on,
 'control_seq', f.control_seq,
 'current_episode_id', f.current_episode_id,
 'retire_started', (f.retire_started_at IS NOT NULL),
 'dispose_requested', (f.dispose_requested_at IS NOT NULL),
 'disposed', (f.disposed_at IS NOT NULL),
 'failure_control_seq', f.failure->'control_seq',
 'install_state', i.state,
 'episode_state', ep.state,
 'episode_closed', (ep.closed_at IS NOT NULL),
 'open_reconcile_slots', (SELECT count(*) FROM v29_cordis.effects x
   WHERE x.fiber_id=f.fiber_id AND x.kind='command_reconcile' AND x.status IN ('ready','claimed'))
) AS facts
FROM v29_cordis.fibers f
JOIN v29_cordis.installs i ON i.install_id=f.install_id
LEFT JOIN v29_cordis.episodes ep ON ep.episode_id=f.current_episode_id AND ep.fiber_id=f.fiber_id
WHERE i.state='installed'
  AND f.disposed_at IS NULL AND f.dispose_requested_at IS NULL
  AND NOT EXISTS(
    SELECT 1 FROM v29_cordis.effects x
    WHERE x.fiber_id=f.fiber_id AND x.kind='command_reconcile' AND x.status IN ('ready','claimed')
  )
  AND (
    (f.want_on AND (
      f.current_episode_id IS NULL
      OR ep.state IN ('reloading','closing')
      OR f.failure IS NOT NULL
    ))
    OR ((NOT f.want_on) AND f.current_episode_id IS NOT NULL AND ep.closed_at IS NULL)
  )
  AND (%s::text IS NULL OR f.fiber_id::text > %s::text)
ORDER BY f.fiber_id::text
LIMIT %s::integer
"""

LISTENER_RECOVERY_SCAN_SQL = """
SELECT 'listener_recovery'::text AS work_kind, e.effect_id::text AS work_id, jsonb_build_object(
 'effect_id', e.effect_id,
 'parent_effect_id', e.parent_effect_id,
 'ordinal', e.ordinal,
 'fiber_id', e.fiber_id,
 'episode_id', e.episode_id,
 'run_id', e.run_id,
 'kind', e.kind,
 'status', e.status,
 'input_digest', e.input_digest,
 'request_actor', e.request_actor,
 'claim_owner', e.claim_owner,
 'attempt', e.attempt,
 'fence', e.fence,
 'lease_expired', (e.lease_until <= clock_timestamp()),
 'settled_at_present', (e.settled_at IS NOT NULL),
 'outcome_digest', e.outcome_digest,
 'exec_type', e.input->'descriptor'->'exec'->>'type',
 'mode', d.input->>'mode',
 'dispatch_status', d.status,
 'snapshot_listeners', jsonb_array_length(coalesce(d.input->'listeners','[]'::jsonb))
) AS facts
FROM v29_cordis.effects e
JOIN v29_cordis.effects d ON d.effect_id=e.parent_effect_id AND d.kind='dispatch'
WHERE e.kind='listener_call' AND e.status='claimed'
  AND e.input->'descriptor'->'exec'->>'type'='host'
  AND (%s::text IS NULL OR e.effect_id::text > %s::text)
ORDER BY e.effect_id::text
LIMIT %s::integer
"""

UPGRADE_SCAN_SQL = """
SELECT 'upgrade_phase'::text AS work_kind, x.operation_id AS work_id, jsonb_build_object(
 'operation_id', x.operation_id,
 'start_key', min(x.request_key),
 'receipt_count', count(*)
) AS facts
FROM (
  SELECT substring(r.request_key from '^cordis/g2-upgrade/v1/([0-9a-f-]{36})/') AS operation_id,
         r.request_key
  FROM v29_cordis.requests r
  WHERE r.verb='command_install'
    AND r.request_key ~ '^cordis/g2-upgrade/v1/[0-9a-f-]{36}/.+/start$'
) x
WHERE x.operation_id IS NOT NULL
  AND (%s::text IS NULL OR x.operation_id > %s::text)
GROUP BY x.operation_id
ORDER BY x.operation_id
LIMIT %s::integer
"""

KIND_SQL = {
    "continuation": CONTINUATION_SCAN_SQL,
    "debt": DEBT_SCAN_SQL,
    "dispose_pending": DISPOSE_SCAN_SQL,
    "lifecycle_control": LIFECYCLE_CONTROL_SCAN_SQL,
    "listener_recovery": LISTENER_RECOVERY_SCAN_SQL,
    "upgrade_phase": UPGRADE_SCAN_SQL,
}

ALLOCATOR_PROBE_SQL = "SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true"


@dataclass(frozen=True)
class LifecycleCandidate:
    work_kind: str
    work_id: str
    facts: dict[str, Any]


@dataclass(frozen=True)
class LifecycleScanPage:
    candidates: tuple[LifecycleCandidate, ...]
    next_work_kind: str | None
    next_work_id: str | None
    event_allocator_next: int


def _invalid_reply() -> PortError:
    return PortError("invalid_reply", LIFECYCLE_SCAN_OPERATION)


def _construction_error(code: str) -> PortError:
    return PortError(code, LIFECYCLE_SCANNER_CONSTRUCT_OPERATION, connection_usable=False, terminal=True)


def _uuid_text(value: Any) -> str:
    return require_uuid_text(value, operation=LIFECYCLE_SCAN_OPERATION, error_code="invalid_reply")


def _optional_uuid(value: Any) -> str | None:
    if value is None:
        return None
    return _uuid_text(value)


def _optional_text(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise _invalid_reply()
    return value


def _bool(value: Any) -> bool:
    if type(value) is not bool:
        raise _invalid_reply()
    return value


def _count(value: Any) -> int:
    if type(value) is not int or isinstance(value, bool) or not 0 <= value <= SAFE_INTEGER_MAX:
        raise _invalid_reply()
    return value


def _digest(value: Any, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise _invalid_reply()
        return None
    if type(value) is not str or HEX64_LOWER.fullmatch(value) is None:
        raise _invalid_reply()
    return value


def derive_lifecycle_control_anchor(facts: dict[str, Any]) -> str:
    """Versioned digest for an ensure candidate's durable scheduling state."""

    material = {
        "v": 1,
        "fiber_id": facts["fiber_id"],
        "install_id": facts["install_id"],
        "want_on": facts["want_on"],
        "control_seq": facts["control_seq"],
        "current_episode_id": facts["current_episode_id"],
        "episode_state": facts["episode_state"],
        "episode_closed": facts["episode_closed"],
        "install_state": facts["install_state"],
        "retire_started": facts["retire_started"],
        "dispose_requested": facts["dispose_requested"],
        "disposed": facts["disposed"],
        "failure_control_seq": facts["failure_control_seq"],
        "open_reconcile_slots": facts["open_reconcile_slots"],
    }
    return canonical_digest(material)


def _validate_common(work_kind: str, work_id: str, facts: Any) -> dict[str, Any]:
    if work_kind not in WORK_KIND_SET or type(facts) is not dict:
        raise _invalid_reply()
    if work_kind == "upgrade_phase":
        if _uuid_text(work_id) != facts.get("operation_id"):
            raise _invalid_reply()
    elif _uuid_text(work_id) not in {
        str(facts.get("effect_id")), str(facts.get("debt_id")), str(facts.get("install_id")), str(facts.get("fiber_id"))
    }:
        raise _invalid_reply()
    return facts


def _validate_candidate(row: Any) -> LifecycleCandidate:
    if not isinstance(row, (tuple, list)) or len(row) != 3:
        raise _invalid_reply()
    work_kind, work_id, facts = row
    if type(work_kind) is not str or type(work_id) is not str:
        raise _invalid_reply()
    facts = _validate_common(work_kind, work_id, facts)

    if work_kind == "continuation":
        required = {"effect_id", "parent_effect_id", "ordinal", "fiber_id", "episode_id", "kind", "status", "input", "input_digest", "request_actor", "attempt", "fence", "claim_owner", "lease_until_present", "settled_at_present", "outcome_digest"}
        if set(facts) != required or facts["kind"] != "command_reconcile" or facts["status"] != "ready":
            raise _invalid_reply()
        _uuid_text(facts["effect_id"]); _uuid_text(facts["parent_effect_id"]); _uuid_text(facts["fiber_id"])
        _optional_uuid(facts["episode_id"])
        if type(facts["ordinal"]) is not int or not 0 <= facts["ordinal"] <= 15:
            raise _invalid_reply()
        if type(facts["input"]) is not dict or type(facts["request_actor"]) is not str or not facts["request_actor"]:
            raise _invalid_reply()
        _digest(facts["input_digest"], required=True); _digest(facts["outcome_digest"])
        if _count(facts["attempt"]) != 0 or _count(facts["fence"]) != 0 or facts["claim_owner"] is not None:
            raise _invalid_reply()
        if _bool(facts["lease_until_present"]) or _bool(facts["settled_at_present"]):
            raise _invalid_reply()
    elif work_kind == "debt":
        required = {"debt_id", "kind", "state", "principal", "fiber_id", "episode_id", "run_id", "effect_id", "external_obligation_id", "evidence_ref", "reason_code", "resolved_at_present", "resolution_ref", "effect_kind", "effect_status", "resolution_count"}
        if set(facts) != required or facts["kind"] not in {"dispatch", "execution", "inverse"} or facts["state"] not in {"open", "reconciling", "resolved", "accepted_unknown"}:
            raise _invalid_reply()
        _uuid_text(facts["debt_id"])
        for key in ("fiber_id", "episode_id", "run_id", "effect_id"):
            _optional_uuid(facts[key])
        if type(facts["principal"]) is not str or type(facts["reason_code"]) is not str:
            raise _invalid_reply()
        _bool(facts["resolved_at_present"]); _count(facts["resolution_count"])
    elif work_kind == "dispose_pending":
        required = {"install_id", "state", "scope_id", "identity", "version", "owner_fiber_id", "owner_episode_id"}
        if set(facts) != required or facts["state"] != "dispose_pending":
            raise _invalid_reply()
        _uuid_text(facts["install_id"]); _uuid_text(facts["scope_id"])
        _optional_uuid(facts["owner_fiber_id"]); _optional_uuid(facts["owner_episode_id"])
    elif work_kind == "lifecycle_control":
        required = {"fiber_id", "install_id", "scope_id", "want_on", "control_seq", "current_episode_id", "retire_started", "dispose_requested", "disposed", "failure_control_seq", "install_state", "episode_state", "episode_closed", "open_reconcile_slots"}
        if set(facts) != required:
            raise _invalid_reply()
        _uuid_text(facts["fiber_id"]); _uuid_text(facts["install_id"]); _uuid_text(facts["scope_id"])
        _optional_uuid(facts["current_episode_id"])
        if type(facts["want_on"]) is not bool or type(facts["control_seq"]) is not int or facts["control_seq"] < 0:
            raise _invalid_reply()
        for key in ("retire_started", "dispose_requested", "disposed", "episode_closed"):
            if type(facts[key]) is not bool:
                raise _invalid_reply()
        if facts["open_reconcile_slots"] != 0 or facts["install_state"] != "installed":
            raise _invalid_reply()
        facts = dict(facts)
        facts["control_anchor"] = derive_lifecycle_control_anchor(facts)
    elif work_kind == "listener_recovery":
        required = {"effect_id", "parent_effect_id", "ordinal", "fiber_id", "episode_id", "run_id", "kind", "status", "input_digest", "request_actor", "claim_owner", "attempt", "fence", "lease_expired", "settled_at_present", "outcome_digest", "exec_type", "mode", "dispatch_status", "snapshot_listeners"}
        if set(facts) != required or facts["kind"] != "listener_call" or facts["status"] != "claimed":
            raise _invalid_reply()
        _uuid_text(facts["effect_id"]); _uuid_text(facts["parent_effect_id"]); _uuid_text(facts["fiber_id"])
        _optional_uuid(facts["episode_id"]); _optional_uuid(facts["run_id"])
        _digest(facts["input_digest"], required=True); _digest(facts["outcome_digest"])
        if type(facts["claim_owner"]) is not str or not facts["claim_owner"]:
            raise _invalid_reply()
        if type(facts["attempt"]) is not int or type(facts["fence"]) is not int or facts["attempt"] < 1 or facts["fence"] < 1:
            raise _invalid_reply()
        if facts["exec_type"] != "host" or facts["mode"] not in {"emit", "parallel", "serial", "bail", "waterfall"}:
            raise _invalid_reply()
        _bool(facts["lease_expired"])
        if _bool(facts["settled_at_present"]):
            raise _invalid_reply()
    else:
        if set(facts) != {"operation_id", "start_key", "receipt_count"} or type(facts["start_key"]) is not str:
            raise _invalid_reply()
        _count(facts["receipt_count"])
    return LifecycleCandidate(work_kind, work_id, facts)


def _verify_scanner_table_authority(connection: Any) -> None:
    ensure_idle_connection(connection, operation=LIFECYCLE_SCANNER_CONSTRUCT_OPERATION)
    try:
        with connection.cursor() as cursor:
            cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
            cursor.execute(SCANNER_TABLE_AUTHORITY_PROBE_SQL)
            rows = cursor.fetchall()
    except BaseException as exc:
        code = classify_precommit_error(exc)
        try:
            connection.rollback()
            rollback_ok = transaction_status(connection) == TRANSACTION_STATUS_IDLE
        except BaseException:
            rollback_ok = False
        if not rollback_ok:
            raise _construction_error("db_failure") from None
        raise _construction_error(code) from None
    try:
        connection.rollback()
        rollback_ok = transaction_status(connection) == TRANSACTION_STATUS_IDLE
    except BaseException:
        rollback_ok = False
    if not rollback_ok:
        raise _construction_error("db_failure")
    if type(rows) is not list:
        rows = list(rows)
    if len(rows) != len(SCANNER_TABLES):
        raise _construction_error("authority_unavailable")
    for row, table in zip(rows, SCANNER_TABLES):
        if not isinstance(row, (tuple, list)) or len(row) != 6 or row[0] != table or row[1] is not True or any(flag is not False for flag in row[2:]):
            raise _construction_error("authority_unavailable")


class CordisLifecycleScanner:
    """Exclusive readonly scanner for M6 lifecycle and recovery candidates."""

    def __init__(self, observer_connection: Any, *, page_size: int = DEFAULT_PAGE_SIZE) -> None:
        if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValueError(f"page_size must be an integer in [1, {MAX_PAGE_SIZE}]")
        self._observer = verify_query_observer(observer_connection, operation=LIFECYCLE_SCANNER_CONSTRUCT_OPERATION)
        _verify_scanner_table_authority(observer_connection)
        self._connection = observer_connection
        self._page_size = page_size
        self._discarded = False
        self._lock = threading.Lock()

    @property
    def observer_login(self) -> str:
        return self._observer.session_user

    @property
    def profile(self) -> str:
        return self._observer.profile

    @property
    def page_size(self) -> int:
        return self._page_size

    @property
    def discarded(self) -> bool:
        return self._discarded

    def discard(self) -> None:
        self._discarded = True

    def _finish_readonly_transaction(self) -> None:
        try:
            self._connection.rollback()
        except BaseException:
            self._discarded = True
            raise PortError("db_failure", LIFECYCLE_SCAN_OPERATION, connection_usable=False, terminal=True) from None
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discarded = True
            raise PortError("db_failure", LIFECYCLE_SCAN_OPERATION, connection_usable=False, terminal=True)

    def _scan_kind(
        self,
        cursor: Any,
        kind: str,
        cursor_kind: str | None,
        cursor_id: str | None,
        limit: int,
        include_resolved_debt: bool,
    ) -> list[Any]:
        if limit <= 0 or (cursor_kind is not None and kind < cursor_kind):
            return []
        same = cursor_kind == kind
        boundary = cursor_id if same else None
        params: tuple[Any, ...]
        if kind == "debt":
            params = (include_resolved_debt, boundary, boundary, limit)
        else:
            params = (boundary, boundary, limit)
        cursor.execute(KIND_SQL[kind], params)
        rows = cursor.fetchall()
        return list(rows) if type(rows) is not list else rows

    def scan_page(
        self,
        cursor_position: tuple[str, str] | None = None,
        *,
        include_resolved_debt: bool = True,
    ) -> LifecycleScanPage:
        """Return one merged keyset page in one readonly transaction.

        Terminal resolved debt is visible by default for audit/operator scans.
        Driver arbitration may opt out of that metadata projection so terminal
        rows cannot consume its bounded actionable-work scan budget.
        """

        if type(include_resolved_debt) is not bool:
            raise PortError("invalid_request", LIFECYCLE_SCAN_OPERATION)
        cursor_kind = cursor_id = None
        if cursor_position is not None:
            if not isinstance(cursor_position, tuple) or len(cursor_position) != 2:
                raise PortError("invalid_request", LIFECYCLE_SCAN_OPERATION)
            cursor_kind, cursor_id = cursor_position
            if cursor_kind not in WORK_KIND_SET:
                raise PortError("invalid_request", LIFECYCLE_SCAN_OPERATION)
            require_uuid_text(cursor_id, operation=LIFECYCLE_SCAN_OPERATION)
        if not self._lock.acquire(blocking=False):
            raise PortError("connection_not_idle", LIFECYCLE_SCAN_OPERATION)
        try:
            ensure_idle_connection(self._connection, operation=LIFECYCLE_SCAN_OPERATION, discarded=self._discarded)
            try:
                with self._connection.cursor() as cursor:
                    cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
                    cursor.execute(ALLOCATOR_PROBE_SQL)
                    allocator_row = cursor.fetchone()
                    if not isinstance(allocator_row, (tuple, list)) or len(allocator_row) != 1 or type(allocator_row[0]) is not int:
                        raise _invalid_reply()
                    merged: list[tuple[str, str, dict[str, Any]]] = []
                    for kind in WORK_KINDS:
                        merged.extend(self._scan_kind(cursor, kind, cursor_kind, cursor_id, self._page_size, include_resolved_debt))
                    merged.sort(key=lambda row: (row[0], row[1]))
                    merged = merged[: self._page_size]
                candidates = tuple(_validate_candidate(row) for row in merged)
                pairs = [(candidate.work_kind, candidate.work_id) for candidate in candidates]
                if pairs != sorted(pairs) or len(set(pairs)) != len(pairs):
                    raise _invalid_reply()
            except PortError as exc:
                try:
                    self._connection.rollback()
                    rollback_ok = transaction_status(self._connection) == TRANSACTION_STATUS_IDLE
                except BaseException:
                    rollback_ok = False
                if not rollback_ok:
                    self._discarded = True
                    raise PortError("db_failure", LIFECYCLE_SCAN_OPERATION, connection_usable=False, terminal=True) from None
                raise PortError(exc.code, LIFECYCLE_SCAN_OPERATION) from None
            except BaseException:
                try:
                    self._connection.rollback()
                    rollback_ok = transaction_status(self._connection) == TRANSACTION_STATUS_IDLE
                except BaseException:
                    rollback_ok = False
                if not rollback_ok:
                    self._discarded = True
                    raise PortError("db_failure", LIFECYCLE_SCAN_OPERATION, connection_usable=False, terminal=True) from None
                raise PortError("db_failure", LIFECYCLE_SCAN_OPERATION) from None
            self._finish_readonly_transaction()
            if candidates:
                next_kind, next_id = candidates[-1].work_kind, candidates[-1].work_id
            else:
                next_kind, next_id = cursor_kind, cursor_id
            return LifecycleScanPage(candidates, next_kind, next_id, allocator_row[0])
        finally:
            self._lock.release()


__all__ = [
    "ALLOCATOR_PROBE_SQL",
    "CONTINUATION_SCAN_SQL",
    "DEBT_SCAN_SQL",
    "DEFAULT_PAGE_SIZE",
    "DISPOSE_SCAN_SQL",
    "KIND_SQL",
    "LIFECYCLE_CONTROL_SCAN_SQL",
    "LIFECYCLE_SCANNER_CONSTRUCT_OPERATION",
    "LIFECYCLE_SCAN_OPERATION",
    "LISTENER_RECOVERY_SCAN_SQL",
    "MAX_PAGE_SIZE",
    "SCANNER_TABLES",
    "SCANNER_TABLE_AUTHORITY_PROBE_SQL",
    "UPGRADE_SCAN_SQL",
    "WORK_KINDS",
    "CordisLifecycleScanner",
    "LifecycleCandidate",
    "LifecycleScanPage",
    "derive_lifecycle_control_anchor",
]
