"""Autonomous single-step driver for persisted Cordis dispose intent.

The driver consumes one scanner candidate at a time.  It is deliberately not a
lifecycle planner: under the Cordis G lock it re-verifies the immutable install
identity, actor, exact continuation identity, receipt state and dispose-step
anchor, then either leaves the transaction as a zero-write rollback or invokes
``v29_cordis.advance`` exactly once through the locked M2 command primitive.
SQL remains the sole planner, validator and writer of domain state.

Construction binds an already authenticated verified runtime ``SqlCommandPort``
and an independent verified readonly observer connection.  The driver never
opens connections, uses bootstrap authority, calls the public command port
``execute`` method, or writes ``v29_cordis`` tables directly.
"""
from __future__ import annotations

import re
import threading
import uuid
from dataclasses import dataclass
from typing import Any

from v29.contracts.envelope import SAFE_INTEGER_MAX, canonical_digest, canonical_json_bytes, parse_canonical_json
from v29.contracts.errors import CanonicalJSONError
from v29.cordis.dispose_scanner import (
    CordisDisposeCandidate,
    DisposeContinuation,
    DisposeContinuationFact,
    _canonical_fact_list,
    _canonical_ready_list,
    derive_dispose_step_anchor,
)
from v29.cordis.sql_command_port import (
    SqlCommandPort,
    _LockedCommandExecution,
    command_effect_id,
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

DISPOSE_DRIVER_CONSTRUCT_OPERATION = "dispose_driver.construct"
DISPOSE_DRIVER_STEP_OPERATION = "dispose_driver.step"
DISPOSE_DRIVER_OBSERVE_OPERATION = "dispose_driver.observe"

DISPOSE_REQUEST_KEY_PREFIX = "cordis/m3/dispose"
DISPOSE_OUTCOMES = frozenset({"idle", "progressed", "replay", "deferred", "refused", "unknown"})
HEX64_LOWER = re.compile(r"^[0-9a-f]{64}$")

DRIVER_TABLES = ("effects", "episodes", "events", "fibers", "installs", "requests")
DRIVER_TABLE_AUTHORITY_PROBE_SQL = (
    "SELECT t.table_name::text, "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'SELECT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'INSERT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'UPDATE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'DELETE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'TRUNCATE') "
    "FROM (VALUES ('effects'),('episodes'),('events'),('fibers'),('installs'),('requests')) AS t(table_name) "
    "ORDER BY t.table_name"
)

DRIVER_REVALIDATE_COLUMNS = (
    "install_id",
    "state",
    "scope_id",
    "identity",
    "version",
    "owner_fiber_id",
    "owner_episode_id",
    "root_dispose_effect_id",
    "root_dispose_request_actor",
    "progress_global_seq",
    "progress_effect_id",
    "progress_payload_digest",
    "initial_dispose_effect_id",
    "continuation_facts",
    "ready_continuations",
)

