"""PostgreSQL LedgerPort for V29 G3.

The port is deliberately thin: every method runs one SQL statement inside the caller's
transaction, so a caller that rolls back leaves no ledger trace, and no method opens a
connection of its own.  The obligation service owns the semantics; this module only
maps them onto the v29_exec tables.

`v29/exec/schema_v2_adaptations.sql` is the writer of obligation *state*. The port may
read that state and may write only the append-only evidence rows a run needs.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Protocol


class LedgerPort(Protocol):
    """The operations the owner runtime needs from a durable ledger."""

    def current_fence(self, owner_id: str) -> str | None: ...

    def record_record(self, execution_id: str, attempt: int) -> dict[str, Any] | None: ...

    def obligation_state(self, obligation_id: str) -> dict[str, Any] | None: ...

    def append_evidence(self, execution_id: str, evidence_ref: str, attempt: int,
                        outcome: str, outcome_digest: str, committed_at_ms: int) -> None: ...


class PgLedgerPort:
    """A LedgerPort over an already-open connection.

    The connection is supplied by the caller and is never committed here: the caller
    owns the transaction boundary, which is what keeps external IO out of the database
    transaction.
    """

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def current_fence(self, owner_id: str) -> str | None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT fence FROM v29_exec.owner_incarnations "
                " WHERE owner_id = %s AND termination_evidence IS NULL "
                " ORDER BY owner_generation DESC LIMIT 1",
                (owner_id,),
            )
            row = cursor.fetchone()
        return None if row is None else str(row[0])

    def record_record(self, execution_id: str, attempt: int) -> dict[str, Any] | None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT execution_id, attempt, idempotency_key, original_fence "
                "  FROM v29_exec.execution_records "
                " WHERE execution_id = %s AND attempt = %s",
                (execution_id, attempt),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {"execution_id": row[0], "attempt": row[1],
                "idempotency_key": row[2], "original_fence": row[3]}

    def obligation_state(self, obligation_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT obligation_id, state, generation, external_execution_id, attribution_state "
                "  FROM v29_exec.external_obligations WHERE obligation_id = %s",
                (obligation_id,),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {"obligation_id": row[0], "state": row[1], "generation": row[2],
                "external_execution_id": row[3], "attribution_state": row[4]}

    def append_evidence(self, execution_id: str, evidence_ref: str, attempt: int,
                        outcome: str, outcome_digest: str, committed_at_ms: int) -> None:
        """Append one visible outcome receipt carrying the evidence reference.

        `outcome_receipts` is append-only by construction: the row is written once per
        (execution_id, attempt) and never updated, so a second append for the same key
        is a ledger conflict rather than a silent overwrite.
        """
        import json as _json
        import uuid as _uuid

        with self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.outcome_receipts "
                "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, "
                " evidence_refs, visible, committed_at_ms) "
                "VALUES (%s, %s, %s, %s, %s, %s::jsonb, true, %s)",
                (str(_uuid.uuid4()), execution_id, attempt, outcome, outcome_digest,
                 _json.dumps([evidence_ref]), committed_at_ms),
            )


__all__ = ["LedgerPort", "PgLedgerPort"]

# ---------------------------------------------------------------------------
# D-G3-01 permit authority adapter.
#
# These helpers are the PostgreSQL half of the native LedgerPort.  They never
# open a transaction and never decide commit/rollback themselves: native.py
# owns exactly one short transaction around one call.  No permit identifier or
# permit-shaped value is accepted, stored, or returned here.
# ---------------------------------------------------------------------------

WIRE_SCHEMA = "v29-exec-owner-port/v1"


def canonical_json_bytes(value) -> bytes:
    """Canonical strict-JSON-compatible bytes for the values this port uses."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _ms_now(cursor):
    cursor.execute("SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint")
    return int(cursor.fetchone()[0])


def _reply(status: str, facts=None, reason=None):
    return {"schema": WIRE_SCHEMA, "status": status, "reason": reason, "facts": facts or {}}


def _record_canonical_from_row(row) -> dict:
    (execution_id, attempt, idempotency_key, original_fence, original_owner,
     artifact_digest, artifact_mode, runtime_digest, approval_id, descriptor_digest,
     input_sha, budget, deadline, retry_policy) = row
    return {
        "artifact_ref": {
            "approval_id": approval_id,
            "artifact_digest": artifact_digest,
            "artifact_mode": artifact_mode,
            "descriptor_digest": descriptor_digest,
            "runtime_digest": runtime_digest,
        },
        "attempt": int(attempt),
        "budget": budget,
        "deadline": deadline,
        "execution_id": execution_id,
        "idempotency_key": idempotency_key,
        "input_bytes_sha256": input_sha,
        "original_fence": original_fence,
        "original_owner": original_owner,
        "retry_policy": retry_policy,
    }


