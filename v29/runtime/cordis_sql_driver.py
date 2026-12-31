"""Production DB-API driver for the V29 Cordis settlement writers.

The driver is deliberately small: every mutation is a call to the versioned
SECURITY DEFINER writer surface.  It contains no table INSERT/UPDATE/DELETE and
imports no database driver; callers inject an already-authenticated DB-API
connection.  Read-only observation queries are projections over Cordis state.
"""
from __future__ import annotations

import copy
import hashlib
import json
import threading
import uuid
import weakref
from dataclasses import dataclass
from typing import Any, Mapping

from v29.contracts import sql_canonical
from v29.contracts.envelope import canonical_json_bytes, validate_json_value
from v29.cordis.sql_port_boundary import (
    MAX_WIRE_BYTES,
    SQL_BODY_MAX_DEPTH,
    PortError,
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    classify_precommit_error,
    connection_is_open,
    ensure_idle_connection,
    json_depth,
    require_exact_keys,
    require_int_range,
    require_object,
    require_sql_body_limits,
    require_uuid_text,
    sqlstate_of,
    transaction_status,
)
from v29.runtime.gateway import ExecutionResult, GatewayDispatch
from v29.runtime.worker import DriverStep, RunObservation, settlement_envelope


def _bytes(value: Any) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytes):
        return value
    return bytes(value)


class CordisSqlDriver:
    """DriverPort implementation whose writes are only advance/advance_v2 calls."""

    def __init__(self, connection: Any, observer: Any | None = None, *, lease_ms: int = 5000,
                 claim_owner: str = "cordis-sql-driver") -> None:
        if type(lease_ms) is not int or lease_ms < 1:
            raise ValueError("lease_ms")
        if not isinstance(claim_owner, str) or not 1 <= len(claim_owner) <= 63:
            raise ValueError("claim_owner")
        self.connection = connection
        self.observer = observer if observer is not None else connection
        self.lease_ms = lease_ms
        self.claim_owner = claim_owner

    def _finish_read(self) -> None:
        try:
            self.observer.rollback()
        except Exception:
            pass

    def _call_bytes(self, function: str, effect_id: str, envelope: Mapping[str, Any], *, commit: bool = True) -> tuple[bytes, dict[str, Any], bytes]:
        if function not in {"advance", "advance_v2"}:
            raise ValueError("unsupported writer")
        # ``advance``/``advance_v2`` require their own canonical bytes as the
        # request identity, so the wire request uses the SQL codec.  The
        # returned ``raw`` stays the exact bytes the database produced.
        try:
            request = sql_canonical.encode(dict(envelope))
        except sql_canonical.SqlCanonicalError as exc:
            raise ValueError(f"settlement envelope is outside the SQL canonical domain: {exc}") from None
        with self.connection.cursor() as cursor:
            cursor.execute(
                f"SELECT v29_cordis.{function}(%s::uuid, %s::bytea)",
                (str(effect_id), request),
            )
            row = cursor.fetchone()
        if row is None:
            raise RuntimeError(f"{function} returned no row")
        raw = _bytes(row[0])
        try:
            response = sql_canonical.decode(raw)
        except sql_canonical.SqlCanonicalError as exc:
            raise RuntimeError(f"{function} returned non-canonical bytes: {exc}") from None
        if commit:
            self.connection.commit()
        return raw, response, request

    def advance(self, effect_id: str, envelope: Mapping[str, Any], *, commit: bool = True) -> tuple[bytes, dict[str, Any], bytes]:
        """Call the frozen v1 writer exactly as-is."""
        return self._call_bytes("advance", effect_id, envelope, commit=commit)

    def advance_v2(self, effect_id: str, envelope: Mapping[str, Any], *, commit: bool = True) -> tuple[bytes, dict[str, Any], bytes]:
        """Call the additive versioned writer; v=1 delegates to frozen advance."""
        return self._call_bytes("advance_v2", effect_id, envelope, commit=commit)

    def session_refresh_run(self, run_id: str) -> Mapping[str, Any]:
        return self.refresh(run_id)

    def observe(self, run_id: str) -> RunObservation:
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT status, cancel_intent, "
                "       (SELECT count(*) FROM v29_cordis.effects e "
                "         WHERE e.run_id=r.run_id AND e.kind<>'barrier' "
                "          AND e.status IN ('ready','claimed')) AS active, "
                "       interaction "
                "FROM v29_cordis.runs r WHERE r.run_id=%s::uuid",
                (str(run_id),),
            )
            row = cursor.fetchone()
        self._finish_read()
        if row is None:
            return RunObservation(str(run_id), "missing", True, False)
        status = str(row[0])
        active = int(row[2] or 0)
        interaction = row[3] if isinstance(row[3], Mapping) else {}
        return RunObservation(
            run_id=str(run_id), status=status,
            terminal=status in {"terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked"},
            blocked_unknown=status == "blocked_unknown",
            cancel_requested=bool(row[1]), active_effects=active,
            waiting_interaction_id=(interaction or {}).get("interaction_id"),
        )

    def _context(self, run_id: str, current_effect: str) -> dict[str, Any]:
        with self.observer.cursor() as cursor:
            cursor.execute("SELECT input, pending_steer FROM v29_cordis.runs WHERE run_id=%s::uuid", (str(run_id),))
            run_row = cursor.fetchone()
            cursor.execute(
                "SELECT effect_id::text, kind, status, input, outcome "
                "FROM v29_cordis.effects WHERE run_id=%s::uuid AND effect_id<>%s::uuid "
                "AND kind IN ('model_call','tool_call') ORDER BY created_at, effect_id",
                (str(run_id), str(current_effect)),
            )
            history = [
                {"effect_id": r[0], "kind": r[1], "status": r[2], "input": r[3], "outcome": r[4]}
                for r in cursor.fetchall()
            ]
        self._finish_read()
        return {
            "run_input": run_row[0] if run_row else {},
            "pending_steer": run_row[1] if run_row else None,
            "history": history,
        }

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        if not allow_dispatch:
            return None
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT effect_id::text, kind, input FROM v29_cordis.effects "
                "WHERE run_id=%s::uuid AND kind IN ('model_call','tool_call') "
                "AND status='ready' ORDER BY created_at, effect_id LIMIT 1",
                (str(run_id),),
            )
            row = cursor.fetchone()
        self._finish_read()
        if row is None:
            # Crash/recovery path: a claimed effect with an already committed
            # V25 settle receipt is eligible only for projection, never for a
            # second external dispatch.  The exact claim token is authoritative
            # Cordis state (attempt/fence/owner), so it can be re-read rather
            # than reconstructed from anything external.
            with self.observer.cursor() as cursor:
                cursor.execute(
                    "SELECT eff.effect_id::text, eff.kind, eff.input, eff.attempt, eff.fence, eff.claim_owner "
                    "FROM v29_cordis.effects eff "
                    "JOIN v29_exec.external_obligations ob ON ob.effect_id=eff.effect_id "
                    "JOIN v29_exec.settle_receipts sr ON sr.execution_id=ob.external_execution_id "
                    "WHERE eff.run_id=%s::uuid AND eff.kind IN ('model_call','tool_call') "
                    "AND eff.status='claimed' ORDER BY eff.created_at, eff.effect_id LIMIT 1",
                    (str(run_id),),
                )
                recovery = cursor.fetchone()
            self._finish_read()
            if recovery is None:
                return None
            effect_id, kind, effect_input = str(recovery[0]), str(recovery[1]), recovery[2]
            token = {"attempt": int(recovery[3]), "fence": int(recovery[4]), "owner": str(recovery[5])}
            context = self._context(run_id, effect_id)
            context["projection_recovery_only"] = True
            return DriverStep(effect_id=effect_id, token=token, kind=kind,
                              input=effect_input if isinstance(effect_input, Mapping) else {},
                              context=context)
        effect_id, kind, effect_input = str(row[0]), str(row[1]), row[2]
        envelope = {
            "v": 1, "class": "claim", "claim": None,
            "body": {"lease_ms": self.lease_ms},
        }
        _raw, response, _request = self.advance_v2(effect_id, envelope)
        if not isinstance(response.get("claim"), Mapping):
            error = response.get("error")
            detail = error.get("detail") if isinstance(error, Mapping) else None
            if isinstance(error, Mapping) and error.get("code") == "stale_claim" and isinstance(detail, Mapping) and detail.get("reason") == "claim_busy":
                return None
            raise RuntimeError(f"claim did not return a token: {response}")
        return DriverStep(
            effect_id=effect_id, token=dict(response["claim"]), kind=kind,
            input=effect_input if isinstance(effect_input, Mapping) else {},
            context=self._context(run_id, effect_id),
        )

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        if outcome.get("claim") != token:
            raise RuntimeError("settlement token drift")
        version = outcome.get("v")
        if version == 2:
            _raw, response, _request = self.advance_v2(effect_id, outcome)
        elif version == 1:
            _raw, response, _request = self.advance(effect_id, outcome)
        else:
            raise RuntimeError("settlement envelope version is unsupported")
        if response.get("disposition") not in {"committed", "replay"}:
            raise RuntimeError(f"settlement did not commit: {response}")
        return response

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.session_refresh_run(%s::uuid)", (str(run_id),))
            value = cursor.fetchone()[0]
        self.connection.commit()
        return value if isinstance(value, Mapping) else {}


