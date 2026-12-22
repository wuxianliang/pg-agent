#!/usr/bin/env python3
"""GC-05 schema_v3 gate: additive migration 10 and contract-v2 SQL semantics.

This gate runs the real PostgreSQL migration chain in disposable scratch clusters.
It proves registration, composition integrity, strict canonical admission,
method-aware replay/conflict, stale zero writes, refusal shape and receipt byte
stability.  It is not an OA/ES vector-lane execution claim.
"""
from __future__ import annotations

import hashlib
import json
import queue
import subprocess
import threading
import time
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json, parse_response_envelope  # noqa: E402
from v29.exec import native  # noqa: E402
from v29.exec.ledger import (  # noqa: E402
    PermitSqlAdapter,
    attach_connection,
    record_ticket_digest,
)

CASES = 0
POLICY = "a" * 64
APPROVAL_POLICY = "b" * 64
SERVICE_METHODS = [
    "create", "mark_boundary_committed", "mark_executing", "mark_evidence_ready",
    "mark_settled", "mark_visibility_unknown", "mark_unknown", "start_compensation",
    "mark_compensated", "mark_compensation_failed", "mark_compensation_not_sent",
    "mark_not_sent", "resolve", "classify_visibility", "reconcile_orphan", "get",
]


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def envelope(method: str, payload: dict, key: str) -> bytes:
    return canonical_json_bytes({
        "schema": "v29-exec-seam/v1", "v": 1, "principal": "advisory",
        "request_key": key, "method": method, "payload": payload,
    })


def service_call(connection, method: str, raw: bytes) -> tuple[bytes, dict]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_exec.obligation_{method}(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    connection.commit()
    return response, json.loads(response.decode("utf-8"))


def call(connection, method: str, payload: dict, key: str) -> tuple[bytes, dict]:
    return service_call(connection, method, envelope(method, payload, key))


def entrypoint_call(connection, function: str, method: str, payload: dict, key: str) -> tuple[bytes, dict]:
    raw = envelope(method, payload, key)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_exec.{function}(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    connection.commit()
    return response, json.loads(response.decode("utf-8"))


def approval_call(connection, function: str, method: str, payload: dict, key: str) -> tuple[bytes, dict]:
    raw = envelope(method, payload, key)
    return approval_raw_call(connection, function, raw)


def approval_raw_call(connection, function: str, raw: bytes) -> tuple[bytes, dict]:
    response, parsed = approval_raw_call_no_commit(connection, function, raw)
    connection.commit()
    return response, parsed


def approval_raw_call_no_commit(connection, function: str, raw: bytes) -> tuple[bytes, dict]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_cordis.{function}(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    return response, json.loads(response.decode("utf-8"))


def service_raw_call_no_commit(connection, method: str, raw: bytes) -> tuple[bytes, dict]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_exec.obligation_{method}(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    return response, json.loads(response.decode("utf-8"))


def seed_policy(connection, policy_id: str = POLICY, approval_required: bool = False) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.compensation_policies "
            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
            " unknown_safe, approval_required, created_by) "
            "VALUES (%s, 'g3v2-test', '{}'::jsonb, convert_to('{}', 'UTF8'), true, %s, 'seed')",
            (policy_id, approval_required))
    connection.commit()


def create_payload(policy_id: str = POLICY) -> dict:
    return {
        "external_execution_id": "ext-" + uuid.uuid4().hex[:10],
        "origin_execution_id": "origin-" + uuid.uuid4().hex[:10],
        "effect_id": str(uuid.uuid4()), "run_id": str(uuid.uuid4()),
        "episode_id": str(uuid.uuid4()), "fiber_id": str(uuid.uuid4()),
        "compensation_policy_id": policy_id, "compensation_parameters": {},
    }


def receipt_count(connection) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_exec.obligation_receipts_v2")
        count = cursor.fetchone()[0]
    connection.rollback()
    return int(count)


def approval_count(connection) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.operator_approvals")
        count = cursor.fetchone()[0]
    connection.rollback()
    return int(count)


def compensation_attempts(connection, obligation_id: str) -> list[dict]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT attempt, state, failure_error_code, admission_receipt, settled_at "
            "  FROM v29_exec.compensation_attempts WHERE obligation_id = %s ORDER BY attempt",
            (obligation_id,))
        rows = cursor.fetchall()
    connection.rollback()
    return [{"attempt": attempt, "state": state, "failure_error_code": failure,
             "admission_receipt": admission_receipt, "settled_at": settled_at}
            for attempt, state, failure, admission_receipt, settled_at in rows]


def insert_execution_record(connection, execution_id: str, *, attempt: int = 1,
                            core_state: str = "CLAIMED", outcome: str | None = None,
                            boundary: bool = False) -> str:
    """Insert one minimal durable execution fixture and optionally its boundary."""
    ticket_digest = hashlib.sha256(("ticket:" + execution_id + ":" + str(attempt)).encode()).hexdigest()
    outcome_digest = hashlib.sha256(("outcome:" + execution_id + ":" + str(attempt)).encode()).hexdigest() if outcome else None
    retry_policy = json.dumps({
        "schema_version": "v25-retry-policy-v1",
        "automatic_retry": "forbidden",
        "new_attempt": "requires_new_policy_commit",
    }, sort_keys=True, separators=(",", ":"))
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records "
            "(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest, "
            " artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget, "
            " deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'{}'::jsonb,'{}'::jsonb,%s::jsonb,%s,%s,%s,%s,1,1)",
            (execution_id, attempt, "idem-" + execution_id, "fence-1", "owner-1", "c" * 64,
             "script", "d" * 64, "approval-1", "e" * 64, "f" * 64,
             retry_policy, ticket_digest, core_state, outcome, outcome_digest))
        if boundary:
            cursor.execute(
                "INSERT INTO v29_exec.dispatch_boundaries "
                "(boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, authorization_expiry_ms) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                ("boundary-" + execution_id, execution_id, attempt, ticket_digest, "fence-1", 2, 60000))
    connection.commit()
    return ticket_digest


def insert_evidence_row(connection, execution_id: str, *, attempt: int = 1,
                        ticket_digest: str, observation: str = "known_not_sent",
                        boundary_id: str | None = None, visibility: str = "visible") -> str:
    """Insert one typed evidence-index row with otherwise inert fixture facts."""
    evidence_id = str(uuid.uuid4())
    wire = hashlib.sha256((evidence_id + observation).encode()).hexdigest()
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.evidence_index "
            "(evidence_id, execution_id, attempt, schema_version, idempotency_key, original_fence, current_fence, "
            " ticket_digest, boundary_id, observation, response_digest, wire_sha256, monotonic_ms, "
            " ledger_time_lower_bound_ms, ledger_time_upper_bound_ms, exit_code, signal, timed_out, stderr_truncated, "
            " cleanup_status, manual_debt, residual_debt, artifact_digest, runtime_digest, visibility, retention_class, settlement_state) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,"
            "'R3 observation JSONL','pending')",
            (evidence_id, execution_id, attempt, "v25-evidence-record-v2", "idem-" + execution_id,
             "fence-1", "fence-1", ticket_digest, boundary_id, observation, None, wire, 10, 1, 2,
             None, None, None, None, "verified_clean", False, None, "c" * 64, "d" * 64, visibility))
    connection.commit()
    return evidence_id


def activate_owner(connection, owner: str, fence: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) "
            "VALUES (%s,%s,1,0,0,60000,1000)",
            (owner, fence))
    connection.commit()


def retry_descriptor() -> dict:
    return {
        "approval_id": "approval-retry",
        "args_schema": {
            "properties": {"dedup_key": "string", "input": "object"},
            "required": ["input", "dedup_key"],
            "schema_version": "v25-args-schema-v1",
        },
        "artifact_mode": "script", "artifact_path": "/tmp/retry-artifact.py",
        "argv0": "/usr/bin/python3", "cwd": "/tmp", "env": {"LANG": "C"},
        "limits": {"cleanup_margin_ms": 100, "max_action_deadline_ms": 900,
                   "stderr_bytes": 1024, "stdout_bytes": 2048, "timeout_ms": 1000},
        "profile": "v25-process-invoke-v1",
        "resource": {"fd_policy": "stdio_only", "process_group": "new"},
        "retry_policy": {"automatic_retry": "forbidden", "new_attempt": "requires_new_policy_commit",
                         "schema_version": "v25-retry-policy-v1"},
        "schema_version": "v25-process-descriptor-v1", "tool": "fixture.retry.tool",
    }


def retry_wire(execution_id: str, attempt: int, key: str = "same-key") -> dict:
    return {
        "args": {"dedup_key": key, "input": {"x": 1}},
        "operation": "invoke", "reservation": "v25:%s:%s" % (execution_id, attempt),
        "tool": "fixture.retry.tool", "v": 2,
    }


def domain_digest(domain: bytes, payload: bytes) -> str:
    return hashlib.sha256(domain + b"\0" + payload).hexdigest()


def retry_record(execution_id: str, attempt: int, descriptor_digest: str, wire: dict,
                 owner: str, fence: str) -> dict:
    input_digest = domain_digest(b"v25.input.v1", canonical_json_bytes(wire) + b"\n")
    return {
        "artifact_ref": {"approval_id": "approval-retry", "artifact_digest": "a" * 64,
                         "artifact_mode": "script", "descriptor_digest": descriptor_digest,
                         "runtime_digest": "b" * 64},
        "attempt": attempt, "budget": {"max_units": 1},
        "deadline": {"action_deadline_ms": 250}, "execution_id": execution_id,
        "idempotency_key": "idem-" + execution_id,
        "input_bytes_sha256": input_digest, "original_fence": fence, "original_owner": owner,
        "retry_policy": {"automatic_retry": "forbidden", "new_attempt": "requires_new_policy_commit",
                         "schema_version": "v25-retry-policy-v1"},
    }


def retry_policy_call(connection, raw: bytes, *, commit: bool = True) -> tuple[bytes, dict]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_exec.new_attempt_policy_apply(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    return response, json.loads(response.decode("utf-8"))


def retry_auth_count(connection, state: str | None = None) -> int:
    sql = "SELECT count(*) FROM v29_exec.new_attempt_authorizations"
    if state is not None:
        sql += " WHERE state = " + repr(state)
    with connection.cursor() as cursor:
        cursor.execute(sql)
        count = cursor.fetchone()[0]
    connection.rollback()
    return int(count)


def retry_execution_auth_states(connection, execution_id: str) -> list[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state FROM v29_exec.new_attempt_authorizations "
            "WHERE execution_id = %s ORDER BY next_attempt",
            (execution_id,))
        states = [row[0] for row in cursor.fetchall()]
    connection.rollback()
    return states


def make_retry_fixture(connection, execution_id: str | None = None) -> dict:
    """Insert one trusted SETTLED known_not_sent attempt and derive exact retry inputs."""
    execution_id = execution_id or ("exec-retry-" + uuid.uuid4().hex[:10])
    owner = "owner-" + execution_id[-8:]
    fence = "fence-" + execution_id[-8:]
    obligation_id = str(uuid.uuid4())
    activate_owner(connection, owner, fence)
    descriptor = retry_descriptor()
    descriptor_digest = domain_digest(b"v25.process.descriptor.v1", canonical_json_bytes(descriptor))
    prior_wire = retry_wire(execution_id, 1)
    next_wire = retry_wire(execution_id, 2)
    prior_record = retry_record(execution_id, 1, descriptor_digest, prior_wire, owner, fence)
    next_record = retry_record(execution_id, 2, descriptor_digest, next_wire, owner, fence)
    prior_ticket = record_ticket_digest(prior_record)
    prior_wire_sha = hashlib.sha256(canonical_json_bytes(prior_wire) + b"\n").hexdigest()
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records "
            "(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest, "
            " artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget, "
            " deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
            "VALUES (%s,1,%s,%s,%s,%s,'script',%s,'approval-retry',%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,"
            "'SETTLED','known_not_sent',%s,1,1)",
            (execution_id, prior_record["idempotency_key"], fence, owner, "a" * 64, "b" * 64,
             descriptor_digest, prior_record["input_bytes_sha256"],
             canonical_json_bytes(prior_record["budget"]).decode(),
             canonical_json_bytes(prior_record["deadline"]).decode(),
             canonical_json_bytes(prior_record["retry_policy"]).decode(),
             prior_ticket, "c" * 64))
        cursor.execute(
            "INSERT INTO v29_exec.external_obligations "
            "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, episode_id, fiber_id, "
            " attribution_state, state, generation, compensation_policy_id, compensation_parameters) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'unattributed','planned',1,%s,'{}'::jsonb)",
            (obligation_id, execution_id, "origin-" + execution_id, str(uuid.uuid4()), str(uuid.uuid4()),
             str(uuid.uuid4()), str(uuid.uuid4()), POLICY))
        cursor.execute(
            "INSERT INTO v29_exec.evidence_index "
            "(evidence_id, execution_id, attempt, schema_version, idempotency_key, original_fence, current_fence, "
            " ticket_digest, boundary_id, observation, response_digest, wire_sha256, monotonic_ms, "
            " ledger_time_lower_bound_ms, ledger_time_upper_bound_ms, exit_code, signal, timed_out, stderr_truncated, "
            " cleanup_status, manual_debt, residual_debt, artifact_digest, runtime_digest, visibility, retention_class, settlement_state) "
            "VALUES (%s,%s,1,'v25-evidence-record-v2',%s,%s,%s,%s,NULL,'known_not_sent',NULL,%s,10,1,2,"
            "NULL,NULL,NULL,NULL,'verified_clean',false,NULL,%s,%s,'visible','R3 observation JSONL','pending')",
            (str(uuid.uuid4()), execution_id, prior_record["idempotency_key"], fence, fence,
             prior_ticket, prior_wire_sha, "a" * 64, "b" * 64))
    connection.commit()
    payload = {
        "descriptor": descriptor, "execution_id": execution_id, "next_attempt": 2,
        "next_record": next_record, "next_wire": next_wire,
        "peer_dedup_binding": {"descriptor_digest": descriptor_digest,
                               "peer_promise": "same_key_non_repetition",
                               "schema_version": "v29-peer-dedup-descriptor-binding-v1",
                               "wire_key_field": "dedup_key"},
        "policy_commit": True, "prior_attempt": 1, "prior_wire": prior_wire,
    }
    envelope_value = {"schema": "v29-new-attempt-policy/v1", "v": 1, "principal": "advisory",
                      "request_key": "retry-" + uuid.uuid4().hex[:8],
                      "method": "commit", "payload": payload}
    return {"execution_id": execution_id, "owner": owner, "fence": fence,
            "obligation_id": obligation_id, "expected_obligation_generation": 1,
            "descriptor": descriptor, "descriptor_digest": descriptor_digest,
            "prior_wire": prior_wire, "next_wire": next_wire,
            "prior_record": prior_record, "next_record": next_record,
            "payload": payload, "envelope": envelope_value,
            "raw": canonical_json_bytes(envelope_value)}