# Exact single-install projection of the scanner's authority facts.  Diagnostic
# pin/debt counts are intentionally absent: SQL decides whether those physical
# facts defer the step; Python only uses this projection for identity/anchor
# re-verification, never as a second lifecycle planner.
DRIVER_REVALIDATE_SQL = """WITH RECURSIVE page AS (
  SELECT i.install_id, i.state, i.scope_id, i.identity, i.version,
         i.owner_fiber_id, i.owner_episode_id
  FROM v29_cordis.installs i
  WHERE i.install_id=%s::uuid
),
dispose_roots AS (
  SELECT p.install_id, e.effect_id, e.status, e.request_actor
  FROM page p
  JOIN v29_cordis.effects e
    ON e.kind = 'command_dispose'
   AND e.parent_effect_id IS NULL
   AND CASE
     WHEN (e.input->>'install_id') ~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
     THEN (e.input->>'install_id')::uuid = p.install_id
     ELSE false
   END
),
continuation_chain(
  install_id, effect_id, parent_effect_id, ordinal, status, input, input_digest,
  request_actor, attempt, fence, outcome_digest, claim_owner, lease_until, settled_at
) AS (
  SELECT r.install_id, c.effect_id, c.parent_effect_id, c.ordinal, c.status,
         c.input, c.input_digest, c.request_actor, c.attempt, c.fence,
         c.outcome_digest, c.claim_owner, c.lease_until, c.settled_at
  FROM dispose_roots r
  JOIN v29_cordis.effects c ON c.parent_effect_id = r.effect_id
  WHERE c.kind = 'command_reconcile'
  UNION
  SELECT cc.install_id, c.effect_id, c.parent_effect_id, c.ordinal, c.status,
         c.input, c.input_digest, c.request_actor, c.attempt, c.fence,
         c.outcome_digest, c.claim_owner, c.lease_until, c.settled_at
  FROM continuation_chain cc
  JOIN v29_cordis.effects c ON c.parent_effect_id = cc.effect_id
  WHERE c.kind = 'command_reconcile'
),
continuation_facts AS (
  SELECT install_id, jsonb_agg(jsonb_build_object(
    'effect_id', effect_id,
    'parent_effect_id', parent_effect_id,
    'ordinal', ordinal,
    'status', status,
    'input_digest', input_digest,
    'outcome_digest', outcome_digest,
    'request_actor', request_actor
  ) ORDER BY effect_id::text) AS facts
  FROM continuation_chain
  GROUP BY install_id
),
ready_continuations AS (
  SELECT install_id, jsonb_agg(jsonb_build_object(
    'effect_id', effect_id,
    'parent_effect_id', parent_effect_id,
    'ordinal', ordinal,
    'status', status,
    'input', input,
    'input_digest', input_digest,
    'request_actor', request_actor,
    'attempt', attempt,
    'fence', fence,
    'outcome_digest', outcome_digest,
    'claim_owner', claim_owner,
    'lease_until_present', (lease_until IS NOT NULL),
    'settled_at_present', (settled_at IS NOT NULL)
  ) ORDER BY effect_id::text) AS rows
  FROM continuation_chain
  WHERE status = 'ready'
  GROUP BY install_id
)
SELECT
  p.install_id::text AS install_id,
  p.state AS state,
  p.scope_id::text AS scope_id,
  p.identity AS identity,
  p.version AS version,
  p.owner_fiber_id::text AS owner_fiber_id,
  p.owner_episode_id::text AS owner_episode_id,
  coalesce(root_progress.effect_id, initial_dispose.effect_id)::text AS root_dispose_effect_id,
  coalesce(root_progress.request_actor, initial_dispose.request_actor) AS root_dispose_request_actor,
  latest_progress.global_seq AS progress_global_seq,
  latest_progress.effect_id::text AS progress_effect_id,
  latest_progress.payload_digest AS progress_payload_digest,
  initial_dispose.effect_id::text AS initial_dispose_effect_id,
  continuation_facts.facts AS continuation_facts,
  ready_continuations.rows AS ready_continuations
FROM page p
LEFT JOIN LATERAL (
  SELECT ev.effect_id, ef.request_actor
  FROM v29_cordis.events ev
  JOIN v29_cordis.effects ef ON ef.effect_id = ev.effect_id
  WHERE ev.entity_type = 'install'
    AND ev.entity_id = p.install_id
    AND ev.event_kind = 'install_dispose_progress'
    AND ev.payload->>'phase' = 'requested'
    AND ef.kind = 'command_dispose'
    AND ef.parent_effect_id IS NULL
    AND CASE
      WHEN (ef.input->>'install_id') ~ '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
      THEN (ef.input->>'install_id')::uuid = p.install_id
      ELSE false
    END
  ORDER BY ev.global_seq ASC
  LIMIT 1
) root_progress ON true
LEFT JOIN LATERAL (
  SELECT ev.global_seq, ev.effect_id, ev.payload_digest
  FROM v29_cordis.events ev
  WHERE ev.entity_type = 'install'
    AND ev.entity_id = p.install_id
    AND ev.event_kind = 'install_dispose_progress'
  ORDER BY ev.global_seq DESC
  LIMIT 1
) latest_progress ON true
LEFT JOIN LATERAL (
  SELECT dr.effect_id, dr.request_actor
  FROM dispose_roots dr
  LEFT JOIN v29_cordis.requests rq ON rq.effect_id = dr.effect_id
  WHERE dr.install_id = p.install_id
    AND dr.status = 'succeeded'
  ORDER BY rq.created_at NULLS LAST, dr.effect_id
  LIMIT 1
) initial_dispose ON true
LEFT JOIN continuation_facts ON continuation_facts.install_id = p.install_id
LEFT JOIN ready_continuations ON ready_continuations.install_id = p.install_id"""

DRIVER_RECEIPT_SQL = (
    "SELECT verb, effect_id::text, request_canonical_bytes, request_digest, request_state, response_envelope "
    "FROM v29_cordis.requests WHERE principal=%s AND request_key=%s"
)

DRIVER_EFFECT_SQL = (
    "SELECT kind, status, request_actor, parent_effect_id::text, ordinal, input, input_digest, "
    "outcome_digest, attempt, fence, claim_owner, (lease_until IS NOT NULL), (settled_at IS NOT NULL) "
    "FROM v29_cordis.effects WHERE effect_id=%s::uuid"
)

DRIVER_HOST_IO_PRESENT_SQL = """WITH RECURSIVE subtree(fiber_id) AS (
  SELECT f.fiber_id
  FROM v29_cordis.fibers f
  WHERE f.install_id=%s::uuid
  UNION
  SELECT child.fiber_id
  FROM subtree s
  JOIN v29_cordis.fibers child ON child.owner_fiber_id = s.fiber_id
),
subtree_episodes AS (
  SELECT e.episode_id FROM subtree s JOIN v29_cordis.episodes e ON e.fiber_id=s.fiber_id
),
subtree_runs AS (
  SELECT r.run_id FROM subtree s JOIN v29_cordis.runs r ON r.owner_fiber_id=s.fiber_id
)
SELECT EXISTS(
  SELECT 1 FROM v29_cordis.effects x
  WHERE x.kind='host_io' AND (
    x.fiber_id IN (SELECT fiber_id FROM subtree)
    OR x.episode_id IN (SELECT episode_id FROM subtree_episodes)
    OR x.run_id IN (SELECT run_id FROM subtree_runs)
  )
)"""


