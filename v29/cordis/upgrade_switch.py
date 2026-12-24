"""Durable Cordis upgrade switch driver (install → drain → switch → retire).

The driver has no journal and no lifecycle reducer of its own.  Its durable
identity is the exact committed ``command_install`` receipt in the versioned
``cordis/g2-upgrade/v1`` namespace.  Every write is one closed Command request
through the M3 locked command primitive: acquire G, re-read the authoritative
rows in that same transaction, execute at most one ``v29_cordis.advance`` and
let the primitive validate/commit it.  Python never writes domain tables and
never commits around the primitive.
"""
from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any

from v29.contracts.envelope import SAFE_INTEGER_MAX, canonical_digest, canonical_json_bytes, parse_canonical_json
from v29.contracts.errors import CanonicalJSONError
from v29.cordis.dispose_scanner import _canonical_fact_list, derive_dispose_step_anchor
from v29.cordis.sql_command_port import (
    SqlCommandPort,
    _LockedCommandExecution,
    command_effect_id,
    parse_command_request,
    validate_command_response,
)
from v29.cordis.sql_port_boundary import (
    PortError,
    TRANSACTION_STATUS_IDLE,
    ensure_idle_connection,
    principal_id_for_login,
    require_uuid_text,
    transaction_status,
)
from v29.cordis.sql_query_port import SET_TRANSACTION_READ_ONLY_SQL, verify_query_observer

UPGRADE_CONSTRUCT_OPERATION = "upgrade_switch.construct"
UPGRADE_START_OPERATION = "upgrade_switch.start"
UPGRADE_STATUS_OPERATION = "upgrade_switch.status"
UPGRADE_STEP_OPERATION = "upgrade_switch.step"
UPGRADE_OBSERVE_OPERATION = "upgrade_switch.observe"

UPGRADE_KEY_PREFIX = "cordis/g2-upgrade/v1"
HEX64_LOWER = re.compile(r"^[0-9a-f]{64}$")
UUID_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
UPGRADE_KEY_RE = re.compile(
    rf"^{UPGRADE_KEY_PREFIX}/(?P<operation>{UUID_RE})/(?P<install>{UUID_RE})/"
    rf"(?P<fiber>{UUID_RE})/(?P<episode>{UUID_RE})/(?P<seq>0|[1-9][0-9]*)/"
    rf"(?P<owner_episode>{UUID_RE})/(?P<rest>start|off(?:/.*)?|on(?:/.*)?|retire(?:/.*)?)$"
)
UPGRADE_OUTCOMES = frozenset({"idle", "progressed", "replay", "deferred", "refused", "unknown"})
UPGRADE_PHASES = frozenset(
    {
        "off_pending",
        "draining",
        "on_pending",
        "activating",
        "retire_pending",
        "retiring",
        "complete",
        "blocked",
        "unknown",
    }
)
PLAN_KEYS = frozenset({"v", "operation_id", "source", "declaration"})
PLAN_SOURCE_KEYS = frozenset({"install_id", "fiber_id", "episode_id", "control_seq", "owner_episode_id"})
FORBIDDEN_PLAN_FIELDS = frozenset({"actor", "principal", "dsn", "sql", "connection", "login"})

UPGRADE_TABLES = (
    "contributions",
    "debts",
    "effects",
    "episodes",
    "events",
    "fibers",
    "installs",
    "pins",
    "requests",
    "runs",
    "scopes",
)
UPGRADE_TABLE_AUTHORITY_PROBE_SQL = (
    "SELECT t.table_name::text, "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'SELECT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'INSERT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'UPDATE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'DELETE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'TRUNCATE') "
    "FROM (VALUES ('contributions'),('debts'),('effects'),('episodes'),('events'),('fibers'),"
    "('installs'),('pins'),('requests'),('runs'),('scopes')) AS t(table_name) ORDER BY t.table_name"
)

OP_RECEIPTS_SQL = (
    "SELECT principal, request_key, verb, effect_id::text, request_canonical_bytes, request_digest, "
    "request_state, response_envelope FROM v29_cordis.requests "
    "WHERE request_key LIKE %s ORDER BY principal, request_key"
)
EXACT_RECEIPTS_SQL = (
    "SELECT principal, request_key, verb, effect_id::text, request_canonical_bytes, request_digest, "
    "request_state, response_envelope FROM v29_cordis.requests WHERE request_key=%s ORDER BY principal"
)
EFFECT_SQL = (
    "SELECT kind, status, request_actor, parent_effect_id::text, ordinal, fiber_id::text, episode_id::text, "
    "input, input_digest, outcome_digest, attempt, fence, claim_owner, lease_until IS NOT NULL, settled_at IS NOT NULL "
    "FROM v29_cordis.effects WHERE effect_id=%s::uuid"
)
INSTALL_SQL = (
    "SELECT install_id::text, scope_id::text, owner_fiber_id::text, owner_episode_id::text, identity, version, "
    "manifest, contracts, artifact_bytes_digest, artifact_kind, state, policy_ref, overlay, disposed_at IS NOT NULL "
    "FROM v29_cordis.installs WHERE install_id=%s::uuid"
)
FIBER_SQL = (
    "SELECT fiber_id::text, install_id::text, owner_fiber_id::text, owner_episode_id::text, scope_id::text, want_on, "
    "control_seq, current_episode_id::text, retire_started_at IS NOT NULL, dispose_requested_at IS NOT NULL, "
    "disposed_at IS NOT NULL, failure FROM v29_cordis.fibers WHERE fiber_id=%s::uuid"
)
EPISODE_SQL = (
    "SELECT episode_id::text, fiber_id::text, epoch, state, closed_at IS NOT NULL, iterator, committed_view "
    "FROM v29_cordis.episodes WHERE episode_id=%s::uuid"
)
PHYSICAL_FACTS_SQL = """
SELECT
 (SELECT count(*) FROM v29_cordis.episodes e WHERE e.fiber_id=%s::uuid AND e.closed_at IS NULL),
 (SELECT count(*) FROM v29_cordis.contributions c WHERE c.fiber_id=%s::uuid AND c.released_at IS NULL),
 (SELECT count(DISTINCT p.pin_id) FROM v29_cordis.pins p WHERE p.released_at IS NULL AND (
   p.consumer_fiber_id=%s::uuid OR p.contribution_id IN
    (SELECT c.contribution_id FROM v29_cordis.contributions c WHERE c.fiber_id=%s::uuid))),
 (SELECT count(*) FROM v29_cordis.runs r WHERE r.owner_fiber_id=%s::uuid AND r.ended_at IS NULL),
 (SELECT count(*) FROM v29_cordis.effects x WHERE x.status IN ('ready','claimed') AND (
   x.fiber_id=%s::uuid OR x.episode_id IN (SELECT e.episode_id FROM v29_cordis.episodes e WHERE e.fiber_id=%s::uuid)
   OR x.run_id IN (SELECT r.run_id FROM v29_cordis.runs r WHERE r.owner_fiber_id=%s::uuid))),
 (SELECT count(*) FROM v29_cordis.effects x WHERE x.status='unknown' AND (
   x.fiber_id=%s::uuid OR x.episode_id IN (SELECT e.episode_id FROM v29_cordis.episodes e WHERE e.fiber_id=%s::uuid)
   OR x.run_id IN (SELECT r.run_id FROM v29_cordis.runs r WHERE r.owner_fiber_id=%s::uuid))),
 (SELECT EXISTS(
   SELECT 1 FROM v29_cordis.effects x WHERE x.kind='host_io' AND (
    x.fiber_id=%s::uuid OR x.episode_id IN (SELECT e.episode_id FROM v29_cordis.episodes e WHERE e.fiber_id=%s::uuid)
    OR x.run_id IN (SELECT r.run_id FROM v29_cordis.runs r WHERE r.owner_fiber_id=%s::uuid))))
"""

LIVE_SERVICE_KEYS_SQL = (
    "SELECT c.key FROM v29_cordis.contributions c WHERE c.fiber_id=%s::uuid AND c.episode_id=%s::uuid "
    "AND c.kind='service' AND c.released_at IS NULL AND c.withdrawn_at IS NULL ORDER BY c.realm, c.key"
)
LIVE_SCOPE_SERVICE_KEYS_SQL = """WITH RECURSIVE lineage(scope_id) AS (
  SELECT s.scope_id FROM v29_cordis.scopes s WHERE s.scope_id=%s::uuid
  UNION
  SELECT s.parent_scope_id FROM lineage l JOIN v29_cordis.scopes s ON s.scope_id=l.scope_id
  WHERE s.parent_scope_id IS NOT NULL
)
SELECT DISTINCT c.key
FROM v29_cordis.contributions c
JOIN v29_cordis.fibers f ON f.fiber_id=c.fiber_id
JOIN v29_cordis.episodes e ON e.episode_id=c.episode_id AND e.fiber_id=f.fiber_id
WHERE f.scope_id IN (SELECT scope_id FROM lineage)
  AND f.current_episode_id=e.episode_id AND f.want_on AND f.dispose_requested_at IS NULL AND f.disposed_at IS NULL
  AND e.state='active' AND e.closed_at IS NULL
  AND c.kind='service' AND c.withdrawn_at IS NULL AND c.released_at IS NULL"""