# M2-D uses the frozen SQL functions, but deliberately does not call the old
# step/settle wrappers above: those publish their responses after commit.  The
# primitives below validate the complete response while the writer transaction
# is still open.  No old caller or default RuntimeWorker wiring is changed.
DRIVER_OPERATION = "driver.prepare"
FINISH_OPERATION = "driver.finish"
DRIVER_KINDS = frozenset({"model_call", "tool_call"})
DRIVER_ERROR_CODES = frozenset({
    "invalid_args", "unauthorized", "not_found_or_denied", "request_conflict",
    "effect_id_conflict", "receipt_conflict", "stale_generation", "registration_stale",
    "already_terminal", "owner_closing", "install_not_ready", "interaction_mismatch",
    "provider_unavailable", "scope_closed", "dependency_unresolved", "provide_conflict",
    "install_identity_conflict", "budget_exceeded", "invalid_outcome", "stale_claim",
    "cleanup_cycle", "retry_with_closure", "blocked_unknown", "spawn_key_conflict",
})
SETTLEMENT_RESPONSE_REASONS = frozenset({"start_failed", "owner_closing", "replay_right_missing"})
PROVEN_COMMIT_ABORT_SQLSTATES = frozenset({"0A000", "40001", "40P01", "42501"})
CLAIM_LOCK_SQL = "SELECT pg_advisory_xact_lock(24, 1)"
WRITER_TRANSACTION_ISOLATION_SQL = "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
WRITER_TRANSACTION_ISOLATION_PROBE_SQL = "SHOW transaction_isolation"
OBSERVER_TRANSACTION_BEGIN_SQL = "START TRANSACTION READ ONLY"
READ_ONLY_TRANSACTION_SQL = "START TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"
READ_ONLY_PROBE_SQL = "SELECT current_setting('transaction_read_only')"
DRIVER_AUTHORITY_PROBE_SQL = """
SELECT method, signature::text, has_schema_privilege(session_user,'v29_cordis','USAGE'),
       has_function_privilege(session_user,signature,'EXECUTE'),
       owner.rolname, p.prosecdef
FROM (VALUES
 ('advance','v29_cordis.advance(uuid,bytea)'::regprocedure),
 ('advance_v2','v29_cordis.advance_v2(uuid,bytea)'::regprocedure)
) AS methods(method, signature)
JOIN pg_proc p ON p.oid=signature
JOIN pg_roles owner ON owner.oid=p.proowner
ORDER BY method
"""
DRIVER_DATABASE_PROBE_SQL = """
SELECT datname::text, oid::bigint, pg_postmaster_start_time(), pg_is_in_recovery()
FROM pg_database WHERE datname=current_database()
"""
OBSERVER_AUTHORITY_PROBE_SQL = """
SELECT schema_name, table_name, has_table_privilege(session_user,schema_name||'.'||table_name,'SELECT')
FROM (VALUES ('v29_cordis','session_bindings'),('v29_cordis','runs'),('v29_cordis','effects'),
             ('v29_exec','external_obligations'),('v29_exec','settle_receipts')) AS tables(schema_name, table_name)
ORDER BY schema_name, table_name
"""
DRIVER_WRITER_SELECT_PROBE_SQL = """
SELECT table_name, has_table_privilege(session_user,table_name,'SELECT')
FROM (VALUES ('v29_cordis.session_bindings'),('v29_cordis.runs'),('v29_cordis.effects'),
             ('v29_exec.external_obligations'),('v29_exec.settle_receipts')) AS tables(table_name)
ORDER BY table_name
"""
OBSERVER_DISALLOWED_PRIVILEGES = (
    "function v29_cordis.advance(uuid,bytea) EXECUTE",
    "function v29_cordis.advance_v2(uuid,bytea) EXECUTE",
    "function v29_cordis.barrier_stage(uuid,text) EXECUTE",
    "function v29_cordis.session_cancel(bytea) EXECUTE",
    "function v29_cordis.session_poll(bytea) EXECUTE",
    "function v29_cordis.session_refresh_run(uuid) EXECUTE",
    "function v29_cordis.session_respond(bytea) EXECUTE",
    "function v29_cordis.session_start(bytea) EXECUTE",
    "function v29_cordis.session_steer(bytea) EXECUTE",
    "function v29_cordis.session_wait(bytea) EXECUTE",
    "function any v29_cordis/v29_exec EXECUTE",
    "schema v29_cordis CREATE",
    "schema v29_exec CREATE",
    "table v29_cordis.effects write",
    "table v29_cordis.runs write",
    "table v29_cordis.session_bindings write",
    "table v29_exec.external_obligations write",
    "table v29_exec.settle_receipts write",
)
OBSERVER_WRITE_AUTHORITY_PROBE_SQL = """
SELECT object_name, disallowed FROM (VALUES
 ('function v29_cordis.advance(uuid,bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.advance(uuid,bytea)','EXECUTE')),
 ('function v29_cordis.advance_v2(uuid,bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.advance_v2(uuid,bytea)','EXECUTE')),
 ('function v29_cordis.barrier_stage(uuid,text) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.barrier_stage(uuid,text)','EXECUTE')),
 ('function v29_cordis.session_cancel(bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.session_cancel(bytea)','EXECUTE')),
 ('function v29_cordis.session_poll(bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.session_poll(bytea)','EXECUTE')),
 ('function v29_cordis.session_refresh_run(uuid) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.session_refresh_run(uuid)','EXECUTE')),
 ('function v29_cordis.session_respond(bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.session_respond(bytea)','EXECUTE')),
 ('function v29_cordis.session_start(bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.session_start(bytea)','EXECUTE')),
 ('function v29_cordis.session_steer(bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.session_steer(bytea)','EXECUTE')),
 ('function v29_cordis.session_wait(bytea) EXECUTE',
  has_function_privilege(session_user,'v29_cordis.session_wait(bytea)','EXECUTE')),
 ('function any v29_cordis/v29_exec EXECUTE',
  EXISTS(SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
         WHERE n.nspname IN ('v29_cordis','v29_exec')
           AND has_function_privilege(session_user,p.oid,'EXECUTE'))),
 ('schema v29_cordis CREATE', has_schema_privilege(session_user,'v29_cordis','CREATE')),
 ('schema v29_exec CREATE', has_schema_privilege(session_user,'v29_exec','CREATE')),
 ('table v29_cordis.effects write',
  has_table_privilege(session_user,'v29_cordis.effects','INSERT')
  OR has_table_privilege(session_user,'v29_cordis.effects','UPDATE')
  OR has_table_privilege(session_user,'v29_cordis.effects','DELETE')
  OR has_table_privilege(session_user,'v29_cordis.effects','TRUNCATE')
  OR has_table_privilege(session_user,'v29_cordis.effects','REFERENCES')
  OR has_table_privilege(session_user,'v29_cordis.effects','TRIGGER')),
 ('table v29_cordis.runs write',
  has_table_privilege(session_user,'v29_cordis.runs','INSERT')
  OR has_table_privilege(session_user,'v29_cordis.runs','UPDATE')
  OR has_table_privilege(session_user,'v29_cordis.runs','DELETE')
  OR has_table_privilege(session_user,'v29_cordis.runs','TRUNCATE')
  OR has_table_privilege(session_user,'v29_cordis.runs','REFERENCES')
  OR has_table_privilege(session_user,'v29_cordis.runs','TRIGGER')),
 ('table v29_cordis.session_bindings write',
  has_table_privilege(session_user,'v29_cordis.session_bindings','INSERT')
  OR has_table_privilege(session_user,'v29_cordis.session_bindings','UPDATE')
  OR has_table_privilege(session_user,'v29_cordis.session_bindings','DELETE')
  OR has_table_privilege(session_user,'v29_cordis.session_bindings','TRUNCATE')
  OR has_table_privilege(session_user,'v29_cordis.session_bindings','REFERENCES')
  OR has_table_privilege(session_user,'v29_cordis.session_bindings','TRIGGER')),
 ('table v29_exec.external_obligations write',
  has_table_privilege(session_user,'v29_exec.external_obligations','INSERT')
  OR has_table_privilege(session_user,'v29_exec.external_obligations','UPDATE')
  OR has_table_privilege(session_user,'v29_exec.external_obligations','DELETE')
  OR has_table_privilege(session_user,'v29_exec.external_obligations','TRUNCATE')
  OR has_table_privilege(session_user,'v29_exec.external_obligations','REFERENCES')
  OR has_table_privilege(session_user,'v29_exec.external_obligations','TRIGGER')),
 ('table v29_exec.settle_receipts write',
  has_table_privilege(session_user,'v29_exec.settle_receipts','INSERT')
  OR has_table_privilege(session_user,'v29_exec.settle_receipts','UPDATE')
  OR has_table_privilege(session_user,'v29_exec.settle_receipts','DELETE')
  OR has_table_privilege(session_user,'v29_exec.settle_receipts','TRUNCATE')
  OR has_table_privilege(session_user,'v29_exec.settle_receipts','REFERENCES')
  OR has_table_privilege(session_user,'v29_exec.settle_receipts','TRIGGER'))
) AS probes(object_name, disallowed)
ORDER BY object_name
"""
DRIVER_TABLES = (
    "v29_cordis.session_bindings", "v29_cordis.runs", "v29_cordis.effects",
    "v29_exec.external_obligations", "v29_exec.settle_receipts",
)