def record_ticket_digest(record: dict) -> str:
    return sha256_hex(b"v25.ticket.v1\0" + canonical_json_bytes(record))


def outcome_digest(outcome: str, response_digest=None, manual_debt=False, residual_debt=False) -> str:
    value = {
        "manual_debt": bool(manual_debt),
        "outcome": outcome,
        "residual_debt": bool(residual_debt),
        "response_digest": response_digest,
        "schema_version": "v25-outcome-record-v1",
    }
    return sha256_hex(b"v25.outcome.v1\0" + canonical_json_bytes(value))


def evidence_from_canonical(evidence: dict) -> dict:
    interval = evidence["ledger_time_interval"]
    return {
        "execution_id": evidence["execution_id"],
        "attempt": int(evidence["attempt"]),
        "schema_version": evidence["schema_version"],
        "idempotency_key": evidence["idempotency_key"],
        "original_fence": evidence["original_fence"],
        "current_fence": evidence["current_fence"],
        "ticket_digest": evidence["ticket_digest"],
        "boundary_id": evidence["boundary_id"] or None,
        "observation": evidence["observation"],
        "response_digest": evidence["response_digest"],
        "wire_sha256": evidence["wire_sha256"],
        "monotonic_ms": int(evidence["monotonic_ms"]),
        "ledger_time_lower_bound_ms": interval.get("lower_bound_ms"),
        "ledger_time_upper_bound_ms": int(interval["upper_bound_ms"]),
        "exit_code": evidence.get("exit_code"),
        "signal": evidence.get("signal"),
        "timed_out": evidence.get("timed_out"),
        "stderr_truncated": evidence.get("stderr_truncated"),
        "cleanup_status": evidence["cleanup_status"],
        "manual_debt": bool(evidence["manual_debt"]),
        "residual_debt": evidence.get("residual_debt"),
        "artifact_digest": evidence["artifact_digest"],
        "runtime_digest": evidence["runtime_digest"],
    }