CONTINUATIONS_SQL = """WITH RECURSIVE chain AS (
  SELECT e.effect_id, e.parent_effect_id, e.ordinal, e.status, e.input, e.input_digest,
         e.request_actor, e.attempt, e.fence, e.outcome_digest, e.claim_owner, e.lease_until, e.settled_at, 1 AS depth
  FROM v29_cordis.effects e
  WHERE e.parent_effect_id=%s::uuid AND e.kind='command_reconcile'
  UNION ALL
  SELECT e.effect_id, e.parent_effect_id, e.ordinal, e.status, e.input, e.input_digest,
         e.request_actor, e.attempt, e.fence, e.outcome_digest, e.claim_owner, e.lease_until, e.settled_at, c.depth+1
  FROM chain c JOIN v29_cordis.effects e ON e.parent_effect_id=c.effect_id AND e.kind='command_reconcile'
  WHERE c.depth < 512
)
SELECT effect_id::text, parent_effect_id::text, ordinal, status, input, input_digest, request_actor,
       attempt, fence, outcome_digest, claim_owner, lease_until IS NOT NULL, settled_at IS NOT NULL, depth
FROM chain ORDER BY depth, effect_id::text"""
DISPOSE_PROGRESS_SQL = (
    "SELECT global_seq, effect_id::text, payload_digest FROM v29_cordis.events "
    "WHERE entity_type='install' AND entity_id=%s::uuid AND event_kind='install_dispose_progress' "
    "ORDER BY global_seq DESC LIMIT 1"
)
INITIAL_DISPOSE_SQL = (
    "SELECT effect_id::text FROM v29_cordis.events WHERE entity_type='install' AND entity_id=%s::uuid "
    "AND event_kind='install_dispose_progress' AND payload->>'phase'='requested' "
    "ORDER BY global_seq ASC LIMIT 1"
)
FOREIGN_DISPOSE_SQL = (
    "SELECT effect_id::text, request_actor FROM v29_cordis.effects WHERE kind='command_dispose' "
    "AND parent_effect_id IS NULL AND input->>'install_id'=%s ORDER BY effect_id::text"
)
RETIRE_CLOSURE_SQL = """WITH RECURSIVE sub(fiber_id) AS (
  SELECT f.fiber_id FROM v29_cordis.fibers f WHERE f.install_id=%s::uuid
  UNION
  SELECT child.fiber_id FROM sub s JOIN v29_cordis.fibers child ON child.owner_fiber_id=s.fiber_id
), sub_installs AS (
  SELECT DISTINCT f.install_id FROM v29_cordis.fibers f WHERE f.fiber_id IN (SELECT fiber_id FROM sub)
)
SELECT
 (SELECT count(*) FROM v29_cordis.fibers f WHERE f.install_id IN (SELECT install_id FROM sub_installs)),
 (SELECT count(*) FROM v29_cordis.fibers f WHERE f.install_id IN (SELECT install_id FROM sub_installs) AND f.disposed_at IS NOT NULL),
 (SELECT count(*) FROM v29_cordis.installs i WHERE i.install_id IN (SELECT install_id FROM sub_installs)),
 (SELECT count(*) FROM v29_cordis.installs i WHERE i.install_id IN (SELECT install_id FROM sub_installs) AND i.state='disposed'),
 (SELECT count(*) FROM v29_cordis.episodes e WHERE e.fiber_id IN (SELECT fiber_id FROM sub) AND e.closed_at IS NULL),
 (SELECT count(*) FROM v29_cordis.contributions c WHERE c.fiber_id IN (SELECT fiber_id FROM sub) AND c.released_at IS NULL),
 (SELECT count(DISTINCT p.pin_id) FROM v29_cordis.pins p WHERE p.released_at IS NULL AND (
   p.consumer_fiber_id IN (SELECT fiber_id FROM sub) OR p.contribution_id IN
    (SELECT c.contribution_id FROM v29_cordis.contributions c WHERE c.fiber_id IN (SELECT fiber_id FROM sub)))),
 (SELECT count(*) FROM v29_cordis.runs r WHERE r.owner_fiber_id IN (SELECT fiber_id FROM sub) AND r.ended_at IS NULL),
 (SELECT EXISTS(SELECT 1 FROM sub_installs si WHERE si.install_id=%s::uuid))
"""


@dataclass(frozen=True)
class UpgradeContinuation:
    effect_id: str
    parent_effect_id: str
    ordinal: int
    status: str
    payload: dict[str, Any]
    input_digest: str
    request_actor: str
    request_key: str
    depth: int


@dataclass(frozen=True)
class UpgradeStepSelection:
    kind: str
    request_key: str
    effect_id: str
    payload: dict[str, Any]
    phase: str
    continuation: UpgradeContinuation | None = None


@dataclass(frozen=True)
class UpgradeSwitchCandidate:
    operation_id: str
    actor: str
    phase: str
    anchor: str
    selection: UpgradeStepSelection


@dataclass(frozen=True)
class UpgradeSwitchStatus:
    operation_id: str
    phase: str
    reason: str | None
    actor: str | None
    candidate: UpgradeSwitchCandidate | None
    facts: dict[str, Any]


@dataclass(frozen=True)
class UpgradeSwitchStepResult:
    outcome: str
    operation_id: str | None
    phase: str | None
    selection: UpgradeStepSelection | None
    reason: str | None
    response: dict[str, Any] | None
    advance_called: bool
    receipt_state: str | None = None
    receipt_exact: bool | None = None
    anchor: str | None = None


@dataclass(frozen=True)
class _Receipt:
    principal: str
    key: str
    verb: str
    effect_id: str
    payload_canonical: bytes
    digest: str
    state: str
    response: Any


@dataclass(frozen=True)
class _Operation:
    operation_id: str
    source_install: str
    source_fiber: str
    source_episode: str
    source_seq: int
    owner_episode: str
    base_key: str
    start_key: str
    payload: dict[str, Any]
    payload_canonical: bytes
    actor: str
    principal: str
    start: _Receipt


def upgrade_key_base(
    operation_id: str,
    source_install: str,
    source_fiber: str,
    source_episode: str,
    source_seq: int,
    owner_episode: str,
) -> str:
    for value in (operation_id, source_install, source_fiber, source_episode, owner_episode):
        require_uuid_text(value, operation=UPGRADE_START_OPERATION, error_code="invalid_request")
    if type(source_seq) is not int or not 0 <= source_seq <= SAFE_INTEGER_MAX:
        raise PortError("invalid_request", UPGRADE_START_OPERATION)
    return (
        f"{UPGRADE_KEY_PREFIX}/{operation_id}/{source_install}/{source_fiber}/"
        f"{source_episode}/{source_seq}/{owner_episode}"
    )


def upgrade_phase_key(base_key: str, phase: str, *, detail: str | None = None, digest: str | None = None) -> str:
    if phase not in {"start", "off", "on", "retire"}:
        raise PortError("invalid_request", UPGRADE_STEP_OPERATION)
    key = f"{base_key}/{phase}"
    if detail is not None:
        if detail not in {"ensure", "dispose"} or type(digest) is not str or HEX64_LOWER.fullmatch(digest) is None:
            raise PortError("invalid_request", UPGRADE_STEP_OPERATION)
        key += f"/{detail}/{digest}"
    if len(key) > 512:
        raise PortError("invalid_request", UPGRADE_STEP_OPERATION)
    return key


def _invalid_reply(operation: str = UPGRADE_STEP_OPERATION) -> PortError:
    return PortError("invalid_reply", operation)


def _rows(cursor: Any) -> list[Any]:
    value = cursor.fetchall()
    return value if type(value) is list else list(value)


def _one(cursor: Any, sql: str, params: tuple[Any, ...]) -> Any:
    cursor.execute(sql, params)
    rows = _rows(cursor)
    if len(rows) > 1:
        raise _invalid_reply()
    return rows[0] if rows else None


def _uuid(value: Any, *, operation: str = UPGRADE_STEP_OPERATION) -> str:
    return require_uuid_text(value, operation=operation, error_code="invalid_reply")


def _optional_uuid(value: Any) -> str | None:
    return None if value is None else _uuid(value)


def _canonical_payload_bytes(payload: dict[str, Any]) -> bytes:
    return canonical_json_bytes(payload)


def _parse_receipt(row: Any) -> _Receipt:
    if not isinstance(row, (tuple, list)) or len(row) != 8:
        raise _invalid_reply()
    principal, key, verb, effect_id, payload, digest, state, response = row
    if isinstance(payload, memoryview):
        payload = payload.tobytes()
    if (
        type(principal) is not str
        or type(key) is not str
        or type(verb) is not str
        or type(payload) is not bytes
        or type(digest) is not str
        or HEX64_LOWER.fullmatch(digest) is None
        or type(state) is not str
    ):
        raise _invalid_reply()
    return _Receipt(principal, key, verb, _uuid(effect_id), payload, digest, state, response)


def _parse_effect_id(value: Any) -> str | None:
    if value is None:
        return None
    return _uuid(value)


def _continuations(cursor: Any, root_effect_id: str, actor: str) -> tuple[UpgradeContinuation, ...]:
    cursor.execute(CONTINUATIONS_SQL, (root_effect_id,))
    out: list[UpgradeContinuation] = []
    for row in _rows(cursor):
        if not isinstance(row, (tuple, list)) or len(row) != 14:
            raise _invalid_reply()
        (
            effect_id,
            parent_id,
            ordinal,
            status,
            payload,
            digest,
            request_actor,
            attempt,
            fence,
            outcome_digest,
            claim_owner,
            lease_present,
            settled_present,
            depth,
        ) = row
        effect_id = _uuid(effect_id)
        parent_id = _uuid(parent_id)
        if type(ordinal) is not int or not 0 <= ordinal <= 15 or type(payload) is not dict:
            raise _invalid_reply()
        if type(request_actor) is not str or type(status) is not str or type(depth) is not int:
            raise _invalid_reply()
        key = f"cordis/reconcile/{parent_id}/{ordinal}"
        principal = principal_id_for_login(request_actor)
        if str(command_effect_id(principal, "command_reconcile", key)) != effect_id:
            raise _invalid_reply()
        if request_actor != actor or canonical_digest(payload) != digest:
            raise _invalid_reply()
        if status == "ready" and (attempt != 0 or fence != 0 or claim_owner is not None or lease_present or settled_present):
            raise _invalid_reply()
        if status == "succeeded" and (type(outcome_digest) is not str or not settled_present):
            raise _invalid_reply()
        out.append(
            UpgradeContinuation(
                effect_id=effect_id,
                parent_effect_id=parent_id,
                ordinal=ordinal,
                status=status,
                payload=dict(payload),
                input_digest=digest,
                request_actor=request_actor,
                request_key=key,
                depth=depth,
            )
        )
    return tuple(out)


def _wire(kind: str, key: str, payload: dict[str, Any]) -> bytes:
    return canonical_json_bytes({"v": 1, "kind": kind, "request_key": key, "payload": payload})


