"""Production DB-API driver for the V29 Cordis settlement writers.

The driver is deliberately small: every mutation is a call to the versioned
SECURITY DEFINER writer surface.  It contains no table INSERT/UPDATE/DELETE and
imports no database driver; callers inject an already-authenticated DB-API
connection.  Read-only observation queries are projections over Cordis state.
"""
from __future__ import annotations

import hashlib
import json
import threading
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.cordis.sql_port_boundary import (
    MAX_WIRE_BYTES,
    PortError,
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    classify_precommit_error,
    connection_is_open,
    ensure_idle_connection,
    parse_wire_bytes,
    reject_sql_canonical_divergence,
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
        request = canonical_json_bytes(dict(envelope))
        with self.connection.cursor() as cursor:
            cursor.execute(
                f"SELECT v29_cordis.{function}(%s::uuid, %s::bytea)",
                (str(effect_id), request),
            )
            row = cursor.fetchone()
        if row is None:
            raise RuntimeError(f"{function} returned no row")
        raw = _bytes(row[0])
        response = parse_canonical_json(raw)
        if raw != canonical_json_bytes(response):
            raise RuntimeError(f"{function} returned non-canonical bytes")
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
CLAIM_LOCK_SQL = "SELECT pg_advisory_xact_lock(24, 1)"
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
OBSERVER_AUTHORITY_PROBE_SQL = """
SELECT schema_name, table_name, has_table_privilege(session_user,schema_name||'.'||table_name,'SELECT')
FROM (VALUES ('v29_cordis','session_bindings'),('v29_cordis','runs'),('v29_cordis','effects'),
             ('v29_exec','external_obligations'),('v29_exec','settle_receipts')) AS tables(schema_name, table_name)
ORDER BY schema_name, table_name
"""
DRIVER_TABLES = (
    "v29_cordis.session_bindings", "v29_cordis.runs", "v29_cordis.effects",
    "v29_exec.external_obligations", "v29_exec.settle_receipts",
)

# Both reads are bound to the authenticated writer's current Session binding.
# A ready row is never selected for a foreign, cancelled or terminal run.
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
    WHERE ob.effect_id=e.effect_id AND ob.run_id=e.run_id
  )
ORDER BY e.created_at, e.effect_id LIMIT 2
"""
DRIVER_RECOVERY_SQL = """
SELECT e.effect_id::text, e.kind, e.attempt, e.fence, e.claim_owner,
       ob.external_execution_id, ob.run_id::text, ob.effect_id::text
FROM v29_cordis.session_bindings b
JOIN v29_cordis.runs r ON r.run_id=b.current_run_id
JOIN v29_cordis.effects e ON e.run_id=r.run_id
JOIN v29_exec.external_obligations ob ON ob.effect_id=e.effect_id AND ob.run_id=e.run_id
JOIN v29_exec.settle_receipts sr ON sr.execution_id=ob.external_execution_id
WHERE b.principal=%s AND b.current_run_id=%s::uuid
  AND e.kind IN ('model_call','tool_call') AND e.status='claimed'
ORDER BY e.created_at, e.effect_id, sr.settle_receipt_id LIMIT 2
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
    WHERE ob.effect_id=e.effect_id AND ob.run_id=e.run_id
  )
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
    WHERE ob.effect_id=e.effect_id AND ob.run_id=e.run_id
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
        reply = parse_wire_bytes(value, operation=operation, error_code="invalid_reply")
        require_object(reply, operation=operation, error_code="invalid_reply")
        if canonical_json_bytes(reply) != value:
            raise _driver_error("invalid_reply", operation)
        return reply
    except PortError:
        raise
    except Exception:
        raise _driver_error("invalid_reply", operation) from None