@dataclass(frozen=True)
class DisposeStepSelection:
    """Exact one-step identity selected from a scanner candidate."""

    kind: str
    install_id: str
    request_key: str
    effect_id: str
    payload: dict[str, Any]
    payload_canonical: bytes
    anchor: str
    continuation: DisposeContinuation | None


@dataclass(frozen=True)
class CordisDisposeStepResult:
    """Closed public result of one autonomous dispose step.

    ``outcome`` is exactly one of ``idle``, ``progressed``, ``replay``,
    ``deferred``, ``refused`` or ``unknown``.  ``advance_called`` records
    whether this step reached the sole SQL write path; zero-write outcomes have
    it false except a SQL-decided ``deferred``/error response, where the call
    committed no receipt/effect/domain rows.  ``receipt_state`` and
    ``receipt_exact`` are readonly post-commit/lost-ACK evidence when available;
    they never mutate state.
    """

    outcome: str
    install_id: str | None
    effect_id: str | None
    request_key: str | None
    anchor: str | None
    reason: str | None
    response: dict[str, Any] | None
    advance_called: bool
    receipt_state: str | None = None
    receipt_exact: bool | None = None
    postcommit_anchor: str | None = None
    postcommit_state: str | None = None


@dataclass(frozen=True)
class _InstallFacts:
    install_id: str
    state: str
    scope_id: str
    identity: str
    version: str
    owner_fiber_id: str | None
    owner_episode_id: str | None
    root_dispose_effect_id: str | None
    root_dispose_request_actor: str | None
    progress_global_seq: int | None
    progress_effect_id: str | None
    progress_payload_digest: str | None
    initial_dispose_effect_id: str
    continuation_facts: tuple[DisposeContinuationFact, ...]
    ready_continuations: tuple[DisposeContinuation, ...]
    dispose_step_anchor: str


@dataclass(frozen=True)
class _ReceiptRow:
    kind: str
    effect_id: str
    payload_canonical: bytes
    digest: str
    state: str
    response: Any


def dispose_request_key(install_id: str, dispose_step_anchor: str) -> str:
    """Derive the stable M3 request key for one immutable dispose-step anchor."""

    install_id = require_uuid_text(
        install_id, operation=DISPOSE_DRIVER_STEP_OPERATION, error_code="invalid_request"
    )
    if type(dispose_step_anchor) is not str or HEX64_LOWER.fullmatch(dispose_step_anchor) is None:
        raise PortError("invalid_request", DISPOSE_DRIVER_STEP_OPERATION)
    return f"{DISPOSE_REQUEST_KEY_PREFIX}/{install_id}/{dispose_step_anchor}"


def _invalid_reply(operation: str = DISPOSE_DRIVER_STEP_OPERATION) -> PortError:
    return PortError("invalid_reply", operation)


def _column_name(column: Any) -> Any:
    name = getattr(column, "name", None)
    if type(name) is str:
        return name
    try:
        return column[0]
    except BaseException:
        return None


def _validate_description(description: Any) -> None:
    if not isinstance(description, (tuple, list)) or len(description) != len(DRIVER_REVALIDATE_COLUMNS):
        raise _invalid_reply()
    if tuple(_column_name(column) for column in description) != DRIVER_REVALIDATE_COLUMNS:
        raise _invalid_reply()


def _require_actor(value: Any) -> str:
    if type(value) is not str or not value or len(value) > 128:
        raise _invalid_reply()
    return value


def _optional_uuid_text(value: Any) -> str | None:
    if value is None:
        return None
    return require_uuid_text(value, operation=DISPOSE_DRIVER_STEP_OPERATION, error_code="invalid_reply")


def _optional_actor_text(value: Any) -> str | None:
    if value is None:
        return None
    return _require_actor(value)


def _optional_count(value: Any) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 1 <= value <= SAFE_INTEGER_MAX:
        raise _invalid_reply()
    return value


