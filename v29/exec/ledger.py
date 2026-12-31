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
import uuid
from typing import Any, Protocol

from v29.exec.model_result import load_validated_model_result
from v29.exec.tool_result import (
    GuardLocalToolResultBuffer,
    deterministic_tool_result_id,
    load_validated_tool_result,
    project_process_response,
    read_exact_response_file,
)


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


def evidence_canonical_from_index_row(row) -> dict:
    """Reconstruct the canonical typed evidence payload from one index row.

    The SQL projection must use the same order as evidence_index's typed columns;
    visibility/storage metadata stays outside the canonical payload.
    """
    return {
        "artifact_digest": row[22],
        "attempt": int(row[2]),
        "boundary_id": row[8] or "",
        "cleanup_status": row[19],
        "current_fence": row[6],
        "execution_id": row[1],
        "exit_code": row[15],
        "idempotency_key": row[4],
        "ledger_time_interval": {
            "lower_bound_ms": row[13],
            "upper_bound_ms": int(row[14]),
        },
        "manual_debt": bool(row[20]),
        "monotonic_ms": int(row[12]),
        "observation": row[9],
        "original_fence": row[5],
        "residual_debt": row[21],
        "response_digest": row[10],
        "runtime_digest": row[23],
        "schema_version": row[3],
        "stderr_truncated": row[18],
        "signal": row[16],
        "ticket_digest": row[7],
        "timed_out": row[17],
        "wire_sha256": row[11],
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

    def _record_boundary_snapshot(self, cursor, execution_id: str, attempt: int,
                                  lock: bool = False, nowait: bool = False):
        """Read the immutable record and its at-most-one boundary as one row.

        The boundary join is deliberately internal to the same SELECT as the record
        projection.  Callers must not validate a record against one read and a boundary
        against another independent read: that pairing is itself authority state.
        """
        sql = (
            "SELECT er." + ", er.".join(self.RECORD_COLUMNS.split(", ")) + ", "
            "er.ticket_digest, er.core_state, er.outcome, er.outcome_digest, "
            "er.created_at_ms, er.updated_at_ms, "
            "b.boundary_id, b.execution_id, b.attempt, b.ticket_digest, b.fence, "
            "b.committed_at_ms, b.authorization_expiry_ms "
            "  FROM v29_exec.execution_records er "
            "  LEFT JOIN v29_exec.dispatch_boundaries b "
            "    ON b.execution_id = er.execution_id AND b.attempt = er.attempt "
            " WHERE er.execution_id = %s AND er.attempt = %s"
        )
        if lock:
            sql += " FOR UPDATE OF er" + (" NOWAIT" if nowait else "")
        cursor.execute(sql, (execution_id, attempt))
        return cursor.fetchone()

    def _snapshot_parts(self, row, execution_id: str, attempt: int):
        record = _record_canonical_from_row(row[:14])
        meta = {
            "ticket_digest": row[14], "core_state": row[15], "outcome": row[16],
            "outcome_digest": row[17], "created_at_ms": int(row[18]), "updated_at_ms": int(row[19]),
        }
        boundary = None
        if row[20] is not None:
            boundary = {
                "boundary_id": row[20], "execution_id": row[21], "attempt": int(row[22]),
                "ticket_digest": row[23], "fence": row[24],
                "committed_at_ms": int(row[25]), "authorization_expiry_ms": int(row[26]),
            }
        corrupt = None
        if record["execution_id"] != execution_id or int(record["attempt"]) != int(attempt):
            corrupt = "record_identity_mismatch"
        elif record_ticket_digest(record) != meta["ticket_digest"]:
            corrupt = "ticket_digest_mismatch"
        elif boundary is not None:
            if boundary["execution_id"] != execution_id or boundary["attempt"] != int(attempt):
                corrupt = "boundary_record_mismatch"
            elif boundary["ticket_digest"] != meta["ticket_digest"] or boundary["fence"] != record["original_fence"]:
                corrupt = "boundary_association_mismatch"
            elif boundary["committed_at_ms"] < meta["created_at_ms"] or boundary["authorization_expiry_ms"] < boundary["committed_at_ms"]:
                corrupt = "boundary_timestamp_impossible"
            elif meta["core_state"] in ("PLANNED", "CLAIMED"):
                corrupt = "boundary_state_conflict"
        elif meta["core_state"] == "DISPATCHED":
            corrupt = "boundary_missing_for_dispatched"
        return record, meta, boundary, corrupt

    @staticmethod
    def _boundary_facts_from_snapshot(boundary: dict):
        return {
            "boundary_id": boundary["boundary_id"],
            "execution_id": boundary["execution_id"],
            "attempt": int(boundary["attempt"]),
            "ticket_digest": boundary["ticket_digest"],
            "fence": boundary["fence"],
            "committed_at_ms": str(int(boundary["committed_at_ms"])),
            "authorization_expiry_ms": str(int(boundary["authorization_expiry_ms"])),
        }

    @staticmethod
    def _authorization_expired(expiry_ms: int, now_ms: int) -> bool:
        # The final authorized millisecond is inclusive.  Equality is therefore live;
        # expiry_ms + 1 is the first expired sample.
        return int(expiry_ms) < int(now_ms)

    def _active_owner(self, cursor, owner: str, fence: str, lock: str = "FOR SHARE"):
        cursor.execute(
            "SELECT owner_id, fence, owner_generation, admit_after_ms, max_action_deadline_ms, cleanup_margin_ms "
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

    @staticmethod
    def _service_obligation(response):
        return response.get("result") or response.get("obligation") or {}

    def _service_success(self, response):
        if response.get("schema") == "v29-exec-obligation-response/v1":
            return response.get("disposition") == "committed"
        return (response.get("v") == 1 and response.get("ok") is True
                and response.get("disposition") == "committed"
                and isinstance(response.get("obligation"), dict)
                and isinstance(response.get("receipt"), dict))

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
            retry_policy_enforced = False
            if attempt > 1:
                # Migration 11 is additive: the frozen legacy g3 chain deliberately has
                # no authorization table.  Feature detection must therefore happen in
                # the same transaction before choosing between the frozen insert path
                # and the new authorization+CAS path.
                cursor.execute("SELECT to_regclass('v29_exec.new_attempt_authorizations')")
                retry_policy_enforced = cursor.fetchone()[0] is not None
                if retry_policy_enforced:
                    retry_expected_generation = request.get("expected_obligation_generation")
                    try:
                        retry_expected_generation_valid = (
                            retry_expected_generation is not None and int(retry_expected_generation) >= 1)
                    except (TypeError, ValueError):
                        retry_expected_generation_valid = False
                    if request.get("obligation_required") is not True or not retry_expected_generation_valid:
                        return _reply("Invalid", reason="retry_obligation_cas_required")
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
            if attempt > 1 and retry_policy_enforced:
                # Retry admission is durable authority, not a wire hint.  Validate the
                # exact proposed canonical record against an issued authorization before
                # the obligation CAS so a refusal is genuinely zero-write.  The atomic
                # SQL redemption below revalidates everything under the authorization
                # row lock before inserting the attempt and consuming the authorization.
                cursor.execute(
                    "SELECT prior_attempt, state, next_record_digest, next_record::text "
                    "  FROM v29_exec.new_attempt_authorizations "
                    " WHERE execution_id = %s AND next_attempt = %s",
                    (execution_id, attempt))
                authorization = cursor.fetchone()
                if authorization is None:
                    return _reply("Invalid", reason="missing_new_attempt_authorization")
                if authorization[1] != "issued":
                    return _reply("Invalid", reason="authorization_already_consumed")
                if int(authorization[0]) != attempt - 1:
                    return _reply("Invalid", reason="authorization_attempt_mismatch")
                if authorization[2] != digest:
                    return _reply("Invalid", reason="authorization_record_mismatch")
                if canonical_json_bytes(json.loads(authorization[3])) != canonical_json_bytes(record):
                    return _reply("Invalid", reason="authorization_record_mismatch")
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
            insert_conflict = False
            if attempt == 1 or not retry_policy_enforced:
                cursor.execute(
                    "INSERT INTO v29_exec.execution_records ("
                    + self.RECORD_COLUMNS.replace("input_bytes_sha256, budget", "input_bytes_sha256, budget")
                    + ", ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,'CLAIMED',NULL,NULL,%s,%s) "
                    # Bare conflict target: a concurrent duplicate can collide on EITHER
                    # (execution_id, attempt) or the canonical ticket unique constraint.
                    # Suppressing only one of them made the loser's outcome depend on the
                    # thread interleaving (Invalid vs a raised 23505 -> Conflict).
                    "ON CONFLICT DO NOTHING RETURNING execution_id",
                    (execution_id, attempt, record["idempotency_key"], record["original_fence"],
                     record["original_owner"], artifact["artifact_digest"], artifact["artifact_mode"],
                     artifact["runtime_digest"], artifact["approval_id"], artifact["descriptor_digest"],
                     record["input_bytes_sha256"], canonical_json_bytes(record["budget"]).decode(),
                     canonical_json_bytes(record["deadline"]).decode(),
                     canonical_json_bytes(record["retry_policy"]).decode(), digest, now_ms, now_ms))
                insert_conflict = cursor.rowcount != 1
            else:
                cursor.execute(
                    "SELECT v29_exec.new_attempt_authorization_redeem(%s, %s, %s::jsonb, %s, %s, %s, %s)",
                    (execution_id, attempt, canonical_json_bytes(record).decode(), digest,
                     obligation_id, expected, now_ms))
                redemption = cursor.fetchone()[0]
                if isinstance(redemption, str):
                    redemption = json.loads(redemption)
                if not redemption.get("ok"):
                    return _reply("Invalid", reason=str(redemption.get("reason") or "authorization_redemption_refused"))
            if insert_conflict:
                # Disambiguate deterministically: the same attempt means this claim
                # already exists; a different attempt with the same ticket means the
                # identity is already bound elsewhere.
                cursor.execute(
                    "SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s",
                    (execution_id, attempt))
                if cursor.fetchone() is not None:
                    return _reply("Invalid", reason="intent_already_exists")
                cursor.execute(
                    "SELECT 1 FROM v29_exec.execution_records WHERE ticket_digest = %s", (digest,))
                if cursor.fetchone() is not None:
                    return _reply("Invalid", reason="identity_conflict")
                return _reply("Invalid", reason="intent_already_exists")
            facts["authorization_expiry_ms"] = str(expiry)
            facts["obligation_generation"] = None if obligation_generation is None else str(obligation_generation)
            return _reply("Committed", facts)

    def boundary(self, request: dict):
        execution_id = request["execution_id"]
        attempt = int(request["attempt"])
        digest = request["ticket_digest"]
        with self_connection_cursor(self) as cursor:
            initial_row = self._record_boundary_snapshot(cursor, execution_id, attempt)
            if initial_row is None:
                return _reply("Conflict", reason="missing_intent")
            record, meta, existing_boundary, corrupt = self._snapshot_parts(initial_row, execution_id, attempt)
            if corrupt is not None:
                return _reply("Corrupt", reason=corrupt)

            # Durable replay is exact identity replay.  It is deliberately returned before
            # owner freshness, expiry, retirement, or write-authorization checks; a stale
            # caller may observe but may not mutate the immutable boundary.
            if existing_boundary is not None:
                if digest == meta["ticket_digest"]:
                    facts = self._boundary_facts_from_snapshot(existing_boundary)
                    facts["obligation_generation"] = None
                    return _reply("Replay", facts=facts)
                return _reply("Conflict", reason="ticket_digest_mismatch")

            if not bool(request["boundary_write"]):
                return _reply("Conflict", reason="missing_outstanding_authority")
            if request["owner"] != record["original_owner"] or request["fence"] != record["original_fence"]:
                return _reply("Conflict", reason="original_authority_mismatch")

            # First-write authority is selected by the immutable record's original
            # owner/fence, never by merely any currently active owner/fence pair.  Lock
            # that exact original incarnation before locking the obligation and attempt.
            owner = self._active_owner(cursor, record["original_owner"], record["original_fence"], "FOR SHARE NOWAIT")
            if owner is None or owner[1] != record["original_fence"]:
                return _reply("Conflict", reason="stale_fence")

            obligation_generation = None
            obligation = None
            if request.get("obligation_generation") is not None:
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Conflict", reason="missing_obligation")
                obligation_generation = int(obligation[2])
                if obligation_generation != int(request["obligation_generation"]):
                    return _reply("Conflict", reason="stale_obligation_generation")

            row = self._record_boundary_snapshot(cursor, execution_id, attempt, lock=True, nowait=True)
            if row is None:
                return _reply("Conflict", reason="missing_intent")
            record, meta, raced_boundary, corrupt = self._snapshot_parts(row, execution_id, attempt)
            if corrupt is not None:
                return _reply("Corrupt", reason=corrupt)
            if raced_boundary is not None:
                if digest == meta["ticket_digest"]:
                    facts = self._boundary_facts_from_snapshot(raced_boundary)
                    facts["obligation_generation"] = None if obligation_generation is None else str(obligation_generation)
                    return _reply("Replay", facts=facts)
                return _reply("Conflict", reason="ticket_digest_mismatch")
            if digest != meta["ticket_digest"]:
                return _reply("Conflict", reason="ticket_digest_mismatch")
            if meta["core_state"] != "CLAIMED":
                return _reply("Conflict", reason="state_conflict")

            expiry_ms = int(meta["created_at_ms"]) + int(owner[4])
            cursor.execute("SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint")
            now_ms = int(cursor.fetchone()[0])
            if self._authorization_expired(expiry_ms, now_ms):
                return _reply("Conflict", reason="authorization_expired")

            cursor.execute(
                "WITH updated AS (\n"
                "  UPDATE v29_exec.execution_records\n"
                "     SET core_state = 'DISPATCHED', updated_at_ms = %s\n"
                "   WHERE execution_id = %s AND attempt = %s\n"
                "     AND core_state = 'CLAIMED' AND original_fence = %s\n"
                "  RETURNING 1\n"
                "), inserted AS (\n"
                "  INSERT INTO v29_exec.dispatch_boundaries (\n"
                "    boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, authorization_expiry_ms\n"
                "  ) SELECT %s, %s, %s, %s, %s, %s, %s\n"
                "    WHERE EXISTS (SELECT 1 FROM updated)\n"
                "  RETURNING boundary_id\n"
                ")\n"
                "SELECT (SELECT count(*) FROM updated), (SELECT boundary_id FROM inserted)",
                (now_ms, execution_id, attempt, record["original_fence"],
                 str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-boundary/" + execution_id + "/" + str(attempt))),
                 execution_id, attempt, digest, record["original_fence"], now_ms, expiry_ms))
            updated_count, boundary_id = cursor.fetchone()
            if int(updated_count) != 1 or boundary_id is None:
                return _reply("Conflict", reason="state_conflict")
            if obligation is not None:
                response = self._service_call(
                    cursor, "mark_boundary_committed", str(obligation[0]), int(request["obligation_generation"]),
                    execution_id + "/boundary/" + str(attempt), {"boundary_ref": str(boundary_id)})
                if not self._service_success(response):
                    raise ObligationRefusal("boundary_obligation_refused")
                obligation_generation = int((self._service_obligation(response)).get(
                    "generation", int(request["obligation_generation"]) + 1))
            facts = {
                "boundary_id": str(boundary_id), "execution_id": execution_id, "attempt": attempt,
                "ticket_digest": digest, "fence": record["original_fence"],
                "committed_at_ms": str(now_ms), "authorization_expiry_ms": str(expiry_ms),
                "obligation_generation": None if obligation_generation is None else str(obligation_generation),
            }
            return _reply("Committed", facts=facts)

    def reread_record(self, request: dict):
        execution_id = request["execution_id"]
        attempt = int(request["attempt"])
        with self_connection_cursor(self) as cursor:
            row = self._record_boundary_snapshot(cursor, execution_id, attempt)
            if row is None:
                return _reply("Missing")
            record, meta, _boundary, corrupt = self._snapshot_parts(row, execution_id, attempt)
            if corrupt is not None:
                return _reply("Corrupt", reason=corrupt)
            return _reply("Committed", facts={
                "execution_id": execution_id, "attempt": attempt, "record": record,
                "core_state": meta["core_state"], "outcome": meta["outcome"],
                "outcome_digest": meta["outcome_digest"], "ticket_digest": meta["ticket_digest"],
            })

    def reread_boundary(self, request: dict):
        execution_id = request["execution_id"]
        attempt = int(request["attempt"])
        with self_connection_cursor(self) as cursor:
            row = self._record_boundary_snapshot(cursor, execution_id, attempt)
            if row is None:
                return _reply("Missing")
            record, meta, boundary, corrupt = self._snapshot_parts(row, execution_id, attempt)
            if boundary is None:
                return _reply("Missing")
            if corrupt is not None:
                return _reply("Corrupt", reason=corrupt)
            facts = self._boundary_facts_from_snapshot(boundary)
            facts["record"] = record
            facts["core_state"] = meta["core_state"]
            return _reply("Committed", facts=facts)

    def revalidate(self, request: dict):
        record = request["record"]
        auth = request["auth"]
        execution_id = record["execution_id"]
        attempt = int(record["attempt"])
        with self_connection_cursor(self) as cursor:
            owner = self._active_owner(cursor, auth["owner"], auth["current_fence"])
            if owner is None:
                return _reply("Invalid", reason="stale_owner")

            obligation_generation = None
            obligation = None
            expected_generation = None
            if request.get("advance_executing"):
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Invalid", reason="missing_obligation")
                expected_generation = int(request["obligation_generation"])
                if int(obligation[2]) != expected_generation:
                    return _reply("Conflict", reason="stale_obligation_generation")

            row = self._record_boundary_snapshot(
                cursor, execution_id, attempt,
                lock=obligation is not None, nowait=obligation is not None)
            if row is None:
                return _reply("Invalid", reason="record_missing")
            stored, meta, boundary, corrupt = self._snapshot_parts(row, execution_id, attempt)
            if corrupt is not None:
                return _reply("Corrupt", reason=corrupt)
            if stored != record or record_ticket_digest(record) != meta["ticket_digest"]:
                return _reply("Invalid", reason="record_identity_conflict")
            if boundary is None:
                return _reply("Invalid", reason="missing_boundary")

            if obligation is not None:
                response = self._service_call(
                    cursor, "mark_executing", str(obligation[0]), expected_generation,
                    execution_id + "/executing/" + str(attempt))
                if not self._service_success(response):
                    raise ObligationRefusal("executing_obligation_refused")
                obligation_generation = str((self._service_obligation(response)).get(
                    "generation", expected_generation + 1))

            return _reply("Valid", facts={
                "authorization_expiry_ms": str(int(boundary["authorization_expiry_ms"])),
                "max_action_deadline_ms": str(int(owner[4])),
                "cleanup_margin_ms": str(int(owner[5])),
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
            if outcome in ("responded_ok", "responded_error"):
                cursor.execute(
                    "SELECT settlement_state FROM v29_exec.tool_result_records "
                    "WHERE external_execution_id=%s AND attempt=%s FOR UPDATE",
                    (execution_id, attempt))
                tool_row = cursor.fetchone()
                if tool_row is not None:
                    if tool_row[0] != "pending":
                        return _reply("Conflict", reason="tool_result_not_pending")
                    cursor.execute(
                        "UPDATE v29_exec.tool_result_records "
                        "SET settlement_state='settled', settled_at=now() "
                        "WHERE external_execution_id=%s AND attempt=%s AND settlement_state='pending'",
                        (execution_id, attempt))
                    if cursor.rowcount != 1:
                        return _reply("Conflict", reason="tool_result_not_pending")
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
                service_method = "mark_not_sent" if outcome == "known_not_sent" else "mark_settled"
                service_extra = {"attempt": attempt} if outcome == "known_not_sent" else None
                response = self._service_call(
                    cursor, service_method, str(obligation[0]), expected,
                    execution_id + "/settled/" + str(attempt), service_extra)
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

    def approval_checkpoint(self, request: dict):
        """Run the OA-EXPIRY-002 action-edge approval checkpoint in SQL.

        The SQL function owns the approval row lock and trusted-clock expiry judgement.
        This adapter only validates the closed result shape and projects it onto the
        owner-port wire: Valid with bounded clock facts, or Invalid with the SQL reason.
        """
        sql_request = {
            "schema": "v29-exec-approval-checkpoint/v1",
            "approval_ref": request["approval_ref"],
            "boundary_ref": request["boundary_ref"],
            "obligation_id": request["obligation_id"],
            "run_id": request["run_id"],
            "compensation_policy_id": request["compensation_policy_id"],
        }
        with self_connection_cursor(self) as cursor:
            cursor.execute(
                "SELECT v29_exec.compensation_approval_checkpoint(%s::bytea)",
                (canonical_json_bytes(sql_request),))
            raw = cursor.fetchone()[0]
            if isinstance(raw, memoryview):
                raw = raw.tobytes()
            result = json.loads(bytes(raw).decode("utf-8"))
        if not isinstance(result, dict) or set(result) != {
                "schema", "approval_ref", "db_time_upper_bound_ms", "reason", "valid"}:
            return _reply("Unknown", reason="approval_checkpoint_response_unvalidated")
        if result.get("schema") != "v29-exec-approval-checkpoint-result/v1":
            return _reply("Unknown", reason="approval_checkpoint_response_unvalidated")
        if result.get("approval_ref") != request["approval_ref"]:
            return _reply("Unknown", reason="approval_checkpoint_response_unvalidated")
        upper = result.get("db_time_upper_bound_ms")
        if not isinstance(upper, str) or not upper.isdigit() or int(upper) > 2**63 - 1:
            return _reply("Unknown", reason="approval_checkpoint_response_unvalidated")
        if result.get("valid") is True:
            if result.get("reason") is not None:
                return _reply("Unknown", reason="approval_checkpoint_response_unvalidated")
            return _reply("Valid", facts={
                "approval_ref": request["approval_ref"],
                "db_time_upper_bound_ms": upper,
            })
        reason = result.get("reason")
        if result.get("valid") is not False or not isinstance(reason, str) or not reason:
            return _reply("Unknown", reason="approval_checkpoint_response_unvalidated")
        return _reply("Invalid", reason=reason)

    def clock_sample(self, request: dict):
        del request
        with self_connection_cursor(self) as cursor:
            cursor.execute("SELECT ceil(extract(epoch from clock_timestamp()) * 1000)::bigint")
            now_ms = int(cursor.fetchone()[0])
        return _reply("Committed", facts={"db_time_upper_bound_ms": str(now_ms)})

    def record_outcome(self, request: dict):
        """Append typed evidence, receipt, and RECEIPTED under the attempt lock.

        Evidence publication is serialized by the same attempt row lock that reconcile
        and settlement use.  Obligation locking, when the obligation context exists,
        happens first; no evidence row is published before its exact record/boundary
        binding has been validated.
        """
        evidence_input = request["evidence"]
        evidence = evidence_from_canonical(evidence_input)
        outcome = request["outcome"]
        response_digest = evidence.get("response_digest")
        manual = evidence["manual_debt"]
        residual = evidence["residual_debt"] is not None
        digest = outcome_digest(outcome, response_digest, manual, residual)
        execution_id = evidence["execution_id"]
        attempt = int(evidence["attempt"])
        tool_projection = None
        model_projection = None
        if "tool_result" in request and "model_result" in request:
            return _reply("Conflict", reason="result_source_conflict")
        if "tool_result" in request:
            if outcome not in ("responded_ok", "responded_error"):
                return _reply("Conflict", reason="tool_result_outcome_invalid")
            try:
                tool_projection = load_validated_tool_result(
                    request["tool_result"], outcome, response_digest, execution_id, attempt)
            except ValueError as exc:
                return _reply("Conflict", reason=str(exc))
        elif "model_result" in request:
            # B3-M additive branch: the model action lane reuses the same record table and
            # the same pending->settled promotion, but validates canonical model bytes
            # instead of the v25 process frame.  Mutually exclusive with `tool_result`.
            if outcome not in ("responded_ok", "responded_error"):
                return _reply("Conflict", reason="model_result_outcome_invalid")
            try:
                model_projection = load_validated_model_result(
                    request["model_result"], outcome, response_digest, execution_id, attempt)
            except ValueError as exc:
                return _reply("Conflict", reason=str(exc))
        with self_connection_cursor(self) as cursor:
            obligation = None
            if request.get("obligation_generation") is not None:
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Conflict", reason="missing_obligation")
                if int(obligation[2]) != int(request["obligation_generation"]):
                    return _reply("Conflict", reason="stale_obligation_generation")

            row = self._record_boundary_snapshot(cursor, execution_id, attempt, lock=True, nowait=True)
            if row is None:
                return _reply("Conflict", reason="missing_intent")
            record, meta, boundary, corrupt = self._snapshot_parts(row, execution_id, attempt)
            if corrupt is not None:
                return _reply("Corrupt", reason=corrupt)
            artifact = record["artifact_ref"]
            bound = (
                evidence["idempotency_key"] == record["idempotency_key"]
                and evidence["original_fence"] == record["original_fence"]
                and evidence["current_fence"] == record["original_fence"]
                and evidence["ticket_digest"] == meta["ticket_digest"]
                and evidence["artifact_digest"] == artifact["artifact_digest"]
                and evidence["runtime_digest"] == artifact["runtime_digest"]
            )
            if not bound:
                return _reply("Conflict", reason="evidence_binding_conflict")
            if outcome == "known_not_sent":
                if meta["core_state"] != "CLAIMED" or boundary is not None or evidence["boundary_id"] is not None:
                    return _reply("Conflict", reason="not_settleable")
            else:
                if (meta["core_state"] != "DISPATCHED" or boundary is None
                        or evidence["boundary_id"] != boundary["boundary_id"]):
                    return _reply("Conflict", reason="not_receiptable")

            now_ms = _ms_now(cursor)
            cursor.execute(
                "INSERT INTO v29_exec.evidence_index ("
                "evidence_id, execution_id, attempt, schema_version, idempotency_key, original_fence, current_fence, "
                "ticket_digest, boundary_id, observation, response_digest, wire_sha256, monotonic_ms, "
                "ledger_time_lower_bound_ms, ledger_time_upper_bound_ms, exit_code, signal, timed_out, "
                "stderr_truncated, cleanup_status, manual_debt, residual_debt, artifact_digest, runtime_digest, "
                "cas_object_digest, cas_offset, cas_length, visibility, retention_class, settlement_state) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NULL,NULL,NULL,'visible','R3 observation JSONL','pending')",
                (str(request["evidence_id"]), execution_id, attempt, evidence["schema_version"],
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
                "VALUES ('outcome-' || gen_random_uuid()::text, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, true, %s)",
                (execution_id, attempt, outcome, digest, response_digest, manual, residual,
                 canonical_json_bytes([str(request["evidence_id"])]).decode(), now_ms))
            result_projection = tool_projection if tool_projection is not None else model_projection
            if result_projection is not None:
                normalized_json = None
                exact_bytes = None
                if outcome == "responded_ok":
                    normalized_json = canonical_json_bytes(result_projection["normalized_value"]).decode()
                else:
                    exact_bytes = result_projection["exact_response_bytes"]
                cursor.execute(
                    "INSERT INTO v29_exec.tool_result_records "
                    "(tool_result_id, external_execution_id, attempt, effect_id, normalized_value, exact_response_bytes, "
                    " response_digest, local_buffer_digest, promoted_from_buffer, settlement_state) "
                    "VALUES (%s::uuid, %s, %s, %s::uuid, %s::jsonb, %s::bytea, %s, %s, true, 'pending')",
                    (result_projection["tool_result_id"], execution_id, attempt, result_projection["effect_id"],
                     normalized_json, exact_bytes, result_projection["response_digest"],
                     result_projection["local_buffer_digest"]))
            if outcome != "known_not_sent":
                cursor.execute(
                    "UPDATE v29_exec.execution_records SET core_state = 'RECEIPTED', outcome = %s, outcome_digest = %s, updated_at_ms = %s "
                    " WHERE execution_id = %s AND attempt = %s AND core_state = 'DISPATCHED'",
                    (outcome, digest, now_ms, execution_id, attempt))
                if cursor.rowcount != 1:
                    return _reply("Conflict", reason="not_receiptable")
            obligation_generation = None
            if obligation is not None:
                expected = int(request["obligation_generation"])
                if outcome == "known_not_sent":
                    # Pre-dispatch not-sent evidence does not cross the executing/evidence
                    # boundary.  Settlement alone dispatches to mark_not_sent after the
                    # durable outcome receipt exists.
                    obligation_generation = str(expected)
                else:
                    response = self._service_call(
                        cursor, "mark_evidence_ready", str(obligation[0]), expected,
                        execution_id + "/evidence/" + str(attempt),
                        {"evidence_ref": str(request["evidence_id"])})
                    if not self._service_success(response):
                        raise ObligationRefusal("evidence_obligation_refused")
                    obligation_generation = str(expected + 1)
            elif request.get("obligation_generation") is not None:
                obligation_generation = str(int(request["obligation_generation"]) + 1)
            return _reply("Committed", {
                "outcome_digest": digest, "evidence_id": str(request["evidence_id"]),
                "outcome": outcome, "ticket_digest": meta["ticket_digest"],
                "boundary_id": None if evidence["boundary_id"] is None else str(evidence["boundary_id"]),
                "obligation_generation": obligation_generation,
            })

    @staticmethod
    def _reconcile_witness(stored, meta, execution_id, attempt,
                           response_digest=None, manual_debt=False, residual_debt=False):
        """Canonical durable witness backing one reconcile disposition.

        The witness carries only values read back from the durable snapshot inside the
        serialized transaction; the caller's evidence list is never echoed.  The Rust
        port revalidates identity binding against it and, for receipt branches,
        recomputes the outcome digest from exactly these response facts.
        """
        return {
            "record": stored,
            "execution_id": execution_id,
            "attempt": int(attempt),
            "idempotency_key": stored["idempotency_key"],
            "original_fence": stored["original_fence"],
            "ticket_digest": meta["ticket_digest"],
            "response_digest": response_digest,
            "manual_debt": bool(manual_debt),
            "residual_debt": bool(residual_debt),
        }

    def reconcile(self, request: dict):
        identity = request["identity"]
        auth = request["auth"]
        execution_id = identity["execution_id"]
        attempt = int(identity["attempt"])
        with self_connection_cursor(self) as cursor:
            if self._active_owner(cursor, auth["owner"], auth["current_fence"]) is None:
                return _reply("StaleOwner", reason="stale_owner")
            if request.get("obligation_generation") is not None:
                obligation = self._obligation(cursor, execution_id)
                if obligation is None:
                    return _reply("Conflict", reason="missing_obligation")
                if int(obligation[2]) != int(request["obligation_generation"]):
                    return _reply("Conflict", reason="stale_obligation_generation")
            row = self._record_boundary_snapshot(cursor, execution_id, attempt, lock=True)
            if row is None:
                return _reply("Conflict", reason="missing_original")
            stored, meta, boundary, corrupt = self._snapshot_parts(row, execution_id, attempt)
            if corrupt is not None:
                return _reply("Corrupt", reason=corrupt)
            if (stored["idempotency_key"], stored["original_fence"]) != (identity["idempotency_key"], identity["original_fence"]):
                return _reply("Conflict", reason="original_identity_conflict")

            cursor.execute(
                "SELECT evidence_id, execution_id, attempt, schema_version, idempotency_key, original_fence, current_fence, "
                "ticket_digest, boundary_id, observation, response_digest, wire_sha256, monotonic_ms, "
                "ledger_time_lower_bound_ms, ledger_time_upper_bound_ms, exit_code, signal, timed_out, "
                "stderr_truncated, cleanup_status, manual_debt, residual_debt, artifact_digest, runtime_digest, "
                "cas_object_digest, cas_offset, cas_length, visibility, retention_class, settlement_state "
                " FROM v29_exec.evidence_index WHERE execution_id=%s AND attempt=%s ORDER BY evidence_id",
                (execution_id, attempt))
            raw_rows = cursor.fetchall()
            visible_rows = []
            visible_canonical = []
            ambiguous_visibility = False
            for evidence_row in raw_rows:
                canonical = evidence_canonical_from_index_row(evidence_row)
                if evidence_row[27] == "visible":
                    visible_rows.append((str(evidence_row[0]), canonical))
                    visible_canonical.append(canonical)
                else:
                    ambiguous_visibility = True

            # Caller-supplied evidence is only a lookup convenience.  Every item must
            # be byte-equivalent as a typed canonical payload to one visible durable row;
            # the reduction below uses only the durable snapshot, never this caller list.
            for supplied in request.get("evidence", []):
                if not any(supplied == canonical for canonical in visible_canonical):
                    return _reply("Conflict", reason="evidence_not_durable")

            artifact = stored["artifact_ref"]
            for _evidence_id, canonical in visible_rows:
                bound = (
                    canonical["execution_id"] == execution_id and canonical["attempt"] == int(attempt)
                    and canonical["idempotency_key"] == stored["idempotency_key"]
                    and canonical["original_fence"] == stored["original_fence"]
                    and canonical["ticket_digest"] == meta["ticket_digest"]
                    and canonical["artifact_digest"] == artifact["artifact_digest"]
                    and canonical["runtime_digest"] == artifact["runtime_digest"]
                )
                if not bound:
                    return _reply("Corrupt", reason="evidence_binding_mismatch")
                if canonical["observation"] == "known_not_sent":
                    if canonical["boundary_id"] != "":
                        return _reply("Corrupt", reason="evidence_binding_mismatch")
                elif boundary is None or canonical["boundary_id"] != boundary["boundary_id"]:
                    return _reply("Corrupt", reason="evidence_binding_mismatch")

            state = meta["core_state"]
            if state == "SETTLED":
                cursor.execute(
                    "SELECT evidence_refs FROM v29_exec.outcome_receipts WHERE execution_id=%s AND attempt=%s AND visible=true",
                    (execution_id, attempt))
                receipt = cursor.fetchone()
                referenced = set((receipt[0] or [])) if receipt is not None else set()
                late = [evidence_id for evidence_id, _canonical in visible_rows if evidence_id not in referenced]
                witness = self._reconcile_witness(stored, meta, execution_id, attempt)
                if late:
                    self._ensure_debt(cursor, execution_id, attempt, "late_evidence_annotation_only", late[0])
                    return _reply("Debt", {"reason": "late_evidence_annotation_only", "_witness": witness})
                return _reply("Adopted", {"reason": "already_settled", "_witness": witness})
            if state == "PLANNED":
                return _reply("Conflict", reason="invalid_core_state")
            if state == "CLAIMED":
                witness = self._reconcile_witness(stored, meta, execution_id, attempt)
                if any(canonical["observation"] == "known_not_sent" for _id, canonical in visible_rows):
                    return _reply("Adopted", {"reason": "known_not_sent_recorded", "_witness": witness})
                return _reply("Adopted", {"reason": "no_new_evidence", "_witness": witness})

            observations = [canonical["observation"] for _id, canonical in visible_rows]
            responded_payloads = {
                (canonical["observation"], canonical["response_digest"], bool(canonical["manual_debt"]),
                 canonical["residual_debt"] is not None)
                for _id, canonical in visible_rows
                if canonical["observation"] in ("responded_ok", "responded_error")
            }
            nonresponded = [item for item in observations if item not in ("responded_ok", "responded_error")]
            if ambiguous_visibility or not visible_rows or "send_uncertain" in observations or len(responded_payloads) > 1 \
                    or (responded_payloads and nonresponded):
                outcome = "send_uncertain"
                response_digest = None
                manual = any(bool(canonical["manual_debt"]) for _id, canonical in visible_rows)
                residual = True
            elif responded_payloads:
                outcome, response_digest, manual, residual = next(iter(responded_payloads))
            elif observations and all(item == "known_not_sent" for item in observations):
                outcome = "known_not_sent"
                response_digest = None
                manual = any(bool(canonical["manual_debt"]) for _id, canonical in visible_rows)
                residual = any(canonical["residual_debt"] is not None for _id, canonical in visible_rows)
            else:
                outcome = "send_uncertain"
                response_digest = None
                manual = any(bool(canonical["manual_debt"]) for _id, canonical in visible_rows)
                residual = True
            digest = outcome_digest(outcome, response_digest, manual, residual)
            if state == "RECEIPTED":
                if meta["outcome"] == outcome and meta["outcome_digest"] == digest:
                    witness = self._reconcile_witness(
                        stored, meta, execution_id, attempt, response_digest, manual, residual)
                    return _reply("Adopted", {"reason": "outcome_already_receipted", "_witness": witness})
                return _reply("Conflict", reason="outcome_conflict")
            if state != "DISPATCHED":
                return _reply("Conflict", reason="invalid_core_state")

            now_ms = _ms_now(cursor)
            evidence_ids = [evidence_id for evidence_id, _canonical in visible_rows]
            cursor.execute(
                "INSERT INTO v29_exec.outcome_receipts "
                "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest, manual_debt, "
                " residual_debt, evidence_refs, visible, committed_at_ms) "
                "VALUES ('outcome-' || gen_random_uuid()::text, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, true, %s)",
                (execution_id, attempt, outcome, digest, response_digest, manual, residual,
                 canonical_json_bytes(evidence_ids).decode(), now_ms))
            cursor.execute(
                "UPDATE v29_exec.execution_records SET core_state='RECEIPTED', outcome=%s, outcome_digest=%s, updated_at_ms=%s "
                " WHERE execution_id=%s AND attempt=%s AND core_state='DISPATCHED'",
                (outcome, digest, now_ms, execution_id, attempt))
            if cursor.rowcount != 1:
                return _reply("Conflict", reason="invalid_core_state")
            reason = "send_uncertain_adopted_as_debt" if outcome == "send_uncertain" else "outcome_receipted"
            witness = self._reconcile_witness(
                stored, meta, execution_id, attempt, response_digest, manual, residual)
            if outcome == "send_uncertain":
                self._ensure_debt(cursor, execution_id, attempt, reason, evidence_ids[0] if evidence_ids else None)
                return _reply("Debt", {"outcome": outcome, "outcome_digest": digest, "reason": reason, "_witness": witness})
            return _reply("Adopted", {"outcome": outcome, "outcome_digest": digest, "reason": reason, "_witness": witness})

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


def _tool_result_quarantine_debt(cursor, execution_id: str, attempt: int,
                                 reason: str, evidence_ref: str | None) -> None:
    """Record the durable fail-closed debt exactly once for one recovery reason."""
    debt_id = str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"v29-tool-result-quarantine:{execution_id}:{int(attempt)}:{reason}"))
    cursor.execute(
        "INSERT INTO v29_exec.v25_residual_debts "
        "(residual_debt_id, execution_id, attempt, debt_class, state, evidence_ref, reason_code) "
        "VALUES (%s::uuid, %s, %s, 'quarantine', 'quarantined', %s, %s) "
        "ON CONFLICT (residual_debt_id) DO NOTHING",
        (debt_id, execution_id, attempt, evidence_ref, reason))


def _stored_tool_projection_matches(tool_row, body: dict, semantic_exact: bytes,
                                    semantic_digest: str, local_digest: str,
                                    effect_id: str) -> bool:
    (_tool_result_id, stored_effect, normalized_text, stored_exact,
     stored_response_digest, stored_local_digest, _promoted, _state) = tool_row
    if str(stored_effect) != str(effect_id):
        return False
    if stored_response_digest != semantic_digest or stored_local_digest != local_digest:
        return False
    if body["result"]["status"] == "ok":
        if normalized_text is None or stored_exact is not None:
            return False
        try:
            stored_value = json.loads(str(normalized_text))
        except (TypeError, ValueError):
            return False
        return canonical_json_bytes(stored_value) == semantic_exact
    if normalized_text is not None or stored_exact is None:
        return False
    if isinstance(stored_exact, memoryview):
        stored_exact = stored_exact.tobytes()
    return bytes(stored_exact) == semantic_exact


def recover_tool_result(connection, *, execution_id: str, attempt: int, effect_id: str,
                        evidence_dir: str, owner: str | None = None,
                        current_fence: str | None = None) -> dict:
    """Recover the durable tool-result lifecycle without rerunning the child.

    Like the other ledger-port helpers this runs inside the caller's sole transaction;
    the caller owns commit/rollback.  It first authenticates the guard-local
    exact-byte file through the digest embedded in its digest-addressed filename.  If
    PostgreSQL has no row, a valid local response is promoted exactly once and left
    pending.  If a pending row belongs to an already-RECEIPTED execution and live owner
    authority is supplied, settlement is finished through the normal `settle` path in
    this same transaction.  Missing, corrupt, or digest-mismatched local bytes are
    never treated as success: they produce quarantine/debt evidence and no replay.
    """

    buffer = GuardLocalToolResultBuffer(evidence_dir, execution_id, int(attempt))
    local_error = None
    slot = None
    payload = None
    body = None
    semantic_exact = None
    semantic_digest = None
    outcome = None
    try:
        slot = buffer.inspect()
        if slot is not None:
            payload = read_exact_response_file(slot.path, slot.digest)
            body, semantic_exact, semantic_digest = project_process_response(payload)
            outcome = "responded_ok" if body["result"]["status"] == "ok" else "responded_error"
    except (OSError, ValueError) as exc:
        local_error = str(exc)

    adapter = attach_connection(PermitSqlAdapter(), connection)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT " + PermitSqlAdapter.RECORD_COLUMNS + ", core_state, outcome, outcome_digest "
            "  FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=%s FOR UPDATE",
            (execution_id, int(attempt)))
        execution_row = cursor.fetchone()
        if execution_row is None:
            return {"status": "Missing", "reason": "missing_original"}
        record = _record_canonical_from_row(execution_row[:14])
        core_state = execution_row[14]
        execution_outcome = execution_row[15]
        execution_outcome_digest = execution_row[16]

        cursor.execute(
            "SELECT tool_result_id, effect_id, normalized_value::text, exact_response_bytes, "
            "       response_digest, local_buffer_digest, promoted_from_buffer, settlement_state "
            "  FROM v29_exec.tool_result_records "
            " WHERE external_execution_id=%s AND attempt=%s FOR UPDATE",
            (execution_id, int(attempt)))
        tool_row = cursor.fetchone()

        evidence_ref = None if slot is None else str(slot.path)
        local_valid = (
            local_error is None and slot is not None and payload is not None
            and body is not None and semantic_exact is not None
        )
        mismatch = False
        if local_valid and tool_row is not None:
            mismatch = not _stored_tool_projection_matches(
                tool_row, body, semantic_exact, semantic_digest, slot.digest, effect_id)

        if not local_valid or mismatch:
            reason = "tool_result_local_digest_mismatch" if mismatch else \
                "tool_result_local_missing_or_corrupt"
            if tool_row is not None and tool_row[7] == "pending":
                cursor.execute(
                    "UPDATE v29_exec.tool_result_records SET settlement_state='quarantined' "
                    "WHERE external_execution_id=%s AND attempt=%s AND settlement_state='pending'",
                    (execution_id, int(attempt)))
            _tool_result_quarantine_debt(
                cursor, execution_id, int(attempt), reason, evidence_ref)
            return {
                "status": "Quarantined", "reason": reason,
                "detail": local_error, "path": evidence_ref,
            }

        assert slot is not None and body is not None and semantic_exact is not None
        assert semantic_digest is not None and outcome is not None

        if tool_row is not None:
            state = tool_row[7]
            if state == "settled":
                return {"status": "Replay", "reason": "already_settled", "path": slot.path}
            if state != "pending":
                return {"status": "Quarantined", "reason": "tool_result_quarantined", "path": slot.path}
            if core_state == "RECEIPTED" and owner is not None and current_fence is not None:
                if execution_outcome != outcome:
                    _tool_result_quarantine_debt(
                        cursor, execution_id, int(attempt),
                        "tool_result_outcome_digest_mismatch", slot.path)
                    return {"status": "Quarantined", "reason": "tool_result_outcome_digest_mismatch",
                            "path": slot.path}
                cursor.execute(
                    "SELECT generation FROM v29_exec.external_obligations "
                    "WHERE external_execution_id=%s", (execution_id,))
                obligation_row = cursor.fetchone()
                settle_request = {
                    "identity": {
                        "execution_id": execution_id,
                        "attempt": int(attempt),
                        "idempotency_key": record["idempotency_key"],
                        "original_fence": record["original_fence"],
                    },
                    "auth": {"owner": owner, "current_fence": current_fence},
                    "outcome": execution_outcome,
                    "outcome_digest": execution_outcome_digest,
                }
                if obligation_row is not None:
                    settle_request["obligation_generation"] = int(obligation_row[0])
                settled = adapter.settle(settle_request)
                if settled["status"] in ("Committed", "Replay"):
                    return {"status": "Settled", "reason": "recovery_settled",
                            "path": slot.path, "settle": settled}
                return {"status": "Conflict", "reason": settled.get("reason") or "settle_failed",
                        "path": slot.path}
            return {"status": "Replay", "reason": "already_promoted_pending", "path": slot.path}

        normalized_json = None
        exact_bytes = None
        if outcome == "responded_ok":
            normalized_json = canonical_json_bytes(body).decode()
        else:
            exact_bytes = semantic_exact
        tool_result_id = deterministic_tool_result_id(execution_id, int(attempt), effect_id)
        cursor.execute(
            "INSERT INTO v29_exec.tool_result_records "
            "(tool_result_id, external_execution_id, attempt, effect_id, normalized_value, exact_response_bytes, "
            " response_digest, local_buffer_digest, promoted_from_buffer, settlement_state) "
            "VALUES (%s::uuid, %s, %s, %s::uuid, %s::jsonb, %s::bytea, %s, %s, true, 'pending')",
            (tool_result_id, execution_id, int(attempt), str(effect_id), normalized_json,
             exact_bytes, semantic_digest, slot.digest))
        return {"status": "Promoted", "reason": "promoted_from_guard_local_buffer",
                "tool_result_id": tool_result_id, "path": slot.path,
                "local_buffer_digest": slot.digest, "response_digest": semantic_digest}


class ObligationRefusal(RuntimeError):
    pass


def self_connection_cursor(adapter):
    return adapter.connection.cursor()


def attach_connection(adapter: PermitSqlAdapter, connection) -> PermitSqlAdapter:
    adapter.connection = connection
    return adapter