def _validate_wire(kind: str, key: str, payload: dict[str, Any]) -> None:
    try:
        parsed = parse_command_request(_wire(kind, key, payload))
    except PortError:
        raise PortError("invalid_request", UPGRADE_STEP_OPERATION) from None
    if parsed["kind"] != kind or parsed["request_key"] != key or parsed["payload"] != payload:
        raise PortError("invalid_request", UPGRADE_STEP_OPERATION)


def _slot_contracts(manifest: Any) -> tuple[tuple[str, str, str], ...]:
    if type(manifest) is not dict or type(manifest.get("provides")) is not list:
        return ()
    result = []
    for item in manifest["provides"]:
        if type(item) is not dict:
            return ()
        descriptor = item.get("descriptor")
        result.append((str(item.get("key")), str((descriptor or {}).get("capability")), str(item.get("contract_version"))))
    return tuple(sorted(result))


def _slot_keys(manifest: Any) -> tuple[str, ...]:
    return tuple(sorted(item[0] for item in _slot_contracts(manifest)))


def _parse_plan(plan: Any) -> dict[str, Any]:
    if type(plan) is not dict or set(plan) != set(PLAN_KEYS) or plan.get("v") != 1:
        raise PortError("invalid_request", UPGRADE_START_OPERATION)
    if FORBIDDEN_PLAN_FIELDS & set(plan):
        raise PortError("invalid_request", UPGRADE_START_OPERATION)
    source = plan["source"]
    if type(source) is not dict or set(source) != set(PLAN_SOURCE_KEYS):
        raise PortError("invalid_request", UPGRADE_START_OPERATION)
    if FORBIDDEN_PLAN_FIELDS & set(source):
        raise PortError("invalid_request", UPGRADE_START_OPERATION)
    operation_id = require_uuid_text(plan["operation_id"], operation=UPGRADE_START_OPERATION, error_code="invalid_request")
    install = require_uuid_text(source["install_id"], operation=UPGRADE_START_OPERATION, error_code="invalid_request")
    fiber = require_uuid_text(source["fiber_id"], operation=UPGRADE_START_OPERATION, error_code="invalid_request")
    episode = require_uuid_text(source["episode_id"], operation=UPGRADE_START_OPERATION, error_code="invalid_request")
    owner_episode = require_uuid_text(source["owner_episode_id"], operation=UPGRADE_START_OPERATION, error_code="invalid_request")
    seq = source["control_seq"]
    if type(seq) is not int or not 0 <= seq <= SAFE_INTEGER_MAX:
        raise PortError("invalid_request", UPGRADE_START_OPERATION)
    declaration = plan["declaration"]
    if type(declaration) is not dict or FORBIDDEN_PLAN_FIELDS & set(declaration):
        raise PortError("invalid_request", UPGRADE_START_OPERATION)
    base = upgrade_key_base(operation_id, install, fiber, episode, seq, owner_episode)
    key = upgrade_phase_key(base, "start")
    try:
        parse_command_request(_wire("command_install", key, declaration))
    except PortError:
        raise PortError("invalid_request", UPGRADE_START_OPERATION) from None
    return {
        "operation_id": operation_id,
        "source_install": install,
        "source_fiber": fiber,
        "source_episode": episode,
        "source_seq": seq,
        "owner_episode": owner_episode,
        "base_key": base,
        "start_key": key,
        "payload": declaration,
        "payload_canonical": canonical_json_bytes(declaration),
    }