def retry_claim_request(fixture: dict) -> dict:
    record = fixture["next_record"]
    return {
        "record": record, "auth": native.make_auth(fixture["owner"], fixture["fence"]),
        "ticket_digest": record_ticket_digest(record),
        "obligation_required": True,
        "expected_obligation_generation": fixture["expected_obligation_generation"],
    }


def retry_claim(adapter, fixture: dict) -> dict:
    return adapter.claim(retry_claim_request(fixture))


def insert_restore_epoch(connection) -> str:
    restore_epoch_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.restore_epochs "
            "(restore_epoch_id, pg_restore_point, evidence_jsonl_high_watermark, "
            " cas_manifest_high_watermark, owner_generation, status) "
            "VALUES (%s,%s,0,0,1,'open')",
            (restore_epoch_id, "restore-point-" + uuid.uuid4().hex[:8]))
    connection.commit()
    return restore_epoch_id


def execution_fact_counts(connection, execution_id: str) -> tuple[int, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_exec.execution_records WHERE execution_id = %s",
                       (execution_id,))
        executions = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id = %s",
                       (execution_id,))
        boundaries = int(cursor.fetchone()[0])
    connection.rollback()
    return executions, boundaries


def insert_open_debt(connection, execution_id: str, *, attempt: int = 1) -> str:
    debt_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.v25_residual_debts "
            "(residual_debt_id, execution_id, attempt, debt_class, state, evidence_ref, reason_code) "
            "VALUES (%s,%s,%s,'debt','open',%s,%s)",
            (debt_id, execution_id, attempt, "evidence-original-1", "send_uncertain_adopted_as_debt"))
    connection.commit()
    return debt_id


