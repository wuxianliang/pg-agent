#!/usr/bin/env python3
"""V29 G3-S7 gate (3/4): a tool result is produced once, promoted once, recoverable."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec.evidence import EvidenceStore  # noqa: E402
from v29.exec.ledger import outcome_digest, recover_tool_result  # noqa: E402
from v29.exec.tool_result import (  # noqa: E402
    GuardLocalToolResultBuffer,
    ToolResultBuffer,
    ToolResultExistsError,
    canonical_json_bytes,
    deterministic_tool_result_id,
    load_validated_tool_result,
    project_process_response,
    sha256_hex,
    tool_result_file_name,
)

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def success_frame(value):
    return (json.dumps({"v": 2, "ok": True, "result": {"value": value}},
                       sort_keys=True, separators=(",", ":")) + "\n").encode()


def error_frame(code="typed_error", message="bounded"):
    return (json.dumps({"v": 2, "ok": False, "error": {"code": code, "message": message}},
                       sort_keys=True, separators=(",", ":")) + "\n").encode()


def insert_execution(connection, execution_id, *, owner="owner-tool-recovery",
                     fence="fence-tool-recovery", core_state="DISPATCHED",
                     outcome=None, digest=None):
    ticket = sha256_hex((execution_id + ":ticket").encode())
    retry = json.dumps({"schema_version": "v25-retry-policy-v1", "automatic_retry": "forbidden",
                        "new_attempt": "requires_new_policy_commit"}, separators=(",", ":"))
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records "
            "(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest, "
            " artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget, "
            " deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
            "VALUES (%s,1,%s,%s,%s,%s,'script',%s,'approval',%s,%s,'{}'::jsonb,'{}'::jsonb,%s::jsonb,%s,%s,%s,%s,1,2)",
            (execution_id, "idem-" + execution_id, fence, owner,
             sha256_hex((execution_id + ":artifact").encode()),
             sha256_hex((execution_id + ":runtime").encode()),
             sha256_hex((execution_id + ":descriptor").encode()),
             sha256_hex((execution_id + ":input").encode()), retry, ticket,
             core_state, outcome, digest))
    connection.commit()
    return {"owner": owner, "fence": fence, "idempotency_key": "idem-" + execution_id,
            "ticket_digest": ticket}


def activate_owner(connection, owner, fence):
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,60000,1000)",
            (owner, fence))
    connection.commit()


def insert_tool_record(connection, execution_id, effect_id, body, exact, response_digest,
                       local_digest, state="pending"):
    normalized = canonical_json_bytes(body).decode() if body["result"]["status"] == "ok" else None
    exact_bytes = exact if body["result"]["status"] != "ok" else None
    settled_at = "now()" if state == "settled" else "NULL"
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.tool_result_records "
            "(tool_result_id, external_execution_id, attempt, effect_id, normalized_value, exact_response_bytes, "
            " response_digest, local_buffer_digest, promoted_from_buffer, settlement_state, settled_at) "
            "VALUES (%s::uuid,%s,1,%s::uuid,%s::jsonb,%s::bytea,%s,%s,true,%s," + settled_at + ")",
            (deterministic_tool_result_id(execution_id, 1, effect_id), execution_id, effect_id,
             normalized, exact_bytes, response_digest, local_digest, state))
    connection.commit()


def scalar(connection, sql, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
    connection.rollback()
    return None if row is None else row[0]


def run_durable_lifecycle_db_lane():
    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-tool-result") as cluster:
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, registry)
            connection.commit()
            effect_id = str(uuid.uuid4())

            with tempfile.TemporaryDirectory(prefix="g3-tool-result-db-") as base:
                # Crash after child response but before PostgreSQL promotion: the exact
                # frame is recovered from the digest-addressed guard-local file and promoted once.
                execution_id = "exec-tool-promote-" + uuid.uuid4().hex[:8]
                insert_execution(connection, execution_id)
                evidence_dir = os.path.join(base, "promote")
                os.mkdir(evidence_dir, 0o700)
                payload = success_frame({"echo": "durable"})
                body, semantic_exact, semantic_digest = project_process_response(payload)
                durable = GuardLocalToolResultBuffer(evidence_dir, execution_id, 1).write_exact_once(payload)
                result = recover_tool_result(
                    connection, execution_id=execution_id, attempt=1, effect_id=effect_id,
                    evidence_dir=evidence_dir)
                check(result["status"] == "Promoted" and result["response_digest"] == semantic_digest,
                      f"crash recovery must promote a valid guard-local result: {result}")
                connection.commit()
                row_count = scalar(connection,
                    "SELECT count(*) FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (execution_id,))
                state = scalar(connection,
                    "SELECT settlement_state FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (execution_id,))
                stored_digest = scalar(connection,
                    "SELECT response_digest FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (execution_id,))
                normalized = scalar(connection,
                    "SELECT normalized_value::text FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (execution_id,))
                check(row_count == 1 and state == "pending" and stored_digest == semantic_digest
                      and json.loads(normalized) == body,
                      "first recovery promotes exactly one pending normalized PostgreSQL row")
                again = recover_tool_result(
                    connection, execution_id=execution_id, attempt=1, effect_id=effect_id,
                    evidence_dir=evidence_dir)
                connection.commit()
                row_count_after = scalar(connection,
                    "SELECT count(*) FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (execution_id,))
                check(again["status"] == "Replay" and again["reason"] == "already_promoted_pending"
                      and row_count_after == 1,
                      f"second crash recovery is exact replay, never a duplicate promotion: {again}")

                # A typed error is represented by exact semantic bytes rather than normalized success.
                error_execution = "exec-tool-error-" + uuid.uuid4().hex[:8]
                error_effect = str(uuid.uuid4())
                insert_execution(connection, error_execution)
                error_dir = os.path.join(base, "error")
                os.mkdir(error_dir, 0o700)
                error_payload = error_frame()
                error_body, error_exact, _error_digest = project_process_response(error_payload)
                GuardLocalToolResultBuffer(error_dir, error_execution, 1).write_exact_once(error_payload)
                error_recovery = recover_tool_result(
                    connection, execution_id=error_execution, attempt=1, effect_id=error_effect,
                    evidence_dir=error_dir)
                connection.commit()
                check(error_recovery["status"] == "Promoted",
                      f"typed error recovery must promote: {error_recovery}")
                stored_exact = scalar(connection,
                    "SELECT octet_length(exact_response_bytes) FROM v29_exec.tool_result_records "
                    "WHERE external_execution_id=%s", (error_execution,))
                normalized_null = scalar(connection,
                    "SELECT normalized_value IS NULL FROM v29_exec.tool_result_records "
                    "WHERE external_execution_id=%s", (error_execution,))
                check(stored_exact == len(error_exact) and normalized_null is True,
                      "typed error stores exact semantic bytes and no normalized success")

                # Crash after outcome PostgreSQL commit but before settle: recovery finishes
                # settlement through the ordinary settle path and the pending row becomes settled.
                settle_execution = "exec-tool-settle-" + uuid.uuid4().hex[:8]
                settle_effect = str(uuid.uuid4())
                settle_owner = "owner-tool-settle"
                settle_fence = "fence-tool-settle"
                activate_owner(connection, settle_owner, settle_fence)
                settle_payload = success_frame({"echo": "settle"})
                settle_body, settle_exact, settle_digest = project_process_response(settle_payload)
                settle_outcome_digest = outcome_digest("responded_ok", settle_digest, False, False)
                record = insert_execution(
                    connection, settle_execution, owner=settle_owner, fence=settle_fence,
                    core_state="RECEIPTED", outcome="responded_ok", digest=settle_outcome_digest)
                with connection.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO v29_exec.outcome_receipts "
                        "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest, "
                        " evidence_refs, visible, committed_at_ms) "
                        "VALUES (%s,%s,1,'responded_ok',%s,%s,'[]'::jsonb,true,3)",
                        ("orc-" + settle_execution, settle_execution, settle_outcome_digest, settle_digest))
                connection.commit()
                settle_dir = os.path.join(base, "settle")
                os.mkdir(settle_dir, 0o700)
                settle_slot = GuardLocalToolResultBuffer(settle_dir, settle_execution, 1).write_exact_once(settle_payload)
                insert_tool_record(connection, settle_execution, settle_effect, settle_body,
                                   settle_exact, settle_digest, settle_slot.digest, "pending")
                recovered = recover_tool_result(
                    connection, execution_id=settle_execution, attempt=1, effect_id=settle_effect,
                    evidence_dir=settle_dir, owner=record["owner"], current_fence=record["fence"])
                connection.commit()
                check(recovered["status"] == "Settled" and recovered["settle"]["status"] == "Committed",
                      f"pending post-outcome row must finish settlement without rerunning: {recovered}")
                settled_state = scalar(connection,
                    "SELECT settlement_state FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (settle_execution,))
                core_state = scalar(connection,
                    "SELECT core_state FROM v29_exec.execution_records WHERE execution_id=%s",
                    (settle_execution,))
                settle_count = scalar(connection,
                    "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s", (settle_execution,))
                check(settled_state == "settled" and core_state == "SETTLED" and settle_count == 1,
                      "recovery settlement atomically settles tool row, execution and receipt")

                # A pending row whose durable bytes no longer match its metadata is quarantined/debt,
                # never a successful replay.
                mismatch_execution = "exec-tool-mismatch-" + uuid.uuid4().hex[:8]
                mismatch_effect = str(uuid.uuid4())
                insert_execution(connection, mismatch_execution)
                mismatch_dir = os.path.join(base, "mismatch")
                os.mkdir(mismatch_dir, 0o700)
                mismatch_payload = success_frame({"echo": "mismatch"})
                mismatch_body, mismatch_exact, mismatch_digest = project_process_response(mismatch_payload)
                GuardLocalToolResultBuffer(mismatch_dir, mismatch_execution, 1).write_exact_once(mismatch_payload)
                insert_tool_record(connection, mismatch_execution, mismatch_effect, mismatch_body,
                                   mismatch_exact, mismatch_digest, "0" * 64, "pending")
                mismatch = recover_tool_result(
                    connection, execution_id=mismatch_execution, attempt=1, effect_id=mismatch_effect,
                    evidence_dir=mismatch_dir)
                connection.commit()
                mismatch_state = scalar(connection,
                    "SELECT settlement_state FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (mismatch_execution,))
                mismatch_debt = scalar(connection,
                    "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id=%s "
                    "AND reason_code='tool_result_local_digest_mismatch'", (mismatch_execution,))
                check(mismatch["status"] == "Quarantined" and mismatch_state == "quarantined"
                      and mismatch_debt == 1,
                      f"digest mismatch must quarantine and never succeed: {mismatch}")

                # Once PostgreSQL has settled, loss/corruption of local bytes is durable debt;
                # the immutable settled row is not rewritten into a fake success or erased.
                loss_execution = "exec-tool-loss-" + uuid.uuid4().hex[:8]
                loss_effect = str(uuid.uuid4())
                insert_execution(connection, loss_execution, core_state="SETTLED",
                                 outcome="responded_ok", digest=settle_outcome_digest)
                loss_dir = os.path.join(base, "loss")
                os.mkdir(loss_dir, 0o700)
                loss_payload = success_frame({"echo": "loss"})
                loss_body, loss_exact, loss_digest = project_process_response(loss_payload)
                loss_slot = GuardLocalToolResultBuffer(loss_dir, loss_execution, 1).write_exact_once(loss_payload)
                insert_tool_record(connection, loss_execution, loss_effect, loss_body,
                                   loss_exact, loss_digest, loss_slot.digest, "settled")
                os.unlink(loss_slot.path)
                loss = recover_tool_result(
                    connection, execution_id=loss_execution, attempt=1, effect_id=loss_effect,
                    evidence_dir=loss_dir)
                connection.commit()
                loss_state = scalar(connection,
                    "SELECT settlement_state FROM v29_exec.tool_result_records WHERE external_execution_id=%s",
                    (loss_execution,))
                loss_debt = scalar(connection,
                    "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id=%s "
                    "AND reason_code='tool_result_local_missing_or_corrupt'", (loss_execution,))
                check(loss["status"] == "Quarantined" and loss_state == "settled" and loss_debt == 1,
                      f"settled PG plus missing local bytes must be debt, never success: {loss}")
        finally:
            connection.close()


def run_response_validation_lane():
    def rejected(payload, label):
        try:
            project_process_response(payload)
            return False
        except ValueError:
            return True

    nested = 0
    for _ in range(100):
        nested = [nested]
    check(rejected(success_frame(nested), "deep"),
          "response JSON deeper than the v25 wire limit is refused without recursion failure")

    bad_meta = (json.dumps({"v": 2, "ok": True,
                            "result": {"value": 1, "meta": {"wall_ms": "7"}}},
                           sort_keys=True, separators=(",", ":")) + "\n").encode()
    check(rejected(bad_meta, "meta"),
          "non-integer response wall-clock metadata is refused")
    check(rejected(error_frame(code="TypedError"), "code"),
          "an error code outside the v25 lowercase profile is refused")
    check(rejected(error_frame(message="x" * 1025), "message"),
          "an overlong error message is refused")

    with tempfile.TemporaryDirectory(prefix="g3-tool-validation-") as base:
        execution_id = "exec-validation-" + uuid.uuid4().hex[:8]
        payload = success_frame({"echo": "validated"})
        slot = GuardLocalToolResultBuffer(base, execution_id, 1).write_exact_once(payload)
        body, _exact, semantic_digest = project_process_response(payload)
        metadata = {
            "effect_id": str(uuid.uuid4()),
            "local_buffer_digest": slot.digest,
            "outcome": "responded_ok",
            "path": slot.path,
            "response_digest": semantic_digest,
        }
        projection = load_validated_tool_result(
            metadata, "responded_ok", semantic_digest, execution_id, 1)
        check(projection["body"] == body and projection["response_digest"] == semantic_digest,
              "a digest-addressed deterministic local path validates into the PostgreSQL projection")
        copied = os.path.join(base, "copied.bin")
        with open(copied, "wb") as stream:
            stream.write(payload)
        wrong_path = dict(metadata, path=copied)
        try:
            load_validated_tool_result(wrong_path, "responded_ok", semantic_digest, execution_id, 1)
            wrong_path_rejected = False
        except ValueError as exc:
            wrong_path_rejected = str(exc) == "tool_result_path_key_mismatch"
        check(wrong_path_rejected and Path(slot.path).name == tool_result_file_name(
            execution_id, 1, slot.digest),
            "metadata cannot bypass the deterministic execution/attempt/digest filename binding")


def run_durable_buffer_lane():
    with tempfile.TemporaryDirectory(prefix="g3-tool-buffer-") as base:
        payload = success_frame({"echo": "ok"})
        buffer = GuardLocalToolResultBuffer(base, "exec-durable", 1)
        first = buffer.write_exact_once(payload)
        check(Path(first.path).read_bytes() == payload,
              "the guard-local file contains exact response bytes")
        check(first.digest in Path(first.path).name and first.digest == sha256_hex(payload),
              "the guard-local filename durably carries the exact-byte digest")
        mode = os.stat(first.path).st_mode & 0o777
        check(mode == 0o600, f"the guard-local response file is private 0600, saw {mode:o}")
        try:
            buffer.write_exact_once(b"attacker")
            duplicate = None
        except ToolResultExistsError as exc:
            duplicate = exc.existing
        check(duplicate == first and Path(first.path).read_bytes() == payload,
              "a same-key duplicate write never overwrites the first exact bytes")
        with open(first.path, "wb") as stream:
            stream.write(b"corrupt" + bytes([10]))
        try:
            buffer.inspect()
            corrupt_refused = False
        except ValueError:
            corrupt_refused = True
        check(corrupt_refused, "corrupted guard-local bytes are never authenticated as recoverable")


def main() -> int:
    global CASES
    CASES = 0

    buffer = ToolResultBuffer()

    # 1. A promoted result is visible and recoverable.
    buffer.buffer("exec-1", 1, b"payload-1")
    check(buffer.recover("exec-1", 1) == b"payload-1", "a buffered result is recoverable")
    check(buffer.promote("exec-1", 1) == "promoted", "the first promotion succeeds")
    check(buffer.recover("exec-1", 1) == b"payload-1", "a promoted result is still recoverable")

    # 2. A second promotion is refused: a result becomes visible exactly once.
    check(buffer.promote("exec-1", 1) == "already_promoted", "the second promotion is refused")

    # 3. Buffering the same key twice keeps the first payload.
    buffer.buffer("exec-2", 1, b"first")
    buffer.buffer("exec-2", 1, b"second")
    check(buffer.recover("exec-2", 1) == b"first", "re-buffering keeps the first payload")

    # 4. Promoting an unbuffered key is not a promotion.
    check(buffer.promote("exec-3", 1) == "buffered", "an unknown key cannot be promoted")

    # 5. Promotion through the evidence store is durable and ordered.
    with tempfile.TemporaryDirectory(prefix="g3-result-") as base:
        with EvidenceStore(os.path.join(base, "ev")) as store:
            outcome = buffer.promote_to_evidence(store, "exec-2", 1)
            check(outcome == "promoted", "promotion through evidence succeeds")
            check(Path(base, "ev", "exec-2_1").read_bytes() == b"first",
                  "the promoted payload is on disk")
            again = buffer.promote_to_evidence(store, "exec-2", 1)
            check(again == "already_promoted", "a second durable promotion is refused")

    # 6. Attempts are distinct keys: two attempts of one execution do not collide.
    buffer.buffer("exec-4", 1, b"attempt-1")
    buffer.buffer("exec-4", 2, b"attempt-2")
    check(buffer.recover("exec-4", 1) == b"attempt-1", "attempt 1 keeps its payload")
    check(buffer.recover("exec-4", 2) == b"attempt-2", "attempt 2 keeps its payload")

    run_response_validation_lane()
    run_durable_buffer_lane()
    run_durable_lifecycle_db_lane()

    print(f"[passed] v29 g3 tool result; cases={CASES}; stage=G3-S7")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