class UpgradeSwitchDriver:
    """Runtime-authority upgrade driver bound to one writer and one observer."""

    def __init__(self, command_port: SqlCommandPort, observer_connection: Any) -> None:
        if type(command_port) is not SqlCommandPort:
            raise PortError("authority_unavailable", UPGRADE_CONSTRUCT_OPERATION, terminal=True)
        identity = command_port._identity
        if identity.group != "v29_runtime":
            raise PortError("authority_unavailable", UPGRADE_CONSTRUCT_OPERATION, terminal=True)
        if observer_connection is None or observer_connection is command_port._runner._connection:
            raise PortError("authority_unavailable", UPGRADE_CONSTRUCT_OPERATION, terminal=True)
        try:
            self._observer = verify_query_observer(observer_connection, operation=UPGRADE_CONSTRUCT_OPERATION)
        except PortError as exc:
            raise PortError(exc.code, UPGRADE_CONSTRUCT_OPERATION, terminal=True) from None
        self._verify_observer_table_authority(observer_connection)
        self._port = command_port
        self._observer_connection = observer_connection
        self._writer_login = identity.session_user
        self._principal_id = command_port.principal_id
        self._lock = threading.Lock()
        self._discarded = False
        self._unknown_attempts: set[tuple[str, str]] = set()

    @property
    def writer_login(self) -> str:
        return self._writer_login

    @property
    def observer_login(self) -> str:
        return self._observer.session_user

    @property
    def discarded(self) -> bool:
        return self._discarded or self._port._runner.discarded

    def discard(self) -> None:
        self._discarded = True
        self._port._runner.discard()

    def _verify_observer_table_authority(self, connection: Any) -> None:
        cursor = None
        try:
            cursor = connection.cursor()
            cursor.execute(UPGRADE_TABLE_AUTHORITY_PROBE_SQL)
            rows = _rows(cursor)
        except BaseException:
            if cursor is not None:
                try:
                    cursor.close()
                finally:
                    self._observer_rollback_quietly()
            raise PortError("authority_unavailable", UPGRADE_CONSTRUCT_OPERATION, terminal=True) from None
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except BaseException:
                    pass
        rollback_ok = self._rollback_to_idle(connection)
        expected = [(table, True, False, False, False, False) for table in UPGRADE_TABLES]
        if rows != expected or not rollback_ok:
            raise PortError("authority_unavailable", UPGRADE_CONSTRUCT_OPERATION, terminal=True)

    def _rollback_to_idle(self, connection: Any) -> bool:
        try:
            connection.rollback()
        except BaseException:
            return False
        return transaction_status(connection) == TRANSACTION_STATUS_IDLE

    def _observer_rollback_quietly(self) -> None:
        try:
            self._observer_connection.rollback()
        except BaseException:
            pass

    def _observer_begin(self) -> Any:
        ensure_idle_connection(self._observer_connection, operation=UPGRADE_OBSERVE_OPERATION)
        cursor = self._observer_connection.cursor()
        try:
            cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
        except BaseException:
            try:
                cursor.close()
            finally:
                self._observer_rollback_quietly()
            raise PortError("db_failure", UPGRADE_OBSERVE_OPERATION) from None
        return cursor

    def _observer_finish(self, cursor: Any) -> None:
        try:
            cursor.close()
        except BaseException:
            pass
        try:
            self._observer_connection.rollback()
        except BaseException:
            raise PortError("db_failure", UPGRADE_OBSERVE_OPERATION) from None
        if transaction_status(self._observer_connection) != TRANSACTION_STATUS_IDLE:
            raise PortError("db_failure", UPGRADE_OBSERVE_OPERATION)

    def _result(
        self,
        outcome: str,
        *,
        operation_id: str | None = None,
        phase: str | None = None,
        selection: UpgradeStepSelection | None = None,
        reason: str | None = None,
        response: dict[str, Any] | None = None,
        advance_called: bool = False,
        receipt_state: str | None = None,
        receipt_exact: bool | None = None,
        anchor: str | None = None,
    ) -> UpgradeSwitchStepResult:
        if outcome not in UPGRADE_OUTCOMES:
            raise ValueError("unknown upgrade outcome")
        return UpgradeSwitchStepResult(
            outcome, operation_id, phase, selection, reason, response, advance_called, receipt_state, receipt_exact, anchor
        )

    # ------------------------- readonly projection -------------------------

    def _fetch_receipts(self, cursor: Any, key_or_pattern: str, *, pattern: bool) -> tuple[_Receipt, ...]:
        sql = OP_RECEIPTS_SQL if pattern else EXACT_RECEIPTS_SQL
        cursor.execute(sql, (key_or_pattern,))
        return tuple(_parse_receipt(row) for row in _rows(cursor))

    def _effect_row(self, cursor: Any, effect_id: str) -> Any:
        return _one(cursor, EFFECT_SQL, (effect_id,))

    def _receipt_exact(
        self,
        cursor: Any,
        receipt: _Receipt,
        *,
        kind: str,
        key: str,
        payload: dict[str, Any],
        principal: str,
    ) -> bool:
        if receipt.key != key or receipt.verb != kind or receipt.principal != principal:
            return False
        if receipt.state != "committed" or receipt.payload_canonical != canonical_json_bytes(payload):
            return False
        if receipt.digest != canonical_digest(payload):
            return False
        expected = str(command_effect_id(uuid.UUID(principal), kind, key))
        if receipt.effect_id != expected or type(receipt.response) is not dict:
            return False
        try:
            response = validate_command_response(canonical_json_bytes(receipt.response), expected_effect_id=uuid.UUID(expected))
        except (PortError, CanonicalJSONError, ValueError, TypeError, RecursionError):
            return False
        if response.get("disposition") != "committed":
            return False
        row = self._effect_row(cursor, expected)
        if not isinstance(row, (tuple, list)) or len(row) != 15:
            return False
        return (
            row[0] == kind
            and row[1] == "succeeded"
            and type(row[2]) is str
            and row[7] == payload
            and row[8] == canonical_digest(payload)
            and row[10] == 0
            and row[11] == 0
            and row[12] is None
            and row[13] is False
            and row[14] is True
        )

    def _parse_operation(self, cursor: Any, operation_id: str) -> _Operation | None:
        pattern = f"{UPGRADE_KEY_PREFIX}/{operation_id}/%/start"
        starts = [r for r in self._fetch_receipts(cursor, pattern, pattern=True) if UPGRADE_KEY_RE.fullmatch(r.key)]
        if len(starts) != 1:
            return None
        start = starts[0]
        match = UPGRADE_KEY_RE.fullmatch(start.key)
        assert match is not None
        try:
            payload = parse_canonical_json(start.payload_canonical)
        except (CanonicalJSONError, ValueError, TypeError, RecursionError):
            raise _invalid_reply(UPGRADE_STATUS_OPERATION) from None
        if type(payload) is not dict:
            raise _invalid_reply(UPGRADE_STATUS_OPERATION)
        effect = self._effect_row(cursor, start.effect_id)
        if not isinstance(effect, (tuple, list)) or len(effect) != 15 or type(effect[2]) is not str:
            raise _invalid_reply(UPGRADE_STATUS_OPERATION)
        actor = effect[2]
        if str(principal_id_for_login(actor)) != start.principal:
            raise _invalid_reply(UPGRADE_STATUS_OPERATION)
        base = start.key[: -len("/start")]
        seq_text = match.group("seq")
        return _Operation(
            operation_id=match.group("operation"),
            source_install=match.group("install"),
            source_fiber=match.group("fiber"),
            source_episode=match.group("episode"),
            source_seq=int(seq_text),
            owner_episode=match.group("owner_episode"),
            base_key=base,
            start_key=start.key,
            payload=payload,
            payload_canonical=start.payload_canonical,
            actor=actor,
            principal=start.principal,
            start=start,
        )

    def _install(self, cursor: Any, install_id: str) -> dict[str, Any] | None:
        row = _one(cursor, INSTALL_SQL, (install_id,))
        if row is None:
            return None
        if len(row) != 14:
            raise _invalid_reply()
        return {
            "install_id": _uuid(row[0]),
            "scope_id": _uuid(row[1]),
            "owner_fiber_id": _optional_uuid(row[2]),
            "owner_episode_id": _optional_uuid(row[3]),
            "identity": row[4],
            "version": row[5],
            "manifest": row[6],
            "contracts": row[7],
            "artifact_digest": row[8],
            "artifact_kind": row[9],
            "state": row[10],
            "policy_ref": row[11],
            "overlay": row[12],
            "disposed": row[13],
        }

    def _fiber(self, cursor: Any, fiber_id: str) -> dict[str, Any] | None:
        row = _one(cursor, FIBER_SQL, (fiber_id,))
        if row is None:
            return None
        if len(row) != 12:
            raise _invalid_reply()
        return {
            "fiber_id": _uuid(row[0]),
            "install_id": _uuid(row[1]),
            "owner_fiber_id": _optional_uuid(row[2]),
            "owner_episode_id": _optional_uuid(row[3]),
            "scope_id": _uuid(row[4]),
            "want_on": row[5],
            "control_seq": row[6],
            "current_episode_id": _optional_uuid(row[7]),
            "retire": row[8],
            "dispose_requested": row[9],
            "disposed": row[10],
            "failure": row[11],
        }

    def _episode(self, cursor: Any, episode_id: str | None) -> dict[str, Any] | None:
        if episode_id is None:
            return None
        row = _one(cursor, EPISODE_SQL, (episode_id,))
        if row is None:
            return None
        if len(row) != 7:
            raise _invalid_reply()
        return {
            "episode_id": _uuid(row[0]),
            "fiber_id": _uuid(row[1]),
            "epoch": row[2],
            "state": row[3],
            "closed": row[4],
            "iterator": row[5],
            "committed_view": row[6],
        }

    def _physical(self, cursor: Any, fiber_id: str) -> dict[str, Any]:
        params = (fiber_id,) * 14
        row = _one(cursor, PHYSICAL_FACTS_SQL, params)
        if row is None or len(row) != 7:
            raise _invalid_reply()
        names = ("open_episodes", "live_contributions", "live_pins", "open_runs", "open_effects", "unknown_effects", "host_io")
        return dict(zip(names, row))

    def _live_service_keys(self, cursor: Any, fiber_id: str, episode_id: str | None) -> tuple[str, ...]:
        if episode_id is None:
            return ()
        cursor.execute(LIVE_SERVICE_KEYS_SQL, (fiber_id, episode_id))
        return tuple(str(row[0]) for row in _rows(cursor))

    def _continuation_state(
        self, cursor: Any, receipt: _Receipt | None, actor: str
    ) -> tuple[tuple[UpgradeContinuation, ...], UpgradeContinuation | None, bool]:
        if receipt is None:
            return (), None, True
        chain = _continuations(cursor, receipt.effect_id, actor)
        ready = [item for item in chain if item.status == "ready"]
        if len(ready) > 1:
            return chain, None, False
        open_bad = [item for item in chain if item.status in ("claimed", "unknown")]
        if open_bad:
            return chain, None, False
        return chain, (ready[0] if ready else None), True

    def _receipt_for(self, receipts: tuple[_Receipt, ...], key: str) -> _Receipt | None:
        matches = [receipt for receipt in receipts if receipt.key == key]
        return matches[0] if len(matches) == 1 else None

    def _phase_continuation_state(
        self,
        cursor: Any,
        receipts: tuple[_Receipt, ...],
        op: _Operation,
        phase: str,
    ) -> tuple[tuple[UpgradeContinuation, ...], UpgradeContinuation | None, bool]:
        prefix = op.base_key + "/" + phase
        roots = [
            receipt
            for receipt in receipts
            if receipt.verb == "command_reconcile"
            and (receipt.key == prefix or receipt.key.startswith(prefix + "/ensure/"))
        ]
        all_chain: list[UpgradeContinuation] = []
        ready_all: list[UpgradeContinuation] = []
        for receipt in sorted(roots, key=lambda item: item.key):
            chain, ready, chain_ok = self._continuation_state(cursor, receipt, op.actor)
            if not chain_ok:
                return tuple(all_chain), None, False
            all_chain.extend(chain)
            if ready is not None:
                ready_all.append(ready)
        if len(ready_all) > 1:
            return tuple(all_chain), None, False
        return tuple(all_chain), (ready_all[0] if ready_all else None), True

    def _stored_reconcile_receipt_exact(self, cursor: Any, receipt: _Receipt, op: _Operation) -> bool:
        try:
            payload = parse_canonical_json(receipt.payload_canonical)
        except (CanonicalJSONError, ValueError, TypeError, RecursionError):
            return False
        if type(payload) is not dict or payload.get("fiber_id") not in {op.source_fiber, op.payload.get("fiber_id")}:
            return False
        if payload.get("action") not in {"on", "off", "ensure"} or type(payload.get("expected_control_seq")) is not int:
            return False
        return self._receipt_exact(
            cursor, receipt, kind="command_reconcile", key=receipt.key, payload=payload, principal=op.principal
        )

    def _validate_operation_receipts(self, cursor: Any, op: _Operation, receipts: tuple[_Receipt, ...]) -> str | None:
        if not self._receipt_exact(
            cursor, op.start, kind="command_install", key=op.start_key, payload=op.payload, principal=op.principal
        ):
            return "start_receipt_not_exact"
        seen_rest: set[str] = set()
        for receipt in receipts:
            match = UPGRADE_KEY_RE.fullmatch(receipt.key)
            if match is None or match.group("operation") != op.operation_id:
                return "upgrade_namespace_foreign"
            rest = match.group("rest")
            seen_rest.add(rest)
            if receipt.principal != op.principal:
                return "upgrade_actor_conflict"
            if receipt.state != "committed":
                return "upgrade_receipt_unknown"
        if "start" not in seen_rest:
            return "upgrade_start_missing"
        order = {"off": 1, "on": 2, "retire": 3}
        for name, minimum in order.items():
            if any(rest == name or rest.startswith(name + "/") for rest in seen_rest):
                if minimum >= 2 and "off" not in seen_rest:
                    return "upgrade_phase_chain_missing"
                if minimum >= 3 and "on" not in seen_rest:
                    return "upgrade_phase_chain_missing"
        return None

    def _domain_snapshot(self, cursor: Any, op: _Operation) -> dict[str, Any]:
        source_install = self._install(cursor, op.source_install)
        source_fiber = self._fiber(cursor, op.source_fiber)
        target_install_id = op.payload.get("install_id")
        target_fiber_id = op.payload.get("fiber_id")
        target_install = self._install(cursor, target_install_id) if type(target_install_id) is str else None
        target_fiber = self._fiber(cursor, target_fiber_id) if type(target_fiber_id) is str else None
        source_episode = self._episode(cursor, op.source_episode)
        source_current_episode = self._episode(
            cursor, source_fiber.get("current_episode_id") if source_fiber is not None else None
        )
        target_episode = self._episode(cursor, target_fiber.get("current_episode_id") if target_fiber is not None else None)
        owner_fiber = self._fiber(cursor, source_install["owner_fiber_id"]) if source_install and source_install["owner_fiber_id"] else None
        owner_episode = self._episode(cursor, op.owner_episode)
        source_physical = self._physical(cursor, op.source_fiber)
        target_physical = self._physical(cursor, target_fiber_id) if type(target_fiber_id) is str else None
        target_live_keys = self._live_service_keys(
            cursor, target_fiber_id, target_fiber.get("current_episode_id") if target_fiber else None
        ) if type(target_fiber_id) is str else ()
        return {
            "source_install": source_install,
            "source_fiber": source_fiber,
            "source_episode": source_episode,
            "source_current_episode": source_current_episode,
            "target_install": target_install,
            "target_fiber": target_fiber,
            "target_episode": target_episode,
            "owner_fiber": owner_fiber,
            "owner_episode": owner_episode,
            "source_physical": source_physical,
            "target_physical": target_physical,
            "target_live_keys": target_live_keys,
        }

    def _declaration_error(self, op: _Operation, snap: dict[str, Any]) -> str | None:
        si = snap["source_install"]
        sf = snap["source_fiber"]
        ti = snap["target_install"]
        tf = snap["target_fiber"]
        payload = op.payload
        if si is None or sf is None or ti is None or tf is None:
            return "upgrade_invariant_missing"
        if sf["install_id"] != op.source_install or tf["install_id"] != payload["install_id"]:
            return "upgrade_invariant_install"
        if si["owner_fiber_id"] is None or si["owner_episode_id"] != op.owner_episode:
            return "upgrade_owner_mismatch"
        if payload.get("scope", {}).get("mode") != "existing" or payload["scope"].get("id") != si["scope_id"]:
            return "upgrade_scope_mismatch"
        owner = payload.get("owner")
        if owner != {"fiber_id": si["owner_fiber_id"], "episode_id": si["owner_episode_id"]}:
            return "upgrade_owner_mismatch"
        if payload.get("identity") != si["identity"] or payload.get("version") == si["version"]:
            return "upgrade_identity_mismatch"
        if payload.get("policy_ref") is not None or payload.get("overlay") != {}:
            return "upgrade_policy_overlay"
        if payload.get("artifact_kind") != si["artifact_kind"]:
            return "upgrade_artifact_kind"
        if _slot_contracts(payload.get("manifest")) != _slot_contracts(si["manifest"]):
            return "upgrade_slot_set_mismatch"
        if ti["scope_id"] != si["scope_id"] or ti["identity"] != si["identity"] or ti["version"] != payload["version"]:
            return "upgrade_target_declaration_mismatch"
        if (ti["owner_fiber_id"], ti["owner_episode_id"]) != (si["owner_fiber_id"], si["owner_episode_id"]):
            return "upgrade_target_owner_mismatch"
        if tf["scope_id"] != si["scope_id"] or (tf["owner_fiber_id"], tf["owner_episode_id"]) != (
            si["owner_fiber_id"], si["owner_episode_id"]
        ):
            return "upgrade_target_fiber_mismatch"
        return None

    def _source_drained(self, snap: dict[str, Any]) -> bool:
        sf = snap["source_fiber"]
        physical = snap["source_physical"]
        return bool(
            sf
            and sf["want_on"] is False
            and sf["current_episode_id"] is None
            and physical["open_episodes"] == 0
            and physical["live_contributions"] == 0
            and physical["live_pins"] == 0
            and physical["open_runs"] == 0
            and physical["open_effects"] == 0
            and physical["unknown_effects"] == 0
            and physical["host_io"] is False
        )

    def _drain_reasons(self, snap: dict[str, Any]) -> list[str]:
        sf = snap["source_fiber"] or {}
        physical = snap["source_physical"]
        reasons = []
        if sf.get("want_on") is not False:
            reasons.append("want_on")
        if sf.get("current_episode_id") is not None or physical["open_episodes"]:
            reasons.append("episode")
        for key, reason in (
            ("live_contributions", "contribution"),
            ("live_pins", "pin"),
            ("open_runs", "run"),
            ("open_effects", "effect"),
            ("unknown_effects", "unknown"),
        ):
            if physical[key]:
                reasons.append(reason)
        if physical["host_io"]:
            reasons.append("host_io")
        return reasons

    def _missing_dependency_keys(self, cursor: Any, snap: dict[str, Any], manifest: Any) -> tuple[str, ...]:
        if type(manifest) is not dict or type(manifest.get("requires")) is not list:
            return ("manifest_requires",)
        source_install = snap["target_install"] or snap["source_install"]
        if source_install is None:
            return ("scope_missing",)
        cursor.execute(LIVE_SCOPE_SERVICE_KEYS_SQL, (source_install["scope_id"],))
        live = {str(row[0]) for row in _rows(cursor)}
        missing = []
        for item in manifest["requires"]:
            key = item if type(item) is str else None
            if key is None or key not in live:
                missing.append(key if key is not None else "manifest_requires")
        return tuple(missing)

    def _target_dormant(self, snap: dict[str, Any], tf_id: str) -> bool:
        tf = snap["target_fiber"]
        physical = snap["target_physical"]
        return bool(
            tf
            and tf["fiber_id"] == tf_id
            and tf["want_on"] is False
            and tf["control_seq"] == 0
            and tf["current_episode_id"] is None
            and tf["dispose_requested"] is False
            and tf["disposed"] is False
            and tf["retire"] is False
            and physical
            and all(physical[name] == 0 for name in ("open_episodes", "live_contributions", "live_pins", "open_runs", "open_effects", "unknown_effects"))
        )

    def _owner_live(self, snap: dict[str, Any]) -> bool:
        owner_fiber = snap["owner_fiber"]
        owner_episode = snap["owner_episode"]
        return bool(
            owner_fiber
            and owner_episode
            and owner_fiber["current_episode_id"] == owner_episode["episode_id"]
            and owner_fiber["want_on"] is True
            and owner_fiber["dispose_requested"] is False
            and owner_fiber["disposed"] is False
            and owner_episode["state"] == "active"
            and owner_episode["closed"] is False
        )

    def _takeover_proven(self, op: _Operation, snap: dict[str, Any]) -> bool:
        tf = snap["target_fiber"]
        ep = snap["target_episode"]
        physical = snap["target_physical"]
        expected = _slot_keys(op.payload.get("manifest"))
        owner_live = self._owner_live(snap)
        return bool(
            owner_live
            and tf
            and ep
            and tf["want_on"] is True
            and tf["control_seq"] == 1
            and tf["current_episode_id"] == ep["episode_id"]
            and ep["state"] == "active"
            and ep["closed"] is False
            and physical
            and physical["unknown_effects"] == 0
            and physical["open_effects"] == 0
            and tuple(sorted(snap["target_live_keys"])) == expected
        )

    def _dispose_anchor(self, cursor: Any, install_id: str, chain: tuple[UpgradeContinuation, ...]) -> str | None:
        progress = _one(cursor, DISPOSE_PROGRESS_SQL, (install_id,))
        initial = _one(cursor, INITIAL_DISPOSE_SQL, (install_id,))
        if initial is None:
            return None
        facts = []
        for item in chain:
            facts.append(
                {
                    "effect_id": item.effect_id,
                    "parent_effect_id": item.parent_effect_id,
                    "ordinal": item.ordinal,
                    "status": item.status,
                    "input_digest": item.input_digest,
                    "outcome_digest": None,
                    "request_actor": item.request_actor,
                }
            )
        try:
            canonical_facts = _canonical_fact_list(facts)
            return derive_dispose_step_anchor(
                install_id=install_id,
                progress_global_seq=int(progress[0]) if progress is not None else None,
                progress_effect_id=_uuid(progress[1]) if progress is not None else None,
                progress_payload_digest=progress[2] if progress is not None else None,
                initial_dispose_effect_id=_uuid(initial[0]),
                continuation_facts=canonical_facts,
            )
        except (PortError, ValueError, TypeError, CanonicalJSONError, RecursionError):
            return None

    def _source_reuse_instance_count(self, cursor: Any, op: _Operation) -> int:
        row = _one(
            cursor,
            "SELECT count(*) FROM v29_cordis.fibers WHERE install_id=%s::uuid AND fiber_id<>%s::uuid AND disposed_at IS NULL",
            (op.source_install, op.source_fiber),
        )
        if row is None or len(row) != 1 or type(row[0]) is not int:
            raise _invalid_reply()
        return int(row[0])

    def _retire_closure_proven(self, cursor: Any, op: _Operation) -> bool:
        row = _one(cursor, RETIRE_CLOSURE_SQL, (op.source_install, op.payload["install_id"]))
        if row is None or len(row) != 9:
            raise _invalid_reply()
        fiber_total, fiber_disposed, install_total, install_disposed, open_episodes, live_contributions, live_pins, open_runs, target_count = row
        return bool(
            fiber_total == fiber_disposed
            and install_total == install_disposed
            and open_episodes == 0
            and live_contributions == 0
            and live_pins == 0
            and open_runs == 0
            and target_count is False
        )

    def _anchor_material(
        self,
        op: _Operation,
        snap: dict[str, Any],
        phase: str,
        selection: UpgradeStepSelection | None,
        receipts: tuple[_Receipt, ...],
    ) -> dict[str, Any]:
        sf = snap["source_fiber"] or {}
        tf = snap["target_fiber"] or {}
        se = snap["source_episode"] or {}
        te = snap["target_episode"] or {}
        si = snap["source_install"] or {}
        ti = snap["target_install"] or {}
        receipt_facts = [
            {
                "key": item.key[len(op.base_key) + 1 :] if item.key.startswith(op.base_key + "/") else item.key,
                "effect_id": item.effect_id,
                "verb": item.verb,
                "digest": item.digest,
                "state": item.state,
            }
            for item in sorted(receipts, key=lambda r: r.key)
        ]
        return {
            "v": 1,
            "operation_id": op.operation_id,
            "phase": phase,
            "source": {
                "install": si.get("install_id"),
                "install_state": si.get("state"),
                "fiber": sf.get("fiber_id"),
                "episode": se.get("episode_id"),
                "epoch": se.get("epoch"),
                "control_seq": sf.get("control_seq"),
                "want_on": sf.get("want_on"),
                "scope": si.get("scope_id"),
                "owner_episode": si.get("owner_episode_id"),
            },
            "target": {
                "install": ti.get("install_id"),
                "install_state": ti.get("state"),
                "fiber": tf.get("fiber_id"),
                "episode": te.get("episode_id"),
                "epoch": te.get("epoch"),
                "control_seq": tf.get("control_seq"),
                "want_on": tf.get("want_on"),
            },
            "receipts": receipt_facts,
            "selection": None
            if selection is None
            else {
                "kind": selection.kind,
                "request_key": selection.request_key,
                "effect_id": selection.effect_id,
                "payload_digest": canonical_digest(selection.payload),
                "continuation": None
                if selection.continuation is None
                else {
                    "parent_effect_id": selection.continuation.parent_effect_id,
                    "ordinal": selection.continuation.ordinal,
                },
            },
        }

    def _project_operation_on_cursor(self, cursor: Any, operation_id: str) -> UpgradeSwitchStatus | None:
        operation_id = require_uuid_text(operation_id, operation=UPGRADE_STATUS_OPERATION, error_code="invalid_request")
        op = self._parse_operation(cursor, operation_id)
        if op is None:
            return None
        if op.actor != self._writer_login or op.principal != str(self._principal_id):
            return UpgradeSwitchStatus(operation_id, "blocked", "actor_mismatch", op.actor, None, {})
        receipts = self._fetch_receipts(cursor, f"{UPGRADE_KEY_PREFIX}/{operation_id}/%", pattern=True)
        receipts = tuple(receipt for receipt in receipts if UPGRADE_KEY_RE.fullmatch(receipt.key))
        receipt_error = self._validate_operation_receipts(cursor, op, receipts)
        snap = self._domain_snapshot(cursor, op)
        declaration_error = self._declaration_error(op, snap)
        if receipt_error is not None or declaration_error is not None:
            return UpgradeSwitchStatus(
                operation_id, "blocked", receipt_error or declaration_error, op.actor, None,
                {"receipt_error": receipt_error, "declaration_error": declaration_error},
            )

        target_install_id = op.payload["install_id"]
        target_fiber_id = op.payload["fiber_id"]
        off_key = upgrade_phase_key(op.base_key, "off")
        on_key = upgrade_phase_key(op.base_key, "on")
        retire_key = upgrade_phase_key(op.base_key, "retire")
        off = self._receipt_for(receipts, off_key)
        on = self._receipt_for(receipts, on_key)
        retire = self._receipt_for(receipts, retire_key)
        off_payload = {"fiber_id": op.source_fiber, "action": "off", "expected_control_seq": op.source_seq}
        on_payload = {"fiber_id": target_fiber_id, "action": "on", "expected_control_seq": 0}
        retire_payload = {"install_id": op.source_install}

        phase = "blocked"
        reason = None
        selection: UpgradeStepSelection | None = None
        continuation = None
        facts: dict[str, Any] = {}

        if off is None:
            sf = snap["source_fiber"]
            se = snap["source_episode"]
            if not self._target_dormant(snap, target_fiber_id):
                reason = "target_moved"
            elif not self._owner_live(snap):
                reason = "owner_generation_stale"
            elif (
                sf
                and se
                and sf["install_id"] == op.source_install
                and sf["current_episode_id"] == op.source_episode
                and sf["control_seq"] == op.source_seq
                and sf["want_on"] is True
                and se["state"] == "active"
                and se["closed"] is False
                and snap["source_install"]["state"] == "installed"
            ):
                phase = "off_pending"
                effect = str(command_effect_id(self._principal_id, "command_reconcile", off_key))
                selection = UpgradeStepSelection("command_reconcile", off_key, effect, off_payload, "off")
            else:
                reason = "source_generation_stale"
        else:
            if not self._receipt_exact(cursor, off, kind="command_reconcile", key=off_key, payload=off_payload, principal=op.principal):
                reason = "off_receipt_conflict"
            else:
                ensure_bad = any(
                    receipt.key.startswith(off_key + "/ensure/") and not self._stored_reconcile_receipt_exact(cursor, receipt, op)
                    for receipt in receipts
                )
                chain, ready, chain_ok = self._phase_continuation_state(cursor, receipts, op, "off")
                if ensure_bad:
                    reason = "off_receipt_conflict"
                elif not chain_ok:
                    reason = "off_continuation_ambiguous"
                elif ready is not None:
                    phase = "draining"
                    continuation = ready
                    selection = UpgradeStepSelection(
                        "command_reconcile", ready.request_key, ready.effect_id, ready.payload, "off", ready
                    )
                    facts["drain_reasons"] = self._drain_reasons(snap)
                elif not self._source_drained(snap):
                    phase = "draining"
                    reasons = self._drain_reasons(snap)
                    facts["drain_reasons"] = reasons
                    if "host_io" in reasons or "unknown" in reasons:
                        reason = "host_io" if "host_io" in reasons else "blocked_unknown"
                    else:
                        # Ask the SQL planner for missing lifecycle work; never synthesize an inverse in Python.
                        sf = snap["source_fiber"]
                        control = sf["control_seq"] if sf else op.source_seq
                        material = canonical_digest({"phase": "off", "control": control, "receipts": [r.effect_id for r in receipts]})
                        key = upgrade_phase_key(op.base_key, "off", detail="ensure", digest=material)
                        existing = self._receipt_for(receipts, key)
                        payload = {"fiber_id": op.source_fiber, "action": "ensure", "expected_control_seq": control}
                        if existing is not None and self._receipt_exact(
                            cursor, existing, kind="command_reconcile", key=key, payload=payload, principal=op.principal
                        ):
                            reason = "drain_waiting_external"
                        else:
                            effect = str(command_effect_id(self._principal_id, "command_reconcile", key))
                            selection = UpgradeStepSelection("command_reconcile", key, effect, payload, "off")
                elif on is None:
                    if self._target_dormant(snap, target_fiber_id):
                        missing = self._missing_dependency_keys(cursor, snap, op.payload.get("manifest"))
                        if missing:
                            reason = "dependency_missing"
                            facts["missing_dependencies"] = list(missing)
                            phase = "on_pending"
                        else:
                            phase = "on_pending"
                            effect = str(command_effect_id(self._principal_id, "command_reconcile", on_key))
                            selection = UpgradeStepSelection("command_reconcile", on_key, effect, on_payload, "on")
                    else:
                        reason = "target_moved"
                else:
                    if not self._receipt_exact(cursor, on, kind="command_reconcile", key=on_key, payload=on_payload, principal=op.principal):
                        reason = "on_receipt_conflict"
                    else:
                        ensure_bad = any(
                            receipt.key.startswith(on_key + "/ensure/") and not self._stored_reconcile_receipt_exact(cursor, receipt, op)
                            for receipt in receipts
                        )
                        chain, ready, chain_ok = self._phase_continuation_state(cursor, receipts, op, "on")
                        missing = self._missing_dependency_keys(cursor, snap, op.payload.get("manifest"))
                        if missing and not self._takeover_proven(op, snap):
                            phase = "activating"
                            reason = "dependency_missing"
                            facts["missing_dependencies"] = list(missing)
                        elif ensure_bad:
                            reason = "on_receipt_conflict"
                        elif not chain_ok:
                            reason = "on_continuation_ambiguous"
                        elif ready is not None:
                            phase = "activating"
                            continuation = ready
                            selection = UpgradeStepSelection(
                                "command_reconcile", ready.request_key, ready.effect_id, ready.payload, "on", ready
                            )
                        elif not self._takeover_proven(op, snap):
                            phase = "activating"
                            tf = snap["target_fiber"]
                            control = tf["control_seq"] if tf else 0
                            material = canonical_digest({"phase": "on", "control": control, "receipts": [r.effect_id for r in receipts]})
                            key = upgrade_phase_key(op.base_key, "on", detail="ensure", digest=material)
                            payload = {"fiber_id": target_fiber_id, "action": "ensure", "expected_control_seq": control}
                            existing = self._receipt_for(receipts, key)
                            if existing is not None and self._receipt_exact(
                                cursor, existing, kind="command_reconcile", key=key, payload=payload, principal=op.principal
                            ):
                                reason = "activation_waiting"
                            else:
                                effect = str(command_effect_id(self._principal_id, "command_reconcile", key))
                                selection = UpgradeStepSelection("command_reconcile", key, effect, payload, "on")
                        elif retire is None:
                            foreign = [row[0] for row in self._foreign_dispose_rows(cursor, op.source_install)]
                            if foreign:
                                reason = "foreign_dispose_race"
                            else:
                                phase = "retire_pending"
                                effect = str(command_effect_id(self._principal_id, "command_dispose", retire_key))
                                selection = UpgradeStepSelection("command_dispose", retire_key, effect, retire_payload, "retire")
                        else:
                            if not self._receipt_exact(
                                cursor, retire, kind="command_dispose", key=retire_key, payload=retire_payload, principal=op.principal
                            ):
                                reason = "retire_receipt_conflict"
                            else:
                                phase, reason, selection, facts = self._project_retire(cursor, op, snap, receipts)

        if reason is not None and phase not in ("draining", "activating", "retiring"):
            phase = "blocked"
        material = self._anchor_material(op, snap, phase, selection, receipts)
        anchor = canonical_digest(material)
        candidate = None
        if selection is not None:
            _validate_wire(selection.kind, selection.request_key, selection.payload)
            candidate = UpgradeSwitchCandidate(operation_id, op.actor, phase, anchor, selection)
        facts.update(
            {
                "source_drained": self._source_drained(snap),
                "takeover_proven": self._takeover_proven(op, snap),
                "target_live_keys": list(snap["target_live_keys"]),
                "anchor": anchor,
            }
        )
        return UpgradeSwitchStatus(operation_id, phase, reason, op.actor, candidate, facts)

    def _foreign_dispose_rows(self, cursor: Any, install_id: str) -> list[Any]:
        cursor.execute(FOREIGN_DISPOSE_SQL, (install_id,))
        return _rows(cursor)

    def _project_retire(
        self, cursor: Any, op: _Operation, snap: dict[str, Any], receipts: tuple[_Receipt, ...]
    ) -> tuple[str, str | None, UpgradeStepSelection | None, dict[str, Any]]:
        facts: dict[str, Any] = {}
        if not self._takeover_proven(op, snap):
            return "blocked", "target_generation_stale", None, facts
        reuse_count = self._source_reuse_instance_count(cursor, op)
        facts["source_reuse_instances"] = reuse_count
        if reuse_count != 0:
            return "blocked", "source_reuse_instance", None, facts
        operation_roots = {
            receipt.effect_id
            for receipt in receipts
            if receipt.verb == "command_dispose" and receipt.key.startswith(op.base_key + "/retire")
        }
        foreign_rows = self._foreign_dispose_rows(cursor, op.source_install)
        foreign = [row[0] for row in foreign_rows if row[0] not in operation_roots]
        if foreign:
            return "blocked", "foreign_dispose_race", None, facts
        root_receipts = [
            receipt for receipt in receipts if receipt.verb == "command_dispose" and receipt.key.startswith(op.base_key + "/retire")
        ]
        all_ready: list[UpgradeContinuation] = []
        all_chain: list[UpgradeContinuation] = []
        for receipt in sorted(root_receipts, key=lambda item: item.key):
            chain, ready, chain_ok = self._continuation_state(cursor, receipt, op.actor)
            if not chain_ok:
                return "blocked", "retire_continuation_ambiguous", None, facts
            all_chain.extend(chain)
            if ready is not None:
                all_ready.append(ready)
        if len(all_ready) > 1:
            return "blocked", "retire_continuation_ambiguous", None, facts
        if all_ready:
            ready = all_ready[0]
            return (
                "retiring",
                None,
                UpgradeStepSelection("command_reconcile", ready.request_key, ready.effect_id, ready.payload, "retire", ready),
                facts,
            )
        source_install = snap["source_install"]
        if source_install and source_install["state"] == "disposed":
            if not self._takeover_proven(op, snap):
                return "blocked", "target_generation_stale", None, facts
            if self._retire_closure_proven(cursor, op):
                return "complete", None, None, facts
            return "blocked", "retire_closure_unproven", None, facts
        chain_tuple = tuple(sorted(all_chain, key=lambda item: item.effect_id))
        anchor = self._dispose_anchor(cursor, op.source_install, chain_tuple)
        if anchor is None:
            return "blocked", "retire_anchor_unproven", None, facts
        key = upgrade_phase_key(op.base_key, "retire", detail="dispose", digest=anchor)
        payload = {"install_id": op.source_install}
        existing = self._receipt_for(receipts, key)
        if existing is not None:
            if self._receipt_exact(cursor, existing, kind="command_dispose", key=key, payload=payload, principal=op.principal):
                return "blocked", "retire_progress_missing", None, facts
            return "blocked", "retire_receipt_conflict", None, facts
        effect = str(command_effect_id(self._principal_id, "command_dispose", key))
        return "retiring", None, UpgradeStepSelection("command_dispose", key, effect, payload, "retire"), facts

    def _project_operation(self, operation_id: str) -> UpgradeSwitchStatus | None:
        cursor = self._observer_begin()
        try:
            status = self._project_operation_on_cursor(cursor, operation_id)
        except BaseException:
            try:
                self._observer_finish(cursor)
            except PortError:
                pass
            raise
        self._observer_finish(cursor)
        return status

    def status(self, operation_id: str) -> UpgradeSwitchStatus:
        status = self._project_operation(operation_id)
        if status is None:
            return UpgradeSwitchStatus(operation_id, "unknown", "operation_not_found", None, None, {})
        return status

    def resume(self, operation_id: str) -> UpgradeSwitchCandidate | None:
        status = self._project_operation(operation_id)
        return None if status is None else status.candidate

    # ------------------------------ writes --------------------------------

    def _check_start_admission(self, cursor: Any, plan: dict[str, Any]) -> str | None:
        payload = plan["payload"]
        target_install = payload["install_id"]
        target_fiber = payload["fiber_id"]
        if target_install == plan["source_install"] or target_fiber == plan["source_fiber"]:
            return "in_place_overwrite"
        if self._install(cursor, target_install) is not None or self._fiber(cursor, target_fiber) is not None:
            return "target_exists"
        si = self._install(cursor, plan["source_install"])
        sf = self._fiber(cursor, plan["source_fiber"])
        se = self._episode(cursor, plan["source_episode"])
        owner_episode = self._episode(cursor, plan["owner_episode"])
        if si is None or sf is None or se is None or owner_episode is None:
            return "source_missing"
        if si["state"] != "installed" or sf["install_id"] != plan["source_install"]:
            return "source_install_stale"
        if sf["current_episode_id"] != plan["source_episode"] or sf["control_seq"] != plan["source_seq"]:
            return "source_generation_stale"
        if sf["want_on"] is not True or se["state"] != "active" or se["closed"] is not False:
            return "source_not_live"
        if si["owner_fiber_id"] is None or si["owner_episode_id"] != plan["owner_episode"]:
            return "owner_mismatch"
        owner_fiber = self._fiber(cursor, si["owner_fiber_id"])
        if owner_fiber is None or owner_fiber["current_episode_id"] != plan["owner_episode"]:
            return "owner_generation_stale"
        if owner_episode["state"] != "active" or owner_episode["closed"] is not False:
            return "owner_not_live"
        scope = payload.get("scope")
        owner = payload.get("owner")
        if scope != {"mode": "existing", "id": si["scope_id"]}:
            return "scope_mismatch"
        if owner != {"fiber_id": si["owner_fiber_id"], "episode_id": si["owner_episode_id"]}:
            return "owner_mismatch"
        if payload.get("identity") != si["identity"] or payload.get("version") == si["version"]:
            return "identity_mismatch"
        if payload.get("policy_ref") is not None or payload.get("overlay") != {} or si["policy_ref"] is not None or si["overlay"] != {}:
            return "policy_overlay"
        if payload.get("artifact_kind") != si["artifact_kind"]:
            return "artifact_kind_mismatch"
        if _slot_contracts(payload.get("manifest")) != _slot_contracts(si["manifest"]):
            return "slot_set_mismatch"
        cursor.execute(
            "SELECT fiber_id::text, disposed_at IS NOT NULL FROM v29_cordis.fibers WHERE install_id=%s::uuid",
            (plan["source_install"],),
        )
        other_live = [row for row in _rows(cursor) if row[0] != plan["source_fiber"] and row[1] is not True]
        if other_live:
            return "source_has_reusable_instance"
        conflict = self._namespace_conflict(cursor, plan)
        if conflict is not None:
            return conflict
        return None

    def _namespace_conflict(self, cursor: Any, plan: dict[str, Any]) -> str | None:
        cursor.execute(
            "SELECT principal, request_key, request_canonical_bytes FROM v29_cordis.requests "
            "WHERE request_key LIKE %s",
            (UPGRADE_KEY_PREFIX + "/%/start",),
        )
        payload = plan["payload"]
        for principal, key, raw in _rows(cursor):
            match = UPGRADE_KEY_RE.fullmatch(key)
            if match is None:
                continue
            if match.group("operation") == plan["operation_id"]:
                continue
            same_source = match.group("fiber") == plan["source_fiber"] or match.group("install") == plan["source_install"]
            overlapping = False
            other_install = self._install(cursor, match.group("install"))
            source_install = self._install(cursor, plan["source_install"])
            if other_install is not None and source_install is not None:
                same_identity = (other_install["scope_id"], other_install["identity"]) == (
                    source_install["scope_id"], source_install["identity"]
                )
                overlapping = same_identity and other_install["state"] != "disposed"
                if not overlapping and other_install["scope_id"] == source_install["scope_id"] and other_install["state"] != "disposed":
                    try:
                        other_payload = parse_canonical_json(raw if type(raw) is bytes else bytes(raw))
                    except (CanonicalJSONError, ValueError, TypeError, RecursionError):
                        other_payload = None
                    if type(other_payload) is dict:
                        overlapping = bool(set(_slot_keys(other_payload.get("manifest"))) & set(_slot_keys(payload.get("manifest"))))
            if same_source or overlapping:
                return "upgrade_slot_busy"
        return None

    def _execute_locked(self, selection: UpgradeStepSelection, operation_id: str) -> UpgradeSwitchStepResult:
        wire = _wire(selection.kind, selection.request_key, selection.payload)
        execution = _LockedCommandExecution(self._port, wire)
        raw_response = None
        with execution as locked:
            if str(locked.effect_id) != selection.effect_id:
                return self._result("refused", operation_id=operation_id, selection=selection, reason="effect_identity_mismatch")
            receipts = self._fetch_receipts_on_connection(locked.connection, selection.request_key)
            exact = [
                receipt for receipt in receipts
                if receipt.principal == str(self._principal_id)
                and receipt.verb == selection.kind
                and receipt.payload_canonical == canonical_json_bytes(selection.payload)
                and receipt.digest == canonical_digest(selection.payload)
                and receipt.state == "committed"
            ]
            if exact:
                receipt = exact[0]
                return self._result(
                    "replay",
                    operation_id=operation_id,
                    phase=selection.phase,
                    selection=selection,
                    response=receipt.response if type(receipt.response) is dict else None,
                    receipt_state=receipt.state,
                    receipt_exact=True,
                )
            if receipts:
                return self._result(
                    "refused",
                    operation_id=operation_id,
                    phase=selection.phase,
                    selection=selection,
                    reason="receipt_conflict",
                    receipt_state=receipts[0].state,
                    receipt_exact=False,
                )
            raw_response = locked.execute()
        response = parse_canonical_json(raw_response)
        if type(response) is not dict:
            raise _invalid_reply()
        return self._classify_response(selection, operation_id, raw_response, response)

    def _fetch_receipts_on_connection(self, connection: Any, key: str) -> tuple[_Receipt, ...]:
        with connection.cursor() as cursor:
            cursor.execute(EXACT_RECEIPTS_SQL, (key,))
            return tuple(_parse_receipt(row) for row in _rows(cursor))

    def _observe_exact_committed(
        self, selection: UpgradeStepSelection, raw_response: bytes
    ) -> tuple[bool, str | None, bool | None]:
        cursor = self._observer_begin()
        try:
            receipts = tuple(
                receipt for receipt in self._fetch_receipts(cursor, selection.request_key, pattern=False)
                if receipt.principal == str(self._principal_id)
            )
            receipt = receipts[0] if len(receipts) == 1 else None
            exact = False
            if receipt is not None:
                exact = (
                    receipt.state == "committed"
                    and receipt.verb == selection.kind
                    and receipt.effect_id == selection.effect_id
                    and receipt.payload_canonical == canonical_json_bytes(selection.payload)
                    and receipt.digest == canonical_digest(selection.payload)
                    and type(receipt.response) is dict
                    and canonical_json_bytes(receipt.response) == raw_response
                )
            effect = self._effect_row(cursor, selection.effect_id)
            effect_exact = False
            if isinstance(effect, (tuple, list)) and len(effect) == 15:
                effect_exact = (
                    effect[0] == selection.kind
                    and effect[1] == "succeeded"
                    and effect[2] == self._writer_login
                    and effect[7] == selection.payload
                    and effect[8] == canonical_digest(selection.payload)
                    and effect[14] is True
                )
                if selection.continuation is not None:
                    effect_exact = effect_exact and effect[3] == selection.continuation.parent_effect_id and effect[4] == selection.continuation.ordinal
                else:
                    effect_exact = effect_exact and effect[3] is None and effect[4] is None
            ok = exact and effect_exact
        except BaseException:
            try:
                self._observer_finish(cursor)
            except PortError:
                pass
            raise
        self._observer_finish(cursor)
        return ok, receipt.state if receipt is not None else None, exact if receipt is not None else False

    def _observe_zero_write(self, selection: UpgradeStepSelection) -> bool:
        cursor = self._observer_begin()
        try:
            receipts = self._fetch_receipts(cursor, selection.request_key, pattern=False)
            effect = self._effect_row(cursor, selection.effect_id)
        except BaseException:
            try:
                self._observer_finish(cursor)
            except PortError:
                pass
            raise
        self._observer_finish(cursor)
        if receipts:
            return False
        if selection.continuation is None:
            return effect is None
        return isinstance(effect, (tuple, list)) and len(effect) == 15 and effect[1] == "ready"

    def _classify_response(
        self, selection: UpgradeStepSelection, operation_id: str, raw_response: bytes, response: dict[str, Any]
    ) -> UpgradeSwitchStepResult:
        if "error" in response:
            code = response["error"]["code"]
            detail = response["error"].get("detail") if type(response["error"].get("detail")) is dict else {}
            reason = detail.get("reason") if type(detail.get("reason")) is str else code
            zero = self._observe_zero_write(selection)
            outcome = "deferred" if code in {"blocked_unknown", "dependency_unresolved"} and zero else ("refused" if zero else "unknown")
            return self._result(
                outcome,
                operation_id=operation_id,
                phase=selection.phase,
                selection=selection,
                reason=reason,
                response=response,
                advance_called=True,
            )
        disposition = response["disposition"]
        if disposition == "deferred":
            zero = self._observe_zero_write(selection)
            return self._result(
                "deferred" if zero else "unknown",
                operation_id=operation_id,
                phase=selection.phase,
                selection=selection,
                reason=response.get("reason") if type(response.get("reason")) is str else "sql_deferred",
                response=response,
                advance_called=True,
            )
        ok, receipt_state, receipt_exact = self._observe_exact_committed(selection, raw_response)
        if not ok:
            return self._result(
                "unknown",
                operation_id=operation_id,
                phase=selection.phase,
                selection=selection,
                reason="postcommit_proof",
                response=response,
                advance_called=True,
                receipt_state=receipt_state,
                receipt_exact=receipt_exact,
            )
        return self._result(
            "progressed" if disposition == "committed" else "replay",
            operation_id=operation_id,
            phase=selection.phase,
            selection=selection,
            response=response,
            advance_called=True,
            receipt_state=receipt_state,
            receipt_exact=receipt_exact,
        )

    def start(self, plan: Any) -> UpgradeSwitchStepResult:
        parsed = _parse_plan(plan)
        operation_id = parsed["operation_id"]
        if (operation_id, parsed["start_key"]) in self._unknown_attempts:
            return self._result("unknown", operation_id=operation_id, reason="commit_unknown_quarantined")
        if not self._lock.acquire(blocking=False):
            raise PortError("connection_not_idle", UPGRADE_START_OPERATION)
        selection = UpgradeStepSelection(
            "command_install",
            parsed["start_key"],
            str(command_effect_id(self._principal_id, "command_install", parsed["start_key"])),
            parsed["payload"],
            "install",
        )
        try:
            if self.discarded:
                raise PortError("authority_unavailable", UPGRADE_START_OPERATION, connection_usable=False, terminal=True)
            wire = _wire(selection.kind, selection.request_key, selection.payload)
            execution = _LockedCommandExecution(self._port, wire)
            with execution as locked:
                receipts = self._fetch_receipts_on_connection(locked.connection, selection.request_key)
                if receipts:
                    receipt = receipts[0]
                    exact = (
                        receipt.principal == str(self._principal_id)
                        and receipt.verb == selection.kind
                        and receipt.effect_id == selection.effect_id
                        and receipt.payload_canonical == parsed["payload_canonical"]
                        and receipt.digest == canonical_digest(selection.payload)
                        and receipt.state == "committed"
                    )
                    return self._result(
                        "replay" if exact and len(receipts) == 1 else "refused",
                        operation_id=operation_id,
                        selection=selection,
                        reason=None if exact and len(receipts) == 1 else "receipt_conflict",
                        response=receipt.response if exact and len(receipts) == 1 and type(receipt.response) is dict else None,
                        receipt_state=receipt.state,
                        receipt_exact=exact,
                    )
                cursor = locked.connection.cursor()
                try:
                    admission = self._check_start_admission(cursor, parsed)
                finally:
                    cursor.close()
                if admission is not None:
                    return self._result("refused", operation_id=operation_id, selection=selection, reason=admission)
                raw_response = locked.execute()
            response = parse_canonical_json(raw_response)
            if type(response) is not dict:
                raise _invalid_reply(UPGRADE_START_OPERATION)
            return self._classify_response(selection, operation_id, raw_response, response)
        except PortError as exc:
            if exc.code == "commit_unknown":
                self._discarded = True
                self._unknown_attempts.add((operation_id, selection.request_key))
                return self._result(
                    "unknown", operation_id=operation_id, selection=selection, reason="commit_unknown", advance_called=True
                )
            if exc.code == "unsupported":
                return self._result(
                    "refused", operation_id=operation_id, selection=selection, reason="sqlstate_0a000", advance_called=True
                )
            raise
        finally:
            self._lock.release()

    def step(self, candidate: UpgradeSwitchCandidate | None) -> UpgradeSwitchStepResult:
        if candidate is None:
            return self._result("idle")
        if type(candidate) is not UpgradeSwitchCandidate or type(candidate.selection) is not UpgradeStepSelection:
            return self._result("refused", reason="invalid_candidate")
        operation_id = candidate.operation_id
        selection = candidate.selection
        if (operation_id, selection.request_key) in self._unknown_attempts:
            return self._result(
                "unknown", operation_id=operation_id, phase=selection.phase, selection=selection, reason="commit_unknown_quarantined"
            )
        if not self._lock.acquire(blocking=False):
            raise PortError("connection_not_idle", UPGRADE_STEP_OPERATION)
        try:
            if self.discarded:
                raise PortError("authority_unavailable", UPGRADE_STEP_OPERATION, connection_usable=False, terminal=True)
            ensure_idle_connection(self._observer_connection, operation=UPGRADE_STEP_OPERATION)
            wire = _wire(selection.kind, selection.request_key, selection.payload)
            try:
                execution = _LockedCommandExecution(self._port, wire)
            except PortError as exc:
                if exc.code in ("invalid_request", "authority_unavailable"):
                    return self._result(
                        "refused", operation_id=operation_id, phase=selection.phase, selection=selection, reason=exc.code
                    )
                raise
            with execution as locked:
                cursor = locked.connection.cursor()
                try:
                    projected = self._project_operation_on_cursor(cursor, operation_id)
                finally:
                    cursor.close()
                if projected is None:
                    return self._result(
                        "refused", operation_id=operation_id, phase=selection.phase, selection=selection, reason="operation_missing"
                    )
                current = projected.candidate
                if projected.phase == "complete" and current is None:
                    return self._result(
                        "idle", operation_id=operation_id, phase="complete", selection=selection, reason="complete", anchor=projected.facts.get("anchor")
                    )
                if current is None:
                    return self._result(
                        "deferred",
                        operation_id=operation_id,
                        phase=projected.phase,
                        selection=selection,
                        reason=projected.reason or "no_progress",
                        anchor=projected.facts.get("anchor"),
                    )
                exact = (
                    current.phase == candidate.phase
                    and current.anchor == candidate.anchor
                    and current.actor == candidate.actor
                    and current.selection == selection
                )
                if not exact:
                    return self._result(
                        "deferred",
                        operation_id=operation_id,
                        phase=projected.phase,
                        selection=selection,
                        reason="stale_candidate",
                        anchor=projected.facts.get("anchor"),
                    )
                raw_response = None
                receipts = self._fetch_receipts_on_connection(locked.connection, selection.request_key)
                if receipts:
                    receipt = receipts[0]
                    exact_receipt = (
                        receipt.principal == str(self._principal_id)
                        and receipt.verb == selection.kind
                        and receipt.effect_id == selection.effect_id
                        and receipt.payload_canonical == canonical_json_bytes(selection.payload)
                        and receipt.digest == canonical_digest(selection.payload)
                        and receipt.state == "committed"
                    )
                    return self._result(
                        "replay" if exact_receipt and len(receipts) == 1 else "refused",
                        operation_id=operation_id,
                        phase=selection.phase,
                        selection=selection,
                        reason=None if exact_receipt and len(receipts) == 1 else "receipt_conflict",
                        response=receipt.response if exact_receipt and len(receipts) == 1 and type(receipt.response) is dict else None,
                        receipt_state=receipt.state,
                        receipt_exact=exact_receipt,
                        anchor=candidate.anchor,
                    )
                raw_response = locked.execute()
            response = parse_canonical_json(raw_response)
            if type(response) is not dict:
                raise _invalid_reply()
            result = self._classify_response(selection, operation_id, raw_response, response)
            return UpgradeSwitchStepResult(
                result.outcome,
                result.operation_id,
                result.phase,
                result.selection,
                result.reason,
                result.response,
                result.advance_called,
                result.receipt_state,
                result.receipt_exact,
                candidate.anchor,
            )
        except PortError as exc:
            if exc.code == "commit_unknown":
                self._discarded = True
                self._unknown_attempts.add((operation_id, selection.request_key))
                receipt_state = None
                receipt_exact = None
                try:
                    cursor = self._observer_begin()
                    rows = self._fetch_receipts(cursor, selection.request_key, pattern=False)
                    if rows:
                        receipt_state = rows[0].state
                        receipt_exact = rows[0].state == "committed"
                    self._observer_finish(cursor)
                except BaseException:
                    self._observer_rollback_quietly()
                return self._result(
                    "unknown",
                    operation_id=operation_id,
                    phase=selection.phase,
                    selection=selection,
                    reason="commit_unknown",
                    advance_called=True,
                    receipt_state=receipt_state,
                    receipt_exact=receipt_exact,
                    anchor=candidate.anchor,
                )
            if exc.code == "unsupported":
                return self._result(
                    "refused",
                    operation_id=operation_id,
                    phase=selection.phase,
                    selection=selection,
                    reason="sqlstate_0a000",
                    advance_called=True,
                    anchor=candidate.anchor,
                )
            raise
        finally:
            self._lock.release()


__all__ = [
    "UPGRADE_KEY_PREFIX",
    "UPGRADE_TABLES",
    "UPGRADE_TABLE_AUTHORITY_PROBE_SQL",
    "UpgradeContinuation",
    "UpgradeStepSelection",
    "UpgradeSwitchCandidate",
    "UpgradeSwitchDriver",
    "UpgradeSwitchStatus",
    "UpgradeSwitchStepResult",
    "upgrade_key_base",
    "upgrade_phase_key",
]