def _reply_union(reply: Mapping[str, Any], *, operation: str) -> tuple[str, Any]:
    """Validate the closed writer union before any commit can occur."""
    if set(reply) == {"v", "error"}:
        error = reply["error"]
        if (type(reply["v"]) is not int or reply["v"] != 1
                or type(error) is not dict or set(error) != {"code", "detail"}
                or type(error["code"]) is not str or error["code"] not in DRIVER_ERROR_CODES
                or type(error["detail"]) is not dict):
            raise _driver_error("invalid_reply", operation)
        return "error", error["code"]
    if type(reply.get("v")) is not int or reply["v"] != 1:
        raise _driver_error("invalid_reply", operation)
    required = {"v", "disposition", "effect_id", "emitted", "revision"}
    if not required <= set(reply) or not set(reply) <= required | {"claim", "input", "execution", "ready_effects"}:
        raise _driver_error("invalid_reply", operation)
    if (reply["disposition"] not in {"claimed", "deferred", "committed", "replay"}
            or type(reply["emitted"]) is not list
            or (reply["disposition"] in {"claimed", "deferred"} and reply["emitted"])
            or type(reply["revision"]) is not int or not 0 <= reply["revision"] <= 9223372036854775807):
        raise _driver_error("invalid_reply", operation)
    require_uuid_text(reply["effect_id"], operation=operation, error_code="invalid_reply")
    for emitted in reply["emitted"]:
        require_uuid_text(emitted, operation=operation, error_code="invalid_reply")
    if reply["disposition"] in {"committed", "replay"}:
        if reply.get("claim") is not None or "input" in reply or "execution" in reply:
            raise _driver_error("invalid_reply", operation)
    elif reply["disposition"] == "deferred":
        if reply.get("claim") is not None or "input" in reply or "execution" in reply:
            raise _driver_error("invalid_reply", operation)
    else:
        claim = reply.get("claim")
        if (type(claim) is not dict or set(claim) != {"attempt", "fence", "owner"}
                or type(claim["attempt"]) is not int or type(claim["fence"]) is not int
                or not 1 <= claim["attempt"] <= 9223372036854775807
                or not 1 <= claim["fence"] <= 9223372036854775807
                or type(claim["owner"]) is not str or type(reply.get("input")) is not dict):
            raise _driver_error("invalid_reply", operation)
        if "execution" in reply:
            execution = reply["execution"]
            if (type(execution) is not dict or set(execution) != {"descriptor", "descriptor_digest"}
                    or type(execution["descriptor"]) is not dict
                    or type(execution["descriptor_digest"]) is not str):
                raise _driver_error("invalid_reply", operation)
        if "ready_effects" in reply:
            if type(reply["ready_effects"]) is not list:
                raise _driver_error("invalid_reply", operation)
    return "reply", reply


@dataclass(frozen=True)
class PreparedDriverHandle:
    """Opaque one-use capability; only the issuing bridge's registry authorizes it."""
    _bridge: Any
    _owner_thread: int
    _secret: bytes
    run_id: str
    effect_id: str
    kind: str
    token: Mapping[str, Any]
    step: DriverStep


@dataclass(frozen=True)
class ProjectionRecovery:
    """Internal reference for GC-08, intentionally without input or context."""
    run_id: str
    effect_id: str
    kind: str
    token: Mapping[str, Any]