class PermitSqlAdapter:
    """SQL semantics for the native V25 LedgerPort.

    Every public method assumes the caller has already begun the sole transaction
    for this callback.  Methods return a closed response dictionary; SQL exceptions
    propagate to that caller, which rolls back and classifies the outcome.
    """

    RECORD_COLUMNS = (
        "execution_id, attempt, idempotency_key, original_fence, original_owner, "
        "artifact_digest, artifact_mode, runtime_digest, approval_id, descriptor_digest, "
        "input_bytes_sha256, budget, deadline, retry_policy"
    )

    def _active_owner(self, cursor, owner: str, fence: str, lock: str = "FOR SHARE"):
        cursor.execute(
            "SELECT owner_id, fence, owner_generation, admit_after_ms, max_action_deadline_ms "
            "  FROM v29_exec.owner_incarnations "
            " WHERE owner_id = %s AND termination_evidence IS NULL " + lock,
            (owner,))
        row = cursor.fetchone()
        if row is None or row[1] != fence:
            return None
        return row

    def _obligation(self, cursor, execution_id: str):
        cursor.execute(
            "SELECT obligation_id, state, generation FROM v29_exec.external_obligations "
            " WHERE external_execution_id = %s FOR UPDATE", (execution_id,))
        return cursor.fetchone()

    def _service_call(self, cursor, method: str, obligation_id: str,
                      expected_generation: int, request_key: str, extra=None):
        payload = {"obligation_id": str(obligation_id), "expected_version": int(expected_generation)}
        if extra:
            payload.update(extra)
        envelope = {
            "schema": "v29-exec-seam/v1", "v": 1, "principal": "v29-owner",
            "request_key": request_key, "method": method, "payload": payload,
        }
        cursor.execute(
            "SELECT v29_exec.obligation_" + method + "(%s::bytea)",
            (canonical_json_bytes(envelope),))
        raw = cursor.fetchone()[0]
        if isinstance(raw, memoryview):
            raw = raw.tobytes()
        elif isinstance(raw, str):
            raw = raw.encode()
        return json.loads(bytes(raw).decode("utf-8"))

    def _service_success(self, response):
        return response.get("schema") == "v29-exec-obligation-response/v1" and response.get("disposition") == "committed"

    def claim(self, request: dict):
        record = request["record"]
        auth = request["auth"]
        execution_id = record["execution_id"]
        attempt = int(record["attempt"])
        digest = record_ticket_digest(record)
        facts = {
            "execution_id": execution_id, "attempt": attempt, "ticket_digest": digest,
            "fence": auth["current_fence"], "authorization_expiry_ms": "0",
            "obligation_generation": None,
        }
        if digest != request["ticket_digest"]:
            return _reply("Invalid", reason="ticket_digest_mismatch")
        with self_connection_cursor(self) as cursor:
            owner = self._active_owner(cursor, auth["owner"], auth["current_fence"])
            if owner is None:
                return _reply("Invalid", reason="stale_owner")
            if record["original_owner"] != auth["owner"] or record["original_fence"] != auth["current_fence"]:
                return _reply("Invalid", reason="original_owner_mismatch")
            admit_after = int(owner[3])
            obligation_generation = None
            obligation_id = None
            obligation_required = bool(request.get("obligation_required"))
            if obligation_required or request.get("expected_obligation_generation") is not None:
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Invalid", reason="missing_obligation")
                obligation_id, state, generation = obligation
                expected = int(request.get("expected_obligation_generation") or generation)
            cursor.execute(
                "SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s",
                (execution_id, attempt))
            if cursor.fetchone() is not None:
                return _reply("Invalid", reason="intent_already_exists")
            cursor.execute(
                "SELECT execution_id, attempt FROM v29_exec.execution_records WHERE ticket_digest = %s",
                (digest,))
            collision = cursor.fetchone()
            if collision is not None:
                return _reply("Invalid", reason="identity_conflict")
            if obligation_id is not None:
                expected = int(request.get("expected_obligation_generation") or 0)
                if state != "planned" or int(generation) != expected:
                    return _reply("Invalid", reason="stale_obligation_generation")
                cursor.execute(
                    "UPDATE v29_exec.external_obligations "
                    "   SET generation = generation + 1, updated_at = clock_timestamp() "
                    " WHERE obligation_id = %s AND generation = %s AND state = 'planned'",
                    (obligation_id, expected))
                if cursor.rowcount != 1:
                    return _reply("Invalid", reason="stale_obligation_generation")
                obligation_generation = expected + 1
            cursor.execute(
                "WITH sample AS (SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint AS now_ms) "
                "SELECT now_ms, now_ms + %s::bigint FROM sample", (int(owner[4]),))
            now_ms, expiry = (int(value) for value in cursor.fetchone())
            if now_ms < admit_after:
                return _reply("Invalid", reason="stale_owner")
            artifact = record["artifact_ref"]
            cursor.execute(
                "INSERT INTO v29_exec.execution_records ("
                + self.RECORD_COLUMNS.replace("input_bytes_sha256, budget", "input_bytes_sha256, budget")
                + ", ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,'CLAIMED',NULL,NULL,%s,%s) "
                "ON CONFLICT (execution_id, attempt) DO NOTHING RETURNING execution_id",
                (execution_id, attempt, record["idempotency_key"], record["original_fence"],
                 record["original_owner"], artifact["artifact_digest"], artifact["artifact_mode"],
                 artifact["runtime_digest"], artifact["approval_id"], artifact["descriptor_digest"],
                 record["input_bytes_sha256"], canonical_json_bytes(record["budget"]).decode(),
                 canonical_json_bytes(record["deadline"]).decode(),
                 canonical_json_bytes(record["retry_policy"]).decode(), digest, now_ms, now_ms))
            if cursor.rowcount != 1:
                return _reply("Invalid", reason="intent_already_exists")
            facts["authorization_expiry_ms"] = str(expiry)
            facts["obligation_generation"] = None if obligation_generation is None else str(obligation_generation)
            return _reply("Committed", facts)

    def boundary(self, request: dict):
        execution_id = request["execution_id"]
        attempt = int(request["attempt"])
        digest = request["ticket_digest"]
        write = bool(request.get("boundary_write"))
        with self_connection_cursor(self) as cursor:
            cursor.execute(
                "SELECT boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, "
                "       authorization_expiry_ms FROM v29_exec.dispatch_boundaries "
                " WHERE execution_id = %s AND attempt = %s", (execution_id, attempt))
            existing = cursor.fetchone()
            if existing is not None and str(existing[3]) == digest:
                return _reply("Replay", self._boundary_facts(existing))
            if not write:
                return _reply("Conflict", reason="missing_outstanding_authority")
            owner = self._active_owner(cursor, request["owner"], request["fence"], "FOR SHARE NOWAIT")
            if owner is None:
                return _reply("Conflict", reason="stale_fence")
            obligation_generation = None
            obligation = None
            if request.get("obligation_generation") is not None:
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Conflict", reason="missing_obligation")
            cursor.execute(
                "SELECT " + self.RECORD_COLUMNS + ", ticket_digest, core_state "
                "  FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s FOR UPDATE NOWAIT",
                (execution_id, attempt))
            row = cursor.fetchone()
            if row is None:
                return _reply("Conflict", reason="missing_intent")
            if row[14] != digest:
                return _reply("Conflict", reason="ticket_digest_mismatch")
            if row[15] != "CLAIMED":
                return _reply("Conflict", reason="intent_not_claimed")
            now_ms = _ms_now(cursor)
            expiry = int(request["authorization_expiry_ms"])
            if expiry < now_ms:
                return _reply("Conflict", reason="authorization_expired")
            cursor.execute(
                "WITH updated AS ("
                " UPDATE v29_exec.execution_records SET core_state = 'DISPATCHED', updated_at_ms = %s "
                " WHERE execution_id = %s AND attempt = %s AND core_state = 'CLAIMED' AND ticket_digest = %s "
                " RETURNING execution_id, attempt, ticket_digest) "
                "INSERT INTO v29_exec.dispatch_boundaries "
                "(boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, authorization_expiry_ms) "
                "SELECT 'boundary-' || gen_random_uuid()::text, execution_id, attempt, ticket_digest, %s, %s, %s "
                "  FROM updated RETURNING boundary_id, execution_id, attempt, ticket_digest, fence, "
                "committed_at_ms, authorization_expiry_ms",
                (now_ms, execution_id, attempt, digest, request["fence"], now_ms, expiry))
            inserted = cursor.fetchone()
            if inserted is None:
                return _reply("Conflict", reason="intent_not_claimed")
            if request.get("obligation_generation") is not None:
                expected = int(request["obligation_generation"])
                response = self._service_call(
                    cursor, "mark_boundary_committed", str(obligation[0]), expected,
                    execution_id + "/boundary/" + str(attempt), {"boundary_ref": str(inserted[0])})
                if not self._service_success(response):
                    raise ObligationRefusal("boundary_obligation_refused")
                obligation_generation = str(expected + 1)
            facts = self._boundary_facts(inserted)
            facts["obligation_generation"] = obligation_generation
            return _reply("Committed", facts)

    def _boundary_facts(self, row):
        return {
            "boundary_id": str(row[0]), "execution_id": str(row[1]), "attempt": int(row[2]),
            "ticket_digest": str(row[3]), "fence": str(row[4]),
            "committed_at_ms": str(int(row[5])), "authorization_expiry_ms": str(int(row[6])),
            "obligation_generation": None,
        }

    def reread_record(self, request: dict):
        execution_id = request["execution_id"]
        attempt = int(request["attempt"])
        with self_connection_cursor(self) as cursor:
            cursor.execute(
                "SELECT " + self.RECORD_COLUMNS + ", ticket_digest, core_state, outcome, outcome_digest "
                "  FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s",
                (execution_id, attempt))
            row = cursor.fetchone()
        if row is None:
            return _reply("Missing")
        record = _record_canonical_from_row(row[:14])
        facts = {"record": record, "core_state": row[15], "outcome": row[16], "outcome_digest": row[17],
                 "ticket_digest": row[14]}
        if record_ticket_digest(record) != row[14]:
            return _reply("Corrupt", facts, reason="ticket_digest_mismatch")
        return _reply("Committed", facts)

    def reread_boundary(self, request: dict):
        with self_connection_cursor(self) as cursor:
            cursor.execute(
                "SELECT boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, "
                "       authorization_expiry_ms FROM v29_exec.dispatch_boundaries "
                " WHERE execution_id = %s AND attempt = %s",
                (request["execution_id"], int(request["attempt"])))
            row = cursor.fetchone()
        if row is None:
            return _reply("Missing")
        return _reply("Committed", self._boundary_facts(row))

    def revalidate(self, request: dict):
        record = request["record"]
        auth = request["auth"]
        execution_id = record["execution_id"]
        attempt = int(record["attempt"])
        with self_connection_cursor(self) as cursor:
            if self._active_owner(cursor, auth["owner"], auth["current_fence"]) is None:
                return _reply("Invalid", reason="stale_owner")
            cursor.execute(
                "SELECT " + self.RECORD_COLUMNS + ", ticket_digest, core_state "
                "  FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s",
                (execution_id, attempt))
            row = cursor.fetchone()
            if row is None:
                return _reply("Invalid", reason="missing_record")
            stored = _record_canonical_from_row(row[:14])
            if stored != record or record_ticket_digest(stored) != row[14]:
                return _reply("Invalid", reason="record_identity_conflict")
            cursor.execute(
                "SELECT authorization_expiry_ms FROM v29_exec.dispatch_boundaries "
                " WHERE execution_id = %s AND attempt = %s AND ticket_digest = %s",
                (execution_id, attempt, row[14]))
            boundary = cursor.fetchone()
            if boundary is None:
                return _reply("Invalid", reason="missing_boundary")
            obligation_generation = None
            if request.get("advance_executing"):
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Invalid", reason="missing_obligation")
                expected = int(request["obligation_generation"])
                response = self._service_call(
                    cursor, "mark_executing", str(obligation[0]), expected,
                    execution_id + "/executing/" + str(attempt))
                if not self._service_success(response):
                    raise ObligationRefusal("executing_obligation_refused")
                obligation_generation = str(expected + 1)
            return _reply("Valid", {
                "authorization_expiry_ms": str(int(boundary[0])),
                "obligation_generation": obligation_generation,
            })

    def settle(self, request: dict):
        identity = request["identity"]
        auth = request["auth"]
        execution_id = identity["execution_id"]
        attempt = int(identity["attempt"])
        outcome = request["outcome"]
        supplied_digest = request["outcome_digest"]
        with self_connection_cursor(self) as cursor:
            if self._active_owner(cursor, auth["owner"], auth["current_fence"]) is None:
                return _reply("StaleOwner", reason="stale_owner")
            cursor.execute(
                "SELECT " + self.RECORD_COLUMNS + ", ticket_digest, core_state, outcome, outcome_digest "
                "  FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s FOR UPDATE",
                (execution_id, attempt))
            row = cursor.fetchone()
            if row is None:
                return _reply("Conflict", reason="missing_original")
            record = _record_canonical_from_row(row[:14])
            if (record["idempotency_key"], record["original_fence"]) != (identity["idempotency_key"], identity["original_fence"]):
                return _reply("Conflict", reason="original_identity_conflict")
            cursor.execute(
                "SELECT sr.settle_receipt_id, sr.execution_id, sr.attempt, sr.ticket_digest, sr.outcome, "
                "       sr.outcome_digest, sr.fence, sr.committed_at_ms, sr.outcome_receipt_id "
                "  FROM v29_exec.settle_receipts sr WHERE sr.execution_id = %s AND sr.attempt = %s",
                (execution_id, attempt))
            existing = cursor.fetchone()
            if existing is not None:
                if existing[4] == outcome and existing[5] == supplied_digest:
                    return _reply("Replay", self._settle_facts(existing))
                return _reply("Conflict", reason="settle_outcome_conflict")
            state = row[15]
            if state == "RECEIPTED" and (row[16] != outcome or row[17] != supplied_digest):
                return _reply("Conflict", reason="settle_outcome_mismatch")
            cursor.execute(
                "SELECT outcome_receipt_id, outcome, outcome_digest, response_digest, manual_debt, residual_debt "
                "  FROM v29_exec.outcome_receipts WHERE execution_id = %s AND attempt = %s AND visible = true",
                (execution_id, attempt))
            visible = cursor.fetchone()
            if visible is None or visible[1] != outcome or visible[2] != supplied_digest:
                return _reply("Conflict", reason="outcome_receipt_missing")
            if state == "RECEIPTED":
                pass
            elif state == "CLAIMED" and outcome == "known_not_sent":
                cursor.execute(
                    "SELECT 1 FROM v29_exec.dispatch_boundaries WHERE execution_id = %s AND attempt = %s",
                    (execution_id, attempt))
                if cursor.fetchone() is not None:
                    return _reply("Conflict", reason="boundary_already_committed")
                cursor.execute(
                    "SELECT 1 FROM v29_exec.evidence_index WHERE execution_id = %s AND attempt = %s "
                    " AND observation = 'known_not_sent' AND visibility = 'visible' AND boundary_id IS NULL",
                    (execution_id, attempt))
                if cursor.fetchone() is None:
                    return _reply("Conflict", reason="pre_dispatch_evidence_missing")
            else:
                return _reply("Conflict", reason="not_settleable")
            now_ms = _ms_now(cursor)
            cursor.execute(
                "INSERT INTO v29_exec.settle_receipts "
                "(settle_receipt_id, outcome_receipt_id, execution_id, attempt, ticket_digest, outcome, "
                " outcome_digest, fence, committed_at_ms) "
                "VALUES ('settle-' || gen_random_uuid()::text, %s, %s, %s, %s, %s, %s, %s, %s)",
                (visible[0], execution_id, attempt, row[14], outcome, supplied_digest, auth["current_fence"], now_ms))
            cursor.execute(
                "UPDATE v29_exec.execution_records SET core_state = 'SETTLED', outcome = %s, outcome_digest = %s, updated_at_ms = %s "
                " WHERE execution_id = %s AND attempt = %s",
                (outcome, supplied_digest, now_ms, execution_id, attempt))
            if cursor.rowcount != 1:
                return _reply("Conflict", reason="not_settleable")
            facts = {
                "receipt_id": "settled", "execution_id": execution_id, "attempt": attempt,
                "ticket_digest": row[14], "outcome": outcome, "outcome_digest": supplied_digest,
                "fence": auth["current_fence"], "committed_at_ms": str(now_ms),
            }
            cursor.execute(
                "SELECT settle_receipt_id, execution_id, attempt, ticket_digest, outcome, outcome_digest, fence, committed_at_ms, outcome_receipt_id "
                "  FROM v29_exec.settle_receipts WHERE execution_id = %s AND attempt = %s",
                (execution_id, attempt))
            facts = self._settle_facts(cursor.fetchone())
            if request.get("obligation_generation") is not None:
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Conflict", reason="missing_obligation")
                expected = int(request["obligation_generation"])
                response = self._service_call(
                    cursor, "mark_settled", str(obligation[0]), expected,
                    execution_id + "/settled/" + str(attempt))
                if not self._service_success(response):
                    raise ObligationRefusal("settle_obligation_refused")
                facts["obligation_generation"] = str(expected + 1)
            else:
                facts["obligation_generation"] = None
            return _reply("Committed", facts)

    def _settle_facts(self, row):
        return {
            "receipt_id": str(row[0]), "execution_id": str(row[1]), "attempt": int(row[2]),
            "ticket_digest": str(row[3]), "outcome": str(row[4]), "outcome_digest": str(row[5]),
            "fence": str(row[6]), "committed_at_ms": str(int(row[7])),
            "obligation_generation": None,
        }

    def record_outcome(self, request: dict):
        """Append one typed evidence index row, one visible outcome receipt, and RECEIPTED.

        This is the owner outcome handoff; it is still inside the same callback-owned
        transaction as every other ledger fact.  A known_not_sent outcome records the
        receipt but leaves core state CLAIMED for the Claimed+PreDispatchFailureNoAction
        settlement path.
        """
        evidence_input = request["evidence"]
        evidence = evidence_from_canonical(evidence_input)
        outcome = request["outcome"]
        response_digest = evidence.get("response_digest")
        manual = evidence["manual_debt"]
        residual = evidence["residual_debt"] is not None
        digest = outcome_digest(outcome, response_digest, manual, residual)
        with self_connection_cursor(self) as cursor:
            now_ms = _ms_now(cursor)
            cursor.execute(
                "INSERT INTO v29_exec.evidence_index ("
                "evidence_id, execution_id, attempt, schema_version, idempotency_key, original_fence, current_fence, "
                "ticket_digest, boundary_id, observation, response_digest, wire_sha256, monotonic_ms, "
                "ledger_time_lower_bound_ms, ledger_time_upper_bound_ms, exit_code, signal, timed_out, "
                "stderr_truncated, cleanup_status, manual_debt, residual_debt, artifact_digest, runtime_digest, "
                "cas_object_digest, cas_offset, cas_length, visibility, retention_class, settlement_state) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,'visible','R3 observation JSONL','pending') "
                "ON CONFLICT (evidence_id) DO NOTHING",
                (str(request["evidence_id"]), evidence["execution_id"], evidence["attempt"], evidence["schema_version"],
                 evidence["idempotency_key"], evidence["original_fence"], evidence["current_fence"], evidence["ticket_digest"],
                 evidence["boundary_id"], evidence["observation"], evidence["response_digest"], evidence["wire_sha256"],
                 evidence["monotonic_ms"], evidence["ledger_time_lower_bound_ms"], evidence["ledger_time_upper_bound_ms"],
                 evidence["exit_code"], evidence["signal"], evidence["timed_out"], evidence["stderr_truncated"],
                 evidence["cleanup_status"], evidence["manual_debt"], evidence["residual_debt"], evidence["artifact_digest"],
                 evidence["runtime_digest"]))
            cursor.execute(
                "INSERT INTO v29_exec.outcome_receipts "
                "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest, manual_debt, "
                " residual_debt, evidence_refs, visible, committed_at_ms) "
                "VALUES ('outcome-' || gen_random_uuid()::text, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, true, %s) "
                "ON CONFLICT (execution_id, attempt) DO NOTHING",
                (evidence["execution_id"], evidence["attempt"], outcome, digest, response_digest, manual, residual,
                 canonical_json_bytes([str(request["evidence_id"])]).decode(), now_ms))
            if outcome == "known_not_sent":
                cursor.execute(
                    "SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s AND core_state = 'CLAIMED'",
                    (evidence["execution_id"], evidence["attempt"]))
                if cursor.fetchone() is None:
                    return _reply("Conflict", reason="not_settleable")
            else:
                cursor.execute(
                    "UPDATE v29_exec.execution_records SET core_state = 'RECEIPTED', outcome = %s, outcome_digest = %s, updated_at_ms = %s "
                    " WHERE execution_id = %s AND attempt = %s AND core_state = 'DISPATCHED'",
                    (outcome, digest, now_ms, evidence["execution_id"], evidence["attempt"]))
                if cursor.rowcount != 1:
                    return _reply("Conflict", reason="not_receiptable")
            if request.get("obligation_generation") is not None:
                obligation = self._obligation(cursor, evidence["execution_id"])
                if obligation is None:
                    return _reply("Conflict", reason="missing_obligation")
                expected = int(request["obligation_generation"])
                response = self._service_call(
                    cursor, "mark_evidence_ready", str(obligation[0]), expected,
                    evidence["execution_id"] + "/evidence/" + str(evidence["attempt"]),
                    {"evidence_ref": str(request["evidence_id"])})
                if not self._service_success(response):
                    raise ObligationRefusal("evidence_obligation_refused")
            return _reply("Committed", {
                "outcome_digest": digest, "evidence_id": str(request["evidence_id"]),
                "obligation_generation": None if request.get("obligation_generation") is None else str(int(request["obligation_generation"]) + 1),
            })

    def reconcile(self, request: dict):
        identity = request["identity"]
        auth = request["auth"]
        execution_id = identity["execution_id"]
        attempt = int(identity["attempt"])
        with self_connection_cursor(self) as cursor:
            if self._active_owner(cursor, auth["owner"], auth["current_fence"]) is None:
                return _reply("StaleOwner", reason="stale_owner")
            cursor.execute(
                "SELECT " + self.RECORD_COLUMNS + ", ticket_digest, core_state, outcome, outcome_digest "
                "  FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s FOR UPDATE",
                (execution_id, attempt))
            row = cursor.fetchone()
            if row is None:
                return _reply("Conflict", reason="missing_original")
            stored = _record_canonical_from_row(row[:14])
            if (stored["idempotency_key"], stored["original_fence"]) != (identity["idempotency_key"], identity["original_fence"]):
                return _reply("Conflict", reason="original_identity_conflict")
            # Cross-check every supplied typed evidence record against the durable index.
            for supplied in request.get("evidence", []):
                ev = evidence_from_canonical(supplied)
                cursor.execute(
                    "SELECT count(*) FROM v29_exec.evidence_index WHERE execution_id=%s AND attempt=%s "
                    " AND ticket_digest=%s AND boundary_id IS NOT DISTINCT FROM %s AND observation=%s "
                    " AND wire_sha256=%s AND visibility='visible'",
                    (execution_id, attempt, ev["ticket_digest"], ev["boundary_id"], ev["observation"], ev["wire_sha256"]))
                if int(cursor.fetchone()[0]) == 0:
                    return _reply("Conflict", reason="evidence_not_durable")
            cursor.execute(
                "SELECT observation, response_digest, manual_debt, residual_debt, evidence_id FROM v29_exec.evidence_index "
                " WHERE execution_id=%s AND attempt=%s AND visibility='visible' ORDER BY evidence_id",
                (execution_id, attempt))
            rows = cursor.fetchall()
            state = row[15]
            if state == "SETTLED":
                if rows:
                    self._ensure_debt(cursor, execution_id, attempt, "late_evidence_annotation_only", str(rows[0][4]))
                    return _reply("Debt", {"reason": "late_evidence_annotation_only"})
                return _reply("Adopted", {"reason": "already_settled"})
            if state in ("PLANNED",):
                return _reply("Conflict", reason="invalid_core_state")
            observations = [str(item[0]) for item in rows]
            uncertain = "send_uncertain" in observations or (state == "DISPATCHED" and not rows)
            responded = [item for item in rows if item[0] in ("responded_ok", "responded_error")]
            if len({item[0] for item in responded}) > 1 or (responded and uncertain):
                outcome = "send_uncertain"
                response_digest = None
                residual = True
            elif responded:
                outcome = responded[0][0]
                response_digest = responded[0][1]
                residual = responded[0][3] is not None
            elif uncertain:
                outcome = "send_uncertain"
                response_digest = None
                residual = True
            elif state == "CLAIMED" and "known_not_sent" in observations:
                return _reply("Adopted", {"reason": "known_not_sent_recorded"})
            else:
                return _reply("Adopted", {"reason": "no_new_evidence"})
            manual = any(bool(item[2]) for item in rows)
            digest = outcome_digest(outcome, response_digest, manual, residual)
            if state == "RECEIPTED":
                if row[16] == outcome and row[17] == digest:
                    return _reply("Adopted", {"reason": "outcome_already_receipted"})
                return _reply("Conflict", reason="outcome_conflict")
            if state != "DISPATCHED":
                return _reply("Conflict", reason="invalid_core_state")
            now_ms = _ms_now(cursor)
            cursor.execute(
                "INSERT INTO v29_exec.outcome_receipts "
                "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest, manual_debt, "
                " residual_debt, evidence_refs, visible, committed_at_ms) "
                "VALUES ('outcome-' || gen_random_uuid()::text, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, true, %s) "
                "ON CONFLICT (execution_id, attempt) DO NOTHING",
                (execution_id, attempt, outcome, digest, response_digest, manual, residual,
                 canonical_json_bytes([str(item[4]) for item in rows]).decode(), now_ms))
            cursor.execute(
                "UPDATE v29_exec.execution_records SET core_state='RECEIPTED', outcome=%s, outcome_digest=%s, updated_at_ms=%s "
                " WHERE execution_id=%s AND attempt=%s AND core_state='DISPATCHED'",
                (outcome, digest, now_ms, execution_id, attempt))
            if cursor.rowcount != 1:
                return _reply("Conflict", reason="invalid_core_state")
            reason = "send_uncertain_adopted_as_debt" if outcome == "send_uncertain" else "outcome_receipted"
            if outcome == "send_uncertain":
                self._ensure_debt(cursor, execution_id, attempt, reason, str(rows[0][4]) if rows else None)
                return _reply("Debt", {"outcome": outcome, "outcome_digest": digest, "reason": reason})
            return _reply("Adopted", {"outcome": outcome, "outcome_digest": digest, "reason": reason})

    def _ensure_debt(self, cursor, execution_id, attempt, reason, evidence_ref):
        cursor.execute(
            "SELECT 1 FROM v29_exec.v25_residual_debts WHERE execution_id=%s AND attempt=%s AND reason_code=%s",
            (execution_id, attempt, reason))
        if cursor.fetchone() is None:
            cursor.execute(
                "INSERT INTO v29_exec.v25_residual_debts "
                "(residual_debt_id, execution_id, attempt, debt_class, state, evidence_ref, reason_code) "
                "VALUES (gen_random_uuid(), %s, %s, 'debt', 'open', %s, %s)",
                (execution_id, attempt, evidence_ref, reason))


class ObligationRefusal(RuntimeError):
    pass


def self_connection_cursor(adapter):
    return adapter.connection.cursor()


def attach_connection(adapter: PermitSqlAdapter, connection) -> PermitSqlAdapter:
    adapter.connection = connection
    return adapter