# Both reads are bound to the authenticated writer's current Session binding.
# A ready row is never selected for a foreign, cancelled or terminal run.
DRIVER_OBLIGATION_CONFLICT_SQL = """
SELECT e.effect_id::text, ob.obligation_id::text, ob.run_id::text, ob.effect_id::text
FROM v29_cordis.session_bindings b
JOIN v29_cordis.runs r ON r.run_id=b.current_run_id
JOIN v29_cordis.effects e ON e.run_id=r.run_id
JOIN v29_exec.external_obligations ob ON ob.effect_id=e.effect_id
WHERE b.principal=%s AND b.current_run_id=%s::uuid
  AND e.kind IN ('model_call','tool_call')
  AND (ob.run_id IS DISTINCT FROM e.run_id OR ob.effect_id IS DISTINCT FROM e.effect_id
   OR ob.episode_id IS DISTINCT FROM e.episode_id OR ob.fiber_id IS DISTINCT FROM e.fiber_id)
ORDER BY e.created_at, e.effect_id, ob.obligation_id LIMIT 1
"""
DRIVER_READY_SQL = """
SELECT e.effect_id::text, e.kind, e.input, r.input, r.pending_steer
FROM v29_cordis.session_bindings b
JOIN v29_cordis.runs r ON r.run_id=b.current_run_id
JOIN v29_cordis.effects e ON e.run_id=r.run_id
WHERE b.principal=%s AND b.current_run_id=%s::uuid
  AND r.status='running' AND r.cancel_intent IS NULL
  AND e.kind IN ('model_call','tool_call') AND e.status='ready'
  AND NOT EXISTS (
    SELECT 1 FROM v29_exec.external_obligations ob
    WHERE ob.effect_id=e.effect_id
  )
ORDER BY e.created_at, e.effect_id LIMIT 2
"""
DRIVER_RECOVERY_SQL = """
SELECT e.effect_id::text, e.kind, e.attempt, e.fence, e.claim_owner,
       count(DISTINCT ob.obligation_id), count(DISTINCT sr.settle_receipt_id),
       min(ob.external_execution_id), e.episode_id::text, e.fiber_id::text,
       min(ob.run_id::text), min(ob.effect_id::text), min(ob.episode_id::text), min(ob.fiber_id::text)
FROM v29_cordis.session_bindings b
JOIN v29_cordis.runs r ON r.run_id=b.current_run_id
JOIN v29_cordis.effects e ON e.run_id=r.run_id
LEFT JOIN v29_exec.external_obligations ob ON ob.effect_id=e.effect_id
LEFT JOIN v29_exec.settle_receipts sr ON sr.execution_id=ob.external_execution_id
WHERE b.principal=%s AND b.current_run_id=%s::uuid
  AND e.kind IN ('model_call','tool_call') AND e.status='claimed'
GROUP BY e.effect_id, e.kind, e.attempt, e.fence, e.claim_owner, e.episode_id, e.fiber_id, e.created_at
ORDER BY e.created_at, e.effect_id LIMIT 2
"""
DRIVER_HISTORY_SQL = """
SELECT effect_id::text, kind, status, input, outcome
FROM v29_cordis.effects
WHERE run_id=%s::uuid AND effect_id<>%s::uuid
  AND kind IN ('model_call','tool_call')
ORDER BY created_at, effect_id LIMIT 65
"""
DRIVER_TARGET_SQL = """
SELECT e.effect_id::text, e.kind, e.input
FROM v29_cordis.session_bindings b
JOIN v29_cordis.runs r ON r.run_id=b.current_run_id
JOIN v29_cordis.effects e ON e.run_id=r.run_id
WHERE b.principal=%s AND b.current_run_id=%s::uuid
  AND r.status='running' AND r.cancel_intent IS NULL
  AND e.effect_id=%s::uuid AND e.kind=%s AND e.status='ready'
  AND NOT EXISTS (
    SELECT 1 FROM v29_exec.external_obligations ob
    WHERE ob.effect_id=e.effect_id
  )
"""
DRIVER_FINISH_OBLIGATION_CONFLICT_SQL = """
SELECT ob.run_id::text, ob.effect_id::text, ob.episode_id::text, ob.fiber_id::text
FROM v29_exec.external_obligations ob
JOIN v29_cordis.effects e ON e.effect_id=ob.effect_id
WHERE ob.effect_id=%s::uuid
  AND (ob.run_id IS DISTINCT FROM e.run_id OR ob.effect_id IS DISTINCT FROM e.effect_id
   OR ob.episode_id IS DISTINCT FROM e.episode_id OR ob.fiber_id IS DISTINCT FROM e.fiber_id)
LIMIT 1
"""
DRIVER_FINISH_TARGET_SQL = """
SELECT e.effect_id::text, e.kind
FROM v29_cordis.session_bindings b
JOIN v29_cordis.runs r ON r.run_id=b.current_run_id
JOIN v29_cordis.effects e ON e.run_id=r.run_id
WHERE b.principal=%s AND b.current_run_id=%s::uuid
  AND r.status='running' AND r.cancel_intent IS NULL
  AND e.effect_id=%s::uuid AND e.kind=%s AND e.status='claimed'
  AND e.attempt=%s AND e.fence=%s AND e.claim_owner=%s
  AND NOT EXISTS (
    SELECT 1 FROM v29_exec.external_obligations ob
    WHERE ob.effect_id=e.effect_id
  )
"""
ADVANCE_V2_SQL = "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)"
# Transaction-local reread used by finish before any commit.  Every query is
# read through the writer connection while the advisory lock is still held, so
# the rows are the exact persisted state of this transaction.
DRIVER_FINISH_EFFECT_SQL = """
SELECT e.effect_id::text, e.run_id::text, e.fiber_id::text, e.episode_id::text,
       e.kind, e.status, e.input, e.input_digest, e.outcome, e.outcome_digest,
       e.attempt, e.fence, e.claim_owner, e.lease_until IS NULL,
       e.settled_at IS NOT NULL, e.request_actor,
       r.status, r.state, r.remaining_steps, r.result, r.ended_at IS NOT NULL,
       r.owner_fiber_id::text, r.owner_episode_id::text
FROM v29_cordis.effects e
JOIN v29_cordis.runs r ON r.run_id=e.run_id
WHERE e.effect_id=%s::uuid
"""
DRIVER_FINISH_SUCCESSORS_SQL = """
SELECT effect_id::text, ordinal, kind, status, input, input_digest,
       run_id::text, fiber_id::text, episode_id::text, request_actor
FROM v29_cordis.effects
WHERE parent_effect_id=%s::uuid
ORDER BY ordinal, effect_id
"""
DRIVER_FINISH_PINS_SQL = """
SELECT p.pin_id::text, p.key, p.consumer_run_id::text, p.contribution_id::text,
       p.provider_fiber_id::text, p.provider_episode_id::text, p.provider_epoch,
       p.contract_digest, p.frozen_descriptor, p.released_at IS NULL,
       c.contract_version, c.released_at IS NULL, provider_ep.epoch,
       owner_ep.committed_view, c.fiber_id::text, c.episode_id::text, c.descriptor
FROM v29_cordis.pins p
JOIN v29_cordis.runs r ON r.run_id=p.consumer_run_id
JOIN v29_cordis.episodes owner_ep ON owner_ep.episode_id=r.owner_episode_id
JOIN v29_cordis.contributions c ON c.contribution_id=p.contribution_id
JOIN v29_cordis.episodes provider_ep ON provider_ep.episode_id=c.episode_id
WHERE p.consumer_run_id=%s::uuid
ORDER BY p.key, p.pin_id
"""


def _driver_error(code: str, operation: str = DRIVER_OPERATION, **kwargs: Any) -> PortError:
    return PortError(code, operation, **kwargs)


def _parse_reply(raw: Any, *, operation: str) -> dict[str, Any]:
    if type(raw) is bytes:
        value = raw
    elif isinstance(raw, memoryview):
        value = raw.tobytes()
    else:
        raise _driver_error("invalid_reply", operation)
    if not 0 < len(value) <= MAX_WIRE_BYTES:
        raise _driver_error("invalid_reply", operation)
    try:
        # The frozen writer returns its own canonical bytes; verifying them
        # requires the SQL codec, not the public envelope encoder.
        reply = sql_canonical.decode(value)
        require_object(reply, operation=operation, error_code="invalid_reply")
        return reply
    except PortError:
        raise
    except Exception:
        raise _driver_error("invalid_reply", operation) from None


def _validate_error_union(reply: Mapping[str, Any], *, operation: str) -> str | None:
    if set(reply) != {"v", "error"}:
        return None
    error = reply["error"]
    if (type(reply["v"]) is not int or reply["v"] != 1
            or type(error) is not dict or set(error) != {"code", "detail"}
            or type(error["code"]) is not str or error["code"] not in DRIVER_ERROR_CODES
            or type(error["detail"]) is not dict):
        raise _driver_error("invalid_reply", operation)
    detail = error["detail"]
    if detail and (set(detail) != {"reason"} or type(detail["reason"]) is not str
                   or not 1 <= len(detail["reason"]) <= 128):
        raise _driver_error("invalid_reply", operation)
    return error["code"]


def _validate_reply_base(reply: Mapping[str, Any], *, operation: str) -> None:
    if (type(reply.get("v")) is not int or reply["v"] != 1
            or type(reply.get("disposition")) is not str
            or type(reply.get("emitted")) is not list
            or type(reply.get("revision")) is not int or reply["revision"] != 0):
        raise _driver_error("invalid_reply", operation)
    require_uuid_text(reply.get("effect_id"), operation=operation, error_code="invalid_reply")
    for emitted in reply["emitted"]:
        require_uuid_text(emitted, operation=operation, error_code="invalid_reply")
    if len(reply["emitted"]) != len(set(reply["emitted"])):
        raise _driver_error("invalid_reply", operation)


def _validate_claim_reply(reply: Mapping[str, Any], *, operation: str) -> None:
    """Closed precommit union for a claim call: error, deferred, or claimed."""
    _validate_reply_base(reply, operation=operation)
    base = {"v", "disposition", "effect_id", "emitted", "revision", "claim"}
    disposition = reply["disposition"]
    if disposition == "deferred":
        if set(reply) != base or reply["claim"] is not None or reply["emitted"]:
            raise _driver_error("invalid_reply", operation)
        return
    if disposition != "claimed":
        raise _driver_error("invalid_reply", operation)
    if not set(reply) <= base | {"input", "execution"} or not base | {"input"} <= set(reply):
        raise _driver_error("invalid_reply", operation)
    claim = reply["claim"]
    if (type(claim) is not dict or set(claim) != {"attempt", "fence", "owner"}
            or type(claim["attempt"]) is not int or type(claim["fence"]) is not int
            or not 1 <= claim["attempt"] <= 9223372036854775807
            or not 1 <= claim["fence"] <= 9223372036854775807
            or type(claim["owner"]) is not str or not 1 <= len(claim["owner"]) <= 63
            or type(reply["input"]) is not dict or reply["emitted"]):
        raise _driver_error("invalid_reply", operation)
    if "execution" in reply:
        execution = reply["execution"]
        digest = execution.get("descriptor_digest") if type(execution) is dict else None
        if (type(execution) is not dict or set(execution) != {"descriptor", "descriptor_digest"}
                or type(execution["descriptor"]) is not dict
                or type(digest) is not str or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)):
            raise _driver_error("invalid_reply", operation)


def _validate_settlement_reply(reply: Mapping[str, Any], *, operation: str, settlement_class: str) -> None:
    """Closed precommit union for one expected settlement class.

    Frozen validate_and_apply_delta hard-codes revision zero; replay of a
    model/tool settlement has empty emitted and no auxiliary keys.  Unknown
    run settlement is exactly unknown_delta(), whose successor array is empty,
    so a committed unknown reply cannot carry emitted successor IDs.
    """
    if settlement_class not in {"success", "failure", "unknown"}:
        raise _driver_error("invalid_request", operation)
    _validate_reply_base(reply, operation=operation)
    base = {"v", "disposition", "effect_id", "emitted", "revision", "claim"}
    if (reply["disposition"] not in {"committed", "replay"}
            or not set(reply) <= base | {"reason", "ready_effects"}
            or not base <= set(reply) or reply["claim"] is not None):
        raise _driver_error("invalid_reply", operation)
    if ("reason" in reply and (type(reply["reason"]) is not str
                               or reply["reason"] not in SETTLEMENT_RESPONSE_REASONS)):
        raise _driver_error("invalid_reply", operation)
    if reply["disposition"] == "replay":
        if reply["emitted"] or "reason" in reply or "ready_effects" in reply:
            raise _driver_error("invalid_reply", operation)
    elif settlement_class == "unknown" and reply["emitted"]:
        raise _driver_error("invalid_reply", operation)
    if "ready_effects" in reply:
        # Driver settlement targets only model/tool effects.  The optional
        # listener replay auxiliary shape is therefore outside this operation's
        # closed union and must not be silently accepted as authority evidence.
        raise _driver_error("invalid_reply", operation)