def _optional_hex64(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str or HEX64_LOWER.fullmatch(value) is None:
        raise _invalid_reply()
    return value


def _parse_facts_row(row: Any) -> _InstallFacts:
    if not isinstance(row, (tuple, list)) or len(row) != len(DRIVER_REVALIDATE_COLUMNS):
        raise _invalid_reply()
    (
        install_id,
        state,
        scope_id,
        identity,
        version,
        owner_fiber_id,
        owner_episode_id,
        root_effect,
        root_actor,
        progress_global_seq,
        progress_effect_id,
        progress_payload_digest,
        initial_dispose_effect_id,
        raw_facts,
        raw_ready,
    ) = row
    install_id = require_uuid_text(install_id, operation=DISPOSE_DRIVER_STEP_OPERATION, error_code="invalid_reply")
    scope_id = require_uuid_text(scope_id, operation=DISPOSE_DRIVER_STEP_OPERATION, error_code="invalid_reply")
    owner_fiber_id = _optional_uuid_text(owner_fiber_id)
    owner_episode_id = _optional_uuid_text(owner_episode_id)
    if type(state) is not str or type(identity) is not str or type(version) is not str:
        raise _invalid_reply()
    root_effect = _optional_uuid_text(root_effect)
    root_actor = _optional_actor_text(root_actor)
    progress_global_seq = _optional_count(progress_global_seq)
    progress_effect_id = _optional_uuid_text(progress_effect_id)
    progress_payload_digest = _optional_hex64(progress_payload_digest)
    initial_dispose_effect_id = require_uuid_text(
        initial_dispose_effect_id, operation=DISPOSE_DRIVER_STEP_OPERATION, error_code="invalid_reply"
    )
    try:
        facts = _canonical_fact_list(raw_facts)
        ready = _canonical_ready_list(raw_ready)
        anchor = derive_dispose_step_anchor(
            install_id=install_id,
            progress_global_seq=progress_global_seq,
            progress_effect_id=progress_effect_id,
            progress_payload_digest=progress_payload_digest,
            initial_dispose_effect_id=initial_dispose_effect_id,
            continuation_facts=facts,
        )
    except (PortError, ValueError, CanonicalJSONError, TypeError, RecursionError):
        raise _invalid_reply() from None
    return _InstallFacts(
        install_id=install_id,
        state=state,
        scope_id=scope_id,
        identity=identity,
        version=version,
        owner_fiber_id=owner_fiber_id,
        owner_episode_id=owner_episode_id,
        root_dispose_effect_id=root_effect,
        root_dispose_request_actor=root_actor,
        progress_global_seq=progress_global_seq,
        progress_effect_id=progress_effect_id,
        progress_payload_digest=progress_payload_digest,
        initial_dispose_effect_id=initial_dispose_effect_id,
        continuation_facts=facts,
        ready_continuations=ready,
        dispose_step_anchor=anchor,
    )


def _parse_receipt_row(row: Any) -> _ReceiptRow:
    if not isinstance(row, (tuple, list)) or len(row) != 6:
        raise _invalid_reply()
    kind, effect_id, payload_bytes, digest, state, response = row
    if type(kind) is not str or type(state) is not str:
        raise _invalid_reply()
    effect_id = require_uuid_text(effect_id, operation=DISPOSE_DRIVER_STEP_OPERATION, error_code="invalid_reply")
    if isinstance(payload_bytes, memoryview):
        payload_bytes = payload_bytes.tobytes()
    if type(payload_bytes) is not bytes:
        raise _invalid_reply()
    if type(digest) is not str or HEX64_LOWER.fullmatch(digest) is None:
        raise _invalid_reply()
    return _ReceiptRow(
        kind=kind,
        effect_id=effect_id,
        payload_canonical=payload_bytes,
        digest=digest,
        state=state,
        response=response,
    )


def _fetchone_exact(cursor: Any, sql: str, params: tuple[Any, ...]) -> Any:
    cursor.execute(sql, params)
    rows = cursor.fetchall()
    if type(rows) is not list:
        rows = list(rows)
    if len(rows) > 1:
        raise _invalid_reply()
    return rows[0] if rows else None


def _fetch_facts(connection: Any, install_id: str) -> _InstallFacts | None:
    with connection.cursor() as cursor:
        cursor.execute(DRIVER_REVALIDATE_SQL, (install_id,))
        _validate_description(cursor.description)
        rows = cursor.fetchall()
    if type(rows) is not list:
        rows = list(rows)
    if len(rows) > 1:
        raise _invalid_reply()
    if not rows:
        return None
    return _parse_facts_row(rows[0])


def _fetch_receipt(connection: Any, principal: uuid.UUID, request_key: str) -> _ReceiptRow | None:
    with connection.cursor() as cursor:
        row = _fetchone_exact(cursor, DRIVER_RECEIPT_SQL, (str(principal), request_key))
    if row is None:
        return None
    return _parse_receipt_row(row)


def _validate_candidate(candidate: CordisDisposeCandidate) -> bool:
    if type(candidate) is not CordisDisposeCandidate:
        return False
    try:
        require_uuid_text(candidate.install_id, operation=DISPOSE_DRIVER_STEP_OPERATION)
        require_uuid_text(candidate.scope_id, operation=DISPOSE_DRIVER_STEP_OPERATION)
        if candidate.owner_fiber_id is not None:
            require_uuid_text(candidate.owner_fiber_id, operation=DISPOSE_DRIVER_STEP_OPERATION)
        if candidate.owner_episode_id is not None:
            require_uuid_text(candidate.owner_episode_id, operation=DISPOSE_DRIVER_STEP_OPERATION)
        if (
            candidate.state != "dispose_pending"
            or candidate.root_dispose_verb != "command_dispose"
            or type(candidate.identity) is not str
            or type(candidate.version) is not str
            or type(candidate.root_dispose_effect_id) is not str
            or type(candidate.root_dispose_request_actor) is not str
        ):
            return False
        require_uuid_text(candidate.root_dispose_effect_id, operation=DISPOSE_DRIVER_STEP_OPERATION)
        if type(candidate.dispose_step_anchor) is not str or HEX64_LOWER.fullmatch(candidate.dispose_step_anchor) is None:
            return False
        if type(candidate.continuation_facts) is not tuple or type(candidate.ready_continuations) is not tuple:
            return False
        counts = (
            candidate.active_pin_count,
            candidate.unknown_effect_count,
            candidate.unknown_inverse_count,
            candidate.open_or_reconciling_debt_count,
        )
        if any(type(count) is not int or not 0 <= count <= SAFE_INTEGER_MAX for count in counts):
            return False
        anchor = derive_dispose_step_anchor(
            install_id=candidate.install_id,
            progress_global_seq=candidate.progress_global_seq,
            progress_effect_id=candidate.progress_effect_id,
            progress_payload_digest=candidate.progress_payload_digest,
            initial_dispose_effect_id=candidate.initial_dispose_effect_id,
            continuation_facts=candidate.continuation_facts,
        )
        if anchor != candidate.dispose_step_anchor:
            return False
        fact_digests = dict((item.effect_id, item.input_digest) for item in candidate.continuation_facts)
        fact_actors = dict((item.effect_id, item.request_actor) for item in candidate.continuation_facts)
        for continuation in candidate.ready_continuations:
            if type(continuation) is not DisposeContinuation:
                return False
            require_uuid_text(continuation.effect_id, operation=DISPOSE_DRIVER_STEP_OPERATION)
            require_uuid_text(continuation.parent_effect_id, operation=DISPOSE_DRIVER_STEP_OPERATION)
            if type(continuation.ordinal) is not int or not 0 <= continuation.ordinal <= 15:
                return False
            if continuation.request_key != f"cordis/reconcile/{continuation.parent_effect_id}/{continuation.ordinal}":
                return False
            if type(continuation.payload) is not dict or continuation.payload_canonical != canonical_json_bytes(continuation.payload):
                return False
            if fact_digests.get(continuation.effect_id) != canonical_digest(continuation.payload):
                return False
            if fact_actors.get(continuation.effect_id) != continuation.request_actor:
                return False
            expected = command_effect_id(
                principal_id_for_login(continuation.request_actor), "command_reconcile", continuation.request_key
            )
            if str(expected) != continuation.effect_id:
                return False
    except (PortError, ValueError, TypeError, AttributeError, CanonicalJSONError, RecursionError):
        return False
    return True


class CordisDisposeDriver:
    """Autonomous one-step Cordis dispose driver bound to fixed runtime authority."""

    def __init__(self, command_port: SqlCommandPort, observer_connection: Any) -> None:
        if type(command_port) is not SqlCommandPort:
            raise PortError("authority_unavailable", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True)
        identity = command_port._identity
        if identity.group != "v29_runtime":
            raise PortError("authority_unavailable", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True)
        if observer_connection is None or observer_connection is command_port._runner._connection:
            raise PortError("authority_unavailable", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True)
        try:
            self._observer = verify_query_observer(observer_connection, operation=DISPOSE_DRIVER_CONSTRUCT_OPERATION)
        except PortError as exc:
            raise PortError(exc.code, DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True) from None
        self._verify_observer_table_authority(observer_connection)
        self._port = command_port
        self._observer_connection = observer_connection
        self._writer_login = identity.session_user
        self._principal_id = command_port.principal_id
        self._driver_lock = threading.Lock()
        self._discarded = False

    @property
    def writer_login(self) -> str:
        return self._writer_login

    @property
    def principal_id(self) -> uuid.UUID:
        return self._principal_id

    @property
    def observer_login(self) -> str:
        return self._observer.session_user

    @property
    def profile(self) -> str:
        return self._observer.profile

    @property
    def discarded(self) -> bool:
        return self._discarded or self._port._runner.discarded

    def discard(self) -> None:
        self._discarded = True
        self._port._runner.discard()

    def _verify_observer_table_authority(self, connection: Any) -> None:
        ensure_idle_connection(connection, operation=DISPOSE_DRIVER_CONSTRUCT_OPERATION)
        try:
            with connection.cursor() as cursor:
                cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
                cursor.execute(DRIVER_TABLE_AUTHORITY_PROBE_SQL)
                rows = cursor.fetchall()
        except BaseException:
            try:
                connection.rollback()
            finally:
                raise PortError("authority_unavailable", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True) from None
        try:
            connection.rollback()
        except BaseException:
            raise PortError("db_failure", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True) from None
        if type(rows) is not list:
            rows = list(rows)
        if len(rows) != len(DRIVER_TABLES):
            raise PortError("authority_unavailable", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True)
        expected = sorted(DRIVER_TABLES)
        for index, row in enumerate(rows):
            if not isinstance(row, (tuple, list)) or len(row) != 6:
                raise PortError("authority_unavailable", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True)
            if row[0] != expected[index] or row[1] is not True or any(flag is not False for flag in row[2:]):
                raise PortError("authority_unavailable", DISPOSE_DRIVER_CONSTRUCT_OPERATION, terminal=True)

    def _result(
        self,
        outcome: str,
        selection: DisposeStepSelection | None,
        *,
        reason: str | None = None,
        response: dict[str, Any] | None = None,
        advance_called: bool = False,
        receipt_state: str | None = None,
        receipt_exact: bool | None = None,
        postcommit_anchor: str | None = None,
        postcommit_state: str | None = None,
    ) -> CordisDisposeStepResult:
        if outcome not in DISPOSE_OUTCOMES:
            raise ValueError("unknown dispose outcome")
        return CordisDisposeStepResult(
            outcome=outcome,
            install_id=selection.install_id if selection is not None else None,
            effect_id=selection.effect_id if selection is not None else None,
            request_key=selection.request_key if selection is not None else None,
            anchor=selection.anchor if selection is not None else None,
            reason=reason,
            response=response,
            advance_called=advance_called,
            receipt_state=receipt_state,
            receipt_exact=receipt_exact,
            postcommit_anchor=postcommit_anchor,
            postcommit_state=postcommit_state,
        )

    def _select(self, candidate: CordisDisposeCandidate) -> DisposeStepSelection:
        if candidate.ready_continuations:
            continuation = candidate.ready_continuations[0]
            return DisposeStepSelection(
                kind="command_reconcile",
                install_id=candidate.install_id,
                request_key=continuation.request_key,
                effect_id=continuation.effect_id,
                payload=continuation.payload,
                payload_canonical=continuation.payload_canonical,
                anchor=candidate.dispose_step_anchor,
                continuation=continuation,
            )
        payload = {"install_id": candidate.install_id}
        key = dispose_request_key(candidate.install_id, candidate.dispose_step_anchor)
        return DisposeStepSelection(
            kind="command_dispose",
            install_id=candidate.install_id,
            request_key=key,
            effect_id=str(command_effect_id(self._principal_id, "command_dispose", key)),
            payload=payload,
            payload_canonical=canonical_json_bytes(payload),
            anchor=candidate.dispose_step_anchor,
            continuation=None,
        )

    def _wire_for(self, selection: DisposeStepSelection) -> bytes:
        return canonical_json_bytes(
            {
                "v": 1,
                "kind": selection.kind,
                "request_key": selection.request_key,
                "payload": selection.payload,
            }
        )

    def _facts_mismatch_result(
        self,
        candidate: CordisDisposeCandidate,
        selection: DisposeStepSelection,
        facts: _InstallFacts | None,
    ) -> CordisDisposeStepResult | None:
        if facts is None:
            return self._result("refused", selection, reason="install_missing")
        if facts.state != "dispose_pending":
            return self._result("deferred", selection, reason="stale_state")
        immutable_equal = (
            facts.scope_id == candidate.scope_id
            and facts.identity == candidate.identity
            and facts.version == candidate.version
            and facts.owner_fiber_id == candidate.owner_fiber_id
            and facts.owner_episode_id == candidate.owner_episode_id
            and facts.root_dispose_effect_id == candidate.root_dispose_effect_id
            and facts.root_dispose_request_actor == candidate.root_dispose_request_actor
            and facts.initial_dispose_effect_id == candidate.initial_dispose_effect_id
        )
        if not immutable_equal:
            return self._result("refused", selection, reason="candidate_mismatch")
        actor_mismatch = facts.root_dispose_request_actor != self._writer_login
        if selection.continuation is not None and selection.continuation.request_actor != self._writer_login:
            actor_mismatch = True
        if actor_mismatch:
            return self._result("refused", selection, reason="actor_mismatch")
        if facts.dispose_step_anchor != candidate.dispose_step_anchor:
            return self._result("deferred", selection, reason="stale_anchor")
        if facts.ready_continuations != candidate.ready_continuations:
            return self._result("deferred", selection, reason="stale_continuation")
        if selection.continuation is not None and selection.continuation not in facts.ready_continuations:
            return self._result("deferred", selection, reason="stale_continuation")
        return None

    def _receipt_exact(self, receipt: _ReceiptRow, selection: DisposeStepSelection) -> bool:
        if (
            receipt.kind != selection.kind
            or receipt.effect_id != selection.effect_id
            or receipt.payload_canonical != selection.payload_canonical
            or receipt.digest != canonical_digest(selection.payload)
        ):
            return False
        if receipt.state != "committed" or type(receipt.response) is not dict:
            return False
        try:
            raw = canonical_json_bytes(receipt.response)
            response = validate_command_response(raw, expected_effect_id=uuid.UUID(selection.effect_id))
        except (PortError, CanonicalJSONError, ValueError, TypeError, RecursionError):
            return False
        return response.get("disposition") == "committed"

    def _receipt_decision(
        self, receipt: _ReceiptRow | None, selection: DisposeStepSelection
    ) -> CordisDisposeStepResult | None:
        if receipt is None:
            return None
        if receipt.state != "committed":
            return self._result(
                "unknown",
                selection,
                reason="receipt_not_committed",
                receipt_state=receipt.state,
                receipt_exact=False,
            )
        if not self._receipt_exact(receipt, selection):
            return self._result(
                "refused",
                selection,
                reason="receipt_conflict",
                receipt_state=receipt.state,
                receipt_exact=False,
            )
        return self._result(
            "replay",
            selection,
            response=receipt.response,
            receipt_state=receipt.state,
            receipt_exact=True,
        )

    def _observer_begin(self) -> Any:
        ensure_idle_connection(self._observer_connection, operation=DISPOSE_DRIVER_OBSERVE_OPERATION)
        cursor = self._observer_connection.cursor()
        try:
            cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
        except BaseException:
            try:
                cursor.close()
            finally:
                self._observer_rollback()
            raise PortError("db_failure", DISPOSE_DRIVER_OBSERVE_OPERATION) from None
        return cursor

    def _observer_rollback(self) -> None:
        try:
            self._observer_connection.rollback()
        except BaseException:
            raise PortError("db_failure", DISPOSE_DRIVER_OBSERVE_OPERATION) from None
        if transaction_status(self._observer_connection) != TRANSACTION_STATUS_IDLE:
            raise PortError("db_failure", DISPOSE_DRIVER_OBSERVE_OPERATION)

    def _observe_state(self, selection: DisposeStepSelection) -> tuple[_ReceiptRow | None, Any, _InstallFacts | None]:
        cursor = self._observer_begin()
        try:
            receipt_row = _fetchone_exact(cursor, DRIVER_RECEIPT_SQL, (str(self._principal_id), selection.request_key))
            cursor.execute(DRIVER_EFFECT_SQL, (selection.effect_id,))
            effect_rows = cursor.fetchall()
            if type(effect_rows) is not list:
                effect_rows = list(effect_rows)
            if len(effect_rows) > 1:
                raise _invalid_reply(DISPOSE_DRIVER_OBSERVE_OPERATION)
            effect_row = effect_rows[0] if effect_rows else None
            cursor.execute(DRIVER_REVALIDATE_SQL, (selection.install_id,))
            _validate_description(cursor.description)
            fact_rows = cursor.fetchall()
            if type(fact_rows) is not list:
                fact_rows = list(fact_rows)
            if len(fact_rows) > 1:
                raise _invalid_reply(DISPOSE_DRIVER_OBSERVE_OPERATION)
        except PortError:
            try:
                self._observer_rollback()
            finally:
                cursor.close()
            raise
        except BaseException:
            try:
                self._observer_rollback()
            except PortError:
                pass
            cursor.close()
            raise PortError("db_failure", DISPOSE_DRIVER_OBSERVE_OPERATION) from None
        finally:
            try:
                cursor.close()
            except BaseException:
                pass
        self._observer_rollback()
        receipt = _parse_receipt_row(receipt_row) if receipt_row is not None else None
        facts = _parse_facts_row(fact_rows[0]) if fact_rows else None
        return receipt, effect_row, facts

    def _effect_success_exact(self, row: Any, selection: DisposeStepSelection) -> bool:
        if not isinstance(row, (tuple, list)) or len(row) != 13:
            return False
        (
            kind,
            status,
            actor,
            parent_effect_id,
            ordinal,
            input_payload,
            input_digest,
            outcome_digest,
            attempt,
            fence,
            claim_owner,
            lease_present,
            settled_present,
        ) = row
        if kind != selection.kind or status != "succeeded" or actor != self._writer_login:
            return False
        if input_payload != selection.payload or input_digest != canonical_digest(selection.payload):
            return False
        if selection.continuation is None:
            if parent_effect_id is not None or ordinal is not None:
                return False
        else:
            if parent_effect_id != selection.continuation.parent_effect_id or ordinal != selection.continuation.ordinal:
                return False
        return (
            type(outcome_digest) is str
            and HEX64_LOWER.fullmatch(outcome_digest) is not None
            and attempt == 0
            and fence == 0
            and claim_owner is None
            and lease_present is False
            and settled_present is True
        )

    def _observe_committed(self, selection: DisposeStepSelection, raw_response: bytes) -> tuple[bool, str | None, bool | None, str | None, str | None]:
        receipt, effect_row, facts = self._observe_state(selection)
        receipt_exact = receipt is not None and self._receipt_exact(receipt, selection)
        response_exact = False
        if receipt_exact and type(receipt.response) is dict:
            try:
                response_exact = canonical_json_bytes(receipt.response) == raw_response
            except (CanonicalJSONError, ValueError, TypeError, RecursionError):
                response_exact = False
        effect_exact = effect_row is not None and self._effect_success_exact(effect_row, selection)
        ok = receipt_exact and response_exact and effect_exact and facts is not None
        return (
            ok,
            receipt.state if receipt is not None else None,
            receipt_exact if receipt is not None else False,
            facts.dispose_step_anchor if facts is not None else None,
            facts.state if facts is not None else None,
        )

    def _effect_ready_exact(self, row: Any, selection: DisposeStepSelection) -> bool:
        if selection.continuation is None or not isinstance(row, (tuple, list)) or len(row) != 13:
            return False
        (
            kind,
            status,
            actor,
            parent_effect_id,
            ordinal,
            input_payload,
            input_digest,
            outcome_digest,
            attempt,
            fence,
            claim_owner,
            lease_present,
            settled_present,
        ) = row
        return (
            kind == "command_reconcile"
            and status == "ready"
            and actor == self._writer_login
            and parent_effect_id == selection.continuation.parent_effect_id
            and ordinal == selection.continuation.ordinal
            and input_payload == selection.payload
            and input_digest == canonical_digest(selection.payload)
            and outcome_digest is None
            and attempt == 0
            and fence == 0
            and claim_owner is None
            and lease_present is False
            and settled_present is False
        )

    def _observe_zero_write(self, selection: DisposeStepSelection) -> bool:
        receipt, effect_row, _facts = self._observe_state(selection)
        if receipt is not None:
            return False
        if selection.continuation is None:
            return effect_row is None
        return effect_row is not None and self._effect_ready_exact(effect_row, selection)

    def _unsupported_reason(self, selection: DisposeStepSelection) -> str:
        cursor = None
        try:
            cursor = self._observer_begin()
            cursor.execute(DRIVER_HOST_IO_PRESENT_SQL, (selection.install_id,))
            row = cursor.fetchone()
            self._observer_rollback()
            if isinstance(row, (tuple, list)) and len(row) == 1 and row[0] is True:
                return "host_io"
        except BaseException:
            try:
                self._observer_connection.rollback()
            except BaseException:
                pass
        finally:
            if cursor is not None:
                try:
                    cursor.close()
                except BaseException:
                    pass
        return "sqlstate_0a000"

    def _classify_response(
        self, selection: DisposeStepSelection, raw_response: bytes, response: dict[str, Any]
    ) -> CordisDisposeStepResult:
        if "error" in response:
            error = response["error"]
            code = error["code"]
            detail_reason = error["detail"].get("reason") if type(error.get("detail")) is dict else None
            reason = detail_reason if type(detail_reason) is str and detail_reason else code
            if code == "blocked_unknown":
                zero = self._observe_zero_write(selection)
                outcome = "deferred" if zero else "unknown"
                return self._result(
                    outcome,
                    selection,
                    reason=f"blocked_unknown:{reason}",
                    response=response,
                    advance_called=True,
                )
            zero = self._observe_zero_write(selection)
            outcome = "refused" if zero else "unknown"
            return self._result(
                outcome,
                selection,
                reason=reason,
                response=response,
                advance_called=True,
            )
        disposition = response["disposition"]
        if disposition == "deferred":
            zero = self._observe_zero_write(selection)
            outcome = "deferred" if zero else "unknown"
            return self._result(
                outcome,
                selection,
                reason=response.get("reason") if type(response.get("reason")) is str else "sql_deferred",
                response=response,
                advance_called=True,
            )
        if disposition in ("committed", "replay"):
            ok, receipt_state, receipt_exact, anchor, state = self._observe_committed(selection, raw_response)
            if not ok:
                return self._result(
                    "unknown",
                    selection,
                    reason="postcommit_proof",
                    response=response,
                    advance_called=True,
                    receipt_state=receipt_state,
                    receipt_exact=receipt_exact,
                    postcommit_anchor=anchor,
                    postcommit_state=state,
                )
            outcome = "progressed" if disposition == "committed" else "replay"
            return self._result(
                outcome,
                selection,
                response=response,
                advance_called=True,
                receipt_state=receipt_state,
                receipt_exact=receipt_exact,
                postcommit_anchor=anchor,
                postcommit_state=state,
            )
        raise _invalid_reply()

    def step(self, candidate: CordisDisposeCandidate | None) -> CordisDisposeStepResult:
        """Re-verify and execute at most one SQL-planned dispose step.

        ``None`` is an explicit idle round.  Every non-idle result is classified
        from exact durable authority; commit acknowledgement loss is terminal
        for the writer and is never auto-retried.
        """

        if candidate is None:
            return self._result("idle", None)
        if not self._driver_lock.acquire(blocking=False):
            raise PortError("connection_not_idle", DISPOSE_DRIVER_STEP_OPERATION)
        selection: DisposeStepSelection | None = None
        try:
            if self.discarded:
                raise PortError(
                    "authority_unavailable", DISPOSE_DRIVER_STEP_OPERATION,
                    connection_usable=False, terminal=True,
                )
            ensure_idle_connection(self._observer_connection, operation=DISPOSE_DRIVER_STEP_OPERATION)
            if not _validate_candidate(candidate):
                return self._result("refused", None, reason="invalid_candidate")
            selection = self._select(candidate)
            wire = self._wire_for(selection)
            try:
                execution = _LockedCommandExecution(self._port, wire)
            except PortError as exc:
                if exc.code in ("invalid_request", "authority_unavailable"):
                    return self._result("refused", selection, reason=exc.code)
                raise
            with execution as locked:
                facts = _fetch_facts(locked.connection, selection.install_id)
                early = self._facts_mismatch_result(candidate, selection, facts)
                if early is not None:
                    return early
                if str(locked.effect_id) != selection.effect_id:
                    return self._result("refused", selection, reason="effect_identity_mismatch")
                receipt = _fetch_receipt(locked.connection, self._principal_id, selection.request_key)
                early = self._receipt_decision(receipt, selection)
                if early is not None:
                    return early
                raw_response = locked.execute()
            response = parse_canonical_json(raw_response)
            if type(response) is not dict:
                raise _invalid_reply()
            return self._classify_response(selection, raw_response, response)
        except PortError as exc:
            if exc.code == "unsupported" and selection is not None:
                return self._result(
                    "refused",
                    selection,
                    reason=self._unsupported_reason(selection),
                    advance_called=True,
                )
            if exc.code == "commit_unknown" and selection is not None:
                self._discarded = True
                receipt_state = None
                receipt_exact = None
                try:
                    receipt, _effect_row, _facts = self._observe_state(selection)
                    if receipt is not None:
                        receipt_state = receipt.state
                        receipt_exact = self._receipt_exact(receipt, selection)
                except PortError:
                    pass
                return self._result(
                    "unknown",
                    selection,
                    reason="commit_unknown",
                    advance_called=True,
                    receipt_state=receipt_state,
                    receipt_exact=receipt_exact,
                )
            if exc.code in ("invalid_request", "authority_unavailable") and selection is not None:
                return self._result("refused", selection, reason=exc.code)
            raise
        finally:
            self._driver_lock.release()