def _verify_driver_identity(connection: Any, observer: Any, *, operation: str) -> str:
    """Prove dedicated non-owner runtime writer and independent readonly observer."""
    if connection is observer:
        raise _driver_error("authority_unavailable", operation, connection_usable=False, terminal=True)
    for conn in (connection, observer):
        ensure_idle_connection(conn, operation=operation)
    probes = (
        (connection, (WRITER_IDENTITY_PROBE_SQL, WRITER_MEMBERSHIP_PROBE_SQL, DRIVER_AUTHORITY_PROBE_SQL)),
        (observer, (WRITER_IDENTITY_PROBE_SQL, WRITER_MEMBERSHIP_PROBE_SQL, OBSERVER_AUTHORITY_PROBE_SQL)),
    )
    rows_by_connection: list[list[Any]] = []
    try:
        for conn, statements in probes:
            result = []
            with conn.cursor() as cursor:
                for sql in statements:
                    cursor.execute(sql)
                    result.append(cursor.fetchall())
            rows_by_connection.append(result)
    except BaseException as exc:
        for conn, _statements in probes:
            try:
                conn.rollback()
            except BaseException:
                pass
        code = "authority_unavailable" if sqlstate_of(exc) in {
            "42501", "28000", "3D000", "42P01", "42883", "0A000",
        } else "db_failure"
        raise _driver_error(code, operation, connection_usable=False, terminal=True) from None
    try:
        for conn, _statements in probes:
            conn.rollback()
            if transaction_status(conn) != 0 or not connection_is_open(conn):
                raise ValueError
        writer_identity, writer_membership, writer_authority = rows_by_connection[0]
        observer_identity, observer_membership, observer_authority = rows_by_connection[1]
        if len(writer_identity) != 1 or len(observer_identity) != 1:
            raise ValueError
        writer = writer_identity[0]
        reader = observer_identity[0]
        if (writer[0] != writer[1] or writer[2] != "UTF8" or writer[3:10] != (True, True, False, False, False, False, False)
                or reader[0] != reader[1] or reader[2] != "UTF8" or reader[3:10] != (True, True, False, False, False, False, False)
                or writer[0] == reader[0]):
            raise ValueError
        if writer_membership != [("v29_runtime",)] or observer_membership != [("v29_readonly",)]:
            raise ValueError
        if len(writer_authority) != 2:
            raise ValueError
        for method, signature, usage, execute, owner, definer in writer_authority:
            if (method not in {"advance", "advance_v2"} or signature.replace(" ", "") != f"v29_cordis.{method}(uuid,bytea)"
                    or usage is not True or execute is not True or owner != "v29_cordis_executor" or definer is not True):
                raise ValueError
        if len(observer_authority) != len(DRIVER_TABLES):
            raise ValueError
        expected_tables = {("v29_cordis", "session_bindings"), ("v29_cordis", "runs"),
                           ("v29_cordis", "effects"), ("v29_exec", "external_obligations"),
                           ("v29_exec", "settle_receipts")}
        if {(row[0], row[1]) for row in observer_authority} != expected_tables:
            raise ValueError
        if any(row[2] is not True for row in observer_authority):
            raise ValueError
        # The writer rechecks fixed visible targets under the same advisory lock.
        # These privileges are checked without SELECTing through the observer.
        with connection.cursor() as cursor:
            for table in DRIVER_TABLES:
                cursor.execute("SELECT has_table_privilege(session_user, %s, 'SELECT')", (table,))
                if cursor.fetchall() != [(True,)]:
                    raise ValueError
        connection.rollback()
        if transaction_status(connection) != 0:
            raise ValueError
    except (TypeError, ValueError, IndexError):
        for conn, _statements in probes:
            try:
                conn.rollback()
            except BaseException:
                pass
        raise _driver_error("authority_unavailable", operation, connection_usable=False, terminal=True) from None
    except BaseException as exc:
        for conn, _statements in probes:
            try:
                conn.rollback()
            except BaseException:
                pass
        code = "authority_unavailable" if sqlstate_of(exc) in {
            "42501", "28000", "3D000", "42P01", "42883", "0A000",
        } else "db_failure"
        raise _driver_error(code, operation, connection_usable=False, terminal=True) from None
    return str(writer[0])


def _check_payload(value: Any, *, operation: str) -> None:
    require_object(value, operation=operation)
    require_sql_body_limits(value, operation=operation)
    reject_sql_canonical_divergence(value, operation=operation)


def _finish_invalid() -> None:
    raise _driver_error("invalid_reply", FINISH_OPERATION)


def _finish_require(condition: bool) -> None:
    if not condition:
        _finish_invalid()