def _validate_operation_reply(reply: Mapping[str, Any], *, operation: str,
                              settlement_class: str | None = None) -> dict[str, Any]:
    error_code = _validate_error_union(reply, operation=operation)
    if error_code is not None:
        return {"error": {"code": error_code}}
    if operation == DRIVER_OPERATION:
        _validate_claim_reply(reply, operation=operation)
    elif operation == FINISH_OPERATION:
        if settlement_class is None:
            raise _driver_error("invalid_request", operation)
        _validate_settlement_reply(reply, operation=operation, settlement_class=settlement_class)
    else:
        raise _driver_error("invalid_reply", operation)
    return dict(reply)


def _uuid_shape(value: Any) -> bool:
    try:
        require_uuid_text(value, operation=DRIVER_OPERATION, error_code="invalid_reply")
        return True
    except PortError:
        return False


def _canonical_equal(left: Any, right: Any, *, operation: str) -> bool:
    try:
        return canonical_json_bytes(left) == canonical_json_bytes(right)
    except Exception:
        raise _driver_error("invalid_reply", operation) from None


@dataclass(frozen=True)
class PreparedDriverHandle:
    """Opaque one-use capability; object identity alone is the public capability."""
    _bridge: Any
    _owner_thread: int


@dataclass(frozen=True)
class _HandleRecord:
    handle_ref: Any
    run_id: str
    effect_id: str
    kind: str
    attempt: int
    fence: int
    owner: str
    legacy_lane: bool
    step: DriverStep


@dataclass(frozen=True)
class ProjectionRecovery:
    """Internal reference for GC-08, intentionally without input or context."""
    run_id: str
    effect_id: str
    kind: str
    token: Mapping[str, Any]


def _probe_rows(connection: Any, statements: tuple[str, ...], *, operation: str) -> list[list[Any]]:
    """Execute constructor probes; caller owns paired transaction finalization."""
    try:
        rows = []
        with connection.cursor() as cursor:
            for sql in statements:
                cursor.execute(sql)
                rows.append([] if getattr(cursor, "description", None) is None else cursor.fetchall())
        return rows
    except BaseException as exc:
        code = "authority_unavailable" if sqlstate_of(exc) in {
            "42501", "28000", "3D000", "42P01", "42883", "0A000",
        } else "db_failure"
        raise _driver_error(code, operation, connection_usable=False, terminal=True) from None


def _end_constructor_probes(connection: Any, observer: Any, *, operation: str) -> None:
    """Attempt finalization of both probe transactions independently."""
    failed = False
    for conn in (connection, observer):
        retire = False
        try:
            conn.rollback()
        except BaseException:
            failed = True
            retire = True
        else:
            if transaction_status(conn) != 0 or not connection_is_open(conn):
                failed = True
                retire = True
        if retire:
            try:
                conn.close()
            except BaseException:
                pass
    if failed:
        raise _driver_error("db_failure", operation, connection_usable=False, terminal=True) from None


def _verify_driver_identity(connection: Any, observer: Any, *, operation: str) -> str:
    """Prove dedicated writer, read-only observer, writer ACLs, and same database."""
    if connection is observer:
        raise _driver_error("authority_unavailable", operation, connection_usable=False, terminal=True)
    for conn in (connection, observer):
        ensure_idle_connection(conn, operation=operation)
    try:
        writer_rows = _probe_rows(connection, (
            WRITER_IDENTITY_PROBE_SQL,
            WRITER_MEMBERSHIP_PROBE_SQL,
            DRIVER_AUTHORITY_PROBE_SQL,
            DRIVER_WRITER_SELECT_PROBE_SQL,
            DRIVER_DATABASE_PROBE_SQL,
        ), operation=operation)
        observer_rows = _probe_rows(observer, (
            OBSERVER_TRANSACTION_BEGIN_SQL,
            READ_ONLY_PROBE_SQL,
            WRITER_IDENTITY_PROBE_SQL,
            WRITER_MEMBERSHIP_PROBE_SQL,
            OBSERVER_AUTHORITY_PROBE_SQL,
            OBSERVER_WRITE_AUTHORITY_PROBE_SQL,
            DRIVER_DATABASE_PROBE_SQL,
        ), operation=operation)
    finally:
        # Probe failure on either connection must not strand the other owned
        # constructor transaction.  Cleanup failure itself is terminal and is
        # attempted independently on both sessions.
        _end_constructor_probes(connection, observer, operation=operation)
    try:
        writer_identity, writer_membership, writer_authority, writer_selects, writer_database = writer_rows
        begin_rows, readonly_rows, observer_identity, observer_membership, observer_authority, observer_writes, observer_database = observer_rows
        if begin_rows != [] or readonly_rows != [("on",)]:
            raise ValueError
        if len(writer_identity) != 1 or len(observer_identity) != 1:
            raise ValueError
        writer = writer_identity[0]
        reader = observer_identity[0]
        expected_flags = (True, True, False, False, False, False, False)
        if (not isinstance(writer, (tuple, list)) or not isinstance(reader, (tuple, list))
                or len(writer) != 10 or len(reader) != 10
                or type(writer[0]) is not str or type(writer[1]) is not str or type(writer[2]) is not str
                or type(reader[0]) is not str or type(reader[1]) is not str or type(reader[2]) is not str
                or any(type(flag) is not bool for flag in writer[3:10])
                or any(type(flag) is not bool for flag in reader[3:10])
                or writer[0] != writer[1] or writer[2] != "UTF8" or tuple(writer[3:10]) != expected_flags
                or reader[0] != reader[1] or reader[2] != "UTF8" or tuple(reader[3:10]) != expected_flags
                or writer[0] == reader[0]):
            raise ValueError
        if writer_membership != [("v29_runtime",)] or observer_membership != [("v29_readonly",)]:
            raise ValueError
        if len(writer_authority) != 2:
            raise ValueError
        for row in writer_authority:
            if not isinstance(row, (tuple, list)) or len(row) != 6:
                raise ValueError
            method, signature, usage, execute, owner, definer = row
            if (type(method) is not str or type(signature) is not str
                    or method not in {"advance", "advance_v2"} or signature.replace(" ", "") != f"v29_cordis.{method}(uuid,bytea)"
                    or usage is not True or execute is not True or owner != "v29_cordis_executor" or definer is not True):
                raise ValueError
        expected_tables = set(DRIVER_TABLES)
        if len(writer_selects) != len(DRIVER_TABLES) or {row[0] for row in writer_selects} != expected_tables:
            raise ValueError
        if any(len(row) != 2 or row[1] is not True for row in writer_selects):
            raise ValueError
        expected_observer_tables = {("v29_cordis", "session_bindings"), ("v29_cordis", "runs"),
                                    ("v29_cordis", "effects"), ("v29_exec", "external_obligations"),
                                    ("v29_exec", "settle_receipts")}
        if len(observer_authority) != len(DRIVER_TABLES) or {(row[0], row[1]) for row in observer_authority} != expected_observer_tables:
            raise ValueError
        if any(len(row) != 3 or row[2] is not True for row in observer_authority):
            raise ValueError
        if (len(observer_writes) != len(OBSERVER_DISALLOWED_PRIVILEGES)
                or {row[0] for row in observer_writes} != set(OBSERVER_DISALLOWED_PRIVILEGES)
                or any(len(row) != 2 or row[1] is not False for row in observer_writes)):
            raise ValueError
        if len(writer_database) != 1 or len(observer_database) != 1:
            raise ValueError
        writer_db = writer_database[0]
        reader_db = observer_database[0]
        if (not isinstance(writer_db, (tuple, list)) or not isinstance(reader_db, (tuple, list))
                or len(writer_db) != 4 or len(reader_db) != 4
                or type(writer_db[0]) is not str or type(writer_db[1]) is not int
                or writer_db[0] != reader_db[0] or writer_db[1] != reader_db[1]
                or writer_db[2] != reader_db[2]
                or writer_db[3] is not False or reader_db[3] is not False):
            raise ValueError
    except (TypeError, ValueError, IndexError):
        raise _driver_error("authority_unavailable", operation, connection_usable=False, terminal=True) from None
    return str(writer[0])


def _check_payload(value: Any, *, operation: str, error_code: str = "invalid_request") -> None:
    """Validate a settlement payload before any SQL statement is prepared.

    The payload crosses into the frozen SQL writer, so its exact wire form is
    the SQL canonical domain.  Encoding it here rejects values that ``jsonb``
    cannot admit (notably U+0000) before a transaction exists, while the public
    ``validate_json_value`` check keeps the adapter's JSON-shape contract.
    """
    try:
        validate_json_value(value)
    except BaseException:
        raise _driver_error(error_code, operation) from None
    require_object(value, operation=operation, error_code=error_code)
    try:
        require_sql_body_limits(value, operation=operation)
        encoded = sql_canonical.encode(value)
        if len(encoded) > MAX_WIRE_BYTES:
            raise PortError(error_code, operation)
    except PortError:
        raise _driver_error(error_code, operation) from None
    except BaseException:
        raise _driver_error(error_code, operation) from None


def _check_driver_context_payload(value: Any) -> None:
    """Validate assembled dispatch context without the Command-body key ceiling.

    The context is provider-facing structured data, not a SQL command body.  It
    therefore retains JSON validity, aggregate-depth and aggregate-byte bounds,
    while the explicit history-row bound is enforced by ``_context`` and the
    Command-specific cumulative object-key ceiling is not applied.  The context
    is read from SQL ``jsonb`` and carried as SQL-domain text, so control
    characters are legal here and only values that cannot be re-admitted
    (U+0000) fail.
    """
    error_code = "invalid_reply"
    try:
        validate_json_value(value)
    except BaseException:
        raise _driver_error(error_code) from None
    require_object(value, operation=DRIVER_OPERATION, error_code=error_code)
    try:
        if json_depth(value) > SQL_BODY_MAX_DEPTH:
            raise PortError(error_code, DRIVER_OPERATION)
        if len(sql_canonical.encode(value)) > MAX_WIRE_BYTES:
            raise PortError(error_code, DRIVER_OPERATION)
    except PortError:
        raise _driver_error(error_code) from None
    except BaseException:
        raise _driver_error(error_code) from None


def _finish_invalid() -> None:
    raise _driver_error("invalid_reply", FINISH_OPERATION)