def original_fact_snapshot(connection, execution_id: str, obligation_id: str) -> str:
    """Serialize the original execution/boundary/debt facts and immutable effect binding."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT row_to_json(er)::text FROM "
            "(SELECT * FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = 1) er",
            (execution_id,))
        execution_json = cursor.fetchone()[0]
        cursor.execute(
            "SELECT coalesce(json_agg(row_to_json(b))::text, '[]') FROM "
            "(SELECT * FROM v29_exec.dispatch_boundaries WHERE execution_id = %s AND attempt = 1 ORDER BY boundary_id) b",
            (execution_id,))
        boundary_json = cursor.fetchone()[0]
        cursor.execute(
            "SELECT coalesce(json_agg(row_to_json(d))::text, '[]') FROM "
            "(SELECT * FROM v29_exec.v25_residual_debts WHERE execution_id = %s AND attempt = 1 ORDER BY residual_debt_id) d",
            (execution_id,))
        debt_json = cursor.fetchone()[0]
        cursor.execute(
            "SELECT row_to_json(o)::text FROM "
            "(SELECT obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, episode_id, fiber_id "
            "  FROM v29_exec.external_obligations WHERE obligation_id = %s) o",
            (obligation_id,))
        identity_json = cursor.fetchone()[0]
    connection.rollback()
    return json.dumps({
        "boundary": boundary_json,
        "debt": debt_json,
        "execution": execution_json,
        "identity": identity_json,
    }, sort_keys=True, separators=(",", ":"))


def obligation_row(connection, obligation_id: str) -> tuple[str, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT state, generation FROM v29_exec.external_obligations WHERE obligation_id = %s",
                       (obligation_id,))
        row = cursor.fetchone()
    connection.rollback()
    return row


def approval_row(connection, approval_ref: str) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT run_id::text, obligation_id::text, compensation_policy_id, issued_by, expiry_ms, "
            "       revoked_at IS NOT NULL, consumed_boundary_ref "
            "  FROM v29_cordis.operator_approvals WHERE approval_ref = %s",
            (approval_ref,))
        row = cursor.fetchone()
    connection.rollback()
    if row is None:
        raise AssertionError("approval row is missing")
    return {"run_id": row[0], "obligation_id": row[1], "compensation_policy_id": row[2],
            "issued_by": row[3], "expiry_ms": row[4], "revoked": row[5],
            "consumed_boundary_ref": row[6]}


def run_thread(operation):
    results = queue.Queue()

    def target():
        try:
            results.put((True, operation()))
        except Exception as exc:  # test orchestration must surface the exact worker failure
            results.put((False, exc))

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    return worker, results


def mutated_envelope(method: str, payload: dict, key: str, replacement: bytes) -> bytes:
    base = envelope(method, payload, key)
    canonical_payload = canonical_json_bytes(payload)
    check(base.count(canonical_payload) == 1, "test fixture payload occurs exactly once")
    return base.replace(canonical_payload, replacement, 1)


def main() -> int:
    global CASES
    CASES = 0

    # Composition is deterministic and the generated successor artifact is not edited by hand.
    composed = subprocess.run(
        [str(ROOT / ".venv/bin/python"), "tools/compose_exec_schema.py", "--check"],
        cwd=ROOT, capture_output=True, text=True, timeout=60)
    check(composed.returncode == 0, f"composer --check is green: {composed.stderr.strip()[:200]}")
    generated = (ROOT / "v29/exec/schema_v3.sql").read_text()
    check("GENERATED by tools/compose_exec_schema.py. Do not edit." in generated,
          "schema_v3.sql is marked generated")
    manifest = json.loads((ROOT / "v29/exec/guarded_exec_manifest.json").read_text())
    check(manifest["step"] == "0010_exec_obligation_contract_v2", "generated manifest names version-10 step")
    check(manifest["function_count"] == 26 and manifest["service_methods"] == 16,
          "manifest inventory carries the v3 helper surface plus sixteen service methods")
    check(manifest["retry_step"]["step"] == "0011_exec_new_attempt_policy" and
          manifest["retry_step"]["function_count"] == 14,
          "manifest carries the additive retry step inventory")
    check(len(manifest["replaces_all"]) == 18, "eighteen same-signature entrypoints are replaced")
    check(manifest["cordis_approval_function_count"] == 4 and
          manifest["cordis_approval_functions"] == [
              "v29_cordis.apply_approval", "v29_cordis.approval_get",
              "v29_cordis.approval_issue", "v29_cordis.approval_revoke"],
          "manifest inventory carries the approval helper and three entrypoints")

    # Catalog/profile wiring: g3v2 is additive, while legacy g3/g4 and the version-6
    # reserved hole remain exactly as before.
    entry = migrations.MIGRATION_CATALOG[10]
    check(entry.step_name == "0010_exec_obligation_contract_v2", "catalog names version 10")
    check(entry.schema_filenames == ("schema_v3.sql",), "catalog binds schema_v3.sql")
    check(entry.depends_on == (8,), "version 10 depends only on version 8")
    retry_entry = migrations.MIGRATION_CATALOG[11]
    check(retry_entry.step_name == "0011_exec_new_attempt_policy" and
          retry_entry.schema_filenames == ("schema_v3_retry.sql",) and retry_entry.depends_on == (10,),
          "catalog binds schema_v3_retry.sql as version 11")
    check(migrations.G3V2_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8, 10, 11), "g3v2 version set")
    check(migrations.G3_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8), "legacy g3 remains frozen")
    check(migrations.G4_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8, 9), "legacy g4 remains frozen")
    check(6 not in migrations.G3V2_REQUIRED_VERSIONS and 6 in migrations.G2_RESERVED_HOLE_VERSIONS,
          "version 6 remains the reserved hole")
    v2_success = {"v": 1, "ok": True, "disposition": "committed", "error": None,
                  "obligation": {"generation": 2}, "receipt": {"disposition": "committed"}}
    check(PermitSqlAdapter._service_success(None, v2_success) is True,
          "ledger accepts the contract-v2 committed response shape")
    check(PermitSqlAdapter._service_success(None, dict(v2_success, disposition="replay")) is False,
          "ledger does not treat a replay as a new success")
    check(PermitSqlAdapter._service_success(None, {
          "schema": "v29-exec-obligation-response/v1", "disposition": "committed"}) is True,
          "ledger keeps accepting the legacy v1 response shape")
    check(PermitSqlAdapter._service_obligation(v2_success)["generation"] == 2,
          "ledger reads generation from the v2 obligation object")

    legacy_registry = migrations._load_step_registry(profile="g3")
    check(sorted(legacy_registry.steps) == [1, 2, 3, 4, 5, 7, 8], "legacy g3 registry excludes version 10")
    registry = migrations._load_step_registry(profile="g3v2")
    check(sorted(registry.steps) == [1, 2, 3, 4, 5, 7, 8, 10, 11], "g3v2 registry includes versions 10 and 11")

    # Legacy g3 remains independently applicable on the schema_v2 implementation.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3v2-legacy-control") as legacy_cluster:
        legacy_connection = legacy_cluster.connect()
        try:
            applied = migrations._apply_registered_steps(legacy_connection, legacy_registry)
            check(applied == [1, 2, 3, 4, 5, 7, 8], f"legacy g3 chain still applies: {applied}")
            with legacy_connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('v29_exec.new_attempt_authorizations')")
                legacy_retry_table = cursor.fetchone()[0]
            legacy_connection.rollback()
            check(legacy_retry_table is None,
                  "legacy g3 chain does not gain the additive retry authorization table")

            legacy_owner = "owner-legacy-retry-mode"
            legacy_fence = "fence-legacy-retry-mode"
            activate_owner(legacy_connection, legacy_owner, legacy_fence)
            legacy_adapter = attach_connection(PermitSqlAdapter(), legacy_connection)
            legacy_execution = "exec-legacy-retry-mode"
            legacy_first = native.make_record(legacy_execution, 1, "idem-legacy-retry", legacy_owner, legacy_fence)
            legacy_second = native.make_record(legacy_execution, 2, "idem-legacy-retry", legacy_owner, legacy_fence)
            legacy_first_claim = legacy_adapter.claim({
                "record": legacy_first,
                "auth": native.make_auth(legacy_owner, legacy_fence),
                "ticket_digest": record_ticket_digest(legacy_first),
            })
            legacy_connection.commit()
            check(legacy_first_claim["status"] == "Committed",
                  f"legacy first physical attempt commits: {legacy_first_claim}")
            legacy_second_claim = legacy_adapter.claim({
                "record": legacy_second,
                "auth": native.make_auth(legacy_owner, legacy_fence),
                "ticket_digest": record_ticket_digest(legacy_second),
            })
            legacy_connection.commit()
            check(legacy_second_claim["status"] == "Committed" and
                  legacy_second_claim["facts"]["attempt"] == 2,
                  f"legacy frozen chain preserves distinct physical attempt insertion without migration-11 inputs: {legacy_second_claim}")
            check(execution_fact_counts(legacy_connection, legacy_execution) == (2, 0),
                  "legacy fallback writes exactly the first and second execution rows")
        finally:
            legacy_connection.close()

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3v2-schema") as cluster:
        connection = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == [1, 2, 3, 4, 5, 7, 8, 10, 11], f"g3v2 chain applies in order: {applied}")
            seed_policy(connection)
            seed_policy(connection, APPROVAL_POLICY, approval_required=True)

            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
                    "       pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig "
                    "  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    " WHERE n.nspname = 'v29_exec'")
                rows = {row[0]: row for row in cursor.fetchall()}
            connection.rollback()
            for method in SERVICE_METHODS:
                name = "obligation_" + method
                check(name in rows, f"{name} exists after version 10")
                _, arguments, owner, definer, config = rows[name]
                check(arguments == "request_canonical bytea", f"{name} keeps the frozen signature")
                check(owner == "v29_exec_owner", f"{name} owner is preserved")
                check(definer is True, f"{name} remains security definer")
                check("search_path=v29_exec, v29_cordis, pg_catalog" in ",".join(config or ()),
                      f"{name} search_path is preserved")
            check("apply_obligation" in rows and "apply_obligation_v2" in rows,
                  "legacy implementation helper is preserved beside the v2 implementation")
            check("restore_epoch_record_check" in rows and "operator_obligation_reconcile" in rows,
                  "operator and restore entrypoints remain present")
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
                    "       pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig, "
                    "       has_function_privilege('v29_operator', p.oid, 'EXECUTE'), "
                    "       has_function_privilege('public', p.oid, 'EXECUTE') "
                    "  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    " WHERE n.nspname = 'v29_cordis' AND p.proname IN "
                    "       ('approval_issue', 'approval_get', 'approval_revoke', 'apply_approval')")
                approval_rows = {row[0]: row for row in cursor.fetchall()}
            connection.rollback()
            check(set(approval_rows) == {"approval_issue", "approval_get", "approval_revoke", "apply_approval"},
                  "approval production helper and three entrypoints exist")
            for approval_name in ("approval_issue", "approval_get", "approval_revoke"):
                _, arguments, owner, definer, config, operator_execute, public_execute = approval_rows[approval_name]
                check(arguments == "request_canonical bytea" and owner == "v29_cordis_executor" and definer is True,
                      f"{approval_name} preserves signature, owner and security-definer mode")
                check("search_path=v29_cordis, v29_exec, pg_catalog" in ",".join(config or ()),
                      f"{approval_name} preserves the frozen search_path")
                check(operator_execute is True and public_execute is False,
                      f"{approval_name} preserves the operator-only execute grant")
            check(approval_rows["apply_approval"][2] == "v29_cordis_executor" and
                  approval_rows["apply_approval"][3] is True and approval_rows["apply_approval"][6] is False,
                  "the internal approval helper is owner-definer and not public")
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                    " WHERE conname = 'obligation_receipts_v2_method_closed'")
                receipt_method_constraint = cursor.fetchone()[0]
            connection.rollback()
            check("'get'" not in receipt_method_constraint,
                  "receipt storage excludes the read-only get method")

            # First durable success: v2 shape, committed disposition, receipt object.
            payload = create_payload()
            key = "v3-create-" + uuid.uuid4().hex[:8]
            first_raw, first = call(connection, "create", payload, key)
            check(set(first) == {"v", "ok", "disposition", "error", "obligation", "receipt"},
                  f"normal response carries the contract-v2 shape, saw {sorted(first)}")
            check(first["v"] == 1 and first["ok"] is True and first["disposition"] == "committed",
                  "first durable success is committed")
            check(first["error"] is None and isinstance(first["obligation"], dict) and isinstance(first["receipt"], dict),
                  "committed response carries obligation and receipt objects")
            check(parse_response_envelope(first_raw)["disposition"] == "committed",
                  "committed response bytes are strict canonical contract-v2 response bytes")
            obligation_id = first["obligation"]["obligation_id"]
            check(first["receipt"]["disposition"] == "committed", "durable receipt stores only committed")
            check(first["receipt"]["payload_digest"] == hashlib.sha256(canonical_json_bytes(payload)).hexdigest(),
                  "payload digest is sha256 of strict canonical payload bytes")
            check(receipt_count(connection) == 1, "first success writes exactly one v2 receipt")

            # Exact replay is byte-exact across replay calls and performs no additional write.
            replay1_raw, replay1 = call(connection, "create", payload, key)
            replay2_raw, replay2 = call(connection, "create", payload, key)
            check(replay1["disposition"] == "replay" and replay2["disposition"] == "replay",
                  "exact identity derives wire replay")
            check(replay1_raw == replay2_raw, "repeated exact replay bytes are byte-exact")
            check(parse_response_envelope(replay1_raw)["disposition"] == "replay",
                  "replay response bytes are strict canonical contract-v2 response bytes")
            check(replay1["receipt"] == first["receipt"] and replay2["receipt"] == first["receipt"],
                  "the committed receipt object is byte-stable across replay")
            check(receipt_count(connection) == 1, "exact replay writes no additional receipt")
            with connection.cursor() as cursor:
                cursor.execute("SELECT replay_response FROM v29_exec.obligation_receipts_v2 WHERE request_key = %s", (key,))
                stored_replay = bytes(cursor.fetchone()[0])
            connection.rollback()
            check(stored_replay == replay1_raw, "stored replay response bytes exactly match the wire replay")

            # Same key with another payload/method is conflict and zero-write.
            conflict_raw, conflict = call(connection, "create", dict(payload, origin_execution_id="different"), key)
            check(conflict["disposition"] == "conflict" and conflict["error"]["code"] == "request_conflict",
                  "same key with a different payload is a conflict")
            check(set(conflict) == {"v", "ok", "disposition", "error", "obligation", "receipt"},
                  "conflict remains a disposition-bearing comparison response")
            method_conflict_raw, method_conflict = call(
                connection, "mark_boundary_committed", {"obligation_id": obligation_id}, key)
            check(method_conflict["disposition"] == "conflict", "same key with another writing method conflicts")
            check(receipt_count(connection) == 1, "conflict outcomes write no receipt rows")

            # CAS staleness and illegal state are stale comparison outcomes, not invalid
            # durable dispositions, and write nothing.
            stale_raw, stale = call(connection, "mark_boundary_committed",
                                    {"obligation_id": obligation_id, "expected_version": 99},
                                    "stale-" + uuid.uuid4().hex[:8])
            check(stale["disposition"] == "stale" and stale["error"]["code"] == "stale_generation",
                  f"stale generation maps to stale zero-write, saw {stale}")
            illegal_raw, illegal = call(connection, "resolve", {"obligation_id": obligation_id},
                                        "illegal-" + uuid.uuid4().hex[:8])
            check(illegal["disposition"] == "stale" and illegal["error"]["code"] == "invalid_state",
                  "illegal state maps to stale zero-write")
            check(receipt_count(connection) == 1, "stale outcomes write no receipt rows")
            with connection.cursor() as cursor:
                cursor.execute("SELECT state, generation FROM v29_exec.external_obligations WHERE obligation_id = %s",
                               (obligation_id,))
                state, generation = cursor.fetchone()
            connection.rollback()
            check((state, generation) == ("planned", 1), "conflict/stale outcomes leave domain state untouched")

            # Zero-write refusal: exactly {v,ok,error}, no disposition/obligation/receipt.
            missing_raw, missing = call(connection, "get", {"obligation_id": str(uuid.uuid4())},
                                        "missing-" + uuid.uuid4().hex[:8])
            check(set(missing) == {"v", "ok", "error"}, "zero-write refusal has exactly v/ok/error")
            check("disposition" not in missing and "obligation" not in missing and "receipt" not in missing,
                  "zero-write refusal omits disposition, obligation and receipt")
            check(missing["ok"] is False and missing["error"]["code"] == "not_found_or_denied",
                  "not-found refusal carries the category error object")
            check(receipt_count(connection) == 1, "zero-write refusal writes no receipt")

            # Positive control: canonical control escapes and raw non-ASCII text are valid.
            positive_payload = {"obligation_id": obligation_id, "s": "line\u000a-snowman-☃", "k\u000a": "key"}
            positive_before = receipt_count(connection)
            positive_raw, positive = call(connection, "get", positive_payload, "canon-positive-" + uuid.uuid4().hex[:6])
            check(positive.get("disposition") == "committed", f"canonical control/non-ASCII input is admitted: {positive}")
            check(positive["receipt"] is None, "a successful get carries no request receipt")
            check(receipt_count(connection) == positive_before, "the positive get writes no receipt row")

            # Strict canonical negatives.  Every input is rejected before jsonb
            # normalization can mask duplicate/order/whitespace/numeric/escape bytes.
            template_payload = {"obligation_id": obligation_id, "marker": "m"}
            negative_cases = [
                ("duplicate", b'{"obligation_id":"x","obligation_id":"x"}', "noncanonical_bytes"),
                ("order", b'{"z":1,"a":1}', "noncanonical_bytes"),
                ("whitespace", None, "noncanonical_bytes"),
                ("malformed", b'{"obligation_id":"x"', "malformed_json"),
                ("float", b'{"obligation_id":"x","n":1.0}', "floating_point_or_exponent_number"),
                ("exponent", b'{"obligation_id":"x","n":1e0}', "floating_point_or_exponent_number"),
                ("unsafe_integer", b'{"obligation_id":"x","n":9007199254740992}', "unsafe_integer"),
                ("alternate_escape", b'{"obligation_id":"x","s":"\\u0061"}', "alternate_or_unnecessary_escape_form"),
                ("lone_surrogate", b'{"obligation_id":"x","s":"\\ud800"}', "lone_surrogate"),
            ]
            before = receipt_count(connection)
            for label, replacement, detail in negative_cases:
                if replacement is None:
                    raw = envelope("get", template_payload, "canon-" + label).replace(b'{"method"', b'{ "method"', 1)
                else:
                    raw = mutated_envelope("get", template_payload, "canon-" + label, replacement)
                _raw, response = service_call(connection, "get", raw)
                check(set(response) == {"v", "ok", "error"}, f"{label} is a zero-write refusal")
                check(response["error"]["code"] == "invalid_args", f"{label} maps to invalid_args")
                check(response["error"].get("detail") == detail,
                      f"{label} is rejected for {detail}, saw {response['error'].get('detail')}")
            invalid_utf8_raw, invalid_utf8 = service_call(connection, "get", b"\xff")
            check(set(invalid_utf8) == {"v", "ok", "error"} and
                  invalid_utf8["error"].get("detail") == "invalid_utf8",
                  "invalid UTF-8 is rejected before casting")
            check(receipt_count(connection) == before, "canonical negative matrix writes no receipts")

            # A byte-different spelling of the same payload object must not be
            # normalized into the original digest.  Because it is noncanonical it is
            # refused before replay lookup and remains a zero write.
            payload_a = create_payload()
            key2 = "digest-" + uuid.uuid4().hex[:8]
            _created_a_raw, created_a = call(connection, "create", payload_a, key2)
            obligation2_id = created_a["obligation"]["obligation_id"]
            check(receipt_count(connection) == 2, "independent successful write keys each have one receipt")

            # obligation_get is read-only and receiptless.  A get must not occupy
            # its request_key: the same key can subsequently admit a writing method.
            readonly_key = "readonly-shared-" + uuid.uuid4().hex[:8]
            _get1_raw, get1 = call(connection, "get", {"obligation_id": obligation2_id}, readonly_key)
            check(get1["disposition"] == "committed" and get1["receipt"] is None,
                  "get returns a committed read response without a receipt")
            check(get1["obligation"]["generation"] == 1 and get1["obligation"]["state"] == "planned",
                  "get reads the current first-generation obligation")
            check(receipt_count(connection) == 2, "get leaves the receipt table unchanged")
            _write_raw, write_after_get = call(
                connection, "mark_boundary_committed",
                {"obligation_id": obligation2_id, "expected_version": 1}, readonly_key)
            check(write_after_get["disposition"] == "committed" and isinstance(write_after_get["receipt"], dict),
                  f"a write admitted after get on the same key: {write_after_get}")
            check(receipt_count(connection) == 3, "the subsequent write owns the previously unused request key")
            _get2_raw, get2 = call(connection, "get", {"obligation_id": obligation2_id}, readonly_key)
            check(get2["disposition"] == "committed" and get2["receipt"] is None,
                  "repeated get remains receiptless even after the key is used by a write")
            check(get2["obligation"]["generation"] == 2 and get2["obligation"]["state"] == "boundary_committed",
                  "get rereads current state instead of replaying a stored receipt")
            check(receipt_count(connection) == 3, "repeated get adds no receipt after the write")
            original_payload_bytes = canonical_json_bytes(payload_a)
            items = list(json.loads(original_payload_bytes).items())
            reordered_payload = json.dumps(dict(reversed(items)), ensure_ascii=False,
                                           separators=(",", ":")).encode("utf-8")
            check(reordered_payload != original_payload_bytes,
                  "digest fixture really changes payload key byte order")
            reordered_raw = mutated_envelope("create", payload_a, key2, reordered_payload)
            _raw, reordered_response = service_call(connection, "create", reordered_raw)
            check(set(reordered_response) == {"v", "ok", "error"} and
                  reordered_response["error"]["code"] == "invalid_args",
                  "jsonb normalization must not turn a byte-different payload into replay")
            check(receipt_count(connection) == 3, "noncanonical byte-different payload writes no receipt")

            # Operator and restore are distinct non-service entrypoints, but their
            # successor wire shape is still contract v2.  Successful admissions use
            # committed/replay receipt semantics; no legacy schema/disposition=invalid
            # response shape remains on these paths.
            operator_refusal_before = receipt_count(connection)
            with connection.cursor() as cursor:
                cursor.execute("SELECT v29_exec.operator_obligation_reconcile(%s::bytea)", (b"\xff",))
                operator_refusal = json.loads(bytes(cursor.fetchone()[0]).decode("utf-8"))
            connection.commit()
            check(set(operator_refusal) == {"v", "ok", "error"} and
                  operator_refusal["error"]["code"] == "invalid_args",
                  "operator validation failure is a v2 zero-write refusal, not v1 invalid")
            check(receipt_count(connection) == operator_refusal_before,
                  "operator validation refusal writes no receipt")
            with connection.cursor() as cursor:
                cursor.execute("GRANT v29_operator TO v29_bootstrap")
            connection.commit()
            operator_before = receipt_count(connection)
            operator_key = "operator-" + uuid.uuid4().hex[:8]
            operator_raw, operator_response = entrypoint_call(
                connection, "operator_obligation_reconcile", "operator_obligation_reconcile",
                {"obligation_id": obligation2_id, "evidence_ref": "evidence-operator-1"}, operator_key)
            check(set(operator_response) == {"v", "ok", "disposition", "error", "obligation", "receipt"},
                  "operator response uses the contract-v2 key shape")
            check("schema" not in operator_response and operator_response["disposition"] == "committed",
                  "operator committed response is not a legacy v1 response")
            check(operator_response["ok"] is True and isinstance(operator_response["receipt"], dict),
                  "operator admission stores a v2 receipt object")
            check(parse_response_envelope(operator_raw)["disposition"] == "committed",
                  "operator committed bytes parse as strict canonical v2 response bytes")
            check(receipt_count(connection) == operator_before + 1,
                  "operator admission writes exactly one receipt row")
            operator_replay_raw, operator_replay = entrypoint_call(
                connection, "operator_obligation_reconcile", "operator_obligation_reconcile",
                {"obligation_id": obligation2_id, "evidence_ref": "evidence-operator-1"}, operator_key)
            check(operator_replay["disposition"] == "replay" and operator_replay_raw != operator_raw,
                  "operator exact replay derives replay rather than repeating committed bytes")
            check(receipt_count(connection) == operator_before + 1,
                  "operator exact replay adds no receipt row")

            # Operator approval issue/get/revoke are real production entrypoints on
            # the same strict canonical envelope and v2 response/replay identity.
            def create_approval_obligation():
                payload_for_approval = create_payload(APPROVAL_POLICY)
                create_key = "approval-create-" + uuid.uuid4().hex[:8]
                _raw, created = call(connection, "create", payload_for_approval, create_key)
                check(created["disposition"] == "committed", "approval-test obligation create commits")
                return payload_for_approval, created["obligation"]["obligation_id"]

            def create_unknown_approval_obligation():
                payload_for_approval, obligation = create_approval_obligation()
                _raw, unknown = call(
                    connection, "mark_unknown",
                    {"obligation_id": obligation, "expected_version": 1},
                    "approval-unknown-" + uuid.uuid4().hex[:8])
                check(unknown["disposition"] == "committed" and unknown["obligation"]["state"] == "unknown",
                      f"approval-test obligation reaches unknown: {unknown}")
                return payload_for_approval, obligation

            def issue_approval(payload_for_approval, obligation, expiry_ms=None, key_prefix="approval-issue"):
                issue_payload = {
                    "run_id": payload_for_approval["run_id"],
                    "obligation_id": obligation,
                    "compensation_policy_id": payload_for_approval["compensation_policy_id"],
                }
                if expiry_ms is not None:
                    issue_payload["expiry_ms"] = expiry_ms
                return approval_call(
                    connection, "approval_issue", "approval_issue", issue_payload,
                    key_prefix + "-" + uuid.uuid4().hex[:8])

            payload_a3, obligation3 = create_approval_obligation()
            approvals_before = approval_count(connection)
            receipts_before_approval = receipt_count(connection)
            issue_raw, issue = issue_approval(payload_a3, obligation3)
            check(set(issue) == {"v", "ok", "disposition", "error", "obligation", "receipt"},
                  "approval_issue uses the contract-v2 response shape")
            check(issue["ok"] is True and issue["disposition"] == "committed" and issue["error"] is None,
                  f"approval_issue commits a bound approval: {issue}")
            approval = issue["obligation"]
            approval_ref = approval["approval_ref"]
            check(isinstance(approval_ref, str) and approval_ref.startswith("v29-approval:") and len(approval_ref) == 49,
                  "approval_ref has the v29-approval:<uuid> format")
            check(approval["run_id"] == payload_a3["run_id"] and approval["obligation_id"] == obligation3 and
                  approval["compensation_policy_id"] == APPROVAL_POLICY and approval["expiry_ms"] == 900000,
                  "approval_issue binds run/obligation/policy and defaults expiry to 900000 ms")
            check(approval["issued_by"] == "v29_bootstrap" and approval["revoked"] is False,
                  "approval issuer and initial revocation state are exposed")
            check(approval_count(connection) == approvals_before + 1,
                  "approval_issue inserts exactly one approval row")
            check(receipt_count(connection) == receipts_before_approval + 1,
                  "approval_issue writes exactly one v2 request receipt")
            row = approval_row(connection, approval_ref)
            check(row["run_id"] == payload_a3["run_id"] and row["obligation_id"] == obligation3 and
                  row["compensation_policy_id"] == APPROVAL_POLICY and row["expiry_ms"] == 900000 and
                  row["revoked"] is False and row["consumed_boundary_ref"] is None,
                  "durable approval row preserves the exact binding and default expiry")

            issue_payload = {
                "run_id": payload_a3["run_id"], "obligation_id": obligation3,
                "compensation_policy_id": APPROVAL_POLICY,
            }
            issue_key = "approval-exact-replay-" + uuid.uuid4().hex[:8]
            issue2_raw, issue2 = approval_call(connection, "approval_issue", "approval_issue", issue_payload, issue_key)
            check(issue2["disposition"] == "committed", "independent approval issue commits")
            replay_a_raw, replay_a = approval_call(connection, "approval_issue", "approval_issue", issue_payload, issue_key)
            replay_b_raw, replay_b = approval_call(connection, "approval_issue", "approval_issue", issue_payload, issue_key)
            check(replay_a["disposition"] == "replay" and replay_b["disposition"] == "replay" and
                  replay_a_raw == replay_b_raw and replay_a["receipt"] == issue2["receipt"],
                  "approval_issue exact replay is byte-stable and does not issue again")
            check(approval_count(connection) == approvals_before + 2,
                  "approval exact replay adds no approval row")
            approval_get_before = receipt_count(connection)
            _get_raw, approval_get = approval_call(
                connection, "approval_get", "approval_get", {"approval_ref": approval_ref},
                "approval-get-" + uuid.uuid4().hex[:8])
            check(approval_get["disposition"] == "committed" and approval_get["receipt"] is None,
                  "approval_get is a committed receiptless read")
            check(approval_get["obligation"]["run_id"] == payload_a3["run_id"] and
                  approval_get["obligation"]["obligation_id"] == obligation3 and
                  approval_get["obligation"]["compensation_policy_id"] == APPROVAL_POLICY and
                  approval_get["obligation"]["expiry_ms"] == 900000 and
                  approval_get["obligation"]["revoked"] is False and
                  approval_get["obligation"]["state"] == "active",
                  "approval_get authoritatively rereads binding, issuer expiry and revocation state")
            check(receipt_count(connection) == approval_get_before,
                  "approval_get does not occupy or write a request receipt")

            revoke_key = "approval-revoke-" + uuid.uuid4().hex[:8]
            _revoke_raw, revoke = approval_call(
                connection, "approval_revoke", "approval_revoke", {"approval_ref": approval_ref}, revoke_key)
            check(revoke["ok"] is True and revoke["disposition"] == "committed" and
                  revoke["obligation"]["state"] == "revoked",
                  f"unconsumed revocation deterministically commits revoked: {revoke}")
            check(approval_row(connection, approval_ref)["revoked"] is True,
                  "revoked state is durable")
            revoke_replay_raw, revoke_replay = approval_call(
                connection, "approval_revoke", "approval_revoke", {"approval_ref": approval_ref}, revoke_key)
            revoke_replay2_raw, revoke_replay2 = approval_call(
                connection, "approval_revoke", "approval_revoke", {"approval_ref": approval_ref}, revoke_key)
            check(revoke_replay["disposition"] == "replay" and revoke_replay2["disposition"] == "replay" and
                  revoke_replay_raw == revoke_replay2_raw,
                  "approval_revoke exact replay is byte-stable")
            _get_revoked_raw, get_revoked = approval_call(
                connection, "approval_get", "approval_get", {"approval_ref": approval_ref},
                "approval-get-revoked-" + uuid.uuid4().hex[:8])
            check(get_revoked["obligation"]["state"] == "revoked" and get_revoked["obligation"]["revoked"] is True,
                  "approval_get rereads the committed revoked state")

            # approval_invalid admission is one atomic committed negative outcome:
            # attempt + budget consumption + receipt commit together, while the
            # original obligation remains byte-for-byte state/generation unchanged.
            def expect_approval_invalid(label: str, obligation: str, start_payload: dict, expected_detail: str):
                before_state = obligation_row(connection, obligation)
                before_attempts = compensation_attempts(connection, obligation)
                before_receipts = receipt_count(connection)
                start_key = label + "-" + uuid.uuid4().hex[:8]
                first_raw, first_response = call(connection, "start_compensation", start_payload, start_key)
                check(first_response["disposition"] == "committed" and first_response["ok"] is False and
                      first_response["error"]["code"] == "approval_invalid",
                      f"{label}: approval failure is a committed negative receipt: {first_response}")
                check(first_response["error"].get("detail") == expected_detail,
                      f"{label}: approval detail is {expected_detail}, saw {first_response['error'].get('detail')}")
                check(first_response["receipt"]["disposition"] == "committed" and
                      first_response["receipt"]["error"]["code"] == "approval_invalid",
                      f"{label}: durable receipt itself carries approval_invalid")
                check(obligation_row(connection, obligation) == before_state,
                      f"{label}: original obligation state and generation are unchanged")
                after_attempts = compensation_attempts(connection, obligation)
                check(len(after_attempts) == len(before_attempts) + 1,
                      f"{label}: exactly one admission attempt consumes budget")
                newest = after_attempts[-1]
                check(newest["state"] == "compensation_not_sent" and
                      newest["failure_error_code"] == "approval_invalid" and
                      newest["settled_at"] is not None and
                      newest["admission_receipt"]["error"]["code"] == "approval_invalid",
                      f"{label}: attempt row is atomically bound to the negative admission receipt")
                check(receipt_count(connection) == before_receipts + 1,
                      f"{label}: exactly one request receipt is written")
                replay1_raw, replay1 = call(connection, "start_compensation", start_payload, start_key)
                replay2_raw, replay2 = call(connection, "start_compensation", start_payload, start_key)
                check(replay1["disposition"] == "replay" and replay2["disposition"] == "replay" and
                      replay1_raw == replay2_raw and replay1["receipt"] == first_response["receipt"],
                      f"{label}: exact replay returns the original negative receipt byte-stably")
                check(len(compensation_attempts(connection, obligation)) == len(before_attempts) + 1 and
                      receipt_count(connection) == before_receipts + 1,
                      f"{label}: exact replay neither reinserts an attempt nor recharges budget")

            _payload_missing, missing_obligation = create_unknown_approval_obligation()
            expect_approval_invalid(
                "approval-missing", missing_obligation,
                {"obligation_id": missing_obligation, "expected_version": 2},
                "approval_missing")

            payload_revoked, revoked_obligation = create_unknown_approval_obligation()
            _raw, revoked_issue = issue_approval(payload_revoked, revoked_obligation)
            revoked_ref = revoked_issue["obligation"]["approval_ref"]
            _raw, _revoked = approval_call(
                connection, "approval_revoke", "approval_revoke", {"approval_ref": revoked_ref},
                "approval-revoke-before-admit-" + uuid.uuid4().hex[:8])
            expect_approval_invalid(
                "approval-revoked", revoked_obligation,
                {"obligation_id": revoked_obligation, "expected_version": 2, "approval_ref": revoked_ref},
                "approval_revoked")

            payload_expired, expired_obligation = create_unknown_approval_obligation()
            _raw, expired_issue = issue_approval(payload_expired, expired_obligation, expiry_ms=1)
            expired_ref = expired_issue["obligation"]["approval_ref"]
            time.sleep(0.02)
            expect_approval_invalid(
                "approval-expired", expired_obligation,
                {"obligation_id": expired_obligation, "expected_version": 2, "approval_ref": expired_ref},
                "approval_expired")

            payload_wrong, wrong_obligation = create_unknown_approval_obligation()
            payload_other, other_obligation = create_unknown_approval_obligation()
            _raw, other_issue = issue_approval(payload_other, other_obligation)
            wrong_ref = other_issue["obligation"]["approval_ref"]
            expect_approval_invalid(
                "approval-wrong-binding", wrong_obligation,
                {"obligation_id": wrong_obligation, "expected_version": 2, "approval_ref": wrong_ref},
                "approval_wrong_binding")

            # A valid live approval admits compensation normally and is not consumed
            # before the boundary transaction itself.
            payload_valid, valid_obligation = create_unknown_approval_obligation()
            _raw, valid_issue = issue_approval(payload_valid, valid_obligation)
            valid_ref = valid_issue["obligation"]["approval_ref"]
            _raw, valid_start = call(
                connection, "start_compensation",
                {"obligation_id": valid_obligation, "expected_version": 2, "approval_ref": valid_ref},
                "approval-valid-start-" + uuid.uuid4().hex[:8])
            check(valid_start["ok"] is True and valid_start["disposition"] == "committed" and
                  valid_start["obligation"]["state"] == "compensating",
                  f"valid approval admits compensation: {valid_start}")
            valid_attempts = compensation_attempts(connection, valid_obligation)
            check(len(valid_attempts) == 1 and valid_attempts[0]["state"] == "admitted" and
                  valid_attempts[0]["failure_error_code"] is None,
                  "valid approval produces one normal admitted compensation attempt")
            check(approval_row(connection, valid_ref)["consumed_boundary_ref"] is None,
                  "start_compensation validates but does not consume the approval before boundary")

            # OA-EXPIRY-002 action-edge checkpoint: direct production SQL semantics.
            # It is a read-only short transaction over one locked approval row, not a
            # compensation lifecycle admission and never consumes the approval.
            def checkpoint_call(payload_for_checkpoint, obligation_for_checkpoint, ref_for_checkpoint, boundary_ref):
                checkpoint_request = canonical_json_bytes({
                    "schema": "v29-exec-approval-checkpoint/v1",
                    "approval_ref": ref_for_checkpoint,
                    "boundary_ref": boundary_ref,
                    "obligation_id": obligation_for_checkpoint,
                    "run_id": payload_for_checkpoint["run_id"],
                    "compensation_policy_id": payload_for_checkpoint["compensation_policy_id"],
                })
                with connection.cursor() as cursor:
                    cursor.execute("SELECT v29_exec.compensation_approval_checkpoint(%s::bytea)",
                                   (checkpoint_request,))
                    checkpoint_raw = bytes(cursor.fetchone()[0])
                connection.commit()
                return json.loads(checkpoint_raw.decode("utf-8"))

            payload_checkpoint, checkpoint_obligation = create_approval_obligation()
            _raw, checkpoint_issue = issue_approval(payload_checkpoint, checkpoint_obligation)
            checkpoint_ref = checkpoint_issue["obligation"]["approval_ref"]
            checkpoint_valid_boundary = "checkpoint-valid-boundary"
            _raw, checkpoint_valid_consume = call(
                connection, "mark_boundary_committed",
                {"obligation_id": checkpoint_obligation, "expected_version": 1,
                 "approval_ref": checkpoint_ref, "boundary_ref": checkpoint_valid_boundary},
                "checkpoint-valid-consume-" + uuid.uuid4().hex[:8])
            check(checkpoint_valid_consume["disposition"] == "committed",
                  "op33 valid consumed fixture consumes through the existing boundary surface")
            checkpoint_valid = checkpoint_call(
                payload_checkpoint, checkpoint_obligation, checkpoint_ref, checkpoint_valid_boundary)
            check(checkpoint_valid["schema"] == "v29-exec-approval-checkpoint-result/v1" and
                  checkpoint_valid["valid"] is True and checkpoint_valid["reason"] is None and
                  checkpoint_valid["approval_ref"] == checkpoint_ref and
                  checkpoint_valid["db_time_upper_bound_ms"].isdigit(),
                  f"op33 SQL checkpoint validates an approval consumed by the exact action boundary: {checkpoint_valid}")
            check(approval_row(connection, checkpoint_ref)["consumed_boundary_ref"] == checkpoint_valid_boundary,
                  "op33 SQL checkpoint accepts the exact consumed boundary without consuming again")

            payload_checkpoint_expired, checkpoint_expired_obligation = create_approval_obligation()
            _raw, checkpoint_expired_issue = issue_approval(
                payload_checkpoint_expired, checkpoint_expired_obligation, expiry_ms=1)
            checkpoint_expired_ref = checkpoint_expired_issue["obligation"]["approval_ref"]
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_cordis.operator_approvals SET consumed_boundary_ref = 'checkpoint-expired-boundary' "
                    "WHERE approval_ref = %s", (checkpoint_expired_ref,))
            connection.commit()
            time.sleep(0.02)
            checkpoint_expired = checkpoint_call(
                payload_checkpoint_expired, checkpoint_expired_obligation, checkpoint_expired_ref,
                "checkpoint-expired-boundary")
            check(checkpoint_expired["valid"] is False and checkpoint_expired["reason"] == "approval_expired",
                  f"op33 SQL checkpoint uses trusted DB ceiling expiry fail-closed: {checkpoint_expired}")

            payload_checkpoint_revoked, checkpoint_revoked_obligation = create_approval_obligation()
            _raw, checkpoint_revoked_issue = issue_approval(payload_checkpoint_revoked, checkpoint_revoked_obligation)
            checkpoint_revoked_ref = checkpoint_revoked_issue["obligation"]["approval_ref"]
            _raw, _checkpoint_revoke = approval_call(
                connection, "approval_revoke", "approval_revoke", {"approval_ref": checkpoint_revoked_ref},
                "checkpoint-revoke-" + uuid.uuid4().hex[:8])
            checkpoint_revoked = checkpoint_call(
                payload_checkpoint_revoked, checkpoint_revoked_obligation, checkpoint_revoked_ref,
                "checkpoint-revoked-boundary")
            check(checkpoint_revoked["valid"] is False and checkpoint_revoked["reason"] == "approval_revoked",
                  f"op33 SQL checkpoint refuses a revoked approval: {checkpoint_revoked}")

            payload_checkpoint_wrong, checkpoint_wrong_obligation = create_approval_obligation()
            payload_checkpoint_other, checkpoint_other_obligation = create_approval_obligation()
            _raw, checkpoint_other_issue = issue_approval(payload_checkpoint_other, checkpoint_other_obligation)
            checkpoint_wrong_ref = checkpoint_other_issue["obligation"]["approval_ref"]
            checkpoint_wrong = checkpoint_call(
                payload_checkpoint_wrong, checkpoint_wrong_obligation, checkpoint_wrong_ref,
                "checkpoint-wrong-binding-boundary")
            check(checkpoint_wrong["valid"] is False and checkpoint_wrong["reason"] == "approval_wrong_binding",
                  f"op33 SQL checkpoint refuses approval bound to another obligation/run/policy: {checkpoint_wrong}")

            payload_checkpoint_consumed, checkpoint_consumed_obligation = create_approval_obligation()
            _raw, checkpoint_consumed_issue = issue_approval(payload_checkpoint_consumed, checkpoint_consumed_obligation)
            checkpoint_consumed_ref = checkpoint_consumed_issue["obligation"]["approval_ref"]
            _raw, checkpoint_consume_boundary = call(
                connection, "mark_boundary_committed",
                {"obligation_id": checkpoint_consumed_obligation, "expected_version": 1,
                 "approval_ref": checkpoint_consumed_ref, "boundary_ref": "checkpoint-consumed-boundary"},
                "checkpoint-consume-" + uuid.uuid4().hex[:8])
            check(checkpoint_consume_boundary["disposition"] == "committed",
                  "op33 consumed fixture consumes through the existing boundary surface")
            checkpoint_consumed = checkpoint_call(
                payload_checkpoint_consumed, checkpoint_consumed_obligation, checkpoint_consumed_ref,
                "checkpoint-other-boundary")
            check(checkpoint_consumed["valid"] is False and checkpoint_consumed["reason"] == "approval_already_consumed",
                  f"op33 SQL checkpoint refuses an approval consumed by another boundary: {checkpoint_consumed}")

            _payload_mismatch, mismatch_obligation = create_unknown_approval_obligation()
            mismatch_before = (receipt_count(connection), len(compensation_attempts(connection, mismatch_obligation)))
            _raw, policy_mismatch = call(
                connection, "start_compensation",
                {"obligation_id": mismatch_obligation, "expected_version": 2,
                 "compensation_policy_id": POLICY},
                "approval-policy-mismatch-" + uuid.uuid4().hex[:8])
            check(set(policy_mismatch) == {"v", "ok", "error"} and
                  policy_mismatch["error"]["code"] == "policy_mismatch",
                  "payload policy mismatch remains a zero-write refusal")
            check((receipt_count(connection), len(compensation_attempts(connection, mismatch_obligation))) == mismatch_before,
                  "policy mismatch writes neither receipt nor compensation attempt")

            # Boundary consumption validates and consumes on the locked approval row.
            # approval_required=true makes approval_ref mandatory; wrong binding and
            # checkpoint expiry are zero-write negatives.
            payload_missing_boundary, missing_boundary_obligation = create_approval_obligation()
            boundary_missing_before = receipt_count(connection)
            _raw, boundary_missing = call(
                connection, "mark_boundary_committed",
                {"obligation_id": missing_boundary_obligation, "expected_version": 1,
                 "boundary_ref": "missing-required-boundary"},
                "boundary-missing-required-" + uuid.uuid4().hex[:8])
            check(set(boundary_missing) == {"v", "ok", "error"} and
                  boundary_missing["error"]["code"] == "approval_invalid" and
                  boundary_missing["error"].get("detail") == "approval_missing",
                  "approval_required boundary without approval_ref is an approval_invalid zero-write refusal")
            check(receipt_count(connection) == boundary_missing_before and
                  obligation_row(connection, missing_boundary_obligation) == ("planned", 1),
                  "missing required approval writes no receipt or boundary transition")

            optional_payload = create_payload()
            _raw, optional_created = call(
                connection, "create", optional_payload,
                "boundary-optional-create-" + uuid.uuid4().hex[:8])
            optional_obligation = optional_created["obligation"]["obligation_id"]
            _raw, optional_issue = issue_approval(optional_payload, optional_obligation)
            optional_ref = optional_issue["obligation"]["approval_ref"]
            _raw, optional_boundary = call(
                connection, "mark_boundary_committed",
                {"obligation_id": optional_obligation, "expected_version": 1,
                 "approval_ref": optional_ref, "boundary_ref": "optional-policy-boundary"},
                "boundary-optional-live-" + uuid.uuid4().hex[:8])
            check(optional_boundary["ok"] is True and optional_boundary["disposition"] == "committed",
                  "approval is still validated when supplied for an approval_required=false policy")
            check(approval_row(connection, optional_ref)["consumed_boundary_ref"] == "optional-policy-boundary",
                  "optional supplied approval is consumed by the boundary")

            payload_boundary, boundary_obligation = create_approval_obligation()
            payload_boundary_other, boundary_other = create_approval_obligation()
            _raw, boundary_other_issue = issue_approval(payload_boundary_other, boundary_other)
            boundary_wrong_ref = boundary_other_issue["obligation"]["approval_ref"]
            boundary_zero_before = receipt_count(connection)
            _raw, boundary_wrong = call(
                connection, "mark_boundary_committed",
                {"obligation_id": boundary_obligation, "expected_version": 1,
                 "approval_ref": boundary_wrong_ref, "boundary_ref": "wrong-boundary"},
                "boundary-wrong-binding-" + uuid.uuid4().hex[:8])
            check(set(boundary_wrong) == {"v", "ok", "error"} and
                  boundary_wrong["error"]["code"] == "approval_invalid" and
                  boundary_wrong["error"].get("detail") == "approval_wrong_binding",
                  "wrong-binding boundary consumption is an approval_invalid zero-write refusal")
            check(receipt_count(connection) == boundary_zero_before and
                  obligation_row(connection, boundary_obligation) == ("planned", 1) and
                  approval_row(connection, boundary_wrong_ref)["consumed_boundary_ref"] is None,
                  "wrong-binding boundary writes no receipt, obligation transition or consumption")

            _raw, boundary_expired_issue = issue_approval(payload_boundary, boundary_obligation, expiry_ms=1)
            boundary_expired_ref = boundary_expired_issue["obligation"]["approval_ref"]
            time.sleep(0.02)
            _raw, boundary_expired = call(
                connection, "mark_boundary_committed",
                {"obligation_id": boundary_obligation, "expected_version": 1,
                 "approval_ref": boundary_expired_ref, "boundary_ref": "expired-boundary"},
                "boundary-expired-" + uuid.uuid4().hex[:8])
            check(set(boundary_expired) == {"v", "ok", "error"} and
                  boundary_expired["error"]["code"] == "approval_invalid" and
                  boundary_expired["error"].get("detail") == "approval_expired",
                  "checkpoint-expired boundary consumption is a zero-write refusal")
            check(obligation_row(connection, boundary_obligation) == ("planned", 1) and
                  approval_row(connection, boundary_expired_ref)["consumed_boundary_ref"] is None,
                  "checkpoint expiry writes zero boundary and no consumption")

            _raw, boundary_issue = issue_approval(payload_boundary, boundary_obligation)
            boundary_ref_live = boundary_issue["obligation"]["approval_ref"]
            _raw, boundary_committed = call(
                connection, "mark_boundary_committed",
                {"obligation_id": boundary_obligation, "expected_version": 1,
                 "approval_ref": boundary_ref_live, "boundary_ref": "boundary-live-1"},
                "boundary-live-" + uuid.uuid4().hex[:8])
            check(boundary_committed["ok"] is True and boundary_committed["disposition"] == "committed" and
                  boundary_committed["obligation"]["state"] == "boundary_committed",
                  f"live approval boundary commits: {boundary_committed}")
            check(approval_row(connection, boundary_ref_live)["consumed_boundary_ref"] == "boundary-live-1",
                  "boundary consumption writes consumed_boundary_ref")
            _raw, crossed = approval_call(
                connection, "approval_revoke", "approval_revoke", {"approval_ref": boundary_ref_live},
                "approval-revoke-crossed-" + uuid.uuid4().hex[:8])
            check(crossed["ok"] is True and crossed["disposition"] == "committed" and
                  crossed["obligation"]["state"] == "already_crossed",
                  "revoking a boundary-consumed approval deterministically returns already_crossed")
            check(approval_row(connection, boundary_ref_live)["revoked"] is False and
                  approval_row(connection, boundary_ref_live)["consumed_boundary_ref"] == "boundary-live-1",
                  "already_crossed does not revoke or withdraw the consumed boundary")

            # Lock-order proof in both directions.  In each direction the first
            # transaction returns while holding its row lock, the second blocks on
            # that same row, and only the first commit determines the outcome.
            payload_lock, lock_obligation = create_approval_obligation()
            _raw, lock_issue = issue_approval(payload_lock, lock_obligation)
            lock_ref = lock_issue["obligation"]["approval_ref"]
            revoke_conn = cluster.connect()
            boundary_conn = cluster.connect()
            try:
                revoke_raw_first = envelope("approval_revoke", {"approval_ref": lock_ref},
                                            "revoke-first-lock-" + uuid.uuid4().hex[:8])
                _rraw, revoke_first_response = approval_raw_call_no_commit(
                    revoke_conn, "approval_revoke", revoke_raw_first)
                check(revoke_first_response["obligation"]["state"] == "revoked",
                      "revoke-first transaction takes the approval row lock and reaches revoked")
                boundary_payload = {"obligation_id": lock_obligation, "expected_version": 1,
                                    "approval_ref": lock_ref, "boundary_ref": "revoke-first-boundary"}
                boundary_raw_first = envelope("mark_boundary_committed", boundary_payload,
                                              "revoke-first-boundary-" + uuid.uuid4().hex[:8])

                def blocked_boundary_after_revoke():
                    raw_result, parsed_result = service_raw_call_no_commit(
                        boundary_conn, "mark_boundary_committed", boundary_raw_first)
                    boundary_conn.commit()
                    return raw_result, parsed_result

                worker, results = run_thread(blocked_boundary_after_revoke)
                time.sleep(0.15)
                check(worker.is_alive(), "revoke-first boundary remains blocked on the approval row lock")
                revoke_conn.commit()
                success, outcome = results.get(timeout=5)
                worker.join(timeout=5)
                check(success, f"boundary worker after revoke completed: {outcome!r}")
                _blocked_raw, blocked_boundary = outcome
                check(set(blocked_boundary) == {"v", "ok", "error"} and
                      blocked_boundary["error"].get("detail") == "approval_revoked",
                      "revoke-first serialization makes the later boundary observe revoked")
                check(obligation_row(connection, lock_obligation) == ("planned", 1) and
                      approval_row(connection, lock_ref)["revoked"] is True and
                      approval_row(connection, lock_ref)["consumed_boundary_ref"] is None,
                      "revoke-first leaves zero boundary and zero consumption")
            finally:
                revoke_conn.close()
                boundary_conn.close()

            payload_lock2, lock_obligation2 = create_approval_obligation()
            _raw, lock_issue2 = issue_approval(payload_lock2, lock_obligation2)
            lock_ref2 = lock_issue2["obligation"]["approval_ref"]
            boundary_conn2 = cluster.connect()
            revoke_conn2 = cluster.connect()
            try:
                boundary_payload2 = {"obligation_id": lock_obligation2, "expected_version": 1,
                                     "approval_ref": lock_ref2, "boundary_ref": "boundary-first-boundary"}
                boundary_raw2 = envelope("mark_boundary_committed", boundary_payload2,
                                         "boundary-first-lock-" + uuid.uuid4().hex[:8])
                _braw, boundary_first_response = service_raw_call_no_commit(
                    boundary_conn2, "mark_boundary_committed", boundary_raw2)
                check(boundary_first_response["disposition"] == "committed",
                      "boundary-first transaction consumes while holding the approval row lock")
                revoke_payload2 = {"approval_ref": lock_ref2}
                revoke_raw2 = envelope("approval_revoke", revoke_payload2,
                                       "boundary-first-revoke-" + uuid.uuid4().hex[:8])

                def blocked_revoke_after_boundary():
                    raw_result, parsed_result = approval_raw_call_no_commit(
                        revoke_conn2, "approval_revoke", revoke_raw2)
                    revoke_conn2.commit()
                    return raw_result, parsed_result

                worker, results = run_thread(blocked_revoke_after_boundary)
                time.sleep(0.15)
                check(worker.is_alive(), "boundary-first revoke remains blocked on the approval row lock")
                boundary_conn2.commit()
                success, outcome = results.get(timeout=5)
                worker.join(timeout=5)
                check(success, f"revoke worker after boundary completed: {outcome!r}")
                _blocked_revoke_raw, blocked_revoke = outcome
                check(blocked_revoke["disposition"] == "committed" and
                      blocked_revoke["obligation"]["state"] == "already_crossed",
                      "boundary-first serialization makes the later revoke already_crossed")
                check(obligation_row(connection, lock_obligation2) == ("boundary_committed", 2) and
                      approval_row(connection, lock_ref2)["consumed_boundary_ref"] == "boundary-first-boundary" and
                      approval_row(connection, lock_ref2)["revoked"] is False,
                      "boundary-first commit is not withdrawn by the later revoke")
            finally:
                boundary_conn2.close()
                revoke_conn2.close()

            # Expiry is judged only at the lock-held checkpoint.  A boundary that
            # passed that checkpoint may commit even when the wall-clock expiry
            # arrives before COMMIT; there is no COMMIT-time re-judgement in SQL.
            payload_precommit, precommit_obligation = create_approval_obligation()
            _raw, precommit_issue = issue_approval(payload_precommit, precommit_obligation, expiry_ms=250)
            precommit_ref = precommit_issue["obligation"]["approval_ref"]
            expiry_conn = cluster.connect()
            try:
                precommit_payload = {"obligation_id": precommit_obligation, "expected_version": 1,
                                     "approval_ref": precommit_ref, "boundary_ref": "precommit-expiry"}
                precommit_raw = envelope("mark_boundary_committed", precommit_payload,
                                         "precommit-expiry-" + uuid.uuid4().hex[:8])
                _raw, precommit_response = service_raw_call_no_commit(
                    expiry_conn, "mark_boundary_committed", precommit_raw)
                check(precommit_response["disposition"] == "committed",
                      "approval passes the locked checkpoint before expiry")
                time.sleep(0.30)
                expiry_conn.commit()
                check(obligation_row(connection, precommit_obligation) == ("boundary_committed", 2) and
                      approval_row(connection, precommit_ref)["consumed_boundary_ref"] == "precommit-expiry",
                      "wall-clock expiry before COMMIT does not re-judge or drop a passed boundary")
            finally:
                expiry_conn.close()

            # Compensation terminal methods settle exactly one open compensation attempt
            # atomically with the obligation CAS.  Original execution identity, immutable
            # effect binding, committed boundary and open debt are snapshots and must not move.
            terminal_cases = [
                ("mark_compensated", "resolved", "compensated"),
                ("mark_compensation_failed", "unknown", "compensation_failed"),
                ("mark_compensation_not_sent", "compensation_not_sent", "compensation_not_sent"),
            ]
            for terminal_method, expected_obligation_state, expected_attempt_state in terminal_cases:
                terminal_payload = create_payload()
                terminal_execution = terminal_payload["external_execution_id"]
                insert_execution_record(connection, terminal_execution, core_state="DISPATCHED", boundary=True)
                insert_open_debt(connection, terminal_execution)
                _raw, terminal_created = call(
                    connection, "create", terminal_payload,
                    "terminal-create-" + terminal_method + "-" + uuid.uuid4().hex[:6])
                terminal_obligation = terminal_created["obligation"]["obligation_id"]
                original_before = original_fact_snapshot(connection, terminal_execution, terminal_obligation)
                _raw, terminal_unknown = call(
                    connection, "mark_unknown",
                    {"obligation_id": terminal_obligation, "expected_version": 1},
                    "terminal-unknown-" + uuid.uuid4().hex[:8])
                check(terminal_unknown["obligation"]["state"] == "unknown",
                      "terminal fixture reaches unknown before compensation")
                _raw, terminal_start = call(
                    connection, "start_compensation",
                    {"obligation_id": terminal_obligation, "expected_version": 2},
                    "terminal-start-" + uuid.uuid4().hex[:8])
                check(terminal_start["obligation"]["state"] == "compensating",
                      f"{terminal_method}: fixture admits one compensation attempt")
                receipts_before_terminal = receipt_count(connection)
                _raw, terminal_response = call(
                    connection, terminal_method,
                    {"obligation_id": terminal_obligation, "expected_version": 3},
                    "terminal-mark-" + terminal_method + "-" + uuid.uuid4().hex[:6])
                check(terminal_response["ok"] is True and terminal_response["disposition"] == "committed" and
                      terminal_response["obligation"]["state"] == expected_obligation_state and
                      terminal_response["obligation"]["generation"] == 4,
                      f"{terminal_method}: terminal obligation transition commits: {terminal_response}")
                terminal_attempts = compensation_attempts(connection, terminal_obligation)
                check(len(terminal_attempts) == 1 and
                      terminal_attempts[0]["state"] == expected_attempt_state and
                      terminal_attempts[0]["settled_at"] is not None,
                      f"{terminal_method}: the unique open attempt is terminally settled")
                check(receipt_count(connection) == receipts_before_terminal + 1,
                      f"{terminal_method}: exactly one terminal request receipt is written")
                check(original_fact_snapshot(connection, terminal_execution, terminal_obligation) == original_before,
                      f"{terminal_method}: original execution/effect/boundary/debt snapshot is unchanged")

            # Zero or multiple open attempts are durable ambiguity: the response is a
            # stale zero-write comparison outcome, never a fabricated terminal success.
            for label, make_multiplicity in (
                ("zero-open", "zero"),
                ("multiple-open", "multiple"),
            ):
                multiplicity_payload = create_payload()
                _raw, multiplicity_created = call(
                    connection, "create", multiplicity_payload,
                    label + "-create-" + uuid.uuid4().hex[:6])
                multiplicity_obligation = multiplicity_created["obligation"]["obligation_id"]
                call(connection, "mark_unknown",
                     {"obligation_id": multiplicity_obligation, "expected_version": 1},
                     label + "-unknown-" + uuid.uuid4().hex[:6])
                _raw, multiplicity_start = call(
                    connection, "start_compensation",
                    {"obligation_id": multiplicity_obligation, "expected_version": 2},
                    label + "-start-" + uuid.uuid4().hex[:6])
                with connection.cursor() as cursor:
                    if make_multiplicity == "zero":
                        cursor.execute(
                            "UPDATE v29_exec.compensation_attempts "
                            "   SET state = 'compensation_failed', settled_at = now() "
                            " WHERE obligation_id = %s AND attempt = 1",
                            (multiplicity_obligation,))
                    else:
                        cursor.execute(
                            "INSERT INTO v29_exec.compensation_attempts "
                            "(compensation_execution_id, obligation_id, attempt, state, admission_principal, "
                            " admission_request_key, admission_payload_digest) "
                            "VALUES (%s,%s,2,'admitted',%s,%s,%s)",
                            (multiplicity_payload["external_execution_id"] + "/comp", multiplicity_obligation,
                             "v29_bootstrap", label + "-manual-second-" + uuid.uuid4().hex[:6], "0" * 64))
                connection.commit()
                before_bad_terminal = (receipt_count(connection), obligation_row(connection, multiplicity_obligation),
                                       compensation_attempts(connection, multiplicity_obligation))
                _raw, bad_terminal = call(
                    connection, "mark_compensated",
                    {"obligation_id": multiplicity_obligation, "expected_version": 3},
                    label + "-terminal-" + uuid.uuid4().hex[:6])
                check(bad_terminal["disposition"] == "stale" and bad_terminal["error"]["code"] == "invalid_state",
                      f"{label}: non-unique open attempt count is stale zero-write: {bad_terminal}")
                check((receipt_count(connection), obligation_row(connection, multiplicity_obligation),
                       compensation_attempts(connection, multiplicity_obligation)) == before_bad_terminal,
                      f"{label}: non-unique open attempt count writes neither receipt nor domain rows")

            # Two racing terminal marks serialize on the obligation row.  The first
            # commit wins; the loser rereads the advanced generation and is stale.
            race_payload = create_payload()
            _raw, race_created = call(
                connection, "create", race_payload,
                "race-create-" + uuid.uuid4().hex[:8])
            race_obligation = race_created["obligation"]["obligation_id"]
            call(connection, "mark_unknown",
                 {"obligation_id": race_obligation, "expected_version": 1},
                 "race-unknown-" + uuid.uuid4().hex[:8])
            call(connection, "start_compensation",
                 {"obligation_id": race_obligation, "expected_version": 2},
                 "race-start-" + uuid.uuid4().hex[:8])
            race_receipts_before = receipt_count(connection)
            race_payload_terminal = {"obligation_id": race_obligation, "expected_version": 3}
            race_key_first = "race-first-" + uuid.uuid4().hex[:8]
            race_key_second = "race-second-" + uuid.uuid4().hex[:8]
            first_conn = cluster.connect()
            second_conn = cluster.connect()
            try:
                first_raw = envelope("mark_compensated", race_payload_terminal, race_key_first)
                _fraw, first_response = service_raw_call_no_commit(first_conn, "mark_compensated", first_raw)
                check(first_response["disposition"] == "committed",
                      "first concurrent terminal mark reaches commit point while holding the obligation lock")
                second_raw = envelope("mark_compensation_failed", race_payload_terminal, race_key_second)

                def blocked_second_terminal():
                    raw_result, parsed_result = service_raw_call_no_commit(
                        second_conn, "mark_compensation_failed", second_raw)
                    second_conn.commit()
                    return raw_result, parsed_result

                race_worker, race_results = run_thread(blocked_second_terminal)
                time.sleep(0.15)
                check(race_worker.is_alive(), "second concurrent terminal mark blocks behind the first row lock")
                first_conn.commit()
                success, outcome = race_results.get(timeout=5)
                race_worker.join(timeout=5)
                check(success, f"second terminal worker completed: {outcome!r}")
                _raw_second, second_response = outcome
                check(second_response["disposition"] == "stale" and
                      second_response["error"]["code"] == "stale_generation",
                      f"second concurrent terminal mark loses the CAS exactly once: {second_response}")
            finally:
                first_conn.close()
                second_conn.close()
            race_attempts = compensation_attempts(connection, race_obligation)
            check(len(race_attempts) == 1 and race_attempts[0]["state"] == "compensated" and
                  race_attempts[0]["settled_at"] is not None,
                  "concurrent terminal marks have exactly one compensated winner")
            check(obligation_row(connection, race_obligation) == ("resolved", 4) and
                  receipt_count(connection) == race_receipts_before + 1,
                  "the losing concurrent terminal mark writes no receipt or second transition")
            replay_terminal_raw, replay_terminal = call(
                connection, "mark_compensated", race_payload_terminal, race_key_first)
            check(replay_terminal["disposition"] == "replay" and
                  receipt_count(connection) == race_receipts_before + 1 and
                  len(compensation_attempts(connection, race_obligation)) == 1,
                  "repeating the winning terminal mark is receipt replay without a second write")

            # start_compensation identity is independent: neither the original external
            # execution identity nor any execution_records identity may be reused.
            for label, reuse_existing in (("same-original", False), ("existing-record", True)):
                reuse_payload = create_payload()
                _raw, reuse_created = call(
                    connection, "create", reuse_payload,
                    label + "-create-" + uuid.uuid4().hex[:6])
                reuse_obligation = reuse_created["obligation"]["obligation_id"]
                call(connection, "mark_unknown",
                     {"obligation_id": reuse_obligation, "expected_version": 1},
                     label + "-unknown-" + uuid.uuid4().hex[:6])
                reused_identity = reuse_payload["external_execution_id"]
                if reuse_existing:
                    reused_identity = "existing-comp-" + uuid.uuid4().hex[:8]
                    insert_execution_record(connection, reused_identity)
                before_reuse = (receipt_count(connection), obligation_row(connection, reuse_obligation),
                                compensation_attempts(connection, reuse_obligation))
                _raw, reuse_response = call(
                    connection, "start_compensation",
                    {"obligation_id": reuse_obligation, "expected_version": 2,
                     "compensation_execution_id": reused_identity},
                    label + "-start-" + uuid.uuid4().hex[:6])
                check(set(reuse_response) == {"v", "ok", "error"} and
                      reuse_response["error"]["code"] == "invalid_args",
                      f"{label}: compensation identity reuse is a zero-write refusal: {reuse_response}")
                check((receipt_count(connection), obligation_row(connection, reuse_obligation),
                       compensation_attempts(connection, reuse_obligation)) == before_reuse,
                      f"{label}: identity reuse writes neither receipt nor admission attempt")

            # mark_not_sent is fact-bound: a positive row requires the same-transaction
            # execution/no-boundary/visible-pre-dispatch-evidence triple; negatives are
            # zero-write refusals and never fabricate resolved_not_sent.
            notsent_payload = create_payload()
            notsent_execution = notsent_payload["external_execution_id"]
            notsent_ticket = insert_execution_record(connection, notsent_execution)
            insert_evidence_row(connection, notsent_execution, ticket_digest=notsent_ticket)
            _raw, notsent_created = call(
                connection, "create", notsent_payload,
                "notsent-create-" + uuid.uuid4().hex[:8])
            notsent_obligation = notsent_created["obligation"]["obligation_id"]
            notsent_before = original_fact_snapshot(connection, notsent_execution, notsent_obligation)
            _raw, notsent_response = call(
                connection, "mark_not_sent",
                {"obligation_id": notsent_obligation, "expected_version": 1, "attempt": 1},
                "notsent-positive-" + uuid.uuid4().hex[:8])
            check(notsent_response["ok"] is True and notsent_response["disposition"] == "committed" and
                  notsent_response["obligation"]["state"] == "resolved_not_sent" and
                  notsent_response["obligation"]["generation"] == 2,
                  f"visible pre-dispatch evidence admits mark_not_sent: {notsent_response}")
            check(original_fact_snapshot(connection, notsent_execution, notsent_obligation) == notsent_before,
                  "mark_not_sent does not rewrite the original execution/boundary/debt facts")

            # With no durable execution row, mark_not_sent has a separate safe
            # negative-fact branch: planned state, exact expected_version, the
            # already-held obligation row lock/CAS, zero executions, zero
            # boundaries, and no restore/owner-generation ambiguity.  Once that
            # branch wins, the real first-claim path loses before inserting any
            # V25 intent or boundary.
            absent_payload = create_payload()
            absent_execution = absent_payload["external_execution_id"]
            _raw, absent_created = call(
                connection, "create", absent_payload,
                "absent-create-" + uuid.uuid4().hex[:8])
            absent_obligation = absent_created["obligation"]["obligation_id"]
            absent_owner = "owner-absent-positive-" + uuid.uuid4().hex[:6]
            absent_fence = "fence-absent-positive-" + uuid.uuid4().hex[:6]
            activate_owner(connection, absent_owner, absent_fence)
            absent_receipts_before = receipt_count(connection)
            _raw, absent_response = call(
                connection, "mark_not_sent",
                {"obligation_id": absent_obligation, "expected_version": 1},
                "absent-positive-" + uuid.uuid4().hex[:8])
            check(absent_response["ok"] is True and absent_response["disposition"] == "committed" and
                  absent_response["obligation"]["state"] == "resolved_not_sent" and
                  absent_response["obligation"]["generation"] == 2,
                  f"absent-record mark_not_sent commits the linearized negative fact: {absent_response}")
            check(receipt_count(connection) == absent_receipts_before + 1 and
                  obligation_row(connection, absent_obligation) == ("resolved_not_sent", 2),
                  "absent-record positive writes exactly one receipt and one obligation CAS")
            absent_adapter = attach_connection(PermitSqlAdapter(), connection)
            absent_record = native.make_record(
                absent_execution, 1, "idem-absent-positive", absent_owner, absent_fence)
            losing_claim = absent_adapter.claim({
                "record": absent_record,
                "auth": native.make_auth(absent_owner, absent_fence),
                "ticket_digest": record_ticket_digest(absent_record),
                "obligation_required": True,
                "expected_obligation_generation": 1,
            })
            connection.rollback()
            check(losing_claim["status"] == "Invalid" and
                  losing_claim["reason"] == "stale_obligation_generation",
                  f"first claim after resolved_not_sent loses the shared obligation CAS: {losing_claim}")
            check(execution_fact_counts(connection, absent_execution) == (0, 0),
                  "the losing first claim writes neither execution intent nor boundary")

            # The same ordering also holds under a real row-lock race, not only
            # sequentially: the uncommitted negative-fact transaction blocks the
            # first claim at the shared obligation row, and the claim rereads the
            # resolved state after that transaction commits.
            race_absent_payload = create_payload()
            race_absent_execution = race_absent_payload["external_execution_id"]
            _raw, race_absent_created = call(
                connection, "create", race_absent_payload,
                "race-absent-create-" + uuid.uuid4().hex[:8])
            race_absent_obligation = race_absent_created["obligation"]["obligation_id"]
            race_absent_owner = "owner-race-absent-" + uuid.uuid4().hex[:6]
            race_absent_fence = "fence-race-absent-" + uuid.uuid4().hex[:6]
            activate_owner(connection, race_absent_owner, race_absent_fence)
            negative_conn = cluster.connect()
            claim_conn = cluster.connect()
            try:
                negative_raw = envelope(
                    "mark_not_sent",
                    {"obligation_id": race_absent_obligation, "expected_version": 1},
                    "race-absent-negative-" + uuid.uuid4().hex[:8])
                _raw_negative, negative_response = service_raw_call_no_commit(
                    negative_conn, "mark_not_sent", negative_raw)
                check(negative_response["disposition"] == "committed",
                      "absent-record negative fact reaches its commit point while holding the obligation row lock")
                race_absent_record = native.make_record(
                    race_absent_execution, 1, "idem-race-absent", race_absent_owner, race_absent_fence)

                def blocked_first_claim():
                    race_adapter = attach_connection(PermitSqlAdapter(), claim_conn)
                    claim_result = race_adapter.claim({
                        "record": race_absent_record,
                        "auth": native.make_auth(race_absent_owner, race_absent_fence),
                        "ticket_digest": record_ticket_digest(race_absent_record),
                        "obligation_required": True,
                        "expected_obligation_generation": 1,
                    })
                    if claim_result["status"] == "Committed":
                        claim_conn.commit()
                    else:
                        claim_conn.rollback()
                    return claim_result

                claim_worker, claim_results = run_thread(blocked_first_claim)
                time.sleep(0.15)
                check(claim_worker.is_alive(),
                      "first claim blocks behind the uncommitted absent-record negative fact")
                negative_conn.commit()
                success, claim_outcome = claim_results.get(timeout=5)
                claim_worker.join(timeout=5)
                check(success, f"blocked first-claim worker completed: {claim_outcome!r}")
                check(claim_outcome["status"] == "Invalid" and
                      claim_outcome["reason"] == "stale_obligation_generation",
                      f"blocked first claim loses after rereading the obligation CAS: {claim_outcome}")
            finally:
                negative_conn.close()
                claim_conn.close()
            check(execution_fact_counts(connection, race_absent_execution) == (0, 0) and
                  obligation_row(connection, race_absent_obligation) == ("resolved_not_sent", 2),
                  "the raced losing first claim writes no V25 intent or boundary")

            # reconcile_orphan uses the same safe absent-record branch from
            # planned.  This is production evidence for the service entrypoint;
            # it is still not an OA/ES vector-lane execution claim.
            orphan_absent_payload = create_payload()
            _raw, orphan_absent_created = call(
                connection, "create", orphan_absent_payload,
                "orphan-absent-create-" + uuid.uuid4().hex[:8])
            orphan_absent_obligation = orphan_absent_created["obligation"]["obligation_id"]
            _raw, orphan_absent_response = call(
                connection, "reconcile_orphan",
                {"obligation_id": orphan_absent_obligation, "expected_version": 1},
                "orphan-absent-positive-" + uuid.uuid4().hex[:8])
            check(orphan_absent_response["ok"] is True and
                  orphan_absent_response["disposition"] == "committed" and
                  orphan_absent_response["obligation"]["state"] == "resolved_not_sent" and
                  orphan_absent_response["obligation"]["generation"] == 2,
                  f"absent-record reconcile_orphan commits resolved_not_sent: {orphan_absent_response}")

            # Omitting expected_version is not an exact CAS input, so neither
            # absent-record method may use the negative-fact branch.
            for missing_cas_method in ("mark_not_sent", "reconcile_orphan"):
                missing_cas_payload = create_payload()
                _raw, missing_cas_created = call(
                    connection, "create", missing_cas_payload,
                    missing_cas_method + "-missing-cas-create-" + uuid.uuid4().hex[:4])
                missing_cas_obligation = missing_cas_created["obligation"]["obligation_id"]
                missing_cas_before = (receipt_count(connection), obligation_row(connection, missing_cas_obligation))
                _raw, missing_cas_response = call(
                    connection, missing_cas_method,
                    {"obligation_id": missing_cas_obligation},
                    missing_cas_method + "-missing-cas-" + uuid.uuid4().hex[:8])
                check(set(missing_cas_response) == {"v", "ok", "error"} and
                      missing_cas_response["error"]["code"] == "invalid_args",
                      f"{missing_cas_method}: absent-record negative fact requires explicit expected_version")
                check((receipt_count(connection), obligation_row(connection, missing_cas_obligation)) == missing_cas_before,
                      f"{missing_cas_method}: missing expected_version is zero-write")

            null_cas_payload = create_payload()
            _raw, null_cas_created = call(
                connection, "create", null_cas_payload,
                "null-cas-create-" + uuid.uuid4().hex[:8])
            null_cas_obligation = null_cas_created["obligation"]["obligation_id"]
            null_cas_before = (receipt_count(connection), obligation_row(connection, null_cas_obligation))
            _raw, null_cas_response = call(
                connection, "mark_not_sent",
                {"obligation_id": null_cas_obligation, "expected_version": None},
                "null-cas-mark-" + uuid.uuid4().hex[:8])
            check(set(null_cas_response) == {"v", "ok", "error"} and
                  null_cas_response["error"]["code"] == "invalid_args",
                  "JSON null expected_version is not an exact absent-record CAS input")
            check((receipt_count(connection), obligation_row(connection, null_cas_obligation)) == null_cas_before,
                  "null expected_version is zero-write")

            # In the opposite linearization order the real first claim wins and
            # advances the generation while leaving state planned.  A stale
            # absent-record mark is a zero-write stale_generation comparison,
            # not a not-sent fact.
            stale_absent_payload = create_payload()
            stale_absent_execution = stale_absent_payload["external_execution_id"]
            _raw, stale_absent_created = call(
                connection, "create", stale_absent_payload,
                "stale-absent-create-" + uuid.uuid4().hex[:8])
            stale_absent_obligation = stale_absent_created["obligation"]["obligation_id"]
            stale_owner = "owner-stale-absent-" + uuid.uuid4().hex[:6]
            stale_fence = "fence-stale-absent-" + uuid.uuid4().hex[:6]
            activate_owner(connection, stale_owner, stale_fence)
            stale_adapter = attach_connection(PermitSqlAdapter(), connection)
            stale_record = native.make_record(
                stale_absent_execution, 1, "idem-stale-absent", stale_owner, stale_fence)
            winning_claim = stale_adapter.claim({
                "record": stale_record,
                "auth": native.make_auth(stale_owner, stale_fence),
                "ticket_digest": record_ticket_digest(stale_record),
                "obligation_required": True,
                "expected_obligation_generation": 1,
            })
            connection.commit()
            check(winning_claim["status"] == "Committed" and
                  winning_claim["facts"]["obligation_generation"] == "2",
                  f"first claim can win the shared CAS before an absent-record mark: {winning_claim}")
            stale_absent_before = (receipt_count(connection), obligation_row(connection, stale_absent_obligation),
                                   execution_fact_counts(connection, stale_absent_execution))
            _raw, stale_absent_response = call(
                connection, "mark_not_sent",
                {"obligation_id": stale_absent_obligation, "expected_version": 1},
                "stale-absent-mark-" + uuid.uuid4().hex[:8])
            check(stale_absent_response["disposition"] == "stale" and
                  stale_absent_response["error"]["code"] == "stale_generation",
                  f"stale generation beats every absent-record fact check: {stale_absent_response}")
            check((receipt_count(connection), obligation_row(connection, stale_absent_obligation),
                   execution_fact_counts(connection, stale_absent_execution)) == stale_absent_before,
                  "the stale absent-record loser writes no receipt, obligation update, execution or boundary")

            negative_notsent_cases = []
            missing_payload = create_payload()
            missing_ticket = insert_execution_record(connection, missing_payload["external_execution_id"])
            negative_notsent_cases.append(("missing-evidence", missing_payload, "visible pre-dispatch known_not_sent evidence is missing"))
            boundary_payload = create_payload()
            boundary_ticket = insert_execution_record(
                connection, boundary_payload["external_execution_id"], boundary=True)
            insert_evidence_row(connection, boundary_payload["external_execution_id"], ticket_digest=boundary_ticket)
            negative_notsent_cases.append(("boundary-present", boundary_payload, "not-sent boundary already exists"))
            unreadable_payload = create_payload()
            unreadable_ticket = insert_execution_record(connection, unreadable_payload["external_execution_id"])
            insert_evidence_row(connection, unreadable_payload["external_execution_id"],
                                ticket_digest=unreadable_ticket, visibility="unreadable")
            negative_notsent_cases.append(("unreadable-evidence", unreadable_payload,
                                           "visible pre-dispatch known_not_sent evidence is missing"))
            contradictory_payload = create_payload()
            contradictory_execution = contradictory_payload["external_execution_id"]
            contradictory_ticket = insert_execution_record(connection, contradictory_execution)
            insert_evidence_row(connection, contradictory_execution, ticket_digest=contradictory_ticket)
            insert_evidence_row(connection, contradictory_execution, ticket_digest=contradictory_ticket,
                                observation="responded_ok")
            negative_notsent_cases.append(("contradictory-evidence", contradictory_payload,
                                           "not-sent evidence is ambiguous"))
            for negative_label, negative_payload, expected_detail in negative_notsent_cases:
                _raw, negative_created = call(
                    connection, "create", negative_payload,
                    negative_label + "-create-" + uuid.uuid4().hex[:6])
                negative_obligation = negative_created["obligation"]["obligation_id"]
                negative_before = (receipt_count(connection), obligation_row(connection, negative_obligation))
                _raw, negative_response = call(
                    connection, "mark_not_sent",
                    {"obligation_id": negative_obligation, "expected_version": 1, "attempt": 1},
                    negative_label + "-mark-" + uuid.uuid4().hex[:6])
                check(set(negative_response) == {"v", "ok", "error"} and
                      negative_response["error"]["code"] == "invalid_state" and
                      negative_response["error"].get("detail") == expected_detail,
                      f"{negative_label}: mark_not_sent negative is a zero-write refusal: {negative_response}")
                check((receipt_count(connection), obligation_row(connection, negative_obligation)) == negative_before,
                      f"{negative_label}: negative mark_not_sent writes no receipt and no resolved_not_sent state")

            # classify_visibility and reconcile_orphan are authoritative rereads with
            # explicit matrix transitions, not self-loop dead ends.  A durable boundary
            # dominates; exact visible pre-dispatch evidence yields resolved_not_sent;
            # unreadable/ambiguous facts yield unknown rather than a guessed success.
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM v29_exec.obligation_transitions "
                    " WHERE method IN ('classify_visibility', 'reconcile_orphan') AND from_state = to_state")
                self_loop_count = int(cursor.fetchone()[0])
            connection.rollback()
            check(self_loop_count == 0, "classification methods have no self-loop dead-end transitions")

            classification_cases = [
                ("resolved_not_sent", "CLAIMED", False, "visible"),
                ("boundary_committed", "DISPATCHED", True, "visible"),
                ("unknown", "CLAIMED", False, "unreadable"),
            ]
            for method, mark_unknown_first in (("classify_visibility", True), ("reconcile_orphan", False)):
                for expected_state, core_state, has_boundary, evidence_visibility in classification_cases:
                    class_payload = create_payload()
                    class_execution = class_payload["external_execution_id"]
                    class_ticket = insert_execution_record(
                        connection, class_execution, core_state=core_state, boundary=has_boundary)
                    insert_evidence_row(connection, class_execution, ticket_digest=class_ticket,
                                        visibility=evidence_visibility)
                    _raw, class_created = call(
                        connection, "create", class_payload,
                        "class-create-" + method + "-" + expected_state + "-" + uuid.uuid4().hex[:5])
                    class_obligation = class_created["obligation"]["obligation_id"]
                    expected_version = 1
                    if mark_unknown_first:
                        _raw, visibility_mark = call(
                            connection, "mark_visibility_unknown",
                            {"obligation_id": class_obligation, "expected_version": 1},
                            "class-vu-" + uuid.uuid4().hex[:8])
                        check(visibility_mark["obligation"]["state"] == "visibility_unknown",
                              "classification fixture reaches visibility_unknown")
                        expected_version = 2
                    _raw, class_response = call(
                        connection, method,
                        {"obligation_id": class_obligation, "expected_version": expected_version, "attempt": 1},
                        "class-" + method + "-" + expected_state + "-" + uuid.uuid4().hex[:5])
                    check(class_response["ok"] is True and class_response["disposition"] == "committed" and
                          class_response["obligation"]["state"] == expected_state,
                          f"{method}/{expected_state}: durable facts determine the classification: {class_response}")

            # A transition absent from the explicit matrix remains a stale zero write
            # even when the same durable facts would otherwise classify successfully.
            invalid_class_payload = create_payload()
            invalid_class_ticket = insert_execution_record(connection, invalid_class_payload["external_execution_id"])
            insert_evidence_row(connection, invalid_class_payload["external_execution_id"],
                                ticket_digest=invalid_class_ticket)
            _raw, invalid_class_created = call(
                connection, "create", invalid_class_payload,
                "invalid-class-create-" + uuid.uuid4().hex[:8])
            invalid_class_obligation = invalid_class_created["obligation"]["obligation_id"]
            call(connection, "mark_unknown",
                 {"obligation_id": invalid_class_obligation, "expected_version": 1},
                 "invalid-class-unknown-" + uuid.uuid4().hex[:8])
            invalid_before = (receipt_count(connection), obligation_row(connection, invalid_class_obligation))
            _raw, invalid_class_response = call(
                connection, "reconcile_orphan",
                {"obligation_id": invalid_class_obligation, "expected_version": 2, "attempt": 1},
                "invalid-class-reconcile-" + uuid.uuid4().hex[:8])
            check(invalid_class_response["disposition"] == "stale" and
                  invalid_class_response["error"]["code"] == "invalid_state",
                  "reconcile_orphan still enforces the explicit transition matrix")
            check((receipt_count(connection), obligation_row(connection, invalid_class_obligation)) == invalid_before,
                  "an out-of-matrix classification writes nothing")

            # A recorded restore epoch makes absence ambiguous.  Neither service
            # method may convert that ambiguity into resolved_not_sent, and both
            # are zero-write refusals rather than honest unknown transitions.
            insert_restore_epoch(connection)
            for restore_method in ("mark_not_sent", "reconcile_orphan"):
                restore_absent_payload = create_payload()
                _raw, restore_absent_created = call(
                    connection, "create", restore_absent_payload,
                    restore_method + "-restore-create-" + uuid.uuid4().hex[:5])
                restore_absent_obligation = restore_absent_created["obligation"]["obligation_id"]
                restore_absent_before = (receipt_count(connection), obligation_row(connection, restore_absent_obligation))
                _raw, restore_absent_response = call(
                    connection, restore_method,
                    {"obligation_id": restore_absent_obligation, "expected_version": 1},
                    restore_method + "-restore-" + uuid.uuid4().hex[:8])
                check(set(restore_absent_response) == {"v", "ok", "error"} and
                      restore_absent_response["error"]["code"] == "invalid_state" and
                      "ambiguity" in restore_absent_response["error"].get("detail", ""),
                      f"{restore_method}: restore ambiguity is a zero-write refusal: {restore_absent_response}")
                check((receipt_count(connection), obligation_row(connection, restore_absent_obligation)) == restore_absent_before,
                      f"{restore_method}: restore ambiguity writes no receipt or resolved_not_sent transition")

            restore_refusal_before = receipt_count(connection)
            _bad_restore_raw, bad_restore = entrypoint_call(
                connection, "restore_epoch_record_check", "restore_epoch_record_check",
                {"check_name": "not_a_check"}, "restore-bad-" + uuid.uuid4().hex[:8])
            check(set(bad_restore) == {"v", "ok", "error"} and
                  bad_restore["error"]["code"] == "invalid_args",
                  "restore validation failure is a v2 zero-write refusal, not v1 invalid")
            check(receipt_count(connection) == restore_refusal_before,
                  "restore validation refusal writes no receipt")
            restore_before = receipt_count(connection)
            restore_key = "restore-" + uuid.uuid4().hex[:8]
            restore_raw, restore_response = entrypoint_call(
                connection, "restore_epoch_record_check", "restore_epoch_record_check",
                {"check_name": "ledger_readable"}, restore_key)
            check(set(restore_response) == {"v", "ok", "disposition", "error", "obligation", "receipt"},
                  "restore response uses the contract-v2 key shape")
            check("schema" not in restore_response and restore_response["disposition"] == "committed",
                  "restore committed response is not a legacy v1 response")
            check(restore_response["ok"] is True and isinstance(restore_response["receipt"], dict),
                  "restore admission stores a v2 receipt object")
            check(parse_response_envelope(restore_raw)["disposition"] == "committed",
                  "restore committed bytes parse as strict canonical v2 response bytes")
            check(receipt_count(connection) == restore_before + 1,
                  "restore admission writes exactly one receipt row")
            restore_replay_raw, restore_replay = entrypoint_call(
                connection, "restore_epoch_record_check", "restore_epoch_record_check",
                {"check_name": "ledger_readable"}, restore_key)
            check(restore_replay["disposition"] == "replay" and restore_replay_raw != restore_raw,
                  "restore exact replay derives replay rather than repeating committed bytes")
            check(receipt_count(connection) == restore_before + 1,
                  "restore exact replay adds no receipt row")

            # Migration 11 partial production lanes: ES-RETRY-002/003 admission facts.
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('v29_exec.new_attempt_authorizations')")
                g3v2_retry_table = cursor.fetchone()[0]
            connection.rollback()
            check(g3v2_retry_table is not None,
                  "g3v2 chain installs the retry authorization table used by strict redemption mode")
            # Earlier restore-admission gate fixtures intentionally leave an epoch row;
            # clear that scratch fixture state so this section starts from a no-restore
            # production-admission baseline.  A dedicated case below reintroduces one.
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM v29_exec.restore_epochs")
            connection.commit()

            def clone_json(value):
                return json.loads(json.dumps(value))

            # ES-RETRY-002: every structural condition is otherwise satisfied, but the
            # peer-dedup wire-key decoded bytes differ across attempts.
            mismatch = make_retry_fixture(connection)
            # The reservation field is an existing wire field.  Canonical args remain
            # byte-identical, while the exact per-attempt reservations necessarily carry
            # different decoded bytes; this isolates the ES-RETRY-002 byte check.
            mismatch_payload = clone_json(mismatch["payload"])
            mismatch_payload["peer_dedup_binding"]["wire_key_field"] = "reservation"
            mismatch_envelope = dict(mismatch["envelope"], payload=mismatch_payload,
                                     request_key="retry-mismatch-" + uuid.uuid4().hex[:8])
            mismatch_raw = canonical_json_bytes(mismatch_envelope)
            _raw, mismatch_response = retry_policy_call(connection, mismatch_raw)
            check(mismatch_response["ok"] is False and
                  mismatch_response["error"]["code"] == "wire_key_bytes_differ",
                  f"ES-RETRY-002 byte mismatch is Invalid wire_key_bytes_differ: {mismatch_response}")
            check(retry_auth_count(connection) == 0 and
                  execution_fact_counts(connection, mismatch["execution_id"]) == (1, 0),
                  "wire-key refusal writes no authorization, new attempt, or boundary")

            # Binding/descriptor bytes are part of admission authority.
            bad_binding = make_retry_fixture(connection)
            bad_payload = clone_json(bad_binding["payload"])
            bad_payload["peer_dedup_binding"]["descriptor_digest"] = "0" * 64
            bad_raw = canonical_json_bytes(dict(bad_binding["envelope"], payload=bad_payload,
                                                request_key="retry-bad-binding-" + uuid.uuid4().hex[:8]))
            _raw, bad_binding_response = retry_policy_call(connection, bad_raw)
            check(bad_binding_response["ok"] is False and
                  bad_binding_response["error"]["code"] == "invalid_args",
                  "descriptor-digest binding mismatch is a zero-write invalid_args refusal")

            # A retry-shaped claim without a durable authorization is fail-closed.
            unauthorized = make_retry_fixture(connection)
            unauthorized_adapter = attach_connection(PermitSqlAdapter(), connection)
            unauthorized_claim = retry_claim(unauthorized_adapter, unauthorized)
            connection.rollback()
            check(unauthorized_claim["status"] == "Invalid" and
                  unauthorized_claim["reason"] == "missing_new_attempt_authorization",
                  f"attempt>1 without authorization fails closed: {unauthorized_claim}")
            check(execution_fact_counts(connection, unauthorized["execution_id"]) == (1, 0),
                  "unauthorized retry claim writes no new attempt or boundary")

            # Retry redemption must never bypass the obligation CAS.  Even with a
            # durable issued authorization, missing/false/empty CAS inputs are a
            # pre-write Invalid at the Python ledger boundary.
            cas_gate = make_retry_fixture(connection)
            _raw, cas_gate_commit = retry_policy_call(connection, cas_gate["raw"])
            check(cas_gate_commit["ok"] is True, "CAS gate fixture authorization commits")
            cas_adapter = attach_connection(PermitSqlAdapter(), connection)
            for label, mutate_request in (
                ("missing_required", lambda request: request.pop("obligation_required")),
                ("false_required", lambda request: request.__setitem__("obligation_required", False)),
                ("missing_expected", lambda request: request.pop("expected_obligation_generation")),
                ("null_expected", lambda request: request.__setitem__("expected_obligation_generation", None)),
                ("zero_expected", lambda request: request.__setitem__("expected_obligation_generation", 0)),
            ):
                cas_request = retry_claim_request(cas_gate)
                mutate_request(cas_request)
                cas_refusal = cas_adapter.claim(cas_request)
                connection.rollback()
                check(cas_refusal["status"] == "Invalid" and
                      cas_refusal["reason"] == "retry_obligation_cas_required",
                      f"{label} retry claim is a zero-write obligation-CAS refusal: {cas_refusal}")
            check(execution_fact_counts(connection, cas_gate["execution_id"]) == (1, 0) and
                  retry_execution_auth_states(connection, cas_gate["execution_id"]) == ["issued"],
                  "obligation-CAS input refusals neither redeem nor insert retry attempts")

            # SQL redemption independently re-reads the obligation row: binding,
            # planned state, and the exact post-CAS generation must all line up.
            sql_gate = make_retry_fixture(connection)
            _raw, sql_gate_commit = retry_policy_call(connection, sql_gate["raw"])
            check(sql_gate_commit["ok"] is True, "SQL gate fixture authorization commits")

            def direct_redeem(obligation_id: str, expected_generation: int) -> dict:
                record = sql_gate["next_record"]
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT v29_exec.new_attempt_authorization_redeem(%s, %s, %s::jsonb, %s, %s, %s, %s)",
                        (sql_gate["execution_id"], 2, canonical_json_bytes(record).decode(),
                         record_ticket_digest(record), obligation_id, expected_generation, 10))
                    redemption = cursor.fetchone()[0]
                connection.rollback()
                if isinstance(redemption, str):
                    redemption = json.loads(redemption)
                return redemption

            wrong_binding = direct_redeem(str(uuid.uuid4()), 1)
            check(wrong_binding["ok"] is False and wrong_binding["reason"] == "obligation_binding_mismatch",
                  f"SQL redemption rejects an obligation binding mismatch: {wrong_binding}")
            without_cas = direct_redeem(sql_gate["obligation_id"], 1)
            check(without_cas["ok"] is False and without_cas["reason"] == "obligation_cas_mismatch",
                  f"SQL redemption rejects generation 1 when no Python CAS happened: {without_cas}")
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_exec.external_obligations SET state = 'settled', generation = 2 "
                    "WHERE obligation_id = %s",
                    (sql_gate["obligation_id"],))
            connection.commit()
            wrong_state = direct_redeem(sql_gate["obligation_id"], 1)
            check(wrong_state["ok"] is False and wrong_state["reason"] == "invalid_obligation_state",
                  f"SQL redemption rejects a non-planned obligation state: {wrong_state}")
            check(execution_fact_counts(connection, sql_gate["execution_id"]) == (1, 0) and
                  retry_execution_auth_states(connection, sql_gate["execution_id"]) == ["issued"],
                  "SQL obligation refusals neither consume authorization nor insert attempts")
            with connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_exec.external_obligations SET state = 'planned', generation = 1 "
                    "WHERE obligation_id = %s",
                    (sql_gate["obligation_id"],))
            connection.commit()
            sql_adapter = attach_connection(PermitSqlAdapter(), connection)
            sql_positive = retry_claim(sql_adapter, sql_gate)
            connection.commit()
            check(sql_positive["status"] == "Committed" and
                  execution_fact_counts(connection, sql_gate["execution_id"]) == (2, 0) and
                  retry_execution_auth_states(connection, sql_gate["execution_id"]) == ["consumed"],
                  f"SQL redemption succeeds only through the real Python obligation CAS path: {sql_positive}")

            # ES-RETRY-003 positive: trusted visible known_not_sent plus exact identity,
            # artifact, policy, frame, and peer-dedup facts admits exactly one attempt.
            positive = make_retry_fixture(connection)
            positive_raw = positive["raw"]
            positive_response_raw, positive_response = retry_policy_call(connection, positive_raw)
            check(positive_response["ok"] is True and positive_response["disposition"] == "committed" and
                  positive_response["authorization"]["state"] == "issued",
                  f"trusted known_not_sent positive commits authorization: {positive_response}")
            check(canonical_json_bytes(parse_canonical_json(positive_response_raw)) == positive_response_raw,
                  "retry authorization committed bytes are strict canonical JSON bytes")
            check(retry_execution_auth_states(connection, positive["execution_id"]) == ["issued"],
                  "positive authorization is durable in issued state")
            replay_raw, replay_response = retry_policy_call(connection, positive_raw)
            check(replay_response["ok"] is True and replay_response["disposition"] == "replay" and
                  replay_raw != positive_response_raw,
                  "same retry request-key exact replay derives stored replay bytes")
            conflict_payload = clone_json(positive["payload"])
            conflict_payload["policy_commit"] = False
            conflict_raw = canonical_json_bytes(dict(positive["envelope"], payload=conflict_payload))
            _raw, conflict_response = retry_policy_call(connection, conflict_raw)
            check(conflict_response["ok"] is False and conflict_response["disposition"] == "conflict" and
                  conflict_response["error"]["code"] == "request_conflict",
                  "same request-key with a different payload is a durable conflict")
            check(retry_execution_auth_states(connection, positive["execution_id"]) == ["issued"],
                  "replay/conflict neither duplicate nor mutate authorization")

            positive_adapter = attach_connection(PermitSqlAdapter(), connection)
            retry_outcome = retry_claim(positive_adapter, positive)
            connection.commit()
            check(retry_outcome["status"] == "Committed",
                  f"issued authorization redeems into attempt 2 atomically: {retry_outcome}")
            check(execution_fact_counts(connection, positive["execution_id"]) == (2, 0) and
                  retry_execution_auth_states(connection, positive["execution_id"]) == ["consumed"],
                  "redemption inserts exactly one new attempt and consumes the authorization")
            ack_loss = retry_claim(positive_adapter, positive)
            connection.rollback()
            check(ack_loss["status"] == "Invalid" and
                  execution_fact_counts(connection, positive["execution_id"]) == (2, 0),
                  "ACK-loss replay of the same claim creates no second attempt")

            # The negative facts named by ES-RETRY-003 remain independently closed.
            for label, mutate in (
                ("send_uncertain", lambda ex: "UPDATE v29_exec.execution_records SET outcome='send_uncertain' WHERE execution_id='" + ex + "'"),
                ("absent_evidence", lambda ex: "DELETE FROM v29_exec.evidence_index WHERE execution_id='" + ex + "'"),
                ("peer_satisfied", lambda ex: "UPDATE v29_exec.evidence_index SET observation='responded_ok' WHERE execution_id='" + ex + "'"),
            ):
                negative_fixture = make_retry_fixture(connection)
                with connection.cursor() as cursor:
                    cursor.execute(mutate(negative_fixture["execution_id"]))
                connection.commit()
                negative_raw = negative_fixture["raw"]
                _raw, negative_response = retry_policy_call(connection, negative_raw)
                check(negative_response["ok"] is False and negative_response["error"]["code"] == "invalid_state",
                      f"{label} does not authorize a retry: {negative_response}")
                check(execution_fact_counts(connection, negative_fixture["execution_id"]) == (1, 0),
                      f"{label} refusal writes no retry facts")

            restore_negative = make_retry_fixture(connection)
            insert_restore_epoch(connection)
            _raw, restore_response = retry_policy_call(connection, restore_negative["raw"])
            check(restore_response["ok"] is False and restore_response["error"]["code"] == "invalid_state" and
                  "ambiguity" in restore_response["error"].get("detail", ""),
                  "restore ambiguity refuses retry admission")
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM v29_exec.restore_epochs")
            connection.commit()

            boundary_negative = make_retry_fixture(connection)
            prior_ticket = record_ticket_digest(boundary_negative["prior_record"])
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_exec.dispatch_boundaries "
                    "(boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, authorization_expiry_ms) "
                    "VALUES (%s,%s,1,%s,%s,2,60000)",
                    ("boundary-" + boundary_negative["execution_id"], boundary_negative["execution_id"],
                     prior_ticket, boundary_negative["fence"]))
            connection.commit()
            _raw, boundary_response = retry_policy_call(connection, boundary_negative["raw"])
            check(boundary_response["ok"] is False and boundary_response["error"]["code"] == "invalid_state",
                  "a prior dispatch boundary refuses retry admission")

            # Two concurrent redemptions of one authorization have at most one winner.
            race = make_retry_fixture(connection)
            _raw, race_commit = retry_policy_call(connection, race["raw"])
            check(race_commit["ok"] is True, "race fixture authorization commits")
            race_connections = [cluster.connect(), cluster.connect()]
            barrier = threading.Barrier(2)
            def race_claim(index):
                adapter = attach_connection(PermitSqlAdapter(), race_connections[index])
                barrier.wait(timeout=10)
                result = retry_claim(adapter, race)
                if result["status"] == "Committed":
                    race_connections[index].commit()
                else:
                    race_connections[index].rollback()
                return result
            workers = [run_thread(lambda index=index: race_claim(index)) for index in (0, 1)]
            race_results = []
            for worker, results in workers:
                worker.join(timeout=20)
                ok, value = results.get(timeout=5)
                check(ok, f"retry race worker failed: {value}")
                race_results.append(value)
            for race_connection in race_connections:
                race_connection.close()
            check(sum(result["status"] == "Committed" for result in race_results) == 1 and
                  sum(result["status"] == "Invalid" for result in race_results) == 1,
                  f"two competing retry claims have exactly one winner: {race_results}")
            check(execution_fact_counts(connection, race["execution_id"]) == (2, 0) and
                  retry_auth_count(connection, "consumed") >= 1,
                  "retry race writes one attempt and consumes one authorization")

        finally:
            connection.close()

    print(f"[passed] v29 g3 schema v3; cases={CASES}; stage=GC-05-partial")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
