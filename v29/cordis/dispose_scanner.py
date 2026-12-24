"""Read-only keyset scanner for persisted Cordis dispose intent.

The scanner is a discovery projection, not a lifecycle writer or authorization
proof.  Its only input is an already authenticated, exclusive verified readonly
observer connection; it never creates connections, reads DSN configuration,
imports DP6, calls ``advance``, or interprets missing pins as dispose authority.
Construction replays the Query observer identity/membership/ACL/profile proof
and then proves SELECT/no-write authority for every table used below.  Every
page is read inside one short repeatable-read readonly transaction that always
ends in rollback.

Candidate contract consumed by the M3 driver
--------------------------------------------

``CordisDisposeCandidate`` is a point-in-time snapshot:

* ``install_id``/``state``: lowercase UUID text and the scanned
  ``dispose_pending`` state.  ``install_id`` is the sole keyset cursor component.
* ``scope_id``, ``identity``, ``version``, ``owner_fiber_id`` and
  ``owner_episode_id``: immutable install correlation fields used for exact
  re-verification and diagnostics, not for a Python lifecycle planner.
* ``root_dispose_verb``/``root_dispose_effect_id``/
  ``root_dispose_request_actor``: the constant ``command_dispose`` verb and the
  first committed dispose command that produced the install's initial
  ``requested`` progress event.  This is the logical dispose-chain
  root/authorization actor.  Chains whose root or continuation actor differs
  from the fixed runtime writer remain visible so the driver can classify
  ``refused(actor_mismatch)`` instead of silently losing recovery evidence.
* ``dispose_step_anchor``: canonical digest produced by
  :func:`derive_dispose_step_anchor`.  Its fixed v1 material covers the latest
  immutable install-progress identity (``global_seq`` preferred, otherwise the
  initial succeeded dispose effect) plus canonical identity/status/digest facts
  for every persisted continuation in the install's dispose chains.  It uses no
  timestamp, reply revision, scanner cursor, or mutable state alone.
* ``progress_global_seq``, ``progress_effect_id``, ``progress_payload_digest``,
  ``initial_dispose_effect_id`` and ``continuation_facts``: the exact raw anchor
  constituents.  A driver can pass them directly to the exported pure helper,
  and can independently reselect the same authoritative shape under the Cordis
  G lock to prove that the digest still matches before any write.
* ``ready_continuations``: all currently untouched ready ``command_reconcile``
  continuations, sorted by effect id.  Each item exposes the persisted
  effect/parent/ordinal, actor, reserved request key, exact decoded payload and
  canonical payload bytes.  The driver normally chooses index zero for a
  deterministic single step.
* count fields are diagnostics/classification hints only.  SQL remains the only
  lifecycle planner and every fact must be re-proven under the writer lock.

Pagination is keyset-only: ``state='dispose_pending'`` plus nullable
``install_id > cursor``, ordered by ``install_id``, with no ``OFFSET``.  A page
cursor means scan position only, never work completion.  Restarting with
``None`` intentionally scans from the beginning; durable receipts/effect
identity, not process-local checkpoints, are the recovery mechanism.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Any

from v29.contracts.envelope import SAFE_INTEGER_MAX, canonical_digest, canonical_json_bytes
from v29.contracts.errors import CanonicalJSONError
from v29.cordis.sql_command_port import command_effect_id, parse_command_request
from v29.cordis.sql_port_boundary import (
    PortError,
    TRANSACTION_STATUS_IDLE,
    classify_precommit_error,
    ensure_idle_connection,
    principal_id_for_login,
    require_uuid_text,
    transaction_status,
)
from v29.cordis.sql_query_port import SET_TRANSACTION_READ_ONLY_SQL, verify_query_observer

DISPOSE_SCANNER_CONSTRUCT_OPERATION = "dispose_scanner.construct"
DISPOSE_SCAN_OPERATION = "dispose_scanner.scan"
DEFAULT_PAGE_SIZE = 32
MAX_PAGE_SIZE = 1024

SCANNER_TABLES = (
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
)

SCANNER_TABLE_AUTHORITY_PROBE_SQL = (
    "SELECT t.table_name::text, "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'SELECT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'INSERT'), "
    "has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'UPDATE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'DELETE'), "
    "has_table_privilege(session_user,'v29_cordis.'||t.table_name,'TRUNCATE') "
    "FROM (VALUES ('contributions'),('debts'),('effects'),('episodes'),('events'),"
    "('fibers'),('installs'),('pins'),('requests'),('runs')) AS t(table_name) "
    "ORDER BY t.table_name"
)

DISPOSE_SCAN_COLUMNS = (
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
    "active_pin_count",
    "unknown_effect_count",
    "unknown_inverse_count",
    "open_or_reconciling_debt_count",
)

# The keyset predicate is parameterized; install state is only a discovery
# filter and never part of the cursor.  Helper SQL functions are deliberately
# not called because internal Cordis functions are revoked from PUBLIC.  The
# recursive subtree and continuation-chain walks therefore use only fixed
# SELECTs over readable authority tables.
DISPOSE_SCAN_SQL = """WITH RECURSIVE page AS (
  SELECT i.install_id, i.state, i.scope_id, i.identity, i.version,
         i.owner_fiber_id, i.owner_episode_id
  FROM v29_cordis.installs i
  WHERE i.state = 'dispose_pending'
    AND (%s::uuid IS NULL OR i.install_id > %s::uuid)
  ORDER BY i.install_id
  LIMIT %s::integer
),
subtree(install_id, fiber_id) AS (
  SELECT p.install_id, f.fiber_id
  FROM page p
  JOIN v29_cordis.fibers f ON f.install_id = p.install_id
  UNION
  SELECT s.install_id, child.fiber_id
  FROM subtree s
  JOIN v29_cordis.fibers child ON child.owner_fiber_id = s.fiber_id
),
subtree_episodes AS (
  SELECT s.install_id, e.episode_id
  FROM subtree s
  JOIN v29_cordis.episodes e ON e.fiber_id = s.fiber_id
),
subtree_runs AS (
  SELECT s.install_id, r.run_id
  FROM subtree s
  JOIN v29_cordis.runs r ON r.owner_fiber_id = s.fiber_id
),
subtree_effects AS (
  SELECT s.install_id, x.effect_id
  FROM subtree s
  JOIN v29_cordis.effects x ON x.fiber_id = s.fiber_id
  UNION
  SELECT se.install_id, x.effect_id
  FROM subtree_episodes se
  JOIN v29_cordis.effects x ON x.episode_id = se.episode_id
  UNION
  SELECT sr.install_id, x.effect_id
  FROM subtree_runs sr
  JOIN v29_cordis.effects x ON x.run_id = sr.run_id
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
),
pin_rows AS (
  SELECT s.install_id, pin.pin_id
  FROM subtree s
  JOIN v29_cordis.pins pin ON pin.consumer_fiber_id = s.fiber_id
  WHERE pin.released_at IS NULL
  UNION
  SELECT s.install_id, pin.pin_id
  FROM subtree s
  JOIN v29_cordis.contributions c ON c.fiber_id = s.fiber_id
  JOIN v29_cordis.pins pin ON pin.contribution_id = c.contribution_id
  WHERE pin.released_at IS NULL
  UNION
  SELECT s.install_id, pin.pin_id
  FROM subtree s
  JOIN v29_cordis.runs r ON r.owner_fiber_id = s.fiber_id
  JOIN v29_cordis.pins pin ON pin.consumer_run_id = r.run_id
  WHERE pin.released_at IS NULL
),
pin_counts AS (
  SELECT install_id, count(DISTINCT pin_id) AS pin_count
  FROM pin_rows
  GROUP BY install_id
),
unknown_effect_counts AS (
  SELECT se.install_id, count(DISTINCT e.effect_id) AS unknown_effect_count
  FROM subtree_effects se
  JOIN v29_cordis.effects e ON e.effect_id = se.effect_id
  WHERE e.kind <> 'host_io' AND e.status = 'unknown'
  GROUP BY se.install_id
),
unknown_inverse_counts AS (
  SELECT s.install_id, count(DISTINCT c.contribution_id) AS unknown_inverse_count
  FROM subtree s
  JOIN v29_cordis.contributions c ON c.fiber_id = s.fiber_id
  WHERE c.released_at IS NULL AND c.inverse->>'op' = 'unknown'
  GROUP BY s.install_id
),
debt_rows AS (
  SELECT s.install_id, d.debt_id
  FROM subtree s
  JOIN v29_cordis.debts d ON d.fiber_id = s.fiber_id
  WHERE d.state IN ('open', 'reconciling')
  UNION
  SELECT se.install_id, d.debt_id
  FROM subtree_episodes se
  JOIN v29_cordis.debts d ON d.episode_id = se.episode_id
  WHERE d.state IN ('open', 'reconciling')
  UNION
  SELECT sr.install_id, d.debt_id
  FROM subtree_runs sr
  JOIN v29_cordis.debts d ON d.run_id = sr.run_id
  WHERE d.state IN ('open', 'reconciling')
  UNION
  SELECT sx.install_id, d.debt_id
  FROM subtree_effects sx
  JOIN v29_cordis.debts d ON d.effect_id = sx.effect_id
  WHERE d.state IN ('open', 'reconciling')
),
debt_counts AS (
  SELECT install_id, count(DISTINCT debt_id) AS debt_count
  FROM debt_rows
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
  ready_continuations.rows AS ready_continuations,
  coalesce(pin_counts.pin_count, 0) AS active_pin_count,
  coalesce(unknown_effect_counts.unknown_effect_count, 0) AS unknown_effect_count,
  coalesce(unknown_inverse_counts.unknown_inverse_count, 0) AS unknown_inverse_count,
  coalesce(debt_counts.debt_count, 0) AS open_or_reconciling_debt_count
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
LEFT JOIN ready_continuations ON ready_continuations.install_id = p.install_id
LEFT JOIN pin_counts ON pin_counts.install_id = p.install_id
LEFT JOIN unknown_effect_counts ON unknown_effect_counts.install_id = p.install_id
LEFT JOIN unknown_inverse_counts ON unknown_inverse_counts.install_id = p.install_id
LEFT JOIN debt_counts ON debt_counts.install_id = p.install_id
ORDER BY p.install_id"""

HEX64_LOWER = re.compile(r"^[0-9a-f]{64}$")
ROOT_DISPOSE_VERB = "command_dispose"
EFFECT_STATUSES = frozenset({"ready", "claimed", "succeeded", "failed", "not_sent", "unknown", "cancelled"})
CONTINUATION_FACT_KEYS = frozenset(
    {
        "effect_id",
        "parent_effect_id",
        "ordinal",
        "status",
        "input_digest",
        "outcome_digest",
        "request_actor",
    }
)
READY_CONTINUATION_KEYS = frozenset(
    {
        "effect_id",
        "parent_effect_id",
        "ordinal",
        "status",
        "input",
        "input_digest",
        "request_actor",
        "attempt",
        "fence",
        "outcome_digest",
        "claim_owner",
        "lease_until_present",
        "settled_at_present",
    }
)


@dataclass(frozen=True)
class DisposeContinuationFact:
    """Immutable continuation identity/status fact used as anchor material."""

    effect_id: str
    parent_effect_id: str
    ordinal: int
    status: str
    input_digest: str
    outcome_digest: str | None
    request_actor: str


@dataclass(frozen=True)
class DisposeContinuation:
    effect_id: str
    request_actor: str
    request_key: str
    payload: dict[str, Any]
    payload_canonical: bytes
    parent_effect_id: str
    ordinal: int


@dataclass(frozen=True)
class CordisDisposeCandidate:
    install_id: str
    state: str
    scope_id: str
    identity: str
    version: str
    owner_fiber_id: str | None
    owner_episode_id: str | None
    root_dispose_verb: str
    root_dispose_effect_id: str
    root_dispose_request_actor: str
    dispose_step_anchor: str
    progress_global_seq: int | None
    progress_effect_id: str | None
    progress_payload_digest: str | None
    initial_dispose_effect_id: str
    continuation_facts: tuple[DisposeContinuationFact, ...]
    ready_continuations: tuple[DisposeContinuation, ...]
    active_pin_count: int
    unknown_effect_count: int
    unknown_inverse_count: int
    open_or_reconciling_debt_count: int


@dataclass(frozen=True)
class DisposeScanPage:
    candidates: tuple[CordisDisposeCandidate, ...]
    next_install_id: str | None


def _construction_error(code: str, *, connection_usable: bool = False) -> PortError:
    return PortError(
        code,
        DISPOSE_SCANNER_CONSTRUCT_OPERATION,
        connection_usable=connection_usable,
        terminal=True,
    )


def _invalid_reply() -> PortError:
    return PortError("invalid_reply", DISPOSE_SCAN_OPERATION)


def _column_name(column: Any) -> Any:
    name = getattr(column, "name", None)
    if type(name) is str:
        return name
    try:
        return column[0]
    except BaseException:
        return None


def _validate_description(description: Any) -> None:
    if not isinstance(description, (tuple, list)) or len(description) != len(DISPOSE_SCAN_COLUMNS):
        raise _invalid_reply()
    if tuple(_column_name(column) for column in description) != DISPOSE_SCAN_COLUMNS:
        raise _invalid_reply()


def _require_hex64(value: Any) -> str:
    if type(value) is not str or HEX64_LOWER.fullmatch(value) is None:
        raise _invalid_reply()
    return value


def _optional_uuid(value: Any) -> str | None:
    if value is None:
        return None
    return require_uuid_text(value, operation=DISPOSE_SCAN_OPERATION, error_code="invalid_reply")


def _optional_actor(value: Any) -> str | None:
    if value is None:
        return None
    if type(value) is not str or not value or len(value) > 128:
        raise _invalid_reply()
    return value


def _required_actor(value: Any) -> str:
    actor = _optional_actor(value)
    if actor is None:
        raise _invalid_reply()
    return actor


def _optional_count(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= SAFE_INTEGER_MAX:
        raise _invalid_reply()
    return value


def _validate_continuation_fact(value: Any) -> DisposeContinuationFact:
    if type(value) is not dict or set(value) != set(CONTINUATION_FACT_KEYS):
        raise _invalid_reply()
    effect_id = require_uuid_text(value["effect_id"], operation=DISPOSE_SCAN_OPERATION, error_code="invalid_reply")
    parent_effect_id = require_uuid_text(
        value["parent_effect_id"], operation=DISPOSE_SCAN_OPERATION, error_code="invalid_reply"
    )
    ordinal = value["ordinal"]
    if type(ordinal) is not int or not 0 <= ordinal <= 15:
        raise _invalid_reply()
    status = value["status"]
    if type(status) is not str or status not in EFFECT_STATUSES:
        raise _invalid_reply()
    input_digest = _require_hex64(value["input_digest"])
    outcome_digest = value["outcome_digest"]
    if outcome_digest is not None:
        outcome_digest = _require_hex64(outcome_digest)
    request_actor = _required_actor(value["request_actor"])
    return DisposeContinuationFact(
        effect_id=effect_id,
        parent_effect_id=parent_effect_id,
        ordinal=ordinal,
        status=status,
        input_digest=input_digest,
        outcome_digest=outcome_digest,
        request_actor=request_actor,
    )


def _continuation_fact_material(fact: DisposeContinuationFact) -> dict[str, Any]:
    return {
        "effect_id": fact.effect_id,
        "parent_effect_id": fact.parent_effect_id,
        "ordinal": fact.ordinal,
        "status": fact.status,
        "input_digest": fact.input_digest,
        "outcome_digest": fact.outcome_digest,
        "request_actor": fact.request_actor,
    }


def _canonical_fact_list(value: Any) -> tuple[DisposeContinuationFact, ...]:
    if value is None:
        return ()
    if type(value) is not list:
        raise _invalid_reply()
    facts = tuple(_validate_continuation_fact(item) for item in value)
    effect_ids = [item.effect_id for item in facts]
    if len(set(effect_ids)) != len(effect_ids):
        raise _invalid_reply()
    return tuple(sorted(facts, key=lambda item: item.effect_id))


def _validate_ready_continuation(value: Any) -> DisposeContinuation:
    if type(value) is not dict or set(value) != set(READY_CONTINUATION_KEYS):
        raise _invalid_reply()
    effect_id = require_uuid_text(value["effect_id"], operation=DISPOSE_SCAN_OPERATION, error_code="invalid_reply")
    parent_effect_id = require_uuid_text(
        value["parent_effect_id"], operation=DISPOSE_SCAN_OPERATION, error_code="invalid_reply"
    )
    ordinal = value["ordinal"]
    if type(ordinal) is not int or not 0 <= ordinal <= 15:
        raise _invalid_reply()
    if value["status"] != "ready":
        raise _invalid_reply()
    request_actor = _required_actor(value["request_actor"])
    if (
        value["attempt"] != 0
        or value["fence"] != 0
        or value["outcome_digest"] is not None
        or value["claim_owner"] is not None
        or value["lease_until_present"] is not False
        or value["settled_at_present"] is not False
    ):
        raise _invalid_reply()
    payload = value["input"]
    if type(payload) is not dict:
        raise _invalid_reply()
    try:
        payload_canonical = canonical_json_bytes(payload)
    except (CanonicalJSONError, ValueError, TypeError, RecursionError):
        raise _invalid_reply() from None
    if canonical_digest(payload) != value["input_digest"]:
        raise _invalid_reply()

    request_key = f"cordis/reconcile/{parent_effect_id}/{ordinal}"
    try:
        expected_effect = command_effect_id(
            principal_id_for_login(request_actor), "command_reconcile", request_key
        )
    except (ValueError, TypeError):
        raise _invalid_reply() from None
    if str(expected_effect) != effect_id:
        raise _invalid_reply()

    wire = {"v": 1, "kind": "command_reconcile", "request_key": request_key, "payload": payload}
    try:
        parsed = parse_command_request(canonical_json_bytes(wire))
    except (PortError, CanonicalJSONError, ValueError, TypeError, RecursionError):
        raise _invalid_reply() from None
    if parsed["payload"] != payload or parsed["payload"]["action"] != "advance":
        raise _invalid_reply()
    return DisposeContinuation(
        effect_id=effect_id,
        request_actor=request_actor,
        request_key=request_key,
        payload=payload,
        payload_canonical=payload_canonical,
        parent_effect_id=parent_effect_id,
        ordinal=ordinal,
    )


def _canonical_ready_list(value: Any) -> tuple[DisposeContinuation, ...]:
    if value is None:
        return ()
    if type(value) is not list:
        raise _invalid_reply()
    continuations = tuple(_validate_ready_continuation(item) for item in value)
    effect_ids = [item.effect_id for item in continuations]
    if len(set(effect_ids)) != len(effect_ids):
        raise _invalid_reply()
    return tuple(sorted(continuations, key=lambda item: item.effect_id))


def _anchor_uuid(value: Any, field: str) -> str:
    try:
        return require_uuid_text(value, operation="dispose_scanner.anchor")
    except PortError:
        raise ValueError(f"{field} must be canonical lowercase UUID text") from None


def _validated_anchor_fact(item: DisposeContinuationFact | dict[str, Any]) -> DisposeContinuationFact:
    if isinstance(item, DisposeContinuationFact):
        item = _continuation_fact_material(item)
    try:
        return _validate_continuation_fact(item)
    except PortError as exc:
        if exc.code == "invalid_reply":
            raise ValueError("invalid continuation fact") from None
        raise


def derive_dispose_step_anchor(
    *,
    install_id: str,
    progress_global_seq: int | None,
    progress_effect_id: str | None,
    progress_payload_digest: str | None,
    initial_dispose_effect_id: str,
    continuation_facts: tuple[DisposeContinuationFact | dict[str, Any], ...] | list[DisposeContinuationFact | dict[str, Any]],
) -> str:
    """Derive the deterministic canonical v1 dispose-step anchor.

    ``continuation_facts`` may contain ``DisposeContinuationFact`` instances
    (the scanner candidate representation) or exact mappings with
    ``effect_id``, ``parent_effect_id``, ``ordinal``, ``status``,
    ``input_digest``, ``outcome_digest`` and ``request_actor``.  Both forms are
    fully revalidated and canonicalized in ascending ``effect_id`` order.  When
    ``progress_global_seq`` is present the progress component is
    ``{"global_seq", "effect_id", "payload_digest"}``; otherwise it is exactly
    ``{"effect_id": initial_dispose_effect_id}``.  The complete canonical
    material is ``{"v": 1, "install_id", "progress", "continuations"}`` and
    its digest is ``canonical_digest``.  No timestamp, reply revision, scanner
    cursor, or mutable status by itself is key material; status appears only
    together with the immutable effect identity/digest of a durable step.

    Raises ``ValueError`` for malformed or internally inconsistent material;
    in particular, progress effect/payload identity must be present exactly
    when ``progress_global_seq`` is present, and the initial dispose effect is
    mandatory fallback identity.
    """

    install_id = _anchor_uuid(install_id, "install_id")
    initial_dispose_effect_id = _anchor_uuid(initial_dispose_effect_id, "initial_dispose_effect_id")
    if not isinstance(continuation_facts, (tuple, list)):
        raise ValueError("continuation_facts must be a tuple or list")
    normalized = [_validated_anchor_fact(item) for item in continuation_facts]
    effect_ids = [item.effect_id for item in normalized]
    if len(set(effect_ids)) != len(effect_ids):
        raise ValueError("duplicate continuation fact effect_id")
    normalized.sort(key=lambda item: item.effect_id)

    if progress_global_seq is not None:
        if type(progress_global_seq) is not int or not 1 <= progress_global_seq <= SAFE_INTEGER_MAX:
            raise ValueError("progress_global_seq must be a positive safe integer")
        if progress_effect_id is None or progress_payload_digest is None:
            raise ValueError("progress effect identity and payload digest are required with progress_global_seq")
        progress_effect_id = _anchor_uuid(progress_effect_id, "progress_effect_id")
        if type(progress_payload_digest) is not str or HEX64_LOWER.fullmatch(progress_payload_digest) is None:
            raise ValueError("progress_payload_digest must be lowercase sha256 hex")
        progress: dict[str, Any] = {
            "global_seq": progress_global_seq,
            "effect_id": progress_effect_id,
            "payload_digest": progress_payload_digest,
        }
    else:
        if progress_effect_id is not None or progress_payload_digest is not None:
            raise ValueError("progress effect identity and payload digest require progress_global_seq")
        progress = {"effect_id": initial_dispose_effect_id}
    material = {
        "v": 1,
        "install_id": install_id,
        "progress": progress,
        "continuations": [_continuation_fact_material(item) for item in normalized],
    }
    try:
        return canonical_digest(material)
    except (CanonicalJSONError, ValueError, TypeError, RecursionError) as exc:
        raise ValueError("invalid dispose-step anchor material") from exc


def _verify_scanner_table_authority(connection: Any) -> None:
    """Prove SELECT and no-write authority for the exact scanner projection."""

    ensure_idle_connection(connection, operation=DISPOSE_SCANNER_CONSTRUCT_OPERATION)
    rollback_ok = False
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
    for row, expected_table in zip(rows, SCANNER_TABLES):
        if not isinstance(row, (tuple, list)) or len(row) != 6:
            raise _construction_error("authority_unavailable")
        table_name, select_allowed, insert_allowed, update_allowed, delete_allowed, truncate_allowed = row
        if table_name != expected_table or select_allowed is not True:
            raise _construction_error("authority_unavailable")
        if not all(flag is False for flag in (insert_allowed, update_allowed, delete_allowed, truncate_allowed)):
            raise _construction_error("authority_unavailable")


class CordisDisposeScanner:
    """Exclusive-connection readonly scanner for ``dispose_pending`` installs."""

    def __init__(self, observer_connection: Any, *, page_size: int = DEFAULT_PAGE_SIZE) -> None:
        if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValueError(f"page_size must be an integer in [1, {MAX_PAGE_SIZE}]")
        self._observer = verify_query_observer(
            observer_connection, operation=DISPOSE_SCANNER_CONSTRUCT_OPERATION
        )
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

    def _ensure_idle(self) -> None:
        ensure_idle_connection(
            self._connection,
            operation=DISPOSE_SCAN_OPERATION,
            discarded=self._discarded,
        )

    def _rollback_after_failure(self) -> bool:
        try:
            self._connection.rollback()
        except BaseException:
            self._discarded = True
            return False
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discarded = True
            return False
        return True

    def _finish_readonly_transaction(self) -> None:
        try:
            self._connection.rollback()
        except BaseException:
            self._discarded = True
            raise PortError(
                "db_failure",
                DISPOSE_SCAN_OPERATION,
                connection_usable=False,
                terminal=True,
            ) from None
        if transaction_status(self._connection) != TRANSACTION_STATUS_IDLE:
            self._discarded = True
            raise PortError(
                "db_failure",
                DISPOSE_SCAN_OPERATION,
                connection_usable=False,
                terminal=True,
            )

    def scan_page(self, last_install_id: str | None = None) -> DisposeScanPage:
        """Return one keyset page; ``None`` always means a fresh empty cursor."""

        if last_install_id is not None:
            require_uuid_text(last_install_id, operation=DISPOSE_SCAN_OPERATION)
        if not self._lock.acquire(blocking=False):
            raise PortError("connection_not_idle", DISPOSE_SCAN_OPERATION)
        try:
            self._ensure_idle()
            try:
                with self._connection.cursor() as cursor:
                    cursor.execute(SET_TRANSACTION_READ_ONLY_SQL)
                    cursor.execute(
                        DISPOSE_SCAN_SQL,
                        (last_install_id, last_install_id, self._page_size),
                    )
                    _validate_description(getattr(cursor, "description", None))
                    rows = cursor.fetchall()
                if type(rows) is not list:
                    rows = list(rows)
                if len(rows) > self._page_size:
                    raise _invalid_reply()
                candidates = tuple(self._project_row(row) for row in rows)
                install_ids = [candidate.install_id for candidate in candidates]
                if install_ids != sorted(install_ids) or len(set(install_ids)) != len(install_ids):
                    raise _invalid_reply()
            except PortError as exc:
                if not self._rollback_after_failure():
                    raise PortError(
                        "db_failure",
                        DISPOSE_SCAN_OPERATION,
                        connection_usable=False,
                        terminal=True,
                    ) from None
                raise PortError(exc.code, DISPOSE_SCAN_OPERATION) from None
            except BaseException as exc:
                code = classify_precommit_error(exc)
                if not self._rollback_after_failure():
                    raise PortError(
                        "db_failure",
                        DISPOSE_SCAN_OPERATION,
                        connection_usable=False,
                        terminal=True,
                    ) from None
                raise PortError(code, DISPOSE_SCAN_OPERATION) from None

            self._finish_readonly_transaction()
            next_install_id = candidates[-1].install_id if candidates else last_install_id
            return DisposeScanPage(candidates=candidates, next_install_id=next_install_id)
        finally:
            self._lock.release()

    def _project_row(self, row: Any) -> CordisDisposeCandidate:
        if not isinstance(row, (tuple, list)) or len(row) != len(DISPOSE_SCAN_COLUMNS):
            raise _invalid_reply()
        (
            install_id_raw,
            state,
            scope_id_raw,
            identity,
            version,
            owner_fiber_id_raw,
            owner_episode_id_raw,
            root_effect_id,
            root_actor,
            progress_global_seq,
            progress_effect_id,
            progress_payload_digest,
            initial_dispose_effect_id,
            continuation_facts_raw,
            ready_continuations_raw,
            active_pin_count,
            unknown_effect_count,
            unknown_inverse_count,
            open_or_reconciling_debt_count,
        ) = row
        install_id = require_uuid_text(install_id_raw, operation=DISPOSE_SCAN_OPERATION, error_code="invalid_reply")
        if state != "dispose_pending":
            raise _invalid_reply()
        scope_id = require_uuid_text(scope_id_raw, operation=DISPOSE_SCAN_OPERATION, error_code="invalid_reply")
        if type(identity) is not str or not identity or type(version) is not str or not version:
            raise _invalid_reply()
        owner_fiber_id = _optional_uuid(owner_fiber_id_raw)
        owner_episode_id = _optional_uuid(owner_episode_id_raw)
        if (owner_fiber_id is None) != (owner_episode_id is None):
            raise _invalid_reply()
        root_effect_id = _optional_uuid(root_effect_id)
        root_actor = _optional_actor(root_actor)
        if root_effect_id is None or root_actor is None:
            raise _invalid_reply()
        if progress_global_seq is not None:
            if type(progress_global_seq) is not int or not 1 <= progress_global_seq <= SAFE_INTEGER_MAX:
                raise _invalid_reply()
        progress_effect_id = _optional_uuid(progress_effect_id)
        if progress_payload_digest is not None:
            progress_payload_digest = _require_hex64(progress_payload_digest)
        initial_dispose_effect_id = _optional_uuid(initial_dispose_effect_id)
        if initial_dispose_effect_id is None:
            raise _invalid_reply()
        if progress_global_seq is not None and (progress_effect_id is None or progress_payload_digest is None):
            raise _invalid_reply()
        if progress_global_seq is None and (progress_effect_id is not None or progress_payload_digest is not None):
            raise _invalid_reply()
        continuation_facts = _canonical_fact_list(continuation_facts_raw)
        ready_continuations = _canonical_ready_list(ready_continuations_raw)
        anchor = derive_dispose_step_anchor(
            install_id=install_id,
            progress_global_seq=progress_global_seq,
            progress_effect_id=progress_effect_id,
            progress_payload_digest=progress_payload_digest,
            initial_dispose_effect_id=initial_dispose_effect_id,
            continuation_facts=continuation_facts,
        )
        return CordisDisposeCandidate(
            install_id=install_id,
            state=state,
            scope_id=scope_id,
            identity=identity,
            version=version,
            owner_fiber_id=owner_fiber_id,
            owner_episode_id=owner_episode_id,
            root_dispose_verb=ROOT_DISPOSE_VERB,
            root_dispose_effect_id=root_effect_id,
            root_dispose_request_actor=root_actor,
            dispose_step_anchor=anchor,
            progress_global_seq=progress_global_seq,
            progress_effect_id=progress_effect_id,
            progress_payload_digest=progress_payload_digest,
            initial_dispose_effect_id=initial_dispose_effect_id,
            continuation_facts=continuation_facts,
            ready_continuations=ready_continuations,
            active_pin_count=_optional_count(active_pin_count),
            unknown_effect_count=_optional_count(unknown_effect_count),
            unknown_inverse_count=_optional_count(unknown_inverse_count),
            open_or_reconciling_debt_count=_optional_count(open_or_reconciling_debt_count),
        )


__all__ = [
    "DISPOSE_SCANNER_CONSTRUCT_OPERATION",
    "DISPOSE_SCAN_OPERATION",
    "DEFAULT_PAGE_SIZE",
    "MAX_PAGE_SIZE",
    "SCANNER_TABLES",
    "SCANNER_TABLE_AUTHORITY_PROBE_SQL",
    "DISPOSE_SCAN_COLUMNS",
    "DISPOSE_SCAN_SQL",
    "ROOT_DISPOSE_VERB",
    "DisposeContinuationFact",
    "DisposeContinuation",
    "CordisDisposeCandidate",
    "DisposeScanPage",
    "derive_dispose_step_anchor",
    "CordisDisposeScanner",
]