def _finish_require(condition: bool) -> None:
    if not condition:
        _finish_invalid()


def _finish_digest(value: Any) -> str:
    """Digest exactly as the frozen SQL writer stores it (SQL canonical domain).

    Every use compares against a SQL-computed column: ``effects.input_digest``,
    ``effects.outcome_digest`` (``sha256(canonical_json(p_outcome -
    'receipt_key'))``), ``contract_digest``/``handler_digest`` and successor
    ``input_digest``.  A control-bearing preimage only matches in the SQL
    domain.
    """
    try:
        return sql_canonical.digest(value)
    except Exception:
        _finish_invalid()
    raise AssertionError("unreachable")


def _finish_hex64(value: Any) -> str:
    if (type(value) is not str or len(value) != 64
            or any(char not in "0123456789abcdef" for char in value)):
        _finish_invalid()
    return value


def _finish_uuid(value: Any) -> str:
    return require_uuid_text(value, operation=FINISH_OPERATION, error_code="invalid_reply")


def _finish_contract(value: Any) -> None:
    if type(value) is not dict or set(value) != {"contract_version", "handler_digest"}:
        _finish_invalid()
    if type(value["contract_version"]) is not str or not 1 <= len(value["contract_version"]) <= 128:
        _finish_invalid()
    _finish_hex64(value["handler_digest"])


def _finish_input_ref(value: Any) -> tuple[str, str]:
    if type(value) is not dict:
        _finish_invalid()
    pin_id = _finish_uuid(value.get("pin_id"))
    key = value.get("key")
    if type(key) is not str or not 1 <= len(key) <= 128:
        _finish_invalid()
    _finish_contract(value.get("contract"))
    return pin_id, key


def _finish_successor_input(kind: str, value: Any, run_id: str) -> None:
    pin_id, _key = _finish_input_ref(value)
    _finish_uuid(pin_id)
    if value.get("v") != 1 or value.get("run_id") != run_id:
        _finish_invalid()
    if kind == "model_call":
        if set(value) != {"v", "run_id", "pin_id", "key", "digests", "contract"}:
            _finish_invalid()
        digests = value["digests"]
        if type(digests) is not dict or set(digests) != {"policy", "schema", "toolset"}:
            _finish_invalid()
        for digest in digests.values():
            _finish_hex64(digest)
        return
    if kind == "tool_call":
        if (set(value) != {"v", "run_id", "pin_id", "key", "descriptor_digest", "call_id", "args", "contract"}
                or type(value["args"]) is not dict
                or type(value["call_id"]) is not str or not 1 <= len(value["call_id"]) <= 512):
            _finish_invalid()
        _finish_hex64(value["descriptor_digest"])
        return
    _finish_invalid()


def _finish_successor_id(actor: str, parent: str, ordinal: int, kind: str) -> str:
    principal = str(uuid.UUID(hashlib.md5(actor.encode("utf-8")).hexdigest()))
    request_key = f"cordis/reconcile/{parent}/{ordinal}"
    digest = hashlib.sha256(f"{principal}:{kind}:{request_key}".encode("utf-8")).hexdigest()[:32]
    return str(uuid.UUID(digest))


def _finish_validate_pin_rows(rows: Any, run_id: str) -> dict[str, tuple[Any, ...]]:
    if type(rows) is not list:
        _finish_invalid()
    pins: dict[str, tuple[Any, ...]] = {}
    for row in rows:
        if not isinstance(row, (tuple, list)) or len(row) != 17:
            _finish_invalid()
        pin_id = _finish_uuid(row[0])
        if pin_id in pins:
            _finish_invalid()
        for index in (2, 3, 4, 5, 14, 15):
            _finish_uuid(row[index])
        if type(row[1]) is not str or not 1 <= len(row[1]) <= 128:
            _finish_invalid()
        if type(row[6]) is not int or type(row[12]) is not int or row[6] != row[12]:
            _finish_invalid()
        _finish_hex64(row[7])
        if type(row[8]) is not dict or type(row[16]) is not dict or row[8] != row[16]:
            _finish_invalid()
        if type(row[9]) is not bool or type(row[11]) is not bool:
            _finish_invalid()
        if type(row[10]) is not str or not 1 <= len(row[10]) <= 128:
            _finish_invalid()
        if type(row[13]) is not dict:
            _finish_invalid()
        _finish_require(row[2] == run_id)
        _finish_require(row[4] == row[14] and row[5] == row[15])
        _finish_require(row[7] == _finish_digest(row[10]))
        _finish_require(row[11] is True)
        view = row[13].get(row[1])
        if type(view) is not dict or set(view) != {
            "contribution_id", "provider_fiber_id", "provider_episode_id",
            "provider_epoch", "descriptor_digest", "contract_version",
        }:
            _finish_invalid()
        _finish_require(view["contribution_id"] == row[3])
        _finish_require(view["provider_fiber_id"] == row[4])
        _finish_require(view["provider_episode_id"] == row[5])
        _finish_require(view["provider_epoch"] == row[6])
        _finish_hex64(view["descriptor_digest"])
        _finish_require(view["contract_version"] == row[10])
        pins[pin_id] = tuple(row)
    return pins


def _finish_validate_pin_ref(value: Mapping[str, Any], pins: Mapping[str, tuple[Any, ...]], *, active: bool) -> None:
    pin_id, key = _finish_input_ref(value)
    row = pins.get(pin_id)
    if row is None:
        _finish_invalid()
    _finish_require(row[1] == key)
    if active:
        _finish_require(row[9] is True)
    view = row[13][key]
    contract = value["contract"]
    _finish_require(contract["contract_version"] == view["contract_version"])
    if "descriptor_digest" in value:
        _finish_require(value["descriptor_digest"] == view["descriptor_digest"])