def _finish_digest(value: Any) -> str:
    try:
        return hashlib.sha256(canonical_json_bytes(value)).hexdigest()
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
    explicit legacy/no-V25 opt-in by the trusted composition root; that opt-in
    asserts the instance is isolated from any projection owner for the run.
    This class deliberately has no refresh, observe or step method and is not
    the RuntimeWorker's default DriverPort.
    """

    def __init__(self, connection: Any, observer: Any, *, lease_ms: int = 5000,
                 legacy_finish: bool = False) -> None:
        require_int_range(lease_ms, 1, 300000, operation=DRIVER_OPERATION)
        if type(legacy_finish) is not bool:
            raise _driver_error("invalid_request")
        self.connection = connection
        self.observer = observer
        self.lease_ms = lease_ms
        self.legacy_finish = legacy_finish
        self.session_user = _verify_driver_identity(connection, observer, operation=DRIVER_OPERATION)
        self._owner_thread = threading.get_ident()
        self._lock = threading.RLock()
        self._handles: dict[int, PreparedDriverHandle] = {}
        self._consumed: set[int] = set()
        self._quarantined: set[str] = set()
        self._discarded = False

    @property
    def connection_usable(self) -> bool:
        return not self._discarded and connection_is_open(self.connection)

    def _owner(self) -> None:
        if threading.get_ident() != self._owner_thread:
            raise _driver_error("invalid_handle")

    def _correlation(self, run_id: str) -> str:
        return hashlib.sha256(("m2d\0" + run_id).encode("ascii")).hexdigest()

    def _quarantine(self, run_id: str, exc: PortError) -> PortError:
        self._quarantined.add(run_id)
        return PortError(exc.code, exc.operation, correlation=self._correlation(run_id),
                         connection_usable=exc.connection_usable, terminal=exc.terminal)

    def _rollback(self, conn: Any, run_id: str) -> None:
        try:
            conn.rollback()
        except BaseException:
            self._discarded = True
            raise _driver_error("db_failure", connection_usable=False, terminal=True) from None
        if transaction_status(conn) != 0 or not connection_is_open(conn):
            self._discarded = True
            raise _driver_error("db_failure", connection_usable=False, terminal=True)

    def _commit(self, conn: Any, run_id: str, operation: str) -> None:
        try:
            conn.commit()
        except BaseException as exc:
            state = sqlstate_of(exc)
            definite = (state is not None and not state.startswith("08")
                        and connection_is_open(conn) and transaction_status(conn) == 0)
            if definite:
                raise _driver_error("db_failure", operation)
            self._discarded = True
            raise self._quarantine(run_id, _driver_error(
                "commit_unknown", operation, connection_usable=False, terminal=True))
        if transaction_status(conn) != 0:
            self._discarded = True
            raise self._quarantine(run_id, _driver_error(
                "commit_unknown", operation, connection_usable=False, terminal=True))

    def _read(self, run_id: str) -> tuple[list[Any], list[Any], dict[str, dict[str, Any]]]:
        """One READ ONLY observer snapshot, always ended before returning."""
        ensure_idle_connection(self.observer, operation=DRIVER_OPERATION, correlation=self._correlation(run_id))
        try:
            with self.observer.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                cursor.execute(DRIVER_READY_SQL, (self.session_user, run_id))
                ready = cursor.fetchall()
                cursor.execute(DRIVER_RECOVERY_SQL, (self.session_user, run_id))
                recovery = cursor.fetchall()
                contexts: dict[str, dict[str, Any]] = {}
                if type(ready) is list and type(recovery) is list and not recovery and len(ready) == 1:
                    candidate = ready[0]
                    if self._valid_ready(candidate, run_id):
                        cursor.execute(DRIVER_HISTORY_SQL, (run_id, candidate[0]))
                        contexts[candidate[0]] = self._context(candidate[0], candidate[3], candidate[4], cursor.fetchall())
            self.observer.rollback()
            if transaction_status(self.observer) != 0:
                raise _driver_error("db_failure")
            if type(ready) is not list or type(recovery) is not list:
                raise _driver_error("invalid_reply")
            return ready, recovery, contexts
        except PortError as exc:
            try:
                self.observer.rollback()
            except BaseException:
                self._discarded = True
                raise _driver_error("db_failure", connection_usable=False, terminal=True) from None
            if transaction_status(self.observer) != 0:
                self._discarded = True
                raise _driver_error("db_failure", connection_usable=False, terminal=True)
            raise PortError(exc.code, exc.operation, correlation=self._correlation(run_id)) from None
        except BaseException as exc:
            try:
                self.observer.rollback()
            except BaseException:
                self._discarded = True
                raise _driver_error("db_failure", connection_usable=False, terminal=True) from None
            code = classify_precommit_error(exc)
            if code == "authority_unavailable":
                raise _driver_error(code, connection_usable=False, terminal=True) from None
            raise _driver_error(code, correlation=self._correlation(run_id)) from None

    @staticmethod
    def _valid_ready(row: Any, run_id: str) -> bool:
        return (isinstance(row, (tuple, list)) and len(row) == 5
                and type(row[0]) is str and row[1] in DRIVER_KINDS
                and type(row[2]) is dict and type(row[3]) is dict
                and (row[4] is None or type(row[4]) is dict))

    @staticmethod
    def _valid_recovery(row: Any, run_id: str) -> bool:
        return (isinstance(row, (tuple, list)) and len(row) == 8
                and type(row[0]) is str and row[1] in DRIVER_KINDS
                and type(row[2]) is int and type(row[3]) is int
                and row[2] >= 1 and row[3] >= 1 and type(row[4]) is str
                and type(row[5]) is str and row[6] == run_id and row[7] == row[0])

    def _context(self, effect_id: str, run_input: Any, pending_steer: Any, rows: Any) -> dict[str, Any]:
        if type(rows) is not list or len(rows) > 64:
            raise _driver_error("invalid_reply")
        history = []
        for row in rows:
            if (not isinstance(row, (tuple, list)) or len(row) != 5
                    or type(row[0]) is not str or row[1] not in DRIVER_KINDS
                    or type(row[2]) is not str or type(row[3]) is not dict
                    or (row[4] is not None and type(row[4]) is not dict)):
                raise _driver_error("invalid_reply")
            history.append({"effect_id": row[0], "kind": row[1], "status": row[2],
                            "input": row[3], "outcome": row[4]})
        context = {"run_input": run_input, "pending_steer": pending_steer, "history": history}
        _check_payload(context, operation=DRIVER_OPERATION)
        return context

    def _advance(self, effect_id: str, envelope: Mapping[str, Any], run_id: str, operation: str) -> dict[str, Any]:
        require_object(dict(envelope), operation=operation)
        reject_sql_canonical_divergence(envelope, operation=operation)
        request = canonical_json_bytes(envelope)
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
        kind, parsed = _reply_union(reply, operation=operation)
        if kind == "reply" and parsed.get("effect_id") != effect_id:
            raise _driver_error("invalid_reply", operation)
        return parsed if kind == "reply" else {"error": {"code": parsed}}

    def prepare(self, dispatch: Mapping[str, Any]) -> dict[str, Any]:
        self._owner()
        request = require_object(dispatch, operation=DRIVER_OPERATION)
        require_exact_keys(request, {"run_id"}, operation=DRIVER_OPERATION)
        run_id = require_uuid_text(request["run_id"], operation=DRIVER_OPERATION)
        correlation = self._correlation(run_id)
        with self._lock:
            ensure_idle_connection(self.connection, operation=DRIVER_OPERATION, correlation=correlation, discarded=self._discarded)
            ensure_idle_connection(self.observer, operation=DRIVER_OPERATION, correlation=correlation)
            if run_id in self._quarantined:
                raise _driver_error("authority_unavailable", correlation=correlation, connection_usable=False, terminal=True)
            ready_rows, recovery_rows, contexts = self._read(run_id)
            if any(not self._valid_recovery(row, run_id) for row in recovery_rows):
                raise _driver_error("invalid_reply", correlation=correlation)
            if recovery_rows:
                # Multiple rows can be duplicate receipt joins or genuinely
                # ambiguous facts.  Neither is safe to turn into a dispatch.
                row = recovery_rows[0]
                recovery = ProjectionRecovery(run_id, row[0], row[1],
                                               {"attempt": row[2], "fence": row[3], "owner": row[4]})
                if len(recovery_rows) != 1:
                    raise _driver_error("invalid_reply", correlation=correlation)
                return {"disposition": "projection_only", "recovery": recovery}
            if not ready_rows:
                return {"disposition": "no_work"}
            if len(ready_rows) != 1 or not self._valid_ready(ready_rows[0], run_id):
                raise _driver_error("invalid_reply", correlation=correlation)
            row = ready_rows[0]
            effect_id, kind, effect_input, run_input, pending_steer = row
            _check_payload(effect_input, operation=DRIVER_OPERATION)
            context = contexts[effect_id]
            envelope = {"v": 1, "class": "claim", "claim": None, "body": {"lease_ms": self.lease_ms}}
            try:
                with self.connection.cursor() as cursor:
                    cursor.execute(CLAIM_LOCK_SQL)
                    if len(cursor.fetchall()) != 1:
                        raise _driver_error("invalid_reply")
                    cursor.execute(DRIVER_TARGET_SQL, (self.session_user, run_id, effect_id, kind))
                    targets = cursor.fetchall()
                if len(targets) != 1 or not isinstance(targets[0], (tuple, list)) or len(targets[0]) != 3:
                    # Another authorized driver won after the observer
                    # snapshot. End this lock-only transaction without a claim.
                    self.connection.rollback()
                    if transaction_status(self.connection) != 0:
                        raise _driver_error("db_failure")
                    return {"disposition": "no_work"}
                if targets[0][0] != effect_id or targets[0][1] != kind or targets[0][2] != effect_input:
                    raise _driver_error("invalid_reply", correlation=correlation)
                response = self._advance(effect_id, envelope, run_id, DRIVER_OPERATION)
            except PortError as exc:
                self._rollback(self.connection, run_id)
                if exc.code == "commit_unknown":
                    raise
                raise PortError(exc.code, exc.operation, correlation=correlation) from None
            except BaseException as exc:
                self._rollback(self.connection, run_id)
                raise _driver_error(classify_precommit_error(exc), correlation=correlation) from None
            if "error" in response:
                self._commit(self.connection, run_id, DRIVER_OPERATION)
                return {"disposition": "refused", "code": response["error"]["code"]}
            if response["disposition"] == "deferred":
                self._commit(self.connection, run_id, DRIVER_OPERATION)
                return {"disposition": "deferred"}
            claim = response["claim"]
            if response["disposition"] != "claimed" or claim["owner"] != self.session_user or response["input"] != effect_input:
                self._rollback(self.connection, run_id)
                raise _driver_error("invalid_reply", correlation=correlation)
            # A descriptor-bearing V25 execution contract is not losslessly
            # representable in the legacy GatewayDispatch consumer this slice.
            if "execution" in response:
                self._rollback(self.connection, run_id)
                raise _driver_error("unsupported", correlation=correlation)
            self._commit(self.connection, run_id, DRIVER_OPERATION)
            step = DriverStep(effect_id=effect_id, token=dict(claim), kind=kind,
                              input=effect_input, context=context)
            handle = PreparedDriverHandle(self, self._owner_thread, hashlib.sha256(
                ("handle\0" + run_id + "\0" + effect_id + "\0" + str(len(self._handles))).encode("ascii")
            ).digest(), run_id, effect_id, kind, dict(claim), step)
            self._handles[id(handle)] = handle
            return {"disposition": "prepared", "handle": handle,
                    "dispatch": GatewayDispatch(effect_id, run_id, kind, effect_input, context)}
        # All exits above publish only after the owned transaction has ended.

    def _handle(self, value: Any) -> PreparedDriverHandle:
        handle = self._handles.get(id(value))
        if (type(value) is not PreparedDriverHandle or handle is not value
                or handle._bridge is not self or handle._owner_thread != self._owner_thread
                or id(handle) in self._consumed):
            raise _driver_error("invalid_handle", FINISH_OPERATION)
        return handle

    @staticmethod
    def _validate_result(handle: PreparedDriverHandle, result: Any) -> None:
        if type(result) is not ExecutionResult:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if result.disposition not in {"responded_ok", "responded_error", "send_uncertain", "known_not_sent"}:
            raise _driver_error("unsupported", FINISH_OPERATION)
        if result.error is not None and type(result.error) is not dict:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if result.residual_debt is not None and type(result.residual_debt) is not dict:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        if result.disposition == "known_not_sent":
            if result.value is not None or result.error is not None:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            return
        if result.disposition == "send_uncertain":
            if result.value is not None:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            return
        if handle.kind == "model_call" and result.disposition == "responded_error":
            if not isinstance(result.error, dict) or type(result.error.get("code")) is not str:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            if result.value is not None and result.value != {}:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            return
        if type(result.value) is not dict:
            raise _driver_error("invalid_request", FINISH_OPERATION)
        _check_payload(result.value, operation=FINISH_OPERATION)
        if handle.kind == "model_call":
            if result.disposition == "responded_ok":
                # The frozen G2 model result contract is checked here rather
                # than allowing worker's Mapping fallback to manufacture data.
                if set(result.value) != {"text", "tool_calls", "interaction", "final", "usage"}:
                    raise _driver_error("invalid_request", FINISH_OPERATION)
                if (type(result.value["text"]) is not str or type(result.value["tool_calls"]) is not list
                        or type(result.value["final"]) is not bool
                        or (result.value["interaction"] is not None and type(result.value["interaction"]) is not dict)
                        or (result.value["usage"] is not None and type(result.value["usage"]) is not dict)):
                    raise _driver_error("invalid_request", FINISH_OPERATION)
        else:
            if set(result.value) != {"status", "output", "usage"} or type(result.value["output"]) is not dict:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            if result.value["usage"] is not None and type(result.value["usage"]) is not dict:
                raise _driver_error("invalid_request", FINISH_OPERATION)
            if result.disposition == "responded_ok" and result.value.get("status") != "ok":
                raise _driver_error("invalid_request", FINISH_OPERATION)
            if result.disposition == "responded_error" and result.value.get("status") != "error":
                raise _driver_error("invalid_request", FINISH_OPERATION)

    def _validate_finish_state(self, handle: PreparedDriverHandle, outcome: Mapping[str, Any],
                               response: Mapping[str, Any]) -> None:
        """Compare the normalized writer reply with protected transaction-local facts."""
        with self.connection.cursor() as cursor:
            cursor.execute(DRIVER_FINISH_EFFECT_SQL, (handle.effect_id,))
            effect_rows = cursor.fetchall()
            cursor.execute(DRIVER_FINISH_SUCCESSORS_SQL, (handle.effect_id,))
            successor_rows = cursor.fetchall()
            cursor.execute(DRIVER_FINISH_PINS_SQL, (handle.run_id,))
            pin_rows = cursor.fetchall()
        if type(effect_rows) is not list or len(effect_rows) != 1:
            _finish_invalid()
        row = effect_rows[0]
        if not isinstance(row, (tuple, list)) or len(row) != 23:
            _finish_invalid()
        for index in (0, 1, 2, 3, 21, 22):
            _finish_uuid(row[index])
        _finish_require(row[0] == handle.effect_id)
        _finish_require(row[1] == handle.run_id)
        _finish_require(row[2] == row[21] and row[3] == row[22])
        _finish_require(row[4] == handle.kind)
        _finish_require(type(row[6]) is dict and row[6] == handle.step.input)
        _finish_require(row[7] == _finish_digest(row[6]))
        _finish_require(row[10] == handle.token["attempt"] and row[11] == handle.token["fence"])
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

        pins = _finish_validate_pin_rows(pin_rows, handle.run_id)
        _finish_validate_pin_ref(handle.step.input, pins, active=False)

        if "error" in response:
            # A domain refusal is valid only if the protected row is still the
            # exact pre-settlement claim.  An error substituted after a real
            # settlement must roll back rather than publish a false refusal.
            _finish_require(row[5] == "claimed")
            _finish_require(row[8] is None and row[9] is None)
            _finish_require(row[12] == handle.token["owner"])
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
        _finish_require(response.get("effect_id") == handle.effect_id)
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
            _finish_successor_input(child[2], child[4], handle.run_id)
            _finish_require(child[5] == _finish_digest(child[4]))
            _finish_require(child[6] == handle.run_id)
            _finish_require(child[7] == row[2] and child[8] == row[3])
            _finish_require(child[9] == row[15])
            _finish_require(child_id == _finish_successor_id(row[15], handle.effect_id, child[1], child[2]))
            _finish_validate_pin_ref(child[4], pins, active=True)
            ordered.append((child[1], child_id))
        ordered.sort()
        _finish_require(response["emitted"] == [child_id for _ordinal, child_id in ordered])
        if row[16] in {"terminal_success", "terminal_failure"}:
            _finish_require(not ordered)

    def finish(self, result: Mapping[str, Any]) -> dict[str, Any]:
        self._owner()
        request = require_object(result, operation=FINISH_OPERATION)
        require_exact_keys(request, {"handle", "result"}, operation=FINISH_OPERATION)
        if not self.legacy_finish:
            raise _driver_error("unsupported", FINISH_OPERATION)
        handle = self._handle(request["handle"])
        with self._lock:
            handle = self._handle(request["handle"])
            self._consumed.add(id(handle))
            self._validate_result(handle, request["result"])
            correlation = self._correlation(handle.run_id)
            ensure_idle_connection(self.connection, operation=FINISH_OPERATION, correlation=correlation, discarded=self._discarded)
            if handle.run_id in self._quarantined:
                raise _driver_error("authority_unavailable", FINISH_OPERATION, correlation=correlation,
                                    connection_usable=False, terminal=True)
            actual = request["result"]
            ensure_idle_connection(self.observer, operation=FINISH_OPERATION, correlation=correlation)
            if actual.disposition == "known_not_sent":
                # No settle SQL at all.  Consuming the capability is permanent;
                # SQL's claim remains and GC-08 must use durable V25 evidence.
                return {"disposition": "unsupported"}
            try:
                step = handle.step
                # Strict validation above makes every helper branch explicit.
                outcome = settlement_envelope(step, actual)
                require_exact_keys(outcome, {"v", "class", "claim", "body"}, operation=FINISH_OPERATION)
                if outcome["claim"] != handle.token or outcome["body"].get("kind") != handle.kind:
                    raise _driver_error("invalid_request", FINISH_OPERATION)
                expected_class = {"responded_ok": "success", "responded_error": "failure",
                                  "send_uncertain": "unknown"}[actual.disposition]
                if outcome["class"] != expected_class:
                    raise _driver_error("invalid_request", FINISH_OPERATION)
                if expected_class == "unknown" and set(outcome["body"]) != {"kind"}:
                    raise _driver_error("invalid_request", FINISH_OPERATION)
                require_sql_body_limits(outcome, operation=FINISH_OPERATION)
                reject_sql_canonical_divergence(outcome, operation=FINISH_OPERATION)
                with self.connection.cursor() as cursor:
                    cursor.execute(CLAIM_LOCK_SQL)
                    if len(cursor.fetchall()) != 1:
                        raise _driver_error("invalid_reply", FINISH_OPERATION)
                    cursor.execute(DRIVER_FINISH_TARGET_SQL, (
                        self.session_user, handle.run_id, handle.effect_id, handle.kind,
                        handle.token["attempt"], handle.token["fence"], handle.token["owner"],
                    ))
                    targets = cursor.fetchall()
                if len(targets) != 1 or tuple(targets[0]) != (handle.effect_id, handle.kind):
                    raise _driver_error("invalid_reply", FINISH_OPERATION, correlation=correlation)
                response = self._advance(handle.effect_id, outcome, handle.run_id, FINISH_OPERATION)
                self._validate_finish_state(handle, outcome, response)
            except PortError as exc:
                self._rollback(self.connection, handle.run_id)
                if exc.code == "commit_unknown":
                    raise
                raise PortError(exc.code, exc.operation, correlation=correlation) from None
            except BaseException as exc:
                self._rollback(self.connection, handle.run_id)
                code = "invalid_request" if isinstance(exc, (TypeError, ValueError)) else classify_precommit_error(exc)
                raise _driver_error(code, FINISH_OPERATION, correlation=correlation) from None
            if "error" in response:
                self._commit(self.connection, handle.run_id, FINISH_OPERATION)
                return {"disposition": "refused", "code": response["error"]["code"]}
            if response["disposition"] not in {"committed", "replay"}:
                self._rollback(self.connection, handle.run_id)
                raise _driver_error("invalid_reply", FINISH_OPERATION, correlation=correlation)
            self._commit(self.connection, handle.run_id, FINISH_OPERATION)
            return {"disposition": "settled", "receipt": response}


__all__ = ["CordisSqlDriver", "SqlCordisDriverPort", "PreparedDriverHandle",
           "ProjectionRecovery", "DRIVER_OPERATION", "FINISH_OPERATION"]