class SqlCordisDriverPort:
    """M2-D prepare/finish bridge over real Cordis claim and settle primitives.

    ``prepare`` is partial and never sends.  ``finish`` is available only after
    explicit legacy/no-V25 opt-in by the trusted composition root.  The bridge
    cannot itself prove run-level owner isolation; the opt-in remains the trusted
    deployment assertion required by the plan.  Lane authority is immutable here
    and copied into each private handle record.  This class deliberately has no
    refresh, observe or step method and is not the RuntimeWorker's default DriverPort.
    """

    def __init__(self, connection: Any, observer: Any, *, lease_ms: int = 5000,
                 legacy_finish: bool = False) -> None:
        require_int_range(lease_ms, 1, 300000, operation=DRIVER_OPERATION)
        if type(legacy_finish) is not bool:
            raise _driver_error("invalid_request")
        self.connection = connection
        self.observer = observer
        self.lease_ms = lease_ms
        self._legacy_finish = legacy_finish
        self.session_user = _verify_driver_identity(connection, observer, operation=DRIVER_OPERATION)
        self._owner_thread = threading.current_thread()
        self._lock = threading.RLock()
        self._handles: dict[int, _HandleRecord] = {}
        self._quarantined: set[str] = set()
        self._discarded = False
        self._connections_retired = False

    @property
    def legacy_finish(self) -> bool:
        return self._legacy_finish

    @property
    def disposed(self) -> bool:
        """Terminal logical disposal state; physical session close is best effort."""
        return self._discarded

    @property
    def connection_usable(self) -> bool:
        return (not self._discarded and connection_is_open(self.connection)
                and connection_is_open(self.observer))

    def _retire_connections(self) -> None:
        """Best-effort synchronous retirement of both dedicated physical sessions.

        Close/disposal errors are deliberately ignored: they cannot improve or
        worsen the already terminal error classification, but every close is
        attempted independently.  PostgreSQL session close rolls back any open
        transaction and therefore releases transaction-scoped advisory locks.
        """
        if self._connections_retired:
            return
        self._connections_retired = True
        seen: set[int] = set()
        for conn in (self.connection, self.observer):
            if id(conn) in seen:
                continue
            seen.add(id(conn))
            try:
                conn.close()
            except BaseException:
                pass

    def _mark_discarded(self) -> None:
        self._discarded = True
        self._retire_connections()

    def _owner(self, operation: str) -> None:
        if threading.current_thread() is not self._owner_thread:
            raise _driver_error("invalid_handle", operation)

    def _correlation(self, run_id: str) -> str:
        return hashlib.sha256(("m2d\0" + run_id).encode("ascii")).hexdigest()

    def _quarantine(self, run_id: str, exc: PortError) -> PortError:
        self._quarantined.add(run_id)
        return PortError(exc.code, exc.operation, correlation=self._correlation(run_id),
                         connection_usable=exc.connection_usable, terminal=exc.terminal)

    def _rollback_owned(self, conn: Any, operation: str, correlation: str | None = None) -> None:
        try:
            conn.rollback()
        except BaseException:
            self._mark_discarded()
            raise _driver_error("db_failure", operation, correlation=correlation,
                                connection_usable=False, terminal=True) from None
        if transaction_status(conn) != 0 or not connection_is_open(conn):
            self._mark_discarded()
            raise _driver_error("db_failure", operation, correlation=correlation,
                                connection_usable=False, terminal=True)

    @staticmethod
    def _proven_commit_abort(state: str | None) -> bool:
        return state is not None and (state.startswith("23") or state in PROVEN_COMMIT_ABORT_SQLSTATES)

    def _require_writer_read_committed(self, cursor: Any, operation: str) -> None:
        """Establish and verify the writer isolation before its first data statement."""
        cursor.execute(WRITER_TRANSACTION_ISOLATION_SQL)
        if transaction_status(self.connection) == 0:
            raise _driver_error("invalid_reply", operation)
        cursor.execute(WRITER_TRANSACTION_ISOLATION_PROBE_SQL)
        rows = cursor.fetchall()
        if (type(rows) is not list or len(rows) != 1
                or not isinstance(rows[0], (tuple, list)) or len(rows[0]) != 1):
            raise _driver_error("invalid_reply", operation)
        isolation = str(rows[0][0]).replace("_", " ").lower()
        if isolation != "read committed":
            raise _driver_error("invalid_reply", operation)

    def _commit(self, conn: Any, run_id: str, operation: str) -> None:
        correlation = self._correlation(run_id)
        try:
            conn.commit()
        except BaseException as exc:
            state = sqlstate_of(exc)
            # Capture affirmative evidence before any cleanup.  In particular,
            # a later successful rollback must not upgrade an initially unknown
            # or unreadable transaction status into proof that COMMIT aborted.
            initial_open = connection_is_open(conn)
            initial_status = transaction_status(conn)
            affirmative_abort_status = initial_status in {0, 3}  # IDLE or INERROR; UNKNOWN=4 is not proof.
            if self._proven_commit_abort(state) and initial_open and affirmative_abort_status:
                cleanup_failed = False
                if initial_status != 0:
                    try:
                        conn.rollback()
                    except BaseException:
                        cleanup_failed = True
                    else:
                        cleanup_failed = transaction_status(conn) != 0 or not connection_is_open(conn)
                if cleanup_failed:
                    self._mark_discarded()
                    raise _driver_error("db_failure", operation, correlation=correlation,
                                        connection_usable=False, terminal=True) from None
                raise _driver_error("db_failure", operation, correlation=correlation) from None
            self._mark_discarded()
            raise self._quarantine(run_id, _driver_error(
                "commit_unknown", operation, connection_usable=False, terminal=True)) from None
        if transaction_status(conn) != 0 or not connection_is_open(conn):
            self._mark_discarded()
            raise self._quarantine(run_id, _driver_error(
                "commit_unknown", operation, connection_usable=False, terminal=True))

    def _read(self, run_id: str) -> tuple[list[Any], list[Any], dict[str, dict[str, Any]]]:
        """One explicitly READ ONLY observer snapshot, always ended exactly once."""
        correlation = self._correlation(run_id)
        ensure_idle_connection(self.observer, operation=DRIVER_OPERATION, correlation=correlation)
        try:
            with self.observer.cursor() as cursor:
                cursor.execute(READ_ONLY_TRANSACTION_SQL)
                cursor.execute(READ_ONLY_PROBE_SQL)
                if cursor.fetchall() != [("on",)]:
                    raise _driver_error("invalid_reply")
                cursor.execute(DRIVER_OBLIGATION_CONFLICT_SQL, (self.session_user, run_id))
                conflicts = cursor.fetchall()
                if type(conflicts) is not list:
                    raise _driver_error("invalid_reply")
                if conflicts:
                    row = conflicts[0]
                    if (not isinstance(row, (tuple, list)) or len(row) != 4
                            or any(type(item) is not str for item in row)):
                        raise _driver_error("invalid_reply")
                    raise _driver_error("invalid_reply")
                cursor.execute(DRIVER_READY_SQL, (self.session_user, run_id))
                ready = cursor.fetchall()
                cursor.execute(DRIVER_RECOVERY_SQL, (self.session_user, run_id))
                recovery = cursor.fetchall()
                if type(ready) is not list or type(recovery) is not list:
                    raise _driver_error("invalid_reply")
                contexts: dict[str, dict[str, Any]] = {}
                # Recovery facts are evaluated before investing in fresh
                # dispatch context.  A valid projection-only handoff must not
                # be blocked by malformed or oversized history belonging to an
                # unrelated ready effect; contradictory recovery still fails
                # closed here inside the same snapshot.
                recovery_state, _recovery_candidate = self._recovery_result(recovery, run_id, correlation)
                if recovery_state == "none" and len(ready) == 1 and self._valid_ready(ready[0], run_id):
                    candidate = ready[0]
                    cursor.execute(DRIVER_HISTORY_SQL, (run_id, candidate[0]))
                    contexts[candidate[0]] = self._context(candidate[0], candidate[3], candidate[4], cursor.fetchall())
        except PortError as exc:
            self._rollback_owned(self.observer, DRIVER_OPERATION, correlation)
            if exc.code == "authority_unavailable":
                self._mark_discarded()
            raise PortError(exc.code, DRIVER_OPERATION, correlation=correlation,
                            connection_usable=exc.connection_usable, terminal=exc.terminal) from None
        except BaseException as exc:
            code = classify_precommit_error(exc)
            self._rollback_owned(self.observer, DRIVER_OPERATION, correlation)
            if code == "authority_unavailable":
                self._mark_discarded()
                raise _driver_error(code, DRIVER_OPERATION, correlation=correlation,
                                    connection_usable=False, terminal=True) from None
            raise _driver_error(code, DRIVER_OPERATION, correlation=correlation) from None
        self._rollback_owned(self.observer, DRIVER_OPERATION, correlation)
        return ready, recovery, contexts

    @staticmethod
    def _valid_ready(row: Any, run_id: str) -> bool:
        return (isinstance(row, (tuple, list)) and len(row) == 5
                and _uuid_shape(row[0]) and row[1] in DRIVER_KINDS
                and type(row[2]) is dict and type(row[3]) is dict
                and (row[4] is None or type(row[4]) is dict))

    @staticmethod
    def _valid_recovery(row: Any, run_id: str) -> bool:
        return (isinstance(row, (tuple, list)) and len(row) == 14
                and _uuid_shape(row[0]) and row[1] in DRIVER_KINDS
                and type(row[2]) is int and type(row[3]) is int
                and row[2] >= 1 and row[3] >= 1 and type(row[4]) is str
                and 1 <= len(row[4]) <= 63
                and type(row[5]) is int and type(row[6]) is int
                and row[5] >= 0 and row[6] >= 0
                and (row[7] is None or type(row[7]) is str)
                and _uuid_shape(row[8]) and _uuid_shape(row[9])
                and (row[10] is None or _uuid_shape(row[10]))
                and (row[11] is None or _uuid_shape(row[11]))
                and (row[12] is None or _uuid_shape(row[12]))
                and (row[13] is None or _uuid_shape(row[13])))

    def _context(self, effect_id: str, run_input: Any, pending_steer: Any, rows: Any) -> dict[str, Any]:
        if type(rows) is not list or len(rows) > 64:
            raise _driver_error("invalid_reply")
        history = []
        for row in rows:
            if (not isinstance(row, (tuple, list)) or len(row) != 5
                    or not _uuid_shape(row[0]) or row[1] not in DRIVER_KINDS
                    or type(row[2]) is not str or type(row[3]) is not dict
                    or (row[4] is not None and type(row[4]) is not dict)):
                raise _driver_error("invalid_reply")
            history.append({"effect_id": row[0], "kind": row[1], "status": row[2],
                            "input": row[3], "outcome": row[4]})
        context = {"run_input": run_input, "pending_steer": pending_steer, "history": history}
        _check_driver_context_payload(context)
        return context

    def _advance(self, effect_id: str, envelope: Mapping[str, Any], run_id: str, operation: str,
                 *, settlement_class: str | None = None) -> dict[str, Any]:
        require_object(dict(envelope), operation=operation)
        # The frozen writer's request identity is its own canonical byte form.
        # Reject an untranslatable envelope before any statement/lock exists.
        try:
            request = sql_canonical.encode(dict(envelope))
        except sql_canonical.SqlCanonicalError:
            raise _driver_error("invalid_request", operation) from None
        if not 0 < len(request) <= MAX_WIRE_BYTES:
            raise _driver_error("invalid_request", operation)
        with self.connection.cursor() as cursor:
            cursor.execute(ADVANCE_V2_SQL, (effect_id, request))
            description = getattr(cursor, "description", None)
            if not isinstance(description, (tuple, list)) or len(description) != 1:
                raise _driver_error("invalid_reply", operation)
            column = description[0]
            code = getattr(column, "type_code", column[1] if len(column) > 1 else None)
            row = cursor.fetchone()
            extra = cursor.fetchone()
        if code != 17 or row is None or extra is not None or not isinstance(row, (tuple, list)) or len(row) != 1:
            raise _driver_error("invalid_reply", operation)
        reply = _parse_reply(row[0], operation=operation)
        parsed = _validate_operation_reply(reply, operation=operation, settlement_class=settlement_class)
        if "error" not in parsed and parsed.get("effect_id") != effect_id:
            raise _driver_error("invalid_reply", operation)
        return parsed

    def _recovery_result(self, rows: list[Any], run_id: str, correlation: str) -> tuple[str, ProjectionRecovery | None]:
        if any(not self._valid_recovery(row, run_id) for row in rows):
            raise _driver_error("invalid_reply", correlation=correlation)
        if not rows:
            return "none", None
        if len(rows) != 1:
            raise _driver_error("invalid_reply", correlation=correlation)
        row = rows[0]
        obligations, receipts = row[5], row[6]
        if obligations == 0:
            if receipts != 0 or any(row[index] is not None for index in (7, 10, 11, 12, 13)):
                raise _driver_error("invalid_reply", correlation=correlation)
            return "none", None
        if obligations == 1 and receipts == 0:
            return "incomplete", None
        if (obligations != 1 or receipts != 1 or row[7] is None or row[10] != run_id
                or row[11] != row[0] or row[12] != row[8] or row[13] != row[9]):
            raise _driver_error("invalid_reply", correlation=correlation)
        return "candidate", ProjectionRecovery(run_id, row[0], row[1],
                                               {"attempt": row[2], "fence": row[3], "owner": row[4]})

    def _claim_transaction(self, run_id: str, effect_id: str, kind: str, effect_input: Mapping[str, Any]) -> tuple[str, dict[str, Any] | None]:
        envelope = {"v": 1, "class": "claim", "claim": None, "body": {"lease_ms": self.lease_ms}}
        with self.connection.cursor() as cursor:
            self._require_writer_read_committed(cursor, DRIVER_OPERATION)
            cursor.execute(CLAIM_LOCK_SQL)
            locks = cursor.fetchall()
            if (type(locks) is not list or len(locks) != 1
                    or not isinstance(locks[0], (tuple, list)) or len(locks[0]) != 1):
                raise _driver_error("invalid_reply")
            cursor.execute(DRIVER_TARGET_SQL, (self.session_user, run_id, effect_id, kind))
            targets = cursor.fetchall()
        if type(targets) is not list:
            raise _driver_error("invalid_reply")
        if not targets:
            return "no_work", None
        if len(targets) != 1 or not isinstance(targets[0], (tuple, list)) or len(targets[0]) != 3:
            raise _driver_error("invalid_reply")
        target = targets[0]
        if (target[0] != effect_id or target[1] != kind
                or not _canonical_equal(target[2], effect_input, operation=DRIVER_OPERATION)):
            raise _driver_error("invalid_reply")
        response = self._advance(effect_id, envelope, run_id, DRIVER_OPERATION)
        if "error" in response:
            return "refused", response
        if response["disposition"] == "deferred":
            return "deferred", response
        claim = response["claim"]
        if claim["owner"] != self.session_user or not _canonical_equal(response["input"], effect_input, operation=DRIVER_OPERATION):
            raise _driver_error("invalid_reply")
        if "execution" in response:
            raise _driver_error("unsupported")
        return "claimed", response

    def prepare(self, dispatch: Mapping[str, Any]) -> dict[str, Any]:
        self._owner(DRIVER_OPERATION)
        request = require_object(dispatch, operation=DRIVER_OPERATION)
        require_exact_keys(request, {"run_id"}, operation=DRIVER_OPERATION)
        run_id = require_uuid_text(request["run_id"], operation=DRIVER_OPERATION)
        correlation = self._correlation(run_id)
        with self._lock:
            self._prune_handles()
            ensure_idle_connection(self.connection, operation=DRIVER_OPERATION, correlation=correlation, discarded=self._discarded)
            ensure_idle_connection(self.observer, operation=DRIVER_OPERATION, correlation=correlation)
            if run_id in self._quarantined:
                raise _driver_error("authority_unavailable", correlation=correlation, connection_usable=False, terminal=True)
            ready_rows, recovery_rows, contexts = self._read(run_id)
            recovery_state, recovery = self._recovery_result(recovery_rows, run_id, correlation)
            if recovery_state == "candidate" and recovery is not None:
                return {"disposition": "projection_only", "recovery": recovery}
            if recovery_state == "incomplete":
                return {"disposition": "no_work"}
            if not ready_rows:
                return {"disposition": "no_work"}
            if len(ready_rows) != 1 or not self._valid_ready(ready_rows[0], run_id):
                raise _driver_error("invalid_reply", correlation=correlation)
            row = ready_rows[0]
            effect_id, kind, effect_input, run_input, pending_steer = row
            _check_payload(effect_input, operation=DRIVER_OPERATION, error_code="invalid_reply")
            context = contexts[effect_id]
            try:
                action, response = self._claim_transaction(run_id, effect_id, kind, effect_input)
            except PortError as exc:
                self._rollback_owned(self.connection, DRIVER_OPERATION, correlation)
                if exc.code == "authority_unavailable":
                    self._mark_discarded()
                    raise PortError(exc.code, DRIVER_OPERATION, correlation=correlation,
                                    connection_usable=False, terminal=True) from None
                raise PortError(exc.code, DRIVER_OPERATION, correlation=correlation) from None
            except BaseException as exc:
                code = classify_precommit_error(exc)
                self._rollback_owned(self.connection, DRIVER_OPERATION, correlation)
                if code == "authority_unavailable":
                    self._mark_discarded()
                    raise _driver_error(code, correlation=correlation, connection_usable=False, terminal=True) from None
                raise _driver_error(code, correlation=correlation) from None
            if action == "no_work":
                self._rollback_owned(self.connection, DRIVER_OPERATION, correlation)
                return {"disposition": "no_work"}
            self._commit(self.connection, run_id, DRIVER_OPERATION)
            if action == "refused" and response is not None:
                return {"disposition": "refused", "code": response["error"]["code"]}
            if action == "deferred":
                return {"disposition": "deferred"}
            if action != "claimed" or response is None:
                raise _driver_error("invalid_reply", correlation=correlation)
            claim = response["claim"]
            handle = PreparedDriverHandle(self, self._owner_thread)
            self._handles[id(handle)] = _HandleRecord(
                weakref.ref(handle), run_id, effect_id, kind,
                claim["attempt"], claim["fence"], claim["owner"], self._legacy_finish,
                DriverStep(effect_id=effect_id, token=claim, kind=kind,
                           input=copy.deepcopy(effect_input), context=copy.deepcopy(context)),
            )
            return {"disposition": "prepared", "handle": handle,
                    "dispatch": GatewayDispatch(effect_id, run_id, kind, effect_input, context)}

    def _prune_handles(self) -> None:
        for key, record in list(self._handles.items()):
            if record.handle_ref() is None:
                del self._handles[key]

    def _handle_record(self, value: Any, *, consume: bool) -> _HandleRecord:
        self._prune_handles()
        record = self._handles.get(id(value)) if type(value) is PreparedDriverHandle else None
        if (record is None or record.handle_ref() is not value
                or value._bridge is not self or value._owner_thread is not self._owner_thread):
            raise _driver_error("invalid_handle", FINISH_OPERATION)
        if consume:
            del self._handles[id(value)]
        return record

    @staticmethod
    def _validate_json_fragment(value: Any, *, operation: str) -> None:
        try:
            validate_json_value(value)
        except BaseException:
            raise _driver_error("invalid_request", operation) from None

    @staticmethod
    def _validate_result(record: _HandleRecord, result: Any) -> None:
        if type(result) is not ExecutionResult:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if (result.disposition not in {"responded_ok", "responded_error", "send_uncertain", "known_not_sent"}
                or result.cleanup not in {"complete", "pending", "unknown"}
                or type(result.wall_ms) is not int or result.wall_ms < 0):
            raise _driver_error("invalid_request", FINISH_OPERATION)
        SqlCordisDriverPort._validate_json_fragment(result.value, operation=FINISH_OPERATION)
        SqlCordisDriverPort._validate_json_fragment(result.error, operation=FINISH_OPERATION)
        SqlCordisDriverPort._validate_json_fragment(result.residual_debt, operation=FINISH_OPERATION)
        if result.error is not None:
            if (type(result.error) is not dict or not set(result.error) <= {"code", "detail"}
                    or "code" not in result.error
                    or type(result.error["code"]) is not str or not 1 <= len(result.error["code"]) <= 128
                    or ("detail" in result.error and type(result.error["detail"]) is not dict)):
                raise _driver_error("invalid_request", FINISH_OPERATION)
            _check_payload(dict(result.error), operation=FINISH_OPERATION)
        if result.residual_debt is not None:
            if type(result.residual_debt) is not dict:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            _check_payload(dict(result.residual_debt), operation=FINISH_OPERATION)
        if result.disposition in {"known_not_sent", "send_uncertain"}:
            if result.value is not None or result.error is not None:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            return
        if result.disposition == "responded_ok" and result.error is not None:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if record.kind == "model_call":
            if result.disposition == "responded_error":
                if result.value is not None or result.error is None:
                    raise _driver_error("invalid_request", FINISH_OPERATION)
                return
            if result.error is not None or type(result.value) is not dict:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            _check_payload(result.value, operation=FINISH_OPERATION)
            if set(result.value) != {"text", "tool_calls", "interaction", "final", "usage"}:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            value = result.value
            if (type(value["text"]) is not str or value["interaction"] is not None
                    or type(value["final"]) is not bool or type(value["tool_calls"]) is not list
                    or len(value["tool_calls"]) > 16):
                raise _driver_error("invalid_request", FINISH_OPERATION)
            if value["final"] and value["tool_calls"]:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            keys = []
            call_ids = []
            for call in value["tool_calls"]:
                if (type(call) is not dict or set(call) != {"call_id", "key", "args"}
                        or type(call["call_id"]) is not str or not 1 <= len(call["call_id"]) <= 128
                        or type(call["key"]) is not str or not 1 <= len(call["key"]) <= 128
                        or type(call["args"]) is not dict):
                    raise _driver_error("invalid_request", FINISH_OPERATION)
                keys.append(call["key"])
                call_ids.append(call["call_id"])
            if len(keys) != len(set(keys)) or len(call_ids) != len(set(call_ids)):
                raise _driver_error("invalid_request", FINISH_OPERATION)
            if value["usage"] is not None:
                if (type(value["usage"]) is not dict
                        or any(type(item) is not int or item < 0 for item in value["usage"].values())):
                    raise _driver_error("invalid_request", FINISH_OPERATION)
            return
        if result.disposition == "responded_error" and result.error is not None:
            # A provider/tool infrastructure failure is a distinct typed input
            # from an in-band tool result.  It must not be contradicted by a
            # direct tool value; worker.settlement_envelope maps it to the
            # frozen status=error tool receipt below.
            if result.value is not None:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            return
        if result.error is not None or type(result.value) is not dict:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        _check_payload(result.value, operation=FINISH_OPERATION)
        value = result.value
        if set(value) != {"status", "output", "usage"} or type(value["output"]) is not dict:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if result.disposition == "responded_ok" and value.get("status") != "ok":
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if result.disposition == "responded_error" and value.get("status") != "error":
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if value["usage"] is not None and (type(value["usage"]) is not dict or set(value["usage"]) != {"wall_ms"}
                                         or type(value["usage"]["wall_ms"]) is not int or value["usage"]["wall_ms"] < 0):
            raise _driver_error("invalid_request", FINISH_OPERATION)

    def _settlement_transaction(self, record: _HandleRecord, actual: ExecutionResult) -> tuple[str, dict[str, Any], dict[str, Any]]:
        token = {"attempt": record.attempt, "fence": record.fence, "owner": record.owner}
        step = DriverStep(effect_id=record.effect_id, token=token, kind=record.kind, input={}, context={})
        outcome = settlement_envelope(step, actual)
        if (actual.disposition == "responded_error" and actual.error is not None
                and "detail" in actual.error):
            # Optional typed error detail is part of the accepted boundary.  The
            # generic worker helpers keep only the code, so preserve the object
            # explicitly rather than silently dropping authority evidence.
            body = dict(outcome["body"])
            if record.kind == "model_call":
                error = dict(body["error"])
                error["detail"] = dict(actual.error["detail"])
                body["error"] = error
            else:
                tool_result = dict(body["result"])
                tool_output = dict(tool_result["output"])
                tool_error = dict(tool_output["error"])
                tool_error["detail"] = dict(actual.error["detail"])
                tool_output["error"] = tool_error
                tool_result["output"] = tool_output
                body["result"] = tool_result
            outcome = dict(outcome)
            outcome["body"] = body
        require_exact_keys(outcome, {"v", "class", "claim", "body"}, operation=FINISH_OPERATION)
        if outcome["claim"] != token or outcome["body"].get("kind") != record.kind:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        expected_class = {"responded_ok": "success", "responded_error": "failure",
                          "send_uncertain": "unknown"}[actual.disposition]
        if outcome["class"] != expected_class:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        body = outcome["body"]
        if type(body) is not dict or body.get("kind") != record.kind:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if expected_class == "unknown":
            if set(body) != {"kind"}:
                raise _driver_error("invalid_request", FINISH_OPERATION)
        elif record.kind == "model_call" and expected_class == "success":
            if set(body) != {"kind", "result"} or not _canonical_equal(body["result"], actual.value, operation=FINISH_OPERATION):
                raise _driver_error("invalid_request", FINISH_OPERATION)
        elif record.kind == "model_call":
            error = body.get("error")
            if (set(body) != {"kind", "error"} or type(error) is not dict
                    or not set(error) <= {"code", "detail"} or "code" not in error
                    or type(error["code"]) is not str or not 1 <= len(error["code"]) <= 128
                    or ("detail" in error and type(error["detail"]) is not dict)):
                raise _driver_error("invalid_request", FINISH_OPERATION)
        else:
            tool_result = body.get("result")
            if (set(body) != {"kind", "result"} or type(tool_result) is not dict
                    or set(tool_result) != {"status", "output", "usage"}
                    or tool_result["status"] != ("ok" if expected_class == "success" else "error")
                    or type(tool_result["output"]) is not dict):
                raise _driver_error("invalid_request", FINISH_OPERATION)
            usage = tool_result["usage"]
            if usage is not None and (type(usage) is not dict or set(usage) != {"wall_ms"}
                                      or type(usage["wall_ms"]) is not int or usage["wall_ms"] < 0):
                raise _driver_error("invalid_request", FINISH_OPERATION)
        require_sql_body_limits(outcome, operation=FINISH_OPERATION)
        # Admission into the frozen writer is SQL canonical; a value jsonb
        # cannot hold (U+0000) is refused while no transaction is open.
        try:
            if len(sql_canonical.encode(outcome)) > MAX_WIRE_BYTES:
                raise PortError("invalid_request", FINISH_OPERATION)
        except PortError:
            raise _driver_error("invalid_request", FINISH_OPERATION) from None
        except BaseException:
            raise _driver_error("invalid_request", FINISH_OPERATION) from None
        with self.connection.cursor() as cursor:
            self._require_writer_read_committed(cursor, FINISH_OPERATION)
            cursor.execute(CLAIM_LOCK_SQL)
            locks = cursor.fetchall()
            if (type(locks) is not list or len(locks) != 1
                    or not isinstance(locks[0], (tuple, list)) or len(locks[0]) != 1):
                raise _driver_error("invalid_reply", FINISH_OPERATION)
            cursor.execute(DRIVER_FINISH_OBLIGATION_CONFLICT_SQL, (record.effect_id,))
            conflicts = cursor.fetchall()
            if type(conflicts) is not list or conflicts:
                raise _driver_error("invalid_reply", FINISH_OPERATION)
            cursor.execute(DRIVER_FINISH_TARGET_SQL, (
                self.session_user, record.run_id, record.effect_id, record.kind,
                record.attempt, record.fence, record.owner,
            ))
            targets = cursor.fetchall()
        if (type(targets) is not list or len(targets) != 1
                or not isinstance(targets[0], (tuple, list)) or len(targets[0]) != 2
                or targets[0][0] != record.effect_id or targets[0][1] != record.kind):
            raise _driver_error("invalid_reply", FINISH_OPERATION)
        response = self._advance(record.effect_id, outcome, record.run_id, FINISH_OPERATION,
                                 settlement_class=expected_class)
        if "error" in response:
            return "refused", response, outcome
        return "settled", response, outcome

    def _validate_finish_state(self, record: _HandleRecord, outcome: Mapping[str, Any],
                               response: Mapping[str, Any]) -> None:
        """Compare the normalized writer reply with protected transaction-local facts."""
        with self.connection.cursor() as cursor:
            cursor.execute(DRIVER_FINISH_EFFECT_SQL, (record.effect_id,))
            effect_rows = cursor.fetchall()
            cursor.execute(DRIVER_FINISH_SUCCESSORS_SQL, (record.effect_id,))
            successor_rows = cursor.fetchall()
            cursor.execute(DRIVER_FINISH_PINS_SQL, (record.run_id,))
            pin_rows = cursor.fetchall()
        if type(effect_rows) is not list or len(effect_rows) != 1:
            _finish_invalid()
        row = effect_rows[0]
        if not isinstance(row, (tuple, list)) or len(row) != 23:
            _finish_invalid()
        for index in (0, 1, 2, 3, 21, 22):
            _finish_uuid(row[index])
        _finish_require(row[0] == record.effect_id)
        _finish_require(row[1] == record.run_id)
        _finish_require(row[2] == row[21] and row[3] == row[22])
        _finish_require(row[4] == record.kind)
        _finish_require(type(row[6]) is dict and row[6] == record.step.input)
        _finish_require(row[7] == _finish_digest(row[6]))
        _finish_require(row[10] == record.step.token["attempt"] and row[11] == record.step.token["fence"])
        if type(row[15]) is not str or not 1 <= len(row[15]) <= 63:
            _finish_invalid()
        _finish_require(row[16] in {"running", "terminal_success", "terminal_failure"})
        _finish_require(type(row[17]) is dict)
        _finish_require(type(row[18]) is int and 0 <= row[18] <= 9223372036854775807)
        _finish_require(type(row[20]) is bool)
        if row[16] == "running":
            _finish_require(row[19] is None and row[20] is False)
        else:
            _finish_require(type(row[19]) is dict and row[20] is True)

        pins = _finish_validate_pin_rows(pin_rows, record.run_id)
        _finish_validate_pin_ref(record.step.input, pins, active=False)

        if "error" in response:
            # A domain refusal is valid only if the protected row is still the
            # exact pre-settlement claim.  An error substituted after a real
            # settlement must roll back rather than publish a false refusal.
            _finish_require(row[5] == "claimed")
            _finish_require(row[8] is None and row[9] is None)
            _finish_require(row[12] == record.step.token["owner"])
            _finish_require(row[13] is False and row[14] is False)
            _finish_require(row[16] == "running" and row[19] is None and row[20] is False)
            _finish_require(successor_rows == [])
            return

        expected_status = {"success": "succeeded", "failure": "failed", "unknown": "unknown"}[outcome["class"]]
        _finish_require(row[5] == expected_status)
        stored_outcome = {key: value for key, value in outcome.items() if key != "receipt_key"}
        _finish_require(type(row[8]) is dict and row[8] == stored_outcome)
        _finish_require(row[9] == _finish_digest(stored_outcome))
        _finish_require(row[12] is None and row[13] is True and row[14] is True)
        # The locked target was claimed immediately before advance.  A terminal
        # row written by this call is therefore a first commit, not a replay.
        _finish_require(response.get("v") == 1)
        _finish_require(response.get("disposition") == "committed")
        _finish_require(response.get("effect_id") == record.effect_id)
        _finish_require(type(response.get("emitted")) is list)
        _finish_require(response.get("revision") == 0)
        _finish_require(response.get("claim") is None)
        _finish_require(not ({"input", "execution", "ready_effects", "reason"} & set(response)))

        if type(successor_rows) is not list:
            _finish_invalid()
        ordered: list[tuple[int, str]] = []
        ordinals: set[int] = set()
        ids: set[str] = set()
        for child in successor_rows:
            if not isinstance(child, (tuple, list)) or len(child) != 10:
                _finish_invalid()
            child_id = _finish_uuid(child[0])
            if child_id in ids:
                _finish_invalid()
            ids.add(child_id)
            if type(child[1]) is not int or not 0 <= child[1] <= 15 or child[1] in ordinals:
                _finish_invalid()
            ordinals.add(child[1])
            if child[2] not in {"model_call", "tool_call"}:
                _finish_invalid()
            _finish_require(child[3] == "ready")
            _finish_require(type(child[4]) is dict)
            _finish_successor_input(child[2], child[4], record.run_id)
            _finish_require(child[5] == _finish_digest(child[4]))
            _finish_require(child[6] == record.run_id)
            _finish_require(child[7] == row[2] and child[8] == row[3])
            _finish_require(child[9] == row[15])
            _finish_require(child_id == _finish_successor_id(row[15], record.effect_id, child[1], child[2]))
            _finish_validate_pin_ref(child[4], pins, active=True)
            ordered.append((child[1], child_id))
        ordered.sort()
        _finish_require(response["emitted"] == [child_id for _ordinal, child_id in ordered])
        if row[16] in {"terminal_success", "terminal_failure"}:
            _finish_require(not ordered)

    def finish(self, result: Mapping[str, Any]) -> dict[str, Any]:
        self._owner(FINISH_OPERATION)
        request = require_object(result, operation=FINISH_OPERATION)
        require_exact_keys(request, {"handle", "result"}, operation=FINISH_OPERATION)
        with self._lock:
            record = self._handle_record(request["handle"], consume=True)
            if not self._legacy_finish or not record.legacy_lane:
                raise _driver_error("unsupported", FINISH_OPERATION)
            correlation = self._correlation(record.run_id)
            try:
                self._validate_result(record, request["result"])
            except PortError:
                raise
            except BaseException:
                raise _driver_error("invalid_request", FINISH_OPERATION, correlation=correlation) from None
            actual = request["result"]
            ensure_idle_connection(self.connection, operation=FINISH_OPERATION, correlation=correlation, discarded=self._discarded)
            ensure_idle_connection(self.observer, operation=FINISH_OPERATION, correlation=correlation)
            if record.run_id in self._quarantined:
                raise _driver_error("authority_unavailable", FINISH_OPERATION, correlation=correlation,
                                    connection_usable=False, terminal=True)
            if actual.disposition == "known_not_sent":
                return {"disposition": "unsupported"}
            try:
                action, response, outcome = self._settlement_transaction(record, actual)
                self._validate_finish_state(record, outcome, response)
            except PortError as exc:
                self._rollback_owned(self.connection, FINISH_OPERATION, correlation)
                if exc.code == "authority_unavailable":
                    self._mark_discarded()
                    raise PortError(exc.code, FINISH_OPERATION, correlation=correlation,
                                    connection_usable=False, terminal=True) from None
                raise PortError(exc.code, FINISH_OPERATION, correlation=correlation) from None
            except BaseException as exc:
                code = "invalid_request" if isinstance(exc, (TypeError, ValueError)) else classify_precommit_error(exc)
                self._rollback_owned(self.connection, FINISH_OPERATION, correlation)
                if code == "authority_unavailable":
                    self._mark_discarded()
                    raise _driver_error(code, FINISH_OPERATION, correlation=correlation,
                                        connection_usable=False, terminal=True) from None
                raise _driver_error(code, FINISH_OPERATION, correlation=correlation) from None
            self._commit(self.connection, record.run_id, FINISH_OPERATION)
            if action == "refused":
                return {"disposition": "refused", "code": response["error"]["code"]}
            return {"disposition": "settled", "receipt": response}


__all__ = ["CordisSqlDriver", "SqlCordisDriverPort", "PreparedDriverHandle",
           "ProjectionRecovery", "DRIVER_OPERATION", "FINISH_OPERATION"]
