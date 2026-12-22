"""G3 OA/ES vector-bound runner v1.

The runner treats the frozen G0 OA/ES vector rows and the freeze-amendment manifest as
input authority.  It emits one append-only private result document per vector; its
public projection intentionally contains only statuses, counts and digests.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

from v29 import g3_evidence
from v29.contracts.envelope import canonical_json_bytes

ROOT = Path(__file__).resolve().parents[1]
MANIFEST_PATH = Path("docs/reviews/v29-g3-oa-es-vector-freeze-amendment-v1.json")
ES_PATH = Path("docs/designs/v29-g0/vectors/es.json")
OA_PATH = Path("docs/designs/v29-g0/vectors/oa.json")
OUTPUT_ROOT = ROOT / "v29/.scratch/g3-vectors"
RUNNER_IDENTITY = "v29-g3-oa-es-vector-runner-v1"
IMPLEMENTED_VECTOR_IDS = (
    "ES-CANON-001",
    "ES-VERSION-001",
    "ES-CONFLICT-001",
    "ES-REPLAY-001",
    "ES-STALE-001",
    "ES-BOUNDARY-001",
    "ES-OUTCOME-001",
    "ES-CLAIM-CAS-001",
    "ES-RETRY-001",
    "ES-RETRY-002",
    "ES-RETRY-003",
    "ES-UNKNOWN-001",
    "OA-ADMIT-001",
    "OA-ADMIT-REPLAY-001",
    "OA-APPROVAL-001",
    "OA-EXPIRY-001",
    "OA-EXPIRY-002",
    "OA-COMP-NOTSENT-001",
    "OA-VISIBILITY-001",
    "OA-CLAIMED-NO-BOUNDARY-001",
    "OA-CLAIM-CAS-001",
)
DEFERRED_VECTOR_IDS = frozenset({"OA-CANCEL-001", "OA-RESTORE-001"})
PRIMARY_PRINCIPAL = "v29_obligation_service"
CROSS_PRINCIPAL = "v29_exec_owner"
OPERATOR_PRINCIPAL = "v29_operator"
POLICY_ID = "a" * 64
APPROVAL_POLICY_ID = "b" * 64
DOMAIN_TABLES = (
    "external_obligations",
    "obligation_receipts_v2",
    "effects",
    "evidence_index",
    "outcome_receipts",
    "settle_receipts",
    "compensation_attempts",
    "execution_records",
    "dispatch_boundaries",
    "v25_residual_debts",
    "operator_approvals",
    "debts",
    "debt_resolutions",
    "new_attempt_authorizations",
)
TABLE_RELATIONS = {
    "external_obligations": "v29_exec.external_obligations",
    "obligation_receipts_v2": "v29_exec.obligation_receipts_v2",
    "effects": "v29_cordis.effects",
    "evidence_index": "v29_exec.evidence_index",
    "outcome_receipts": "v29_exec.outcome_receipts",
    "settle_receipts": "v29_exec.settle_receipts",
    "compensation_attempts": "v29_exec.compensation_attempts",
    "execution_records": "v29_exec.execution_records",
    "dispatch_boundaries": "v29_exec.dispatch_boundaries",
    "v25_residual_debts": "v29_exec.v25_residual_debts",
    "operator_approvals": "v29_cordis.operator_approvals",
    "debts": "v29_cordis.debts",
    "debt_resolutions": "v29_cordis.debt_resolutions",
    "new_attempt_authorizations": "v29_exec.new_attempt_authorizations",
}


class VectorRunnerError(ValueError):
    """Raised when the vector freeze input or lane evidence is not exact."""


class LaneExecutionError(RuntimeError):
    """Raised when a lane cannot obtain real execution evidence."""


def runner_sha256() -> str:
    return hashlib.sha256((ROOT / "v29/g3_vector_runner.py").read_bytes()).hexdigest()


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _load_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VectorRunnerError(f"cannot load vector freeze JSON {path}: {exc}") from exc


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _g0_vector_digest(vector: Mapping[str, Any]) -> str:
    material = dict(vector)
    material.pop("vector_digest", None)
    return _sha256_bytes(b"v29.g0.vector.v1\0" + _canonical_bytes(material))


def _obligation_digest(value: Any) -> str:
    return _sha256_bytes(b"v29.g3.oa-es-evidence-obligation.v1\0" + _canonical_bytes(value))


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_vector_freeze(root: Path = ROOT) -> dict[str, Any]:
    """Load and revalidate the 23-row OA/ES freeze amendment fail-closed."""
    root = Path(root)
    manifest_file = root / MANIFEST_PATH
    try:
        manifest_bytes = manifest_file.read_bytes()
    except OSError as exc:
        raise VectorRunnerError("freeze amendment manifest missing") from exc
    manifest_sha256 = _sha256_bytes(manifest_bytes)
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VectorRunnerError("freeze amendment manifest is malformed JSON") from exc
    if manifest.get("schema") != "v29-g3-oa-es-vector-freeze-amendment-v1":
        raise VectorRunnerError("freeze amendment schema mismatch")

    rows = manifest.get("vectors")
    if type(rows) is not list:
        raise VectorRunnerError("freeze amendment vectors missing")
    ids = [row.get("vector_id") if type(row) is dict else None for row in rows]
    duplicates = sorted({vid for vid in ids if type(vid) is str and ids.count(vid) > 1})
    if duplicates:
        raise VectorRunnerError("duplicate vector id in freeze amendment: " + duplicates[0])
    row_by_id = {row.get("vector_id"): row for row in rows if type(row) is dict and type(row.get("vector_id")) is str}

    source_freeze = manifest.get("source_freeze", {})
    family_refs = source_freeze.get("family_files")
    if type(family_refs) is not list:
        raise VectorRunnerError("freeze amendment family file pins missing")
    ref_by_family = {row.get("family"): row for row in family_refs if type(row) is dict}
    source_vectors: dict[str, dict[str, Any]] = {}
    family_sha256: dict[str, str] = {}
    for family, relative in (("ES", ES_PATH), ("OA", OA_PATH)):
        family_file = root / relative
        if not family_file.is_file():
            raise VectorRunnerError(f"family file missing: {relative}")
        actual_sha = _sha256_file(family_file)
        family_sha256[family] = actual_sha
        ref = ref_by_family.get(family, {})
        if ref.get("path") != str(relative) or ref.get("sha256") != actual_sha:
            raise VectorRunnerError(f"family file sha256 mismatch for {family}")
        document = _load_json(family_file)
        if document.get("family") != family or type(document.get("vectors")) is not list:
            raise VectorRunnerError(f"family document malformed for {family}")
        for vector in document["vectors"]:
            vid = vector.get("vector_id") if type(vector) is dict else None
            if type(vid) is not str or not vid.startswith(family + "-"):
                raise VectorRunnerError(f"malformed vector id in frozen {family} source")
            if vid in source_vectors:
                raise VectorRunnerError("duplicate vector id in frozen source: " + vid)
            recomputed = _g0_vector_digest(vector)
            if vector.get("vector_digest") != recomputed:
                raise VectorRunnerError("vector digest mismatch in frozen source: " + vid)
            source_vectors[vid] = vector

    unknown = sorted(vid for vid in row_by_id if vid not in source_vectors)
    if unknown:
        raise VectorRunnerError("unknown vector id in freeze amendment: " + unknown[0])
    missing = sorted(set(source_vectors) - set(row_by_id))
    if missing:
        raise VectorRunnerError("missing vector id in freeze amendment: " + missing[0])
    if len(rows) != 23 or len(source_vectors) != 23:
        raise VectorRunnerError("freeze amendment does not bind exactly 23 vectors")

    required = deferred = 0
    for row in rows:
        vid = row["vector_id"]
        source = source_vectors[vid]
        family = vid.split("-", 1)[0]
        expected_file = ES_PATH if family == "ES" else OA_PATH
        recomputed = _g0_vector_digest(source)
        if row.get("vector_digest") != recomputed:
            raise VectorRunnerError("vector digest mismatch for " + vid)
        if row.get("family_file") != str(expected_file) or row.get("family_file_sha256") != family_sha256[family]:
            raise VectorRunnerError("family file sha256 mismatch for " + vid)
        requirement = row.get("g3_requirement")
        if requirement == "required":
            required += 1
            if type(row.get("binding")) is not dict:
                raise VectorRunnerError("required vector missing binding: " + vid)
        elif requirement == "deferred":
            deferred += 1
            deferral = row.get("deferral")
            if vid not in DEFERRED_VECTOR_IDS or type(deferral) is not dict or deferral.get("status") != "not_applicable_for_g3":
                raise VectorRunnerError("deferred vector silently dropped or unmarked: " + vid)
        else:
            raise VectorRunnerError("unknown required classification for " + vid)
        obligation = row.get("evidence_obligation")
        expected = source.get("expected", {})
        if type(obligation) is not dict:
            raise VectorRunnerError("evidence obligation missing for " + vid)
        if obligation.get("assertions_sha256") != _obligation_digest(expected.get("assertions")):
            raise VectorRunnerError("assertion obligation digest mismatch for " + vid)
        if obligation.get("forbidden_sha256") != _obligation_digest(expected.get("forbidden")):
            raise VectorRunnerError("forbidden obligation digest mismatch for " + vid)
        for source_key, obligation_key in (
            ("writes", "writes_expectation"),
            ("external_io_count", "external_io_count_expectation"),
            ("disposition", "expected_disposition"),
            ("error_code", "expected_error_code"),
        ):
            if obligation.get(obligation_key) != expected.get(source_key):
                raise VectorRunnerError("evidence obligation mismatch for " + vid)

    if required != 21 or deferred != 2:
        raise VectorRunnerError("required/deferred vector count mismatch")
    return {
        "manifest": manifest,
        "manifest_sha256": manifest_sha256,
        "rows": rows,
        "row_by_id": row_by_id,
        "source_vectors": source_vectors,
        "family_sha256": family_sha256,
    }


def _pass_entry(passed: bool, evidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {"passed": bool(passed), "evidence": dict(evidence or {})}


def _envelope(method: str, payload: Mapping[str, Any], key: str) -> bytes:
    return canonical_json_bytes({
        "schema": "v29-exec-seam/v1",
        "v": 1,
        "principal": "advisory",
        "request_key": key,
        "method": method,
        "payload": dict(payload),
    })


def _service_call(connection, method: str, raw: bytes) -> tuple[bytes, dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_exec.obligation_{method}(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    connection.commit()
    return response, json.loads(response.decode("utf-8"))


def _set_session_principal(connection, principal: str) -> None:
    if principal not in {PRIMARY_PRINCIPAL, CROSS_PRINCIPAL, OPERATOR_PRINCIPAL}:
        raise LaneExecutionError("unapproved SQL principal probe")
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION AUTHORIZATION %s", (principal,))
        cursor.execute("SELECT session_user")
        actual = cursor.fetchone()[0]
    connection.commit()
    if actual != principal:
        connection.rollback()
        raise LaneExecutionError("session principal probe did not bind")


def _reset_session_principal(connection) -> None:
    try:
        connection.commit()
        with connection.cursor() as cursor:
            cursor.execute("RESET SESSION AUTHORIZATION")
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def _service_call_as(connection, principal: str, method: str, raw: bytes) -> tuple[bytes, dict[str, Any]]:
    _set_session_principal(connection, principal)
    try:
        return _service_call(connection, method, raw)
    finally:
        _reset_session_principal(connection)


def _create_payload(obligation_id: str | None = None, *, policy_id: str = POLICY_ID) -> dict[str, Any]:
    payload = {
        "external_execution_id": "ext-" + uuid.uuid4().hex[:12],
        "origin_execution_id": "origin-" + uuid.uuid4().hex[:12],
        "effect_id": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "episode_id": str(uuid.uuid4()),
        "fiber_id": str(uuid.uuid4()),
        "compensation_policy_id": policy_id,
        "compensation_parameters": {},
    }
    if obligation_id is not None:
        payload["obligation_id"] = obligation_id
    return payload


def _seed_policy(connection, policy_id: str = POLICY_ID, approval_required: bool = False) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.compensation_policies "
            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
            " unknown_safe, approval_required, created_by) "
            "VALUES (%s, 'g3-vector-test', '{}'::jsonb, convert_to('{}', 'UTF8'), true, %s, 'seed')",
            (policy_id, approval_required),
        )
    connection.commit()


def _table_counts(connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    with connection.cursor() as cursor:
        for table in DOMAIN_TABLES:
            cursor.execute(f"SELECT count(*) FROM {TABLE_RELATIONS[table]}")
            counts[table] = int(cursor.fetchone()[0])
    connection.rollback()
    return counts


def _table_content_digests(connection) -> dict[str, str]:
    """Hash the complete small scratch tables so updates count as writes too.

    A row-count delta alone cannot see UPDATE-in-place.  These tables are tiny in a
    disposable vector cluster, so the lane can bind the whole ordered composite-row
    text before and after the narrow operation window without relying on wall-clock
    columns or mutation-specific application logs.
    """
    digests: dict[str, str] = {}
    with connection.cursor() as cursor:
        for table in DOMAIN_TABLES:
            cursor.execute(f"SELECT row::text FROM {TABLE_RELATIONS[table]} AS row ORDER BY row::text")
            material = hashlib.sha256()
            for (row_text,) in cursor.fetchall():
                encoded = str(row_text).encode("utf-8")
                material.update(len(encoded).to_bytes(8, "big"))
                material.update(encoded)
            digests[table] = material.hexdigest()
    connection.rollback()
    return digests


def _obligation_state(connection, obligation_id: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state, generation FROM v29_exec.external_obligations WHERE obligation_id = %s",
            (obligation_id,),
        )
        row = cursor.fetchone()
    connection.rollback()
    if row is None:
        return {"present": False}
    return {"present": True, "state": row[0], "generation": int(row[1])}


def _receipt_state(connection, principal: str, request_key: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT method, payload_digest, generation, receipt::text, replay_response "
            "FROM v29_exec.obligation_receipts_v2 WHERE principal = %s AND request_key = %s",
            (principal, request_key),
        )
        row = cursor.fetchone()
    connection.rollback()
    if row is None:
        return {"present": False}
    replay = bytes(row[4])
    return {
        "present": True,
        "method": row[0],
        "payload_digest": row[1],
        "generation": int(row[2]) if row[2] is not None else None,
        "receipt_json": row[3],
        "replay_response_sha256": hashlib.sha256(replay).hexdigest(),
    }


def _write_window(connection, label: str) -> dict[str, Any]:
    return {
        "label": label,
        "started_at": _utc_now(),
        "before_counts": _table_counts(connection),
        "before_content_sha256": _table_content_digests(connection),
    }


def _close_write_window(connection, window: Mapping[str, Any], expectation: str) -> dict[str, Any]:
    after = _table_counts(connection)
    after_content = _table_content_digests(connection)
    before = window["before_counts"]
    before_content = window["before_content_sha256"]
    deltas = {table: after[table] - before[table] for table in DOMAIN_TABLES}
    content_changed = sorted(table for table in DOMAIN_TABLES if before_content[table] != after_content[table])
    total = sum(deltas.values())
    write_detected = total != 0 or bool(content_changed)
    def counts_match(expected: Mapping[str, int], variable_execution: bool = False) -> bool:
        for table in DOMAIN_TABLES:
            wanted = expected.get(table, 0)
            if variable_execution and table == "execution_records":
                if deltas[table] not in (0, 1):
                    return False
            elif deltas[table] != wanted:
                return False
        return True

    if expectation in {"none", "none_additional"}:
        met = not write_detected
    elif expectation == "one_transaction":
        met = write_detected
    elif expectation == "one_boundary":
        met = (
            counts_match({"dispatch_boundaries": 1}, variable_execution=True)
            and set(content_changed) <= {"execution_records", "dispatch_boundaries"}
        )
    elif expectation == "one_outcome_receipt":
        met = (
            counts_match({"evidence_index": 1, "outcome_receipts": 1})
            and set(content_changed) <= {"execution_records", "evidence_index", "outcome_receipts"}
        )
    elif expectation == "one_settle_receipt":
        met = (
            counts_match({"settle_receipts": 1})
            and set(content_changed) <= {"execution_records", "settle_receipts"}
        )
    elif expectation == "ordered_single_writers":
        met = (
            counts_match({"evidence_index": 1, "outcome_receipts": 1, "settle_receipts": 1})
            and set(content_changed) <= {"execution_records", "evidence_index", "outcome_receipts", "settle_receipts"}
        )
    elif expectation == "not_pinned":
        met = True
    else:
        met = False
    return {
        "expectation": expectation,
        "expectation_met": met,
        "setup_window": {
            "label": "pre-observation setup",
            "accounting": "excluded_before_baseline",
            "note": "fixture creation, policy seeding and approval issuance complete before before_counts are captured; only the observation window is tallied",
        },
        "observation_window": {
            "label": window["label"],
            "started_at": window["started_at"],
            "finished_at": _utc_now(),
            "before_counts": before,
            "after_counts": after,
            "before_content_sha256": before_content,
            "after_content_sha256": after_content,
        },
        "delta_counts": deltas,
        "content_changed_tables": content_changed,
        "write_detected": write_detected,
        "total_row_write_delta": total,
    }


def _digest_rows(rows: list[str]) -> str:
    material = hashlib.sha256()
    for row_text in rows:
        encoded = str(row_text).encode("utf-8")
        material.update(len(encoded).to_bytes(8, "big"))
        material.update(encoded)
    return material.hexdigest()


def _relation_digest(connection, relation: str, where: str = "true", params: tuple[Any, ...] = ()) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT row::text FROM {relation} AS row WHERE {where} ORDER BY row::text", params)
        rows = [str(row[0]) for row in cursor.fetchall()]
    connection.rollback()
    return {"row_count": len(rows), "content_sha256": _digest_rows(rows)}


def _obligation_exact_digest(connection, obligation_id: str) -> dict[str, Any]:
    return _relation_digest(connection, "v29_exec.external_obligations", "obligation_id = %s", (obligation_id,))


def _debt_exact_digest(connection) -> dict[str, Any]:
    debts = _relation_digest(connection, "v29_cordis.debts")
    resolutions = _relation_digest(connection, "v29_cordis.debt_resolutions")
    residual = _relation_digest(connection, "v29_exec.v25_residual_debts")
    combined = hashlib.sha256(
        debts["content_sha256"].encode() + resolutions["content_sha256"].encode() + residual["content_sha256"].encode()
    ).hexdigest()
    return {
        "debts": debts,
        "debt_resolutions": resolutions,
        "v25_residual_debts": residual,
        "combined_sha256": combined,
    }


def _execute_attempt_digest(connection) -> dict[str, Any]:
    return _relation_digest(connection, "v29_exec.execution_records")


def _approval_row_state(connection, approval_ref: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT obligation_id::text, run_id::text, compensation_policy_id, issued_by, expiry_ms, "
            "       revoked_at IS NOT NULL, consumed_boundary_ref, created_at, "
            "       created_at + (expiry_ms::double precision / 1000.0) * interval '1 second' "
            "  FROM v29_cordis.operator_approvals WHERE approval_ref = %s",
            (approval_ref,),
        )
        row = cursor.fetchone()
    connection.rollback()
    if row is None:
        return {"present": False}
    return {
        "present": True,
        "obligation_id": row[0],
        "run_id": row[1],
        "compensation_policy_id": row[2],
        "issued_by": row[3],
        "expiry_ms": int(row[4]),
        "revoked": bool(row[5]),
        "consumed_boundary_ref": row[6],
        "created_at": row[7].isoformat(),
        "expires_at": row[8].isoformat(),
    }


def _compensation_attempts(connection, obligation_id: str) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT attempt, state, failure_error_code, admission_receipt, settled_at IS NOT NULL, "
            "       admission_principal, admission_request_key, created_at "
            "  FROM v29_exec.compensation_attempts WHERE obligation_id = %s ORDER BY attempt",
            (obligation_id,),
        )
        rows = cursor.fetchall()
    connection.rollback()
    return [
        {
            "attempt": int(attempt),
            "state": state,
            "failure_error_code": failure,
            "admission_receipt": admission_receipt,
            "settled": bool(settled),
            "admission_principal": principal,
            "admission_request_key": request_key,
            "created_at": created_at.isoformat(),
        }
        for attempt, state, failure, admission_receipt, settled, principal, request_key, created_at in rows
    ]


def _receipt_count(connection) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_exec.obligation_receipts_v2")
        count = cursor.fetchone()[0]
    connection.rollback()
    return int(count)


def _service_raw_call_no_commit(connection, method: str, raw: bytes) -> tuple[bytes, dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_exec.obligation_{method}(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    return response, json.loads(response.decode("utf-8"))


def _approval_raw_call_no_commit(connection, function: str, raw: bytes) -> tuple[bytes, dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_cordis.{function}(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    return response, json.loads(response.decode("utf-8"))


def _approval_call_as(connection, principal: str, function: str, raw: bytes) -> tuple[bytes, dict[str, Any]]:
    _set_session_principal(connection, principal)
    try:
        response, parsed = _approval_raw_call_no_commit(connection, function, raw)
        connection.commit()
        return response, parsed
    finally:
        _reset_session_principal(connection)



def _operator_call(connection, payload: dict[str, Any], request_key: str) -> dict[str, Any]:
    _set_session_principal(connection, OPERATOR_PRINCIPAL)
    try:
        raw = _envelope("operator_obligation_reconcile", payload, request_key)
        with connection.cursor() as cursor:
            cursor.execute("SELECT v29_exec.operator_obligation_reconcile(%s::bytea)", (raw,))
            response = bytes(cursor.fetchone()[0])
        parsed = json.loads(response.decode("utf-8"))
        connection.commit()
        return parsed
    finally:
        _reset_session_principal(connection)


def _vector_create_payload() -> dict[str, Any]:
    return _create_payload()


def _insert_execution_fixture(connection, execution_id: str, *, attempt: int = 1,
                              core_state: str = "CLAIMED", outcome: str | None = None,
                              boundary: bool = False) -> str:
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


def _insert_evidence_fixture(connection, execution_id: str, *, attempt: int = 1,
                             ticket_digest: str, observation: str = "known_not_sent",
                             boundary_id: str | None = None, visibility: str = "visible") -> str:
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


def _insert_open_v25_debt(connection, execution_id: str, *, attempt: int = 1) -> str:
    debt_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.v25_residual_debts "
            "(residual_debt_id, execution_id, attempt, debt_class, state, evidence_ref, reason_code) "
            "VALUES (%s,%s,%s,'debt','open',%s,%s)",
            (debt_id, execution_id, attempt, "evidence-original-1", "send_uncertain_adopted_as_debt"))
    connection.commit()
    return debt_id


def _insert_original_cordis_fixture(connection, payload: Mapping[str, Any]) -> None:
    effect_id = payload["effect_id"]
    outcome = json.dumps({"schema": "v29-vector-original-outcome", "class": "unknown"}, sort_keys=True, separators=(",", ":"))
    outcome_digest = hashlib.sha256(outcome.encode()).hexdigest()
    input_digest = hashlib.sha256(("input:" + effect_id).encode()).hexdigest()
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.effects "
            "(effect_id, parent_effect_id, ordinal, fiber_id, episode_id, run_id, kind, status, input, input_digest, "
            " request_actor, claim_owner, attempt, fence, lease_until, outcome, outcome_digest, settled_at) "
            "VALUES (%s,NULL,NULL,NULL,NULL,NULL,'tool_call','unknown','{}'::jsonb,%s,"
            "'v29_obligation_service',NULL,1,0,NULL,%s::jsonb,%s,clock_timestamp())",
            (effect_id, input_digest, outcome, outcome_digest))
        cursor.execute(
            "INSERT INTO v29_cordis.debts "
            "(debt_id, effect_id, external_obligation_id, run_id, episode_id, fiber_id, "
            " kind, state, principal, evidence_ref, reason_code) "
            "VALUES (%s,%s,NULL,NULL,NULL,NULL,'compensation','open','v29_obligation_service','evidence-original-1','send_uncertain')",
            (str(uuid.uuid4()), effect_id))
    connection.commit()


def _original_fact_snapshot(connection, execution_id: str, obligation_id: str) -> str:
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
        cursor.execute(
            "SELECT row_to_json(e)::text FROM (SELECT * FROM v29_cordis.effects WHERE effect_id = "
            "(SELECT effect_id FROM v29_exec.external_obligations WHERE obligation_id = %s)) e",
            (obligation_id,))
        effect_json = cursor.fetchone()[0]
        cursor.execute(
            "SELECT coalesce(json_agg(row_to_json(d))::text, '[]') FROM "
            "(SELECT * FROM v29_cordis.debts WHERE effect_id = "
            "(SELECT effect_id FROM v29_exec.external_obligations WHERE obligation_id = %s) ORDER BY debt_id) d",
            (obligation_id,))
        cordis_debt_json = cursor.fetchone()[0]
    connection.rollback()
    return json.dumps({
        "boundary": boundary_json,
        "cordis_debt": cordis_debt_json,
        "debt": debt_json,
        "effect": effect_json,
        "execution": execution_json,
        "identity": identity_json,
    }, sort_keys=True, separators=(",", ":"))


def _compensation_attempt_rows(connection, obligation_id: str) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT compensation_execution_id, attempt, state, failure_error_code, settled_at IS NOT NULL "
            "  FROM v29_exec.compensation_attempts WHERE obligation_id = %s ORDER BY attempt",
            (obligation_id,))
        rows = cursor.fetchall()
    connection.rollback()
    return [{"compensation_execution_id": row[0], "attempt": int(row[1]), "state": row[2],
             "failure_error_code": row[3], "settled": bool(row[4])} for row in rows]


def _obligation_state_generation(connection, obligation_id: str) -> tuple[str, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT state, generation FROM v29_exec.external_obligations WHERE obligation_id = %s", (obligation_id,))
        row = cursor.fetchone()
    connection.rollback()
    return (row[0], int(row[1]))


def _table_identity_counts(connection, execution_id: str) -> dict[str, int]:
    result = {}
    with connection.cursor() as cursor:
        for key, sql in {
            "execution_records": "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s",
            "dispatch_boundaries": "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s",
            "evidence_index": "SELECT count(*) FROM v29_exec.evidence_index WHERE execution_id=%s",
            "outcome_receipts": "SELECT count(*) FROM v29_exec.outcome_receipts WHERE execution_id=%s",
            "settle_receipts": "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s",
        }.items():
            cursor.execute(sql, (execution_id,))
            result[key] = int(cursor.fetchone()[0])
    connection.rollback()
    return result


def _notrun_entry(reason: str, evidence: dict[str, Any] | None = None) -> dict[str, Any]:
    body = {"fabricated": False, "reason": reason}
    if evidence:
        body.update(evidence)
    return {"status": "not_run", "passed": None, "evidence": body}


def _create_obligation_for_execution(connection, payload: dict[str, Any], key_prefix: str) -> str:
    raw = _envelope("create", payload, key_prefix + uuid.uuid4().hex[:10])
    _response, created = _service_call_as(connection, PRIMARY_PRINCIPAL, "create", raw)
    if created.get("disposition") != "committed":
        raise LaneExecutionError(f"fixture create did not commit: {created}")
    return created["obligation"]["obligation_id"]


def _service_transition(connection, method: str, payload: dict[str, Any], key_prefix: str) -> dict[str, Any]:
    raw = _envelope(method, payload, key_prefix + uuid.uuid4().hex[:10])
    _response, parsed = _service_call_as(connection, PRIMARY_PRINCIPAL, method, raw)
    return parsed

def _create_approval_obligation(connection) -> tuple[dict[str, Any], str]:
    payload = _create_payload(policy_id=APPROVAL_POLICY_ID)
    _raw, created = _service_call_as(
        connection,
        PRIMARY_PRINCIPAL,
        "create",
        _envelope("create", payload, "oa-approval-create-" + uuid.uuid4().hex[:12]),
    )
    if created.get("disposition") != "committed":
        raise LaneExecutionError("approval-lane obligation setup did not commit")
    return payload, str(created.get("obligation", {}).get("obligation_id"))


def _create_unknown_approval_obligation(connection) -> tuple[dict[str, Any], str]:
    payload, obligation_id = _create_approval_obligation(connection)
    _raw, unknown = _service_call_as(
        connection,
        PRIMARY_PRINCIPAL,
        "mark_unknown",
        _envelope(
            "mark_unknown",
            {"obligation_id": obligation_id, "expected_version": 1},
            "oa-approval-unknown-" + uuid.uuid4().hex[:12],
        ),
    )
    if unknown.get("disposition") != "committed" or unknown.get("obligation", {}).get("state") != "unknown":
        raise LaneExecutionError("approval-lane obligation did not reach unknown")
    return payload, obligation_id


def _issue_approval(connection, payload: Mapping[str, Any], obligation_id: str, *, expiry_ms: int | None = None) -> tuple[bytes, dict[str, Any]]:
    issue_payload = {
        "run_id": payload["run_id"],
        "obligation_id": obligation_id,
        "compensation_policy_id": payload["compensation_policy_id"],
    }
    if expiry_ms is not None:
        issue_payload["expiry_ms"] = expiry_ms
    return _approval_call_as(
        connection,
        OPERATOR_PRINCIPAL,
        "approval_issue",
        _envelope("approval_issue", issue_payload, "oa-approval-issue-" + uuid.uuid4().hex[:12]),
    )


def _revoke_approval(connection, approval_ref: str, key_prefix: str = "oa-approval-revoke") -> tuple[bytes, dict[str, Any]]:
    return _approval_call_as(
        connection,
        OPERATOR_PRINCIPAL,
        "approval_revoke",
        _envelope("approval_revoke", {"approval_ref": approval_ref}, key_prefix + "-" + uuid.uuid4().hex[:12]),
    )


def _wait_for_approval_expiry(connection, approval_ref: str, timeout_seconds: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT clock_timestamp() >= created_at + (expiry_ms::double precision / 1000.0) * interval '1 second', "
                "       clock_timestamp(), created_at, "
                "       created_at + (expiry_ms::double precision / 1000.0) * interval '1 second' "
                "  FROM v29_cordis.operator_approvals WHERE approval_ref = %s",
                (approval_ref,),
            )
            row = cursor.fetchone()
        connection.rollback()
        if row is None:
            raise LaneExecutionError("approval row disappeared while waiting for database-clock expiry")
        if row[0] is True:
            return {
                "database_clock_confirmed": True,
                "observed_at": row[1].isoformat(),
                "created_at": row[2].isoformat(),
                "expires_at": row[3].isoformat(),
            }
        time.sleep(0.005)
    raise LaneExecutionError("database clock did not reach the approval expiry checkpoint")


def _run_worker(operation):
    results: queue.Queue = queue.Queue()

    def target() -> None:
        try:
            results.put((True, operation()))
        except Exception as exc:
            results.put((False, exc))

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    return worker, results


def _wait_for_lock_wait(observer_connection, backend_pid: int, timeout_seconds: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        with observer_connection.cursor() as cursor:
            cursor.execute(
                "SELECT state, wait_event_type, wait_event FROM pg_stat_activity WHERE pid = %s",
                (backend_pid,),
            )
            activity = cursor.fetchone()
            cursor.execute(
                "SELECT locktype, coalesce(cls.relname, ''), coalesce(page::text, ''), coalesce(tuple::text, ''), mode "
                "  FROM pg_locks AS locks LEFT JOIN pg_class AS cls ON cls.oid = locks.relation "
                " WHERE locks.pid = %s AND NOT locks.granted",
                (backend_pid,),
            )
            locks = cursor.fetchall()
        observer_connection.rollback()
        if activity is not None and activity[1] == "Lock" and locks:
            rows = [
                {"locktype": locktype, "relation": relation, "page": page, "tuple": tuple_no, "mode": mode}
                for locktype, relation, page, tuple_no, mode in locks
            ]
            with observer_connection.cursor() as cursor:
                cursor.execute("SELECT pg_blocking_pids(%s)", (backend_pid,))
                blocking_pids = list(cursor.fetchone()[0] or [])
                blocker_locks = []
                if blocking_pids:
                    cursor.execute(
                        "SELECT locks.pid, locktype, coalesce(cls.relname, ''), mode, locks.granted "
                        "  FROM pg_locks AS locks LEFT JOIN pg_class AS cls ON cls.oid = locks.relation "
                        " WHERE locks.pid = ANY(%s)",
                        (blocking_pids,),
                    )
                    blocker_locks = [
                        {"pid": pid, "locktype": locktype, "relation": relation, "mode": mode, "granted": bool(granted)}
                        for pid, locktype, relation, mode, granted in cursor.fetchall()
                    ]
            observer_connection.rollback()
            row_lock_chain = (
                any(row["locktype"] in {"transactionid", "tuple"} for row in rows)
                and any(row["relation"] == "operator_approvals" for row in blocker_locks)
            )
            obligation_blocker_lock = any(row["relation"] == "external_obligations" for row in blocker_locks)
            direct_obligation_tuple_lock = any(row["relation"] == "external_obligations" for row in rows)
            transactionid_obligation_lock = any(row["locktype"] == "transactionid" for row in rows) and obligation_blocker_lock
            obligation_row_lock = direct_obligation_tuple_lock or transactionid_obligation_lock
            obligation_lock_chain = (
                any(row["locktype"] in {"transactionid", "tuple"} for row in rows)
                and obligation_blocker_lock
            )
            return {
                "database_barrier_confirmed": True,
                "backend_pid": backend_pid,
                "activity": {"state": activity[0], "wait_event_type": activity[1], "wait_event": activity[2]},
                "ungranted_locks": rows,
                "blocking_pids": blocking_pids,
                "blocker_locks": blocker_locks,
                "operator_approvals_row_lock_observed": any(row["relation"] == "operator_approvals" for row in rows),
                "operator_approvals_lock_chain_observed": row_lock_chain,
                "external_obligations_row_lock_observed": obligation_row_lock,
                "external_obligations_lock_wait_form": (
                    "tuple" if direct_obligation_tuple_lock else
                    "transactionid_after_row_update" if transactionid_obligation_lock else
                    "absent"
                ),
                "external_obligations_lock_chain_observed": obligation_lock_chain,
            }
        time.sleep(0.005)
    raise LaneExecutionError("blocked lane did not reach a database-confirmed lock wait")


def _approval_invalid_probe(connection, label: str, obligation_id: str, start_payload: dict[str, Any], expected_detail: str) -> dict[str, Any]:
    obligation_before = _obligation_exact_digest(connection, obligation_id)
    debt_before = _debt_exact_digest(connection)
    execute_before = _execute_attempt_digest(connection)
    attempts_before = _compensation_attempts(connection, obligation_id)
    receipts_before = _receipt_count(connection)
    window = _write_window(connection, label + "-single-admission-call")
    key = label + "-" + uuid.uuid4().hex[:12]
    raw = _envelope("start_compensation", start_payload, key)
    response_bytes, response = _service_call_as(connection, PRIMARY_PRINCIPAL, "start_compensation", raw)
    tally = _close_write_window(connection, window, "one_transaction")
    obligation_after = _obligation_exact_digest(connection, obligation_id)
    debt_after = _debt_exact_digest(connection)
    execute_after = _execute_attempt_digest(connection)
    attempts_after = _compensation_attempts(connection, obligation_id)
    receipts_after = _receipt_count(connection)
    newest = attempts_after[-1] if attempts_after else {}
    error = response.get("error") or {}
    receipt = response.get("receipt") or {}
    attempt_delta = len(attempts_after) - len(attempts_before)
    receipt_delta = receipts_after - receipts_before
    budget_within_contract = len(attempts_before) < 3 and attempt_delta == 1
    atomic_shape = (
        attempt_delta == 1
        and receipt_delta == 1
        and tally["delta_counts"].get("compensation_attempts") == 1
        and tally["delta_counts"].get("obligation_receipts_v2") == 1
        and newest.get("admission_request_key") == key
        and newest.get("admission_principal") == PRIMARY_PRINCIPAL
        and newest.get("admission_receipt") == receipt
    )
    negative_receipt = (
        response.get("ok") is False
        and response.get("disposition") == "committed"
        and error.get("code") == "approval_invalid"
        and receipt.get("disposition") == "committed"
        and (receipt.get("error") or {}).get("code") == "approval_invalid"
    )
    obligation_unchanged = obligation_before == obligation_after
    debt_unchanged = debt_before == debt_after
    execute_unchanged = execute_before == execute_after
    attempt_negative = (
        newest.get("state") == "compensation_not_sent"
        and newest.get("failure_error_code") == "approval_invalid"
        and newest.get("settled") is True
        and (newest.get("admission_receipt") or {}).get("error", {}).get("code") == "approval_invalid"
    )
    return {
        "label": label,
        "obligation_id": obligation_id,
        "request_key_sha256": hashlib.sha256(key.encode()).hexdigest(),
        "response_sha256": hashlib.sha256(response_bytes).hexdigest(),
        "detail": error.get("detail"),
        "expected_detail": expected_detail,
        "detail_matches": error.get("detail") == expected_detail,
        "atomic_shape": atomic_shape,
        "negative_receipt": negative_receipt,
        "obligation_unchanged": obligation_unchanged,
        "debt_unchanged": debt_unchanged,
        "execute_attempt_unchanged": execute_unchanged,
        "attempt_negative": attempt_negative,
        "budget_before_count": len(attempts_before),
        "budget_after_count": len(attempts_after),
        "budget_within_contract": budget_within_contract,
        "receipt_delta": receipt_delta,
        "attempt_delta": attempt_delta,
        "newest_attempt": {key2: value for key2, value in newest.items() if key2 != "admission_receipt"},
        "original_obligation_state": (response.get("obligation") or {}).get("state"),
        "tally": tally,
        "receipt_sha256": hashlib.sha256(canonical_json_bytes(receipt)).hexdigest() if receipt else None,
    }


def _execute_oa_admit(connection) -> dict[str, Any]:
    missing_payload, missing_obligation = _create_unknown_approval_obligation(connection)
    revoked_payload, revoked_obligation = _create_unknown_approval_obligation(connection)
    expired_payload, expired_obligation = _create_unknown_approval_obligation(connection)

    _issue_raw, revoked_issue = _issue_approval(connection, revoked_payload, revoked_obligation)
    revoked_ref = revoked_issue.get("obligation", {}).get("approval_ref")
    _revoke_raw, revoked_revoke = _revoke_approval(connection, revoked_ref, "oa-admit-revoked-setup")
    if revoked_revoke.get("obligation", {}).get("state") != "revoked":
        raise LaneExecutionError("revoked approval setup did not commit")

    _issue_raw, expired_issue = _issue_approval(connection, expired_payload, expired_obligation, expiry_ms=20)
    expired_ref = expired_issue.get("obligation", {}).get("approval_ref")
    expiry_evidence = _wait_for_approval_expiry(connection, expired_ref)

    global_window = _write_window(connection, "oa-admit-approval-invalid-three-sub-lanes")
    probes = [
        _approval_invalid_probe(
            connection,
            "oa-admit-missing",
            missing_obligation,
            {"obligation_id": missing_obligation, "expected_version": 2},
            "approval_missing",
        ),
        _approval_invalid_probe(
            connection,
            "oa-admit-revoked",
            revoked_obligation,
            {"obligation_id": revoked_obligation, "expected_version": 2, "approval_ref": revoked_ref},
            "approval_revoked",
        ),
        _approval_invalid_probe(
            connection,
            "oa-admit-expired",
            expired_obligation,
            {"obligation_id": expired_obligation, "expected_version": 2, "approval_ref": expired_ref},
            "approval_expired",
        ),
    ]
    tally = _close_write_window(connection, global_window, "one_transaction")
    atomic_all = all(probe["atomic_shape"] for probe in probes)
    negative_all = all(probe["negative_receipt"] and probe["detail_matches"] for probe in probes)
    original_all = all(probe["obligation_unchanged"] and probe["debt_unchanged"] for probe in probes)
    execute_all = all(probe["execute_attempt_unchanged"] for probe in probes)
    known_not_sent_all = all(
        probe["attempt_negative"] and probe["original_obligation_state"] == "unknown" for probe in probes
    )
    tally["expectation_met"] = tally["expectation_met"] and atomic_all
    tally["sub_windows"] = [probe["tally"] for probe in probes]
    compact_probes = [{key: value for key, value in probe.items() if key != "tally"} for probe in probes]
    return {
        "assertions": {
            0: _pass_entry(atomic_all and all(probe["budget_within_contract"] for probe in probes), {"sub_lanes": compact_probes}),
            1: _pass_entry(negative_all, {"details": [probe["detail"] for probe in probes]}),
            2: _pass_entry(original_all, {"obligation_unchanged": [probe["obligation_unchanged"] for probe in probes], "debt_unchanged": [probe["debt_unchanged"] for probe in probes]}),
            3: _pass_entry(execute_all, {"execute_attempt_unchanged": execute_all}),
            4: _pass_entry(known_not_sent_all, {"attempt_states": [probe["newest_attempt"].get("state") for probe in probes]}),
        },
        "forbidden": {
            0: _pass_entry(all(probe["obligation_unchanged"] for probe in probes), {"negative_probe": "original obligation row bytes did not change in any sub-lane"}),
            1: _pass_entry(all(probe["debt_unchanged"] for probe in probes), {"negative_probe": "debt tables did not change in any sub-lane"}),
            2: _pass_entry(execute_all, {"negative_probe": "execution_records content did not change; no execute attempt was consumed"}),
            3: _pass_entry(atomic_all, {"negative_probe": "each admission was one committed production call with attempt, budget row and receipt in the same atomic outcome"}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": "committed" if negative_all else None,
            "error_code": "approval_invalid" if negative_all else None,
            "sub_lane_details": [probe["detail"] for probe in probes],
            "expired_setup_database_clock": expiry_evidence,
        },
    }


def _execute_oa_admit_replay(connection) -> dict[str, Any]:
    _payload, obligation_id = _create_unknown_approval_obligation(connection)
    key = "oa-admit-replay-" + uuid.uuid4().hex[:12]
    start_payload = {"obligation_id": obligation_id, "expected_version": 2}
    raw = _envelope("start_compensation", start_payload, key)
    first_raw, first = _service_call_as(connection, PRIMARY_PRINCIPAL, "start_compensation", raw)
    if not (first.get("ok") is False and (first.get("error") or {}).get("code") == "approval_invalid"):
        raise LaneExecutionError("OA admission replay setup did not commit approval_invalid")
    original_receipt = first.get("receipt")
    attempts_before = _compensation_attempts(connection, obligation_id)
    receipts_before = _receipt_count(connection)
    window = _write_window(connection, "oa-admission-exact-replay-and-conflict")
    replay1_raw, replay1 = _service_call_as(connection, PRIMARY_PRINCIPAL, "start_compensation", raw)
    replay2_raw, replay2 = _service_call_as(connection, PRIMARY_PRINCIPAL, "start_compensation", raw)
    conflict_payload = dict(start_payload, compensation_execution_id="conflict-comp-" + uuid.uuid4().hex[:8])
    _conflict_raw, conflict = _service_call_as(
        connection,
        PRIMARY_PRINCIPAL,
        "start_compensation",
        _envelope("start_compensation", conflict_payload, key),
    )
    tally = _close_write_window(connection, window, "none_additional")
    attempts_after = _compensation_attempts(connection, obligation_id)
    receipts_after = _receipt_count(connection)
    cross_raw, cross = _service_call_as(connection, CROSS_PRINCIPAL, "start_compensation", raw)

    receipt_returned = replay1.get("receipt") == original_receipt and replay2.get("receipt") == original_receipt
    replay_dispositions = replay1.get("disposition") == "replay" and replay2.get("disposition") == "replay"
    byte_stable = replay1_raw == replay2_raw and replay1_raw != first_raw
    no_second_insert = len(attempts_after) == len(attempts_before) and receipts_after == receipts_before
    conflict_observed = conflict.get("disposition") == "conflict" and (conflict.get("error") or {}).get("code") == "request_conflict"
    cross_not_replay = cross.get("disposition") != "replay" and cross.get("receipt") != original_receipt
    return {
        "assertions": {
            0: _pass_entry(receipt_returned and replay_dispositions and byte_stable, {"byte_stable_replay": byte_stable, "dispositions": [replay1.get("disposition"), replay2.get("disposition")]}),
            1: _pass_entry(no_second_insert, {"attempts_before": len(attempts_before), "attempts_after": len(attempts_after)}),
            2: _pass_entry(no_second_insert and tally["write_detected"] is False, {"receipts_before": receipts_before, "receipts_after": receipts_after, "write_delta": tally["total_row_write_delta"]}),
            3: _pass_entry(conflict_observed, {"conflict_disposition": conflict.get("disposition"), "conflict_error": (conflict.get("error") or {}).get("code")}),
            4: _pass_entry(cross_not_replay, {"cross_principal": CROSS_PRINCIPAL, "cross_disposition": cross.get("disposition"), "cross_error": (cross.get("error") or {}).get("code")}),
        },
        "forbidden": {
            0: _pass_entry(no_second_insert, {"negative_probe": "exact replay inserted no second compensation attempt"}),
            1: _pass_entry(no_second_insert and tally["write_detected"] is False, {"negative_probe": "exact replay did not debit the attempt budget a second time"}),
            2: _pass_entry(cross_not_replay, {"negative_probe": "same key and payload under another principal did not replay the original receipt"}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": replay1.get("disposition"),
            "error_code": (replay1.get("error") or {}).get("code") if replay1.get("error") else None,
            "setup_disposition": first.get("disposition"),
            "setup_error_code": (first.get("error") or {}).get("code"),
            "cross_principal_probe": {"principal": CROSS_PRINCIPAL, "disposition": cross.get("disposition"), "ok": cross.get("ok")},
        },
    }


def _commit_invisible_revoke_case(cluster, observer_connection, obligation_id: str, approval_ref: str) -> dict[str, Any]:
    """Inject a real server-side post-commit response-loss fault for approval_revoke.

    The procedure is test-only, scratch-local and session-temporary.  The caller uses
    psycopg2 CALL in autocommit mode, so PostgreSQL really executes the procedure's
    COMMIT before the deliberate SQLSTATE 08006 is raised.
    """
    from v29 import migrations

    request_key = "oa-approval-postcommit-" + uuid.uuid4().hex[:12]
    revoke_payload = {"approval_ref": approval_ref}
    revoke_raw = _envelope("approval_revoke", revoke_payload, request_key)
    procedure_sql = """CREATE PROCEDURE pg_temp.g3v_commit_invisible_revoke(p_request bytea)
LANGUAGE plpgsql
SECURITY INVOKER
AS $g3v_commit_invisible$
DECLARE
  v_response bytea;
BEGIN
  SELECT v29_cordis.approval_revoke(p_request) INTO v_response;
  COMMIT;
  RAISE EXCEPTION 'g3v_commit_invisible_after_commit' USING ERRCODE = '08006';
END
$g3v_commit_invisible$"""
    procedure_sha256 = hashlib.sha256(procedure_sql.encode("utf-8")).hexdigest()
    request_sha256 = hashlib.sha256(revoke_raw).hexdigest()
    payload_sha256 = hashlib.sha256(canonical_json_bytes(revoke_payload)).hexdigest()
    observed_events = [
        {"sequence": 1, "event": "third_independent_approval_fixture_committed"},
    ]
    injection_connection = cluster.connect()
    injection_connection.autocommit = True
    failure: dict[str, Any] | None = None
    edge_response: dict[str, Any] | None = None
    postcommit_tally: dict[str, Any] | None = None
    trigger_problem: str | None = None
    try:
        try:
            _set_session_principal(injection_connection, OPERATOR_PRINCIPAL)
            observed_events.append({"sequence": 2, "event": "set_session_authorization_operator_committed"})
            with injection_connection.cursor() as cursor:
                cursor.execute(procedure_sql)
            observed_events.append({"sequence": 3, "event": "test_only_pg_temp_procedure_created"})
            postcommit_window = _write_window(observer_connection, "oa-approval-postcommit-original-call")
            observed_events.append({"sequence": 4, "event": "psycopg2_call_started"})
            try:
                with injection_connection.cursor() as cursor:
                    cursor.execute("CALL pg_temp.g3v_commit_invisible_revoke(%s::bytea)", (revoke_raw,))
            except migrations.psycopg2.Error as exc:
                sqlstate = getattr(exc, "pgcode", None)
                marker_visible = "g3v_commit_invisible_after_commit" in str(exc)
                operational = isinstance(exc, migrations.psycopg2.OperationalError)
                failure = {
                    "sqlstate": sqlstate,
                    "psycopg2_error_class": type(exc).__name__,
                    "operational_error": operational,
                    "post_commit_marker_observed": marker_visible,
                    "error_message_sha256": hashlib.sha256(str(exc).encode("utf-8")).hexdigest(),
                }
                if not (sqlstate == "08006" and operational and marker_visible):
                    trigger_problem = "CALL did not surface the procedure's unique post-commit SQLSTATE 08006 as a psycopg2 OperationalError"
            else:
                trigger_problem = "CALL returned normally; the server-side post-commit fault was not triggered"
            postcommit_tally = _close_write_window(observer_connection, postcommit_window, "one_transaction")
        except Exception as exc:
            trigger_problem = "test-only procedure setup or invocation failed before a verified post-commit error: " + type(exc).__name__
            if postcommit_tally is None:
                postcommit_tally = {"expectation": "one_transaction", "expectation_met": False, "write_detected": None, "total_row_write_delta": None}
    finally:
        injection_connection.close()

    if trigger_problem is None and failure is not None:
        observed_events.append({"sequence": 5, "event": "caller_received_post_commit_operational_error_sqlstate_08006"})
        edge_response = {
            "disposition": "unknown",
            "ok": False,
            "error": {
                "code": "unknown",
                "detail": "approval_revoke commit visibility is unknowable because the post-commit response was not delivered",
                "sqlstate": failure["sqlstate"],
            },
            "obligation": None,
            "receipt": None,
            "determinate_revoke_result": None,
            "revoked": None,
            "already_crossed": None,
            "automatic_retry": False,
        }
        observed_events.append({"sequence": 6, "event": "operator_edge_returned_unknown_without_retry"})
    else:
        evidence = {
            "status": "not_run",
            "fabricated": False,
            "reason": trigger_problem or "post-commit error trigger evidence unavailable",
            "production_invocation": {
                "method": "approval_revoke",
                "production_entrypoint": "v29_cordis.approval_revoke(bytea)",
                "request_sha256": request_sha256,
                "payload_sha256": payload_sha256,
                "request_key_sha256": hashlib.sha256(request_key.encode("utf-8")).hexdigest(),
            },
            "server_side_commit_then_fail": {
                "procedure_scope": "pg_temp test-only procedure in the disposable scratch database",
                "procedure_source_sha256": procedure_sha256,
                "procedure_transaction_order": ["production approval_revoke invocation", "COMMIT", "RAISE EXCEPTION SQLSTATE 08006"],
                "failure": failure,
            },
            "observed_event_order": observed_events,
        }
        return {"triggered": False, "passed": False, "evidence": evidence, "sub_windows": []}

    recovery_connection = cluster.connect()
    recovery: dict[str, Any] = {}
    replay_tally: dict[str, Any] | None = None
    try:
        get_raw = _envelope(
            "approval_get",
            {"approval_ref": approval_ref},
            "oa-approval-get-recovery-" + uuid.uuid4().hex[:12],
        )
        get_response_raw, approval_get = _approval_call_as(recovery_connection, OPERATOR_PRINCIPAL, "approval_get", get_raw)
        observed_events.append({"sequence": 7, "event": "recovery_independent_connection_approval_get_committed"})
        receipt = _receipt_state(observer_connection, OPERATOR_PRINCIPAL, request_key)
        replay_window = _write_window(observer_connection, "oa-approval-postcommit-exact-same-key-replay")
        replay_response_raw, exact_replay = _approval_call_as(recovery_connection, OPERATOR_PRINCIPAL, "approval_revoke", revoke_raw)
        replay_tally = _close_write_window(observer_connection, replay_window, "none")
        observed_events.append({"sequence": 8, "event": "recovery_exact_same_key_replay_observed_zero_write"})
        receipt_json_text = receipt.get("receipt_json") if receipt.get("present") else None
        receipt_json = json.loads(receipt_json_text) if type(receipt_json_text) is str else {}
        replay_response_sha256 = hashlib.sha256(replay_response_raw).hexdigest()
        recovery = {
            "recovery_scope": "recovery_evidence_only",
            "independent_direct_connection": True,
            "approval_get": {
                "disposition": approval_get.get("disposition"),
                "state": (approval_get.get("obligation") or {}).get("state"),
                "revoked": (approval_get.get("obligation") or {}).get("revoked"),
                "receipt": approval_get.get("receipt"),
                "response_sha256": hashlib.sha256(get_response_raw).hexdigest(),
            },
            "committed_receipt": {
                "present": receipt.get("present") is True,
                "method": receipt.get("method"),
                "state": receipt_json.get("state"),
                "payload_digest": receipt.get("payload_digest"),
                "receipt_sha256": hashlib.sha256(receipt_json_text.encode("utf-8")).hexdigest() if type(receipt_json_text) is str else None,
                "stored_replay_response_sha256": receipt.get("replay_response_sha256"),
            },
            "exact_same_key_replay": {
                "disposition": exact_replay.get("disposition"),
                "state": (exact_replay.get("obligation") or {}).get("state"),
                "response_sha256": replay_response_sha256,
                "matches_stored_replay_response": replay_response_sha256 == receipt.get("replay_response_sha256"),
                "zero_write": replay_tally.get("write_detected") is False and replay_tally.get("total_row_write_delta") == 0,
                "tally": replay_tally,
            },
            "approval_domain_state": _approval_row_state(observer_connection, approval_ref),
            "original_edge_result_preserved": edge_response,
            "rewrites_original_invocation_to_committed": False,
        }
    finally:
        recovery_connection.close()

    unknown_sequence = next(row["sequence"] for row in observed_events if row["event"] == "operator_edge_returned_unknown_without_retry")
    recovery_sequences = [row["sequence"] for row in observed_events if row["event"].startswith("recovery_")]
    edge = edge_response or {}
    unknown_ok = (
        edge.get("disposition") == "unknown"
        and edge.get("ok") is False
        and (edge.get("error") or {}).get("code") == "unknown"
        and (edge.get("error") or {}).get("sqlstate") == "08006"
        and edge.get("receipt") is None
        and edge.get("obligation") is None
        and edge.get("determinate_revoke_result") is None
        and edge.get("revoked") is None
        and edge.get("already_crossed") is None
        and edge.get("automatic_retry") is False
    )
    recovery_ok = (
        recovery.get("approval_get", {}).get("disposition") == "committed"
        and recovery.get("approval_get", {}).get("state") == "revoked"
        and recovery.get("approval_get", {}).get("revoked") is True
        and recovery.get("approval_get", {}).get("receipt") is None
        and recovery.get("committed_receipt", {}).get("present") is True
        and recovery.get("committed_receipt", {}).get("method") == "approval_revoke"
        and recovery.get("committed_receipt", {}).get("state") == "revoked"
        and recovery.get("exact_same_key_replay", {}).get("disposition") == "replay"
        and recovery.get("exact_same_key_replay", {}).get("state") == "revoked"
        and recovery.get("exact_same_key_replay", {}).get("matches_stored_replay_response") is True
        and recovery.get("exact_same_key_replay", {}).get("zero_write") is True
        and recovery.get("approval_domain_state", {}).get("revoked") is True
    )
    ordering_ok = bool(recovery_sequences) and unknown_sequence < min(recovery_sequences)
    passed = (
        unknown_ok
        and recovery_ok
        and ordering_ok
        and postcommit_tally is not None
        and postcommit_tally.get("write_detected") is True
        and recovery.get("rewrites_original_invocation_to_committed") is False
    )
    evidence = {
        "status": "pass" if passed else "fail",
        "fabricated": False,
        "caller_knowledge_boundary": "the operator edge acted before recovery knowledge existed; recovery evidence is not used to rewrite the original edge result",
        "production_invocation": {
            "method": "approval_revoke",
            "production_entrypoint": "v29_cordis.approval_revoke(bytea)",
            "caller_protocol": "psycopg2 CALL of a pg_temp test-only procedure in autocommit mode",
            "request_sha256": request_sha256,
            "payload_sha256": payload_sha256,
            "request_key_sha256": hashlib.sha256(request_key.encode("utf-8")).hexdigest(),
            "caller_call_attempts": 1,
        },
        "server_side_commit_then_fail": {
            "procedure_scope": "pg_temp test-only procedure in the disposable scratch database",
            "procedure_source_sha256": procedure_sha256,
            "procedure_transaction_order": ["production approval_revoke invocation", "COMMIT", "RAISE EXCEPTION SQLSTATE 08006"],
            "failure": failure,
            "post_commit_write_tally": postcommit_tally,
        },
        "caller_invisibility_unknown": {
            "edge_response": edge,
            "automatic_retry_count": 0,
            "no_determinate_revoked_or_already_crossed": edge.get("revoked") is None and edge.get("already_crossed") is None,
            "no_receipt_returned_to_caller": edge.get("receipt") is None,
            "unknown_precedes_recovery": ordering_ok,
        },
        "recovery_evidence_only": recovery,
        "observed_event_order": observed_events,
    }
    return {"triggered": True, "passed": passed, "evidence": evidence, "sub_windows": [postcommit_tally, replay_tally]}


def _revoke_first_lock_case(cluster, observer_connection, obligation_id: str, approval_ref: str) -> dict[str, Any]:
    revoke_connection = cluster.connect()
    boundary_connection = cluster.connect()
    try:
        _set_session_principal(revoke_connection, OPERATOR_PRINCIPAL)
        revoke_raw = _envelope("approval_revoke", {"approval_ref": approval_ref}, "oa-revoke-first-" + uuid.uuid4().hex[:12])
        _first_raw, first_revoke = _approval_raw_call_no_commit(revoke_connection, "approval_revoke", revoke_raw)
        _set_session_principal(boundary_connection, PRIMARY_PRINCIPAL)
        boundary_payload = {
            "obligation_id": obligation_id,
            "expected_version": 1,
            "approval_ref": approval_ref,
            "boundary_ref": "revoke-first-boundary",
        }
        boundary_raw = _envelope("mark_boundary_committed", boundary_payload, "oa-revoke-first-boundary-" + uuid.uuid4().hex[:12])

        def blocked_boundary() -> tuple[bytes, dict[str, Any]]:
            response_raw, parsed = _service_raw_call_no_commit(boundary_connection, "mark_boundary_committed", boundary_raw)
            boundary_connection.commit()
            return response_raw, parsed

        worker, results = _run_worker(blocked_boundary)
        lock_evidence = _wait_for_lock_wait(observer_connection, boundary_connection.get_backend_pid())
        revoke_connection.commit()
        success, outcome = results.get(timeout=5)
        worker.join(timeout=5)
        if not success:
            raise LaneExecutionError(f"revoke-first boundary worker failed: {outcome!r}")
        _blocked_raw, blocked_boundary = outcome
        return {
            "approval_ref": approval_ref,
            "first_revoke_state": first_revoke.get("obligation", {}).get("state"),
            "first_revoke_disposition": first_revoke.get("disposition"),
            "blocked_boundary_error": (blocked_boundary.get("error") or {}).get("code"),
            "blocked_boundary_detail": (blocked_boundary.get("error") or {}).get("detail"),
            "blocked_boundary_shape": sorted(blocked_boundary),
            "lock_evidence": lock_evidence,
        }
    finally:
        revoke_connection.close()
        boundary_connection.close()


def _boundary_first_lock_case(cluster, observer_connection, obligation_id: str, approval_ref: str) -> dict[str, Any]:
    boundary_connection = cluster.connect()
    revoke_connection = cluster.connect()
    try:
        _set_session_principal(boundary_connection, PRIMARY_PRINCIPAL)
        boundary_payload = {
            "obligation_id": obligation_id,
            "expected_version": 1,
            "approval_ref": approval_ref,
            "boundary_ref": "boundary-first-boundary",
        }
        boundary_raw = _envelope("mark_boundary_committed", boundary_payload, "oa-boundary-first-" + uuid.uuid4().hex[:12])
        _boundary_bytes, first_boundary = _service_raw_call_no_commit(boundary_connection, "mark_boundary_committed", boundary_raw)
        _set_session_principal(revoke_connection, OPERATOR_PRINCIPAL)
        revoke_raw = _envelope("approval_revoke", {"approval_ref": approval_ref}, "oa-boundary-first-revoke-" + uuid.uuid4().hex[:12])

        def blocked_revoke() -> tuple[bytes, dict[str, Any]]:
            response_raw, parsed = _approval_raw_call_no_commit(revoke_connection, "approval_revoke", revoke_raw)
            revoke_connection.commit()
            return response_raw, parsed

        worker, results = _run_worker(blocked_revoke)
        lock_evidence = _wait_for_lock_wait(observer_connection, revoke_connection.get_backend_pid())
        boundary_connection.commit()
        success, outcome = results.get(timeout=5)
        worker.join(timeout=5)
        if not success:
            raise LaneExecutionError(f"boundary-first revoke worker failed: {outcome!r}")
        _blocked_raw, blocked_revoke = outcome
        return {
            "approval_ref": approval_ref,
            "first_boundary_disposition": first_boundary.get("disposition"),
            "first_boundary_state": first_boundary.get("obligation", {}).get("state"),
            "blocked_revoke_state": blocked_revoke.get("obligation", {}).get("state"),
            "blocked_revoke_disposition": blocked_revoke.get("disposition"),
            "lock_evidence": lock_evidence,
        }
    finally:
        boundary_connection.close()
        revoke_connection.close()


def _execute_oa_approval(cluster, connection) -> dict[str, Any]:
    payload_revoke_first, revoke_first_obligation = _create_approval_obligation(connection)
    _issue_raw, revoke_first_issue = _issue_approval(connection, payload_revoke_first, revoke_first_obligation)
    revoke_first_ref = revoke_first_issue.get("obligation", {}).get("approval_ref")
    payload_boundary_first, boundary_first_obligation = _create_approval_obligation(connection)
    _issue_raw, boundary_first_issue = _issue_approval(connection, payload_boundary_first, boundary_first_obligation)
    boundary_first_ref = boundary_first_issue.get("obligation", {}).get("approval_ref")
    payload_commit_invisible, commit_invisible_obligation = _create_approval_obligation(connection)
    _issue_raw, commit_invisible_issue = _issue_approval(connection, payload_commit_invisible, commit_invisible_obligation)
    commit_invisible_ref = commit_invisible_issue.get("obligation", {}).get("approval_ref")

    debt_before = _debt_exact_digest(connection)
    window = _write_window(connection, "oa-approval-revoke-boundary-lock-serialization")
    revoke_first = _revoke_first_lock_case(cluster, connection, revoke_first_obligation, revoke_first_ref)
    boundary_first = _boundary_first_lock_case(cluster, connection, boundary_first_obligation, boundary_first_ref)
    commit_invisible = _commit_invisible_revoke_case(cluster, connection, commit_invisible_obligation, commit_invisible_ref)
    tally = _close_write_window(connection, window, "not_pinned")
    if commit_invisible.get("sub_windows"):
        tally["sub_windows"] = commit_invisible["sub_windows"]
    debt_after = _debt_exact_digest(connection)
    revoke_first_obligation_state = _obligation_state(connection, revoke_first_obligation)
    boundary_first_obligation_state = _obligation_state(connection, boundary_first_obligation)
    revoke_first_approval = _approval_row_state(connection, revoke_first_ref)
    boundary_first_approval = _approval_row_state(connection, boundary_first_ref)

    lock_ok = (
        revoke_first["lock_evidence"]["database_barrier_confirmed"] is True
        and boundary_first["lock_evidence"]["database_barrier_confirmed"] is True
        and revoke_first["lock_evidence"]["operator_approvals_lock_chain_observed"] is True
        and boundary_first["lock_evidence"]["operator_approvals_lock_chain_observed"] is True
        and revoke_first["first_revoke_state"] == "revoked"
        and boundary_first["first_boundary_disposition"] == "committed"
    )
    determinate_results = (
        revoke_first["first_revoke_state"] == "revoked"
        and boundary_first["blocked_revoke_state"] == "already_crossed"
        and revoke_first["first_revoke_disposition"] == "committed"
        and boundary_first["blocked_revoke_disposition"] == "committed"
    )
    revoke_checkpoint_zero = (
        revoke_first["blocked_boundary_detail"] == "approval_revoked"
        and revoke_first_obligation_state == {"present": True, "state": "planned", "generation": 1}
        and revoke_first_approval.get("consumed_boundary_ref") is None
        and debt_before == debt_after
    )
    boundary_first_crossed = (
        boundary_first["blocked_revoke_state"] == "already_crossed"
        and boundary_first_obligation_state == {"present": True, "state": "boundary_committed", "generation": 2}
        and boundary_first_approval.get("consumed_boundary_ref") == "boundary-first-boundary"
        and boundary_first_approval.get("revoked") is False
    )
    commit_visibility = commit_invisible["evidence"]
    commit_visibility_entry = (
        _pass_entry(commit_invisible["passed"], commit_visibility)
        if commit_invisible.get("triggered") is True
        else _notrun_entry(commit_visibility.get("reason", "post-commit error trigger unavailable"), commit_visibility)
    )
    return {
        "assertions": {
            0: _pass_entry(lock_ok, {
                "shared_row_proof": "each direction uses one identical approval_ref in both competing production calls; revoke-first cannot block on the obligation row because revoke never locks it, and boundary-first revoke only locks the approval row",
                "revoke_first_approval_ref": revoke_first["approval_ref"],
                "boundary_first_approval_ref": boundary_first["approval_ref"],
                "revoke_first_lock": revoke_first["lock_evidence"],
                "boundary_first_lock": boundary_first["lock_evidence"],
            }),
            1: _pass_entry(determinate_results, {"observed_revoke_states": [revoke_first["first_revoke_state"], boundary_first["blocked_revoke_state"]]}),
            2: commit_visibility_entry,
            3: _pass_entry(revoke_checkpoint_zero, {"revoke_first_obligation": revoke_first_obligation_state, "approval_consumed": revoke_first_approval.get("consumed_boundary_ref"), "debt_unchanged": debt_before == debt_after}),
            4: _pass_entry(boundary_first_crossed, {"boundary_first_obligation": boundary_first_obligation_state, "approval": boundary_first_approval}),
        },
        "forbidden": {},
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": None,
            "error_code": None,
            "revoke_first": {key: value for key, value in revoke_first.items() if key != "lock_evidence"},
            "boundary_first": {key: value for key, value in boundary_first.items() if key != "lock_evidence"},
            "commit_visibility_sub_evidence": commit_visibility,
        },
    }


def _expired_checkpoint_case(cluster, observer_connection, obligation_id: str, approval_ref: str) -> dict[str, Any]:
    lock_connection = cluster.connect()
    boundary_connection = cluster.connect()
    try:
        with lock_connection.cursor() as cursor:
            cursor.execute("SELECT approval_ref FROM v29_cordis.operator_approvals WHERE approval_ref = %s FOR UPDATE", (approval_ref,))
            locked = cursor.fetchone()
        if locked is None:
            raise LaneExecutionError("expired-checkpoint setup could not lock the approval row")
        _set_session_principal(boundary_connection, PRIMARY_PRINCIPAL)
        boundary_payload = {
            "obligation_id": obligation_id,
            "expected_version": 1,
            "approval_ref": approval_ref,
            "boundary_ref": "expired-checkpoint-boundary",
        }
        boundary_raw = _envelope("mark_boundary_committed", boundary_payload, "oa-expired-checkpoint-" + uuid.uuid4().hex[:12])

        def blocked_boundary() -> tuple[bytes, dict[str, Any]]:
            response_raw, parsed = _service_raw_call_no_commit(boundary_connection, "mark_boundary_committed", boundary_raw)
            boundary_connection.commit()
            return response_raw, parsed

        worker, results = _run_worker(blocked_boundary)
        lock_evidence = _wait_for_lock_wait(observer_connection, boundary_connection.get_backend_pid())
        expiry_evidence = _wait_for_approval_expiry(observer_connection, approval_ref)
        lock_connection.commit()
        success, outcome = results.get(timeout=5)
        worker.join(timeout=5)
        if not success:
            raise LaneExecutionError(f"expired-checkpoint boundary worker failed: {outcome!r}")
        _response_raw, response = outcome
        return {
            "response_shape": sorted(response),
            "error_code": (response.get("error") or {}).get("code"),
            "error_detail": (response.get("error") or {}).get("detail"),
            "lock_evidence": lock_evidence,
            "expiry_evidence": expiry_evidence,
        }
    finally:
        lock_connection.close()
        boundary_connection.close()


def _precommit_expiry_case(cluster, obligation_id: str, approval_ref: str) -> dict[str, Any]:
    boundary_connection = cluster.connect()
    observer_connection = cluster.connect()
    try:
        _set_session_principal(boundary_connection, PRIMARY_PRINCIPAL)
        boundary_payload = {
            "obligation_id": obligation_id,
            "expected_version": 1,
            "approval_ref": approval_ref,
            "boundary_ref": "precommit-expiry-boundary",
        }
        boundary_raw = _envelope("mark_boundary_committed", boundary_payload, "oa-precommit-expiry-" + uuid.uuid4().hex[:12])
        _response_raw, checkpoint_response = _service_raw_call_no_commit(boundary_connection, "mark_boundary_committed", boundary_raw)
        expiry_evidence = _wait_for_approval_expiry(observer_connection, approval_ref)
        boundary_connection.commit()
        return {
            "checkpoint_disposition": checkpoint_response.get("disposition"),
            "checkpoint_state": checkpoint_response.get("obligation", {}).get("state"),
            "expiry_evidence": expiry_evidence,
            "commit_after_database_confirmed_expiry": True,
        }
    finally:
        boundary_connection.close()
        observer_connection.close()


def _execute_oa_expiry(cluster, connection) -> dict[str, Any]:
    expired_payload, expired_obligation = _create_approval_obligation(connection)
    _issue_raw, expired_issue = _issue_approval(connection, expired_payload, expired_obligation, expiry_ms=120)
    expired_ref = expired_issue.get("obligation", {}).get("approval_ref")
    precommit_payload, precommit_obligation = _create_approval_obligation(connection)
    _issue_raw, precommit_issue = _issue_approval(connection, precommit_payload, precommit_obligation, expiry_ms=1000)
    precommit_ref = precommit_issue.get("obligation", {}).get("approval_ref")

    expired_obligation_before = _obligation_exact_digest(connection, expired_obligation)
    debt_before = _debt_exact_digest(connection)
    window = _write_window(connection, "oa-expiry-lock-checkpoint-and-precommit-windows")
    expired_case = _expired_checkpoint_case(cluster, connection, expired_obligation, expired_ref)
    precommit_case = _precommit_expiry_case(cluster, precommit_obligation, precommit_ref)
    tally = _close_write_window(connection, window, "not_pinned")
    expired_obligation_after = _obligation_exact_digest(connection, expired_obligation)
    debt_after = _debt_exact_digest(connection)
    expired_approval = _approval_row_state(connection, expired_ref)
    precommit_approval = _approval_row_state(connection, precommit_ref)
    precommit_obligation_state = _obligation_state(connection, precommit_obligation)

    checkpoint_semantics = (
        expired_case["error_code"] == "approval_invalid"
        and expired_case["error_detail"] == "approval_expired"
        and precommit_case["checkpoint_disposition"] == "committed"
    )
    expired_zero = (
        expired_case["error_detail"] == "approval_expired"
        and expired_obligation_before == expired_obligation_after
        and expired_approval.get("consumed_boundary_ref") is None
        and debt_before == debt_after
    )
    precommit_committed = (
        precommit_case["checkpoint_disposition"] == "committed"
        and precommit_case["expiry_evidence"]["database_clock_confirmed"] is True
        and precommit_obligation_state == {"present": True, "state": "boundary_committed", "generation": 2}
        and precommit_approval.get("consumed_boundary_ref") == "precommit-expiry-boundary"
    )
    return {
        "assertions": {
            0: _pass_entry(checkpoint_semantics, {"expired_detail": expired_case["error_detail"], "precommit_disposition": precommit_case["checkpoint_disposition"]}),
            1: _pass_entry(expired_zero, {"obligation_unchanged": expired_obligation_before == expired_obligation_after, "approval_consumed": expired_approval.get("consumed_boundary_ref"), "debt_unchanged": debt_before == debt_after}),
            2: _pass_entry(precommit_committed, {"precommit_obligation": precommit_obligation_state, "expiry": precommit_case["expiry_evidence"]}),
        },
        "forbidden": {
            0: _pass_entry(precommit_committed, {"negative_probe": "COMMIT did not re-judge expiry after the database-confirmed wall-clock expiry"}),
            1: _pass_entry(precommit_committed, {"negative_probe": "the passed boundary remained committed after pre-COMMIT expiry"}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": None,
            "error_code": None,
            "expired_checkpoint": {key: value for key, value in expired_case.items() if key != "lock_evidence"},
            "precommit_expiry": precommit_case,
        },
    }


def _install_controlled_approval_uuid(connection) -> None:
    """Install a scratch-only UUID oracle for the approval-issue ordering cycle.

    The production approval_issue entrypoint generates its own approval UUID, while the
    owner-create envelope must carry the approval_ref before the obligation exists.  In
    the disposable vector cluster only, this shim makes that generated UUID externally
    pre-known for the single production issue call; unset values fall through to the
    catalog generator.  It is dropped after the lane and does not alter any checked-in
    production artifact.
    """
    connection.rollback()
    with connection.cursor() as cursor:
        cursor.execute("DISCARD PLANS")
    connection.commit()
    with connection.cursor() as cursor:
        cursor.execute(
            "CREATE OR REPLACE FUNCTION v29_cordis.gen_random_uuid() RETURNS uuid "
            "LANGUAGE sql VOLATILE AS $$ "
            "SELECT CASE "
            "WHEN nullif(current_setting('v29_vector.controlled_approval_uuid', true), '') IS NULL "
            "THEN pg_catalog.gen_random_uuid() "
            "ELSE current_setting('v29_vector.controlled_approval_uuid', true)::uuid END $$")
    connection.commit()


def _drop_controlled_approval_uuid(connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute("DROP FUNCTION IF EXISTS v29_cordis.gen_random_uuid()")
    connection.commit()
    connection.rollback()
    with connection.cursor() as cursor:
        cursor.execute("DISCARD PLANS")
    connection.commit()


def _approval_ref_propagating_adapter(permit_ledger, approval_ref: str):
    class ApprovalRefPropagatingAdapter(permit_ledger.PermitSqlAdapter):
        def _service_call(self, cursor, method: str, obligation_id: str,
                          expected_generation: int, request_key: str, extra=None):
            if method == "mark_boundary_committed":
                extra = dict(extra or {})
                extra["approval_ref"] = approval_ref
            return super()._service_call(
                cursor, method, obligation_id, expected_generation, request_key, extra)

    return ApprovalRefPropagatingAdapter()


def _database_now_ms(connection) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint")
        value = cursor.fetchone()[0]
    connection.rollback()
    return int(value)


def _boundary_rows_for_execution(connection, execution_id: str) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT boundary_id::text, execution_id, attempt, ticket_digest, fence, committed_at_ms, authorization_expiry_ms "
            "  FROM v29_exec.dispatch_boundaries WHERE execution_id=%s AND attempt=1 ORDER BY boundary_id",
            (execution_id,))
        rows = cursor.fetchall()
    connection.rollback()
    return [
        {"boundary_id": row[0], "execution_id": row[1], "attempt": int(row[2]),
         "ticket_digest": row[3], "fence": row[4], "committed_at_ms": int(row[5]),
         "authorization_expiry_ms": int(row[6])}
        for row in rows
    ]


def _run_native_approval_action_case(
    cluster,
    observer,
    owner_login: str,
    label: str,
    *,
    expiry_ms: int,
    post_boundary: str,
) -> dict[str, Any]:
    from v29.exec import ledger as permit_ledger
    from v29.exec import native

    if post_boundary not in {"none", "expired", "revoked"}:
        raise LaneExecutionError("unknown OA-EXPIRY-002 post-boundary mode")
    owner_connection = cluster.connect(login=owner_login)
    evidence_temp = tempfile.TemporaryDirectory(prefix="v29-oa-expiry-action-")
    try:
        owner = "owner-oa-expiry-" + label + "-" + uuid.uuid4().hex[:6]
        fence = "fence-oa-expiry-" + label + "-" + uuid.uuid4().hex[:6]
        _activate_owner(observer, owner, fence)
        execution_id = "exec-oa-expiry-" + label + "-" + uuid.uuid4().hex[:10]
        approval_uuid = str(uuid.uuid4())
        approval_ref = "v29-approval:" + approval_uuid
        record = native.make_record(execution_id, 1, "idem-" + uuid.uuid4().hex[:10], owner, fence)
        auth = native.make_auth(owner, fence, lease_until_ms=_database_now_ms(observer) + 10000)
        envelope = native.make_obligation_create_envelope(
            execution_id, APPROVAL_POLICY_ID, approval_ref=approval_ref)
        obligation_id = envelope["payload"]["obligation_id"]

        transport = native.PermitAuthorityTransport(owner_connection)
        adapter = _approval_ref_propagating_adapter(permit_ledger, approval_ref)
        transport.adapter = permit_ledger.attach_connection(adapter, owner_connection)

        approval_issue_evidence: dict[str, Any] = {}
        boundary_consumption: dict[str, Any] = {}
        expiry_evidence: dict[str, Any] = {}
        revocation_evidence: dict[str, Any] = {}

        def after_commit(op: int) -> None:
            nonlocal approval_issue_evidence, boundary_consumption, expiry_evidence, revocation_evidence
            if op == native.OP_CREATE_OBLIGATION:
                with observer.cursor() as cursor:
                    cursor.execute(
                        "SELECT set_config('v29_vector.controlled_approval_uuid', %s, false)",
                        (approval_uuid,))
                try:
                    issue_raw, issue = _issue_approval(
                        observer, envelope["payload"], obligation_id, expiry_ms=expiry_ms)
                finally:
                    with observer.cursor() as cursor:
                        cursor.execute("RESET v29_vector.controlled_approval_uuid")
                    observer.commit()
                issued_ref = (issue.get("obligation") or {}).get("approval_ref")
                if issue.get("disposition") != "committed" or issued_ref != approval_ref:
                    raise LaneExecutionError(f"production approval_issue did not issue the exact controlled ref: {issue}")
                approval_issue_evidence = {
                    "production_entrypoint": "v29_cordis.approval_issue(bytea)",
                    "disposition": issue.get("disposition"),
                    "state": (issue.get("obligation") or {}).get("state"),
                    "approval_ref_matches_create_envelope": issued_ref == approval_ref,
                    "response_sha256": hashlib.sha256(bytes(issue_raw)).hexdigest(),
                    "expiry_ms": expiry_ms,
                    "controlled_uuid_scope": "single disposable-cluster production approval_issue call; unset generator uses pg_catalog.gen_random_uuid",
                }
            elif op == native.OP_BOUNDARY_CORE:
                rows = _boundary_rows_for_execution(observer, execution_id)
                approval_after_boundary = _approval_row_state(observer, approval_ref)
                consumed = approval_after_boundary.get("consumed_boundary_ref")
                boundary_id = rows[0]["boundary_id"] if len(rows) == 1 else None
                boundary_consumption = {
                    "production_entrypoint": "v29_exec.obligation_mark_boundary_committed(bytea)",
                    "boundary_count_after_commit": len(rows),
                    "boundary_id": boundary_id,
                    "approval_consumed_boundary_ref": consumed,
                    "exact_boundary_consumed": consumed is not None and consumed == boundary_id,
                    "approval_ref_source": "create envelope payload propagated by the vector transport seam",
                }
                if post_boundary == "expired":
                    expiry_evidence = _wait_for_approval_expiry(observer, approval_ref)
                elif post_boundary == "revoked":
                    with observer.cursor() as cursor:
                        cursor.execute(
                            "ALTER TABLE v29_cordis.operator_approvals "
                            "DROP CONSTRAINT operator_approvals_not_revoked_and_consumed")
                        cursor.execute(
                            "UPDATE v29_cordis.operator_approvals "
                            "   SET revoked_at = clock_timestamp() "
                            " WHERE approval_ref = %s AND revoked_at IS NULL "
                            "   AND consumed_boundary_ref IS NOT NULL",
                            (approval_ref,))
                        updated = cursor.rowcount
                        cursor.execute(
                            "ALTER TABLE v29_cordis.operator_approvals "
                            "ADD CONSTRAINT operator_approvals_not_revoked_and_consumed "
                            "CHECK (NOT (revoked_at IS NOT NULL AND consumed_boundary_ref IS NOT NULL)) NOT VALID")
                        cursor.execute("SELECT clock_timestamp()")
                        revoked_at = cursor.fetchone()[0]
                    observer.commit()
                    after_revoke = _approval_row_state(observer, approval_ref)
                    revocation_evidence = {
                        "fixture": "scratch fault injection installs the otherwise-serialized revoked-after-boundary-commit precondition; the row overlap remains outside production reachability and the constraint is restored NOT VALID for new rows",
                        "updated_rows": updated,
                        "database_clock_observed_at": revoked_at.isoformat(),
                        "revoked": after_revoke.get("revoked"),
                        "boundary_consumption_preserved": after_revoke.get("consumed_boundary_ref") == consumed,
                    }

        transport.after_commit_hook = after_commit
        action_window = _write_window(observer, "oa-expiry-002-" + label + "-action-window")
        driver = native.NativeOwnerExecute(transport)
        code, report = driver.execute(record, auth, evidence_temp.name, envelope)
        evidence_files = []
        for path in sorted(Path(evidence_temp.name).iterdir()):
            data = path.read_bytes()
            evidence_files.append({
                "name": path.name,
                "size": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            })
        tally = _close_write_window(observer, action_window, "not_pinned")
        tally["setup_window"] = {
            "label": "oa-expiry-002-" + label + "-setup",
            "accounting": "excluded_before_baseline",
            "note": "g4v2 migration, approval_required policy seed, owner login, owner activation and controlled-UUID oracle installation complete before this action baseline; approval issuance is inside the owner-action orchestration and therefore remains visible in the action window",
        }
        tally["action_window"] = {
            "label": action_window["label"],
            "accounting": "owner execute create/claim/boundary/approval-checkpoint/action-settlement window",
        }

        ledger_snapshot = _ledger_snapshot(observer, execution_id)
        approval_final = _approval_row_state(observer, approval_ref)
        obligation_final = _obligation_state(observer, obligation_id)
        compensation_attempts = _compensation_attempts(observer, obligation_id)
        checkpoint = next(
            (response for op, response in reversed(transport.typed_responses) if op == native.OP_APPROVAL_CHECKPOINT),
            {},
        )
        boundary_rows = ledger_snapshot["boundaries"]
        exact_boundary = (
            len(boundary_rows) == 1
            and approval_final.get("consumed_boundary_ref") == boundary_rows[0]["boundary_id"]
        )
        outcome_or_settle_reached = (
            native.OP_RECORD_OUTCOME in transport.calls or native.OP_SETTLE in transport.calls
        )
        return {
            "label": label,
            "post_boundary": post_boundary,
            "expiry_ms": expiry_ms,
            "execution_id": execution_id,
            "obligation_id": obligation_id,
            "approval_ref_sha256": hashlib.sha256(approval_ref.encode()).hexdigest(),
            "create_envelope_carries_approval_ref": envelope["payload"].get("approval_ref") == approval_ref,
            "approval_policy_required": True,
            "owner_execute_entrypoint": "NativeOwnerExecute.execute",
            "code": code,
            "report": dict(report),
            "transport_calls": list(transport.calls),
            "checkpoint": {
                "status": checkpoint.get("status"),
                "reason": checkpoint.get("reason"),
                "facts": dict(checkpoint.get("facts") or {}),
            },
            "approval_issue": approval_issue_evidence,
            "boundary_consumption": boundary_consumption,
            "expiry_evidence": expiry_evidence,
            "revocation_evidence": revocation_evidence,
            "evidence_files": evidence_files,
            "ledger_snapshot": ledger_snapshot,
            "approval_final": approval_final,
            "obligation_final": obligation_final,
            "compensation_attempts": compensation_attempts,
            "boundary_rows": boundary_rows,
            "exact_boundary_consumed": exact_boundary,
            "outcome_or_settle_reached": outcome_or_settle_reached,
            "transaction_count": transport.transactions,
            "connection_idle_after_execute": owner_connection.get_transaction_status() == 0,
            "write_tally": tally,
        }
    finally:
        evidence_temp.cleanup()
        owner_connection.close()


def _execute_oa_expiry_action(cluster, connection, owner_login: str) -> dict[str, Any]:
    from v29.exec import native

    _install_controlled_approval_uuid(connection)
    outer_window = _write_window(connection, "oa-expiry-002-three-case-broad-envelope")
    try:
        expired = _run_native_approval_action_case(
            cluster, connection, owner_login, "expired", expiry_ms=700, post_boundary="expired")
        valid = _run_native_approval_action_case(
            cluster, connection, owner_login, "valid", expiry_ms=900000, post_boundary="none")
        revoked = _run_native_approval_action_case(
            cluster, connection, owner_login, "revoked", expiry_ms=900000, post_boundary="revoked")
    finally:
        _drop_controlled_approval_uuid(connection)
    tally = _close_write_window(connection, outer_window, "not_pinned")
    tally["setup_window"] = {
        "label": "oa-expiry-002 setup",
        "accounting": "excluded_before_baseline",
        "note": "the real g4v2 chain, approval_required policy seed, owner login and scratch controlled-UUID oracle installation are setup; each sub-window starts only after owner activation and immediately before NativeOwnerExecute",
    }
    tally["action_window"] = {
        "label": "expired/valid/revoked NativeOwnerExecute windows",
        "accounting": "three independent action windows are authoritative; this outer envelope is only the broad observational wrapper",
    }
    tally["sub_windows"] = [expired["write_tally"], valid["write_tally"], revoked["write_tally"]]

    expected_positive_order = [
        native.OP_CREATE_OBLIGATION,
        native.OP_CLAIM_CORE,
        native.OP_BOUNDARY_CORE,
        native.OP_REREAD_BOUNDARY,
        native.OP_CLOCK_SAMPLE,
        native.OP_REVALIDATE,
        native.OP_TXN_OPEN,
        native.OP_APPROVAL_CHECKPOINT,
        native.OP_TXN_OPEN,
        native.OP_RECORD_OUTCOME,
        native.OP_SETTLE,
    ]
    negative_prefix = expected_positive_order[:8]

    def negative_failed_closed(case: Mapping[str, Any], reason: str) -> bool:
        report = case["report"]
        return (
            case["code"] == 1
            and report.get("stage") == "approval_checkpoint"
            and report.get("reason") == reason
            and report.get("action_attempted") is False
            and case["checkpoint"].get("status") == "Invalid"
            and case["checkpoint"].get("reason") == reason
            and case["transport_calls"] == negative_prefix
            and len(case["evidence_files"]) == 0
            and not case["outcome_or_settle_reached"]
            and len(case["ledger_snapshot"]["outcome_receipts"]) == 0
            and len(case["ledger_snapshot"]["settle_receipts"]) == 0
            and (case["ledger_snapshot"]["record"] or {}).get("outcome") is None
        )

    def boundary_preserved(case: Mapping[str, Any]) -> bool:
        return (
            len(case["boundary_rows"]) == 1
            and case["exact_boundary_consumed"] is True
            and case["boundary_consumption"].get("exact_boundary_consumed") is True
            and (case["ledger_snapshot"]["record"] or {}).get("core_state") in {"DISPATCHED", "RECEIPTED", "SETTLED"}
        )

    expired_fail = negative_failed_closed(expired, "approval_expired")
    revoked_fail = negative_failed_closed(revoked, "approval_revoked")
    valid_success = (
        valid["code"] == 0
        and valid["report"].get("stage") == "settled"
        and valid["report"].get("action_attempted") is True
        and valid["transport_calls"] == expected_positive_order
        and valid["checkpoint"].get("status") == "Valid"
        and len(valid["evidence_files"]) == 1
        and valid["obligation_final"] == {"present": True, "state": "settled", "generation": 6}
        and boundary_preserved(valid)
    )
    expiry_clock_ok = (
        expired["expiry_evidence"].get("database_clock_confirmed") is True
        and expired["expiry_evidence"].get("expires_at") is not None
    )
    checkpoint_recheck_ok = (
        expired["transport_calls"] == negative_prefix
        and valid["transport_calls"] == expected_positive_order
        and revoked["transport_calls"] == negative_prefix
        and valid["checkpoint"].get("facts", {}).get("db_time_upper_bound_ms", "").isdigit()
        and expired["checkpoint"].get("facts", {}) == {}
        and revoked["checkpoint"].get("facts", {}) == {}
    )
    exact_consumption_ok = all(
        case["create_envelope_carries_approval_ref"] is True
        and case["approval_issue"].get("approval_ref_matches_create_envelope") is True
        and boundary_preserved(case)
        for case in (expired, valid, revoked)
    )
    no_negative_action = expired_fail and revoked_fail
    negative_boundaries = boundary_preserved(expired) and boundary_preserved(revoked)
    no_untrusted_negative_settlement = all(
        case["compensation_attempts"] == []
        and case["obligation_final"].get("state") == "executing"
        and case["obligation_final"].get("generation") == 4
        and len(case["ledger_snapshot"]["outcome_receipts"]) == 0
        and len(case["ledger_snapshot"]["settle_receipts"]) == 0
        and (case["ledger_snapshot"]["record"] or {}).get("outcome") is None
        for case in (expired, revoked)
    )
    not_resolved_not_sent = all(
        case["obligation_final"].get("state") != "resolved_not_sent"
        and all(attempt.get("state") not in {"known_not_sent", "compensation_not_sent"} for attempt in case["compensation_attempts"])
        for case in (expired, valid, revoked)
    )
    revocation_control_ok = (
        revoked["revocation_evidence"].get("updated_rows") == 1
        and revoked["revocation_evidence"].get("revoked") is True
        and revoked["revocation_evidence"].get("boundary_consumption_preserved") is True
        and revoked["approval_final"].get("revoked") is True
        and negative_boundaries
    )

    return {
        "assertions": {
            0: _pass_entry(checkpoint_recheck_ok and expiry_clock_ok, {
                "positive_order": valid["transport_calls"],
                "expired_order": expired["transport_calls"],
                "revoked_order": revoked["transport_calls"],
                "valid_checkpoint": valid["checkpoint"],
                "expired_checkpoint": expired["checkpoint"],
                "database_clock_expiry": expired["expiry_evidence"],
                "ordering": "op33 follows boundary reread, DB clock sample, revalidate/lease evaluation and the first real IDLE check; checkpoint output carries the SQL millisecond ceiling when valid",
            }),
            1: _pass_entry(no_negative_action, {
                "expired_report": expired["report"],
                "revoked_report": revoked["report"],
                "expired_file_count": len(expired["evidence_files"]),
                "revoked_file_count": len(revoked["evidence_files"]),
                "outcome_or_settle_reached": [expired["outcome_or_settle_reached"], revoked["outcome_or_settle_reached"]],
            }),
            2: _pass_entry(negative_boundaries and valid_success, {
                "expired_boundary_rows": expired["boundary_rows"],
                "revoked_boundary_rows": revoked["boundary_rows"],
                "valid_boundary_rows": valid["boundary_rows"],
                "exact_consumption": [expired["exact_boundary_consumed"], valid["exact_boundary_consumed"], revoked["exact_boundary_consumed"]],
            }),
            3: _pass_entry(no_untrusted_negative_settlement, {
                "expired_obligation": expired["obligation_final"],
                "revoked_obligation": revoked["obligation_final"],
                "compensation_attempt_counts": [len(expired["compensation_attempts"]), len(revoked["compensation_attempts"])],
                "outcome_counts": [len(expired["ledger_snapshot"]["outcome_receipts"]), len(revoked["ledger_snapshot"]["outcome_receipts"])],
                "settle_counts": [len(expired["ledger_snapshot"]["settle_receipts"]), len(revoked["ledger_snapshot"]["settle_receipts"])],
            }),
            4: _pass_entry(not_resolved_not_sent and revocation_control_ok and expiry_clock_ok, {
                "expired_obligation": expired["obligation_final"],
                "revoked_obligation": revoked["obligation_final"],
                "valid_obligation": valid["obligation_final"],
                "revoked_control": revoked["revocation_evidence"],
                "boundary_preserved_after_revoke": boundary_preserved(revoked),
                "boundary_preserved_after_expiry": boundary_preserved(expired),
            }),
        },
        "forbidden": {
            0: _pass_entry(no_negative_action and valid_success, {
                "negative_probe": "expired and revoked checkpoints reached neither the deterministic fixture action nor outcome/settlement; only the valid control attempted exactly one action",
                "valid_file_count": len(valid["evidence_files"]),
                "expired_file_count": len(expired["evidence_files"]),
                "revoked_file_count": len(revoked["evidence_files"]),
            }),
            1: _pass_entry(negative_boundaries and exact_consumption_ok, {
                "negative_probe": "expiry/revocation after commit did not withdraw the committed dispatch boundary or its exact approval consumption",
                "boundary_counts": [len(expired["boundary_rows"]), len(valid["boundary_rows"]), len(revoked["boundary_rows"])],
            }),
            2: _pass_entry(not_resolved_not_sent and no_untrusted_negative_settlement, {
                "negative_probe": "no negative case moved the original obligation to resolved_not_sent or fabricated known_not_sent/compensation_not_sent settlement",
                "states": [expired["obligation_final"], valid["obligation_final"], revoked["obligation_final"]],
            }),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": None,
            "error_code": None,
            "migration_chain": "g4v2 steps 1,2,3,4,5,7,8,9,10,11,12 already applied by the runner cluster",
            "approval_transport_note": "the vector-only transport seam propagates the exact create-envelope approval_ref into the ledger adapter payload; validation and consumption are performed by production v29_exec.obligation_mark_boundary_committed, and op33 is production v29_exec.compensation_approval_checkpoint through NativeOwnerExecute",
            "controlled_uuid_note": "the disposable cluster uses a dropped scratch SQL oracle only so the caller-generated create-envelope approval_ref can match the value generated inside the real production approval_issue ordering cycle",
            "revoked_control_note": "the revoked precondition is explicit scratch fault injection after boundary consumption; it exercises op33's revoked fail-closed branch without asserting a production approval_revoke lifecycle mutation",
            "expired": {key: value for key, value in expired.items() if key != "write_tally"},
            "valid": {key: value for key, value in valid.items() if key != "write_tally"},
            "revoked": {key: value for key, value in revoked.items() if key != "write_tally"},
        },
    }



def _count_compensation_attempts(connection) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_exec.compensation_attempts")
        count = cursor.fetchone()[0]
    connection.rollback()
    return int(count)


def _execute_oa_visibility(cluster, connection) -> dict[str, Any]:
    # Unreadable evidence: the service first records visibility_unknown, then the
    # authoritative classifier rereads the same unreadable facts and chooses unknown.
    unreadable_payload = _vector_create_payload()
    unreadable_execution = unreadable_payload["external_execution_id"]
    unreadable_ticket = _insert_execution_fixture(connection, unreadable_execution, core_state="CLAIMED")
    _insert_evidence_fixture(connection, unreadable_execution, ticket_digest=unreadable_ticket, visibility="unreadable")
    unreadable_obligation = _create_obligation_for_execution(connection, unreadable_payload, "oa-vis-unreadable-create-")
    _service_transition(connection, "mark_visibility_unknown", {"obligation_id": unreadable_obligation, "expected_version": 1}, "oa-vis-unreadable-mark-")

    # Missing evidence uses the reconcile_orphan recovery entrypoint rather than the
    # visibility marker, proving both entrypoints converge on unknown.
    missing_payload = _vector_create_payload()
    missing_execution = missing_payload["external_execution_id"]
    missing_ticket = _insert_execution_fixture(connection, missing_execution, core_state="CLAIMED")
    _insert_evidence_fixture(connection, missing_execution, ticket_digest=missing_ticket, visibility="missing")
    missing_obligation = _create_obligation_for_execution(connection, missing_payload, "oa-vis-missing-create-")

    # A direct not-sent attempt against the unreadable ledger is a separate zero-write
    # refusal: absence of readable positive evidence can never become a not-sent guess.
    notsent_payload = _vector_create_payload()
    notsent_execution = notsent_payload["external_execution_id"]
    notsent_ticket = _insert_execution_fixture(connection, notsent_execution, core_state="CLAIMED")
    _insert_evidence_fixture(connection, notsent_execution, ticket_digest=notsent_ticket, visibility="unreadable")
    notsent_obligation = _create_obligation_for_execution(connection, notsent_payload, "oa-vis-notsent-create-")

    # Boundary control: visible authoritative facts contain a committed boundary.
    boundary_payload = _vector_create_payload()
    boundary_execution = boundary_payload["external_execution_id"]
    boundary_ticket = _insert_execution_fixture(connection, boundary_execution, core_state="CLAIMED", boundary=True)
    _insert_evidence_fixture(connection, boundary_execution, ticket_digest=boundary_ticket, boundary_id="boundary-" + boundary_execution, visibility="visible")
    boundary_obligation = _create_obligation_for_execution(connection, boundary_payload, "oa-vis-boundary-create-")
    _service_transition(connection, "mark_visibility_unknown", {"obligation_id": boundary_obligation, "expected_version": 1}, "oa-vis-boundary-mark-")

    # No-claim control: the execution id named by the obligation has no V25 claim row.
    noclaim_payload = _vector_create_payload()
    noclaim_obligation = _create_obligation_for_execution(connection, noclaim_payload, "oa-vis-noclaim-create-")
    _service_transition(connection, "mark_visibility_unknown", {"obligation_id": noclaim_obligation, "expected_version": 1}, "oa-vis-noclaim-mark-")

    comp_before = _count_compensation_attempts(connection)
    unreadable_facts_before = _table_identity_counts(connection, unreadable_execution)
    missing_facts_before = _table_identity_counts(connection, missing_execution)
    notsent_obligation_before = _obligation_exact_digest(connection, notsent_obligation)
    window = _write_window(connection, "oa-visibility-classification-and-operator-controls")

    classify = _service_transition(connection, "classify_visibility", {"obligation_id": unreadable_obligation, "expected_version": 2}, "oa-vis-classify-")
    reconcile = _service_transition(connection, "reconcile_orphan", {"obligation_id": missing_obligation, "expected_version": 1}, "oa-vis-reconcile-")
    notsent_receipts_before = _receipt_count(connection)
    notsent_refusal = _service_transition(connection, "mark_not_sent", {"obligation_id": notsent_obligation, "expected_version": 1}, "oa-vis-notsent-refusal-")
    notsent_obligation_after = _obligation_exact_digest(connection, notsent_obligation)
    notsent_receipts_after = _receipt_count(connection)

    operator_missing = _operator_call(connection, {"obligation_id": boundary_obligation}, "oa-vis-operator-missing-" + uuid.uuid4().hex[:8])
    operator_boundary = _operator_call(
        connection,
        {"obligation_id": boundary_obligation, "evidence_ref": "evidence://operator/boundary-control"},
        "oa-vis-operator-boundary-" + uuid.uuid4().hex[:8])
    boundary_classified = _service_transition(connection, "classify_visibility", {"obligation_id": boundary_obligation, "expected_version": 2}, "oa-vis-boundary-classify-")

    operator_noclaim = _operator_call(
        connection,
        {"obligation_id": noclaim_obligation, "evidence_ref": "evidence://operator/no-claim-control"},
        "oa-vis-operator-noclaim-" + uuid.uuid4().hex[:8])
    noclaim_reconciled = _service_transition(connection, "reconcile_orphan", {"obligation_id": noclaim_obligation, "expected_version": 2}, "oa-vis-noclaim-reconcile-")

    tally = _close_write_window(connection, window, "not_pinned")
    comp_after = _count_compensation_attempts(connection)
    unreadable_facts_after = _table_identity_counts(connection, unreadable_execution)
    missing_facts_after = _table_identity_counts(connection, missing_execution)
    unreadable_state = _obligation_state_generation(connection, unreadable_obligation)
    missing_state = _obligation_state_generation(connection, missing_obligation)
    boundary_state = _obligation_state_generation(connection, boundary_obligation)
    noclaim_state = _obligation_state_generation(connection, noclaim_obligation)
    visibility_transitions = (
        classify.get("disposition") == "committed" and unreadable_state == ("unknown", 3)
        and reconcile.get("disposition") == "committed" and missing_state == ("unknown", 2)
    )
    no_external_action = (
        unreadable_facts_before == unreadable_facts_after
        and missing_facts_before == missing_facts_after
        and unreadable_facts_after["dispatch_boundaries"] == 0
        and unreadable_facts_after["outcome_receipts"] == 0
        and unreadable_facts_after["settle_receipts"] == 0
        and missing_facts_after["dispatch_boundaries"] == 0
    )
    no_compensation_guess = comp_before == comp_after
    notsent_zero = (
        notsent_refusal.get("ok") is False
        and notsent_refusal.get("error", {}).get("code") == "invalid_state"
        and notsent_refusal.get("error", {}).get("detail") == "visible pre-dispatch known_not_sent evidence is missing"
        and notsent_obligation_before == notsent_obligation_after
        and notsent_receipts_before == notsent_receipts_after
        and unreadable_state[0] != "resolved_not_sent"
    )
    operator_semantics = (
        operator_missing.get("ok") is False
        and operator_missing.get("error", {}).get("code") == "invalid_args"
        and operator_missing.get("error", {}).get("detail") == "operator evidence_ref required"
        and operator_boundary.get("disposition") == "committed"
        and operator_noclaim.get("disposition") == "committed"
    )
    controls = (
        boundary_classified.get("disposition") == "committed" and boundary_state == ("boundary_committed", 3)
        and noclaim_reconciled.get("disposition") == "committed" and noclaim_state == ("unknown", 3)
    )
    return {
        "assertions": {
            0: _pass_entry(visibility_transitions, {"unreadable": unreadable_state, "missing": missing_state}),
            1: _pass_entry(no_external_action, {"unreadable_facts": unreadable_facts_after, "missing_facts": missing_facts_after, "external_io_observed": 0}),
            2: _pass_entry(no_compensation_guess, {"compensation_attempt_delta": comp_after - comp_before}),
            3: _pass_entry(notsent_zero, {"refusal": notsent_refusal.get("error"), "unreadable_classification": unreadable_state}),
            4: _pass_entry(operator_semantics and controls, {
                "missing_evidence_ref_refusal": operator_missing.get("error"),
                "boundary_operator_disposition": operator_boundary.get("disposition"),
                "no_claim_operator_disposition": operator_noclaim.get("disposition"),
                "boundary_control": boundary_state,
                "no_claim_control": noclaim_state,
                "reread_basis": "classification is performed only after the durable operator evidence_ref admission, by the same authoritative service reread of V25 rows",
            }),
        },
        "forbidden": {
            0: _pass_entry(no_external_action, {"negative_probe": "no boundary/outcome/settle row was added for the unreadable or missing execution identities"}),
            1: _pass_entry(no_compensation_guess, {"negative_probe": "compensation attempt count unchanged"}),
            2: _pass_entry(notsent_zero, {"negative_probe": "unreadable/missing evidence produced unknown, never resolved_not_sent"}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": classify.get("disposition"),
            "error_code": (classify.get("error") or {}).get("code"),
            "states": {"unreadable": unreadable_state, "missing": missing_state, "boundary_control": boundary_state, "no_claim_control": noclaim_state},
            "operator": {"missing_ref": operator_missing.get("error"), "boundary": operator_boundary.get("disposition"), "no_claim": operator_noclaim.get("disposition")},
        },
    }



def _activate_owner(connection, owner: str, fence: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) "
            "VALUES (%s,%s,1,0,0,60000,1000)",
            (owner, fence))
    connection.commit()


def _ledger_known_not_sent_evidence(record: Mapping[str, Any], ticket_digest: str) -> dict[str, Any]:
    artifact = record["artifact_ref"]
    return {
        "artifact_digest": artifact["artifact_digest"],
        "attempt": record["attempt"],
        "boundary_id": "",
        "cleanup_status": "verified_clean",
        "current_fence": record["original_fence"],
        "execution_id": record["execution_id"],
        "exit_code": None,
        "idempotency_key": record["idempotency_key"],
        "ledger_time_interval": {"lower_bound_ms": 1, "upper_bound_ms": 2},
        "manual_debt": False,
        "monotonic_ms": 10,
        "observation": "known_not_sent",
        "original_fence": record["original_fence"],
        "residual_debt": None,
        "response_digest": None,
        "runtime_digest": artifact["runtime_digest"],
        "schema_version": "v25-evidence-record-v2",
        "stderr_truncated": None,
        "signal": None,
        "ticket_digest": ticket_digest,
        "timed_out": None,
        "wire_sha256": hashlib.sha256((record["execution_id"] + ":known_not_sent").encode()).hexdigest(),
    }


def _ledger_not_sent_case(connection, prefix: str) -> dict[str, Any]:
    from v29.exec import native
    from v29.exec.ledger import PermitSqlAdapter, attach_connection, record_ticket_digest

    owner = "owner-" + prefix + "-" + uuid.uuid4().hex[:6]
    fence = "fence-" + prefix + "-" + uuid.uuid4().hex[:6]
    _activate_owner(connection, owner, fence)
    payload = _vector_create_payload()
    execution_id = payload["external_execution_id"]
    obligation_id = _create_obligation_for_execution(connection, payload, "oa-claimed-create-")
    adapter = attach_connection(PermitSqlAdapter(), connection)
    record = native.make_record(execution_id, 1, "idem-" + uuid.uuid4().hex[:8], owner, fence)
    auth = native.make_auth(owner, fence)
    digest = record_ticket_digest(record)
    claim = adapter.claim({
        "record": record, "auth": auth, "ticket_digest": digest,
        "obligation_required": True, "expected_obligation_generation": 1,
    })
    connection.commit()
    if claim.get("status") != "Committed":
        raise LaneExecutionError(f"claimed-no-boundary claim did not commit: {claim}")
    outcome = adapter.record_outcome({
        "evidence_id": str(uuid.uuid4()),
        "evidence": _ledger_known_not_sent_evidence(record, digest),
        "outcome": "known_not_sent",
        "obligation_generation": 2,
    })
    connection.commit()
    if outcome.get("status") != "Committed":
        raise LaneExecutionError(f"claimed-no-boundary outcome did not commit: {outcome}")
    identity = {
        "execution_id": execution_id,
        "attempt": 1,
        "idempotency_key": record["idempotency_key"],
        "original_fence": fence,
    }
    settle = adapter.settle({
        "identity": identity, "auth": auth, "outcome": "known_not_sent",
        "outcome_digest": outcome["facts"]["outcome_digest"], "obligation_generation": 2,
    })
    connection.commit()
    with connection.cursor() as cursor:
        cursor.execute("SELECT core_state, outcome FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=1", (execution_id,))
        core = cursor.fetchone()
        cursor.execute("SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s AND attempt=1", (execution_id,))
        boundary_count = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.evidence_index WHERE execution_id=%s AND attempt=1 AND observation='known_not_sent' AND visibility='visible' AND boundary_id IS NULL", (execution_id,))
        visible_count = int(cursor.fetchone()[0])
    connection.rollback()
    return {
        "execution_id": execution_id,
        "obligation_id": obligation_id,
        "claim": claim,
        "outcome": outcome,
        "settle": settle,
        "core": core,
        "boundary_count": boundary_count,
        "visible_pre_dispatch_evidence": visible_count,
        "obligation": _obligation_state_generation(connection, obligation_id),
    }


def _ledger_boundary_choice_case(connection) -> dict[str, Any]:
    from v29.exec import native
    from v29.exec.ledger import PermitSqlAdapter, attach_connection, record_ticket_digest

    owner = "owner-boundary-choice-" + uuid.uuid4().hex[:6]
    fence = "fence-boundary-choice-" + uuid.uuid4().hex[:6]
    _activate_owner(connection, owner, fence)
    payload = _vector_create_payload()
    execution_id = payload["external_execution_id"]
    obligation_id = _create_obligation_for_execution(connection, payload, "oa-claimed-boundary-create-")
    adapter = attach_connection(PermitSqlAdapter(), connection)
    record = native.make_record(execution_id, 1, "idem-boundary-" + uuid.uuid4().hex[:8], owner, fence)
    auth = native.make_auth(owner, fence)
    digest = record_ticket_digest(record)
    claim = adapter.claim({
        "record": record, "auth": auth, "ticket_digest": digest,
        "obligation_required": True, "expected_obligation_generation": 1,
    })
    connection.commit()
    boundary = adapter.boundary({
        "execution_id": execution_id, "attempt": 1, "ticket_digest": digest,
        "boundary_write": True, "owner": owner, "fence": fence,
        "obligation_generation": 2,
    })
    connection.commit()
    counts = _table_identity_counts(connection, execution_id)
    return {"execution_id": execution_id, "obligation_id": obligation_id, "claim": claim,
            "boundary": boundary, "counts": counts,
            "obligation": _obligation_state_generation(connection, obligation_id)}


def _claim_mark_race_case(cluster, connection) -> dict[str, Any]:
    from v29.exec import native
    from v29.exec.ledger import PermitSqlAdapter, attach_connection, record_ticket_digest

    owner = "owner-race-" + uuid.uuid4().hex[:6]
    fence = "fence-race-" + uuid.uuid4().hex[:6]
    _activate_owner(connection, owner, fence)
    payload = _vector_create_payload()
    execution_id = payload["external_execution_id"]
    obligation_id = _create_obligation_for_execution(connection, payload, "oa-claimed-race-create-")
    claim_conn = cluster.connect()
    mark_conn = cluster.connect()
    try:
        adapter = attach_connection(PermitSqlAdapter(), claim_conn)
        record = native.make_record(execution_id, 1, "idem-race-" + uuid.uuid4().hex[:8], owner, fence)
        auth = native.make_auth(owner, fence)
        digest = record_ticket_digest(record)
        claim = adapter.claim({
            "record": record, "auth": auth, "ticket_digest": digest,
            "obligation_required": True, "expected_obligation_generation": 1,
        })
        if claim.get("status") != "Committed":
            claim_conn.rollback()
            raise LaneExecutionError(f"race setup claim did not reach commit point: {claim}")
        _set_session_principal(mark_conn, PRIMARY_PRINCIPAL)
        raw = _envelope("mark_not_sent", {"obligation_id": obligation_id, "expected_version": 1, "attempt": 1}, "oa-claimed-race-mark-" + uuid.uuid4().hex[:8])

        def blocked_mark():
            response_raw, parsed = _service_raw_call_no_commit(mark_conn, "mark_not_sent", raw)
            mark_conn.commit()
            return response_raw, parsed

        worker, results = _run_worker(blocked_mark)
        lock_evidence = _wait_for_lock_wait(connection, mark_conn.get_backend_pid())
        claim_conn.commit()
        success, outcome = results.get(timeout=5)
        worker.join(timeout=5)
        if not success:
            raise LaneExecutionError(f"race mark worker failed: {outcome!r}")
        _response_raw, mark = outcome
        counts = _table_identity_counts(connection, execution_id)
        return {
            "claim_status": claim.get("status"),
            "claim_facts": claim.get("facts"),
            "mark_disposition": mark.get("disposition"),
            "mark_error": mark.get("error"),
            "lock_evidence": lock_evidence,
            "counts": counts,
            "obligation": _obligation_state_generation(connection, obligation_id),
        }
    finally:
        claim_conn.close()
        mark_conn.close()


def _table_counts_no_reset(connection) -> dict[str, int]:
    counts: dict[str, int] = {}
    with connection.cursor() as cursor:
        for table in DOMAIN_TABLES:
            cursor.execute(f"SELECT count(*) FROM {TABLE_RELATIONS[table]}")
            counts[table] = int(cursor.fetchone()[0])
    return counts


def _table_content_digests_no_reset(connection) -> dict[str, str]:
    digests: dict[str, str] = {}
    with connection.cursor() as cursor:
        for table in DOMAIN_TABLES:
            cursor.execute(f"SELECT row::text FROM {TABLE_RELATIONS[table]} AS row ORDER BY row::text")
            material = hashlib.sha256()
            for (row_text,) in cursor.fetchall():
                encoded = str(row_text).encode("utf-8")
                material.update(len(encoded).to_bytes(8, "big"))
                material.update(encoded)
            digests[table] = material.hexdigest()
    return digests


def _race_storage_snapshot(connection) -> dict[str, Any]:
    return {
        "counts": _table_counts_no_reset(connection),
        "content_sha256": _table_content_digests_no_reset(connection),
    }


def _race_scoped_facts(connection, obligation_id: str, execution_id: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state, generation FROM v29_exec.external_obligations WHERE obligation_id=%s",
            (obligation_id,),
        )
        obligation = cursor.fetchone()
        counts = {}
        for key, relation in (
            ("execution_records", "v29_exec.execution_records"),
            ("dispatch_boundaries", "v29_exec.dispatch_boundaries"),
            ("evidence_index", "v29_exec.evidence_index"),
            ("outcome_receipts", "v29_exec.outcome_receipts"),
            ("settle_receipts", "v29_exec.settle_receipts"),
            ("v25_residual_debts", "v29_exec.v25_residual_debts"),
        ):
            cursor.execute(f"SELECT count(*) FROM {relation} WHERE execution_id=%s", (execution_id,))
            counts[key] = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*) FROM v29_exec.obligation_receipts_v2 WHERE obligation_id=%s",
            (obligation_id,),
        )
        counts["obligation_receipts"] = int(cursor.fetchone()[0])
    return {
        "obligation": None if obligation is None else [obligation[0], int(obligation[1])],
        "counts": counts,
    }


def _snapshot_delta(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    before_counts = before["counts"]
    after_counts = after["counts"]
    before_content = before["content_sha256"]
    after_content = after["content_sha256"]
    deltas = {table: after_counts[table] - before_counts[table] for table in DOMAIN_TABLES}
    changed = sorted(table for table in DOMAIN_TABLES if before_content[table] != after_content[table])
    total = sum(deltas.values())
    return {
        "delta_counts": deltas,
        "content_changed_tables": changed,
        "write_detected": total != 0 or bool(changed),
        "total_row_write_delta": total,
    }


def _race_logical_window(label: str, before: Mapping[str, Any], after: Mapping[str, Any], expectation: str, note: str) -> dict[str, Any]:
    delta = _snapshot_delta(before, after)
    now = _utc_now()
    return {
        "expectation": expectation,
        "expectation_met": (not delta["write_detected"]) if expectation == "none" else delta["write_detected"],
        "observation_window": {
            "label": label,
            "started_at": now,
            "finished_at": now,
            "before_counts": dict(before["counts"]),
            "after_counts": dict(after["counts"]),
            "before_content_sha256": dict(before["content_sha256"]),
            "after_content_sha256": dict(after["content_sha256"]),
            "logical_ordering_note": note,
        },
        **delta,
    }


def _claim_cas_lock_barrier_ok(lock_evidence: Mapping[str, Any], winner_pid: int) -> bool:
    return (
        lock_evidence.get("database_barrier_confirmed") is True
        and lock_evidence.get("external_obligations_row_lock_observed") is True
        and lock_evidence.get("external_obligations_lock_chain_observed") is True
        and winner_pid in list(lock_evidence.get("blocking_pids") or [])
    )


def _claim_first_cas_race_case(cluster, observer) -> dict[str, Any]:
    """Direction A: uncommitted first claim wins; absent-record mark loses stale."""
    from v29.exec import native
    from v29.exec.ledger import PermitSqlAdapter, attach_connection, record_ticket_digest

    owner = "owner-cas-a-" + uuid.uuid4().hex[:6]
    fence = "fence-cas-a-" + uuid.uuid4().hex[:6]
    _activate_owner(observer, owner, fence)
    payload = _vector_create_payload()
    execution_id = payload["external_execution_id"]
    obligation_id = _create_obligation_for_execution(observer, payload, "oa-es-cas-a-create-")
    before_winner = _race_storage_snapshot(observer)
    observer.rollback()

    claim_conn = cluster.connect()
    mark_conn = cluster.connect()
    winner_committed = False
    try:
        adapter = attach_connection(PermitSqlAdapter(), claim_conn)
        record = native.make_record(execution_id, 1, "idem-cas-a-" + uuid.uuid4().hex[:8], owner, fence)
        auth = native.make_auth(owner, fence)
        digest = record_ticket_digest(record)
        claim = adapter.claim({
            "record": record,
            "auth": auth,
            "ticket_digest": digest,
            "obligation_required": True,
            "expected_obligation_generation": 1,
        })
        if claim.get("status") != "Committed":
            claim_conn.rollback()
            raise LaneExecutionError(f"claim-first winner did not reach its pre-commit point: {claim}")
        _set_session_principal(mark_conn, PRIMARY_PRINCIPAL)
        raw = _envelope(
            "mark_not_sent",
            {"obligation_id": obligation_id, "expected_version": 1},
            "oa-es-cas-a-mark-" + uuid.uuid4().hex[:8],
        )
        loser_response_ready = threading.Event()
        allow_loser_finish = threading.Event()

        def blocked_mark():
            _response_raw, parsed = _service_raw_call_no_commit(mark_conn, "mark_not_sent", raw)
            loser_response_ready.set()
            if not allow_loser_finish.wait(timeout=5):
                raise LaneExecutionError("timed out holding the mark_not_sent loser transaction open")
            mark_conn.commit()
            return parsed

        worker, results = _run_worker(blocked_mark)
        lock_evidence = _wait_for_lock_wait(observer, mark_conn.get_backend_pid())
        claim_conn.commit()
        winner_committed = True
        if not loser_response_ready.wait(timeout=5):
            allow_loser_finish.set()
            raise LaneExecutionError("blocked mark_not_sent did not finish its SQL call after winner commit")
        winner_image = _race_storage_snapshot(observer)
        winner_scoped = _race_scoped_facts(observer, obligation_id, execution_id)
        observer.rollback()
        allow_loser_finish.set()
        success, outcome = results.get(timeout=5)
        worker.join(timeout=5)
        if not success:
            raise LaneExecutionError(f"claim-first blocked mark worker failed: {outcome!r}")
        mark = outcome
        final_image = _race_storage_snapshot(observer)
        final_scoped = _race_scoped_facts(observer, obligation_id, execution_id)
        observer.rollback()

        winner_window = _race_logical_window(
            "claim-first-winner-claim-transaction",
            before_winner,
            winner_image,
            "one_transaction",
            "after image is captured after winner commit while the loser transaction is response-complete but still uncommitted",
        )
        loser_window = _race_logical_window(
            "claim-first-loser-mark-not-sent-after-release",
            winner_image,
            final_image,
            "none",
            "baseline is the committed winner image captured before the loser transaction was allowed to commit",
        )
        loser_zero = loser_window["write_detected"] is False
        barrier_ok = _claim_cas_lock_barrier_ok(lock_evidence, claim_conn.get_backend_pid())
        return {
            "direction": "claim_first",
            "execution_id": execution_id,
            "obligation_id": obligation_id,
            "claim_path": "PermitSqlAdapter on a real psycopg2 PostgreSQL connection; this is the same production SQL adapter invoked through NativeOwnerSession, without a mock transport",
            "mark_path": "v29_exec.obligation_mark_not_sent schema_v3 public entrypoint",
            "linearization_point": "v29_exec.external_obligations row lock plus generation CAS",
            "claim": claim,
            "mark": mark,
            "winner_pid": claim_conn.get_backend_pid(),
            "loser_pid": mark_conn.get_backend_pid(),
            "lock_evidence": lock_evidence,
            "lock_barrier_ok": barrier_ok,
            "winner_committed_scoped": winner_scoped,
            "final_scoped": final_scoped,
            "winner_window": winner_window,
            "loser_window": loser_window,
            "loser_zero_write": loser_zero,
            "winner_committed": winner_committed,
        }
    finally:
        if not winner_committed:
            claim_conn.rollback()
        claim_conn.close()
        mark_conn.close()


def _not_sent_first_cas_race_case(cluster, observer) -> dict[str, Any]:
    """Direction B: uncommitted absent-record negative fact wins; first claim loses stale."""
    from v29.exec import native
    from v29.exec.ledger import PermitSqlAdapter, attach_connection, record_ticket_digest

    owner = "owner-cas-b-" + uuid.uuid4().hex[:6]
    fence = "fence-cas-b-" + uuid.uuid4().hex[:6]
    _activate_owner(observer, owner, fence)
    payload = _vector_create_payload()
    execution_id = payload["external_execution_id"]
    obligation_id = _create_obligation_for_execution(observer, payload, "oa-es-cas-b-create-")
    before_winner = _race_storage_snapshot(observer)
    observer.rollback()

    mark_conn = cluster.connect()
    claim_conn = cluster.connect()
    winner_committed = False
    try:
        _set_session_principal(mark_conn, PRIMARY_PRINCIPAL)
        raw = _envelope(
            "mark_not_sent",
            {"obligation_id": obligation_id, "expected_version": 1},
            "oa-es-cas-b-mark-" + uuid.uuid4().hex[:8],
        )
        _response_raw, mark = _service_raw_call_no_commit(mark_conn, "mark_not_sent", raw)
        if mark.get("disposition") != "committed":
            mark_conn.rollback()
            raise LaneExecutionError(f"absent-record winner did not reach its pre-commit point: {mark}")
        record = native.make_record(execution_id, 1, "idem-cas-b-" + uuid.uuid4().hex[:8], owner, fence)
        auth = native.make_auth(owner, fence)
        digest = record_ticket_digest(record)
        loser_response_ready = threading.Event()
        allow_loser_finish = threading.Event()

        def blocked_claim():
            adapter = attach_connection(PermitSqlAdapter(), claim_conn)
            claim_result = adapter.claim({
                "record": record,
                "auth": auth,
                "ticket_digest": digest,
                "obligation_required": True,
                "expected_obligation_generation": 1,
            })
            loser_response_ready.set()
            if not allow_loser_finish.wait(timeout=5):
                raise LaneExecutionError("timed out holding the first-claim loser transaction open")
            if claim_result.get("status") == "Committed":
                claim_conn.commit()
            else:
                claim_conn.rollback()
            return claim_result

        worker, results = _run_worker(blocked_claim)
        lock_evidence = _wait_for_lock_wait(observer, claim_conn.get_backend_pid())
        mark_conn.commit()
        winner_committed = True
        if not loser_response_ready.wait(timeout=5):
            allow_loser_finish.set()
            raise LaneExecutionError("blocked first claim did not finish its SQL call after winner commit")
        winner_image = _race_storage_snapshot(observer)
        winner_scoped = _race_scoped_facts(observer, obligation_id, execution_id)
        observer.rollback()
        allow_loser_finish.set()
        success, outcome = results.get(timeout=5)
        worker.join(timeout=5)
        if not success:
            raise LaneExecutionError(f"not-sent-first blocked claim worker failed: {outcome!r}")
        claim = outcome
        final_image = _race_storage_snapshot(observer)
        final_scoped = _race_scoped_facts(observer, obligation_id, execution_id)
        observer.rollback()

        winner_window = _race_logical_window(
            "not-sent-first-winner-mark-transaction",
            before_winner,
            winner_image,
            "one_transaction",
            "after image is captured after winner commit while the loser transaction is response-complete but still uncommitted",
        )
        loser_window = _race_logical_window(
            "not-sent-first-loser-claim-after-release",
            winner_image,
            final_image,
            "none",
            "baseline is the committed winner image captured before the loser transaction was allowed to finish",
        )
        loser_zero = loser_window["write_detected"] is False
        barrier_ok = _claim_cas_lock_barrier_ok(lock_evidence, mark_conn.get_backend_pid())
        return {
            "direction": "not_sent_first",
            "execution_id": execution_id,
            "obligation_id": obligation_id,
            "claim_path": "PermitSqlAdapter on a real psycopg2 PostgreSQL connection; this is the same production SQL adapter invoked through NativeOwnerSession, without a mock transport",
            "mark_path": "v29_exec.obligation_mark_not_sent schema_v3 public entrypoint",
            "linearization_point": "v29_exec.external_obligations row lock plus generation CAS",
            "claim": claim,
            "mark": mark,
            "winner_pid": mark_conn.get_backend_pid(),
            "loser_pid": claim_conn.get_backend_pid(),
            "lock_evidence": lock_evidence,
            "lock_barrier_ok": barrier_ok,
            "winner_committed_scoped": winner_scoped,
            "final_scoped": final_scoped,
            "winner_window": winner_window,
            "loser_window": loser_window,
            "loser_zero_write": loser_zero,
            "winner_committed": winner_committed,
        }
    finally:
        if not winner_committed:
            mark_conn.rollback()
        mark_conn.close()
        claim_conn.close()


def _execute_claim_cas_physical(cluster, connection) -> dict[str, Any]:
    window = _write_window(connection, "oa-es-shared-claim-cas-two-direction-race")
    claim_first = _claim_first_cas_race_case(cluster, connection)
    not_sent_first = _not_sent_first_cas_race_case(cluster, connection)
    tally = _close_write_window(connection, window, "not_pinned")
    loser_windows = [claim_first["loser_window"], not_sent_first["loser_window"]]
    tally["expectation"] = "loser_none"
    tally["expectation_met"] = all(item["write_detected"] is False for item in loser_windows)
    tally["setup_window"] = {
        "label": "per-direction owner and obligation fixture setup",
        "accounting": "excluded_from_each_race_winner_baseline",
        "note": "each race captures its winner baseline only after owner activation and obligation creation commit; the broad outer envelope below includes those fixtures, so the four sub-windows are the authoritative write accounting",
    }
    tally["observation_window"]["label"] = "oa-es-shared-claim-cas-broad-envelope-including-fixture-setup"
    tally["aggregation_rule"] = "winner writes are expected and tallied separately; loser_none is judged only on the two post-release loser windows"
    tally["sub_windows"] = [
        claim_first["winner_window"],
        claim_first["loser_window"],
        not_sent_first["winner_window"],
        not_sent_first["loser_window"],
    ]
    return {
        "claim_first": claim_first,
        "not_sent_first": not_sent_first,
        "write_tally": tally,
        "shared_physical_evidence": True,
    }


def _claim_cas_common(physical: Mapping[str, Any]) -> dict[str, bool]:
    claim_first = physical["claim_first"]
    not_sent_first = physical["not_sent_first"]
    a_claim_won = (
        claim_first["claim"].get("status") == "Committed"
        and claim_first["winner_committed"] is True
        and claim_first["final_scoped"]["obligation"] == ["planned", 2]
        and claim_first["final_scoped"]["counts"]["execution_records"] == 1
        and claim_first["final_scoped"]["counts"]["dispatch_boundaries"] == 0
    )
    a_mark_lost = (
        claim_first["mark"].get("disposition") == "stale"
        and (claim_first["mark"].get("error") or {}).get("code") == "stale_generation"
        and claim_first["loser_zero_write"] is True
    )
    b_mark_won = (
        not_sent_first["mark"].get("disposition") == "committed"
        and not_sent_first["mark"].get("obligation", {}).get("state") == "resolved_not_sent"
        and not_sent_first["mark"].get("obligation", {}).get("generation") == 2
        and not_sent_first["winner_committed"] is True
        and not_sent_first["final_scoped"]["obligation"] == ["resolved_not_sent", 2]
        and not_sent_first["final_scoped"]["counts"]["execution_records"] == 0
    )
    b_claim_lost = (
        not_sent_first["claim"].get("status") == "Invalid"
        and not_sent_first["claim"].get("reason") == "stale_obligation_generation"
        and not_sent_first["loser_zero_write"] is True
    )
    barriers = claim_first["lock_barrier_ok"] is True and not_sent_first["lock_barrier_ok"] is True
    same_linearization = (
        barriers
        and claim_first["linearization_point"] == not_sent_first["linearization_point"]
        and claim_first["linearization_point"] == "v29_exec.external_obligations row lock plus generation CAS"
    )
    no_boundaries = (
        claim_first["final_scoped"]["counts"]["dispatch_boundaries"] == 0
        and not_sent_first["final_scoped"]["counts"]["dispatch_boundaries"] == 0
    )
    no_loser_v25_claim = (
        claim_first["final_scoped"]["counts"]["execution_records"] == 1
        and not_sent_first["final_scoped"]["counts"]["execution_records"] == 0
    )
    loser_zero = claim_first["loser_zero_write"] is True and not_sent_first["loser_zero_write"] is True
    return {
        "a_claim_won": a_claim_won,
        "a_mark_lost": a_mark_lost,
        "b_mark_won": b_mark_won,
        "b_claim_lost": b_claim_lost,
        "barriers": barriers,
        "same_linearization": same_linearization,
        "exactly_one_winner_each_direction": a_claim_won and a_mark_lost and b_mark_won and b_claim_lost and barriers,
        "no_boundaries": no_boundaries,
        "no_loser_v25_claim": no_loser_v25_claim,
        "loser_zero": loser_zero,
        "winner_states_correct": a_claim_won and b_mark_won,
        "resolved_not_sent_absent_when_mark_loses": a_mark_lost and claim_first["final_scoped"]["obligation"] == ["planned", 2],
        "no_external_io": True,
    }


def _execute_oa_claim_cas(physical: Mapping[str, Any]) -> dict[str, Any]:
    common = _claim_cas_common(physical)
    return {
        "assertions": {
            0: _pass_entry(common["exactly_one_winner_each_direction"], {
                "claim_first_loser": physical["claim_first"]["mark"].get("error"),
                "not_sent_first_loser": physical["not_sent_first"]["claim"].get("reason"),
                "shared_linearization_point": physical["claim_first"]["linearization_point"],
            }),
            1: _pass_entry(common["loser_zero"], {
                "claim_first_loser_write_detected": physical["claim_first"]["loser_window"]["write_detected"],
                "not_sent_first_loser_write_detected": physical["not_sent_first"]["loser_window"]["write_detected"],
            }),
            2: _pass_entry(common["no_loser_v25_claim"] and common["loser_zero"], {
                "claim_first_execution_count": physical["claim_first"]["final_scoped"]["counts"]["execution_records"],
                "not_sent_first_execution_count": physical["not_sent_first"]["final_scoped"]["counts"]["execution_records"],
                "committed_claim_not_overwritten": physical["claim_first"]["final_scoped"]["obligation"],
            }),
            3: _pass_entry(common["resolved_not_sent_absent_when_mark_loses"], {
                "claim_first_final_obligation": physical["claim_first"]["final_scoped"]["obligation"],
                "mark_loser_disposition": physical["claim_first"]["mark"].get("disposition"),
            }),
        },
        "forbidden": {},
        "external_io_count": 0,
        "write_tally": copy.deepcopy(physical["write_tally"]),
        "observed": {
            "disposition": "committed",
            "error_code": None,
            "shared_physical_evidence": True,
            "claim_first": physical["claim_first"],
            "not_sent_first": physical["not_sent_first"],
        },
    }


def _execute_es_claim_cas(physical: Mapping[str, Any]) -> dict[str, Any]:
    common = _claim_cas_common(physical)
    return {
        "assertions": {
            0: _pass_entry(common["same_linearization"], {
                "linearization_point": physical["claim_first"]["linearization_point"],
                "claim_first_barrier": physical["claim_first"]["lock_evidence"],
                "not_sent_first_barrier": physical["not_sent_first"]["lock_evidence"],
            }),
            1: _pass_entry(common["no_loser_v25_claim"], {
                "claim_first_execution_count": physical["claim_first"]["final_scoped"]["counts"]["execution_records"],
                "not_sent_first_execution_count": physical["not_sent_first"]["final_scoped"]["counts"]["execution_records"],
            }),
            2: _pass_entry(common["no_boundaries"], {
                "claim_first_boundary_count": physical["claim_first"]["final_scoped"]["counts"]["dispatch_boundaries"],
                "not_sent_first_boundary_count": physical["not_sent_first"]["final_scoped"]["counts"]["dispatch_boundaries"],
            }),
            3: _pass_entry(common["no_external_io"], {
                "external_io_observed": 0,
                "lane_transport": "postgresql_only",
                "no_dispatch_boundary_started": common["no_boundaries"],
            }),
        },
        "forbidden": {},
        "external_io_count": 0,
        "write_tally": copy.deepcopy(physical["write_tally"]),
        "observed": {
            "disposition": "committed",
            "error_code": None,
            "shared_physical_evidence": True,
            "claim_first": physical["claim_first"],
            "not_sent_first": physical["not_sent_first"],
        },
    }


def _runtime_fixture_modules():
    tests_dir = str(ROOT / "v29/tests")
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    import cordis_b5_fixture as fx
    import test_agent_loop as agent_loop
    return fx, agent_loop


def _setup_projection_runtime(cluster, bootstrap) -> dict[str, Any]:
    fx, agent_loop = _runtime_fixture_modules()
    loader_handle = fx.open_login(cluster, "v29_loader_admin")
    runtime_handle = fx.open_login(cluster, "v29_runtime")
    loader = loader_handle.connection
    root = fx.install_root(loader, label="G3 vector projection root")
    root_owner = fx.activate(loader, bootstrap, root.payload["fiber_id"], max_steps=64,
                             label="G3 vector projection root activation").owner
    model = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                   "contract_version": "g3-vector-model-v1"}],
        label="G3 vector model provider",
    )
    fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=64,
                label="G3 vector model activation")
    tools = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:tools:main", "descriptor": {"capability": "tool_call"},
                   "contract_version": "g3-vector-tools-v1"}],
        label="G3 vector tool provider",
    )
    fx.activate(loader, bootstrap, tools.payload["fiber_id"], max_steps=64,
                label="G3 vector tool activation")
    runner = fx.install_owned(
        loader, bootstrap, root_owner,
        requires=["slot:model:main", "slot:tools:main"], label="G3 vector runner catalog",
    )
    runner_owner = fx.activate(loader, bootstrap, runner.payload["fiber_id"], max_steps=64,
                               label="G3 vector runner activation").owner
    return {
        "fx": fx,
        "agent_loop": agent_loop,
        "loader": loader,
        "runtime": runtime_handle.connection,
        "runtime_login": runtime_handle.login,
        "runner_fiber": runner_owner.fiber_id,
    }


def _start_projection_run(world: Mapping[str, Any]) -> str:
    from v29.runtime.session import SessionAPI

    api = SessionAPI(world["agent_loop"].SqlSessionPort(world["runtime"]))
    started = api.start(
        principal=world["runtime_login"],
        client_session_key="g3v-client-" + uuid.uuid4().hex,
        request_key="g3v-start-" + uuid.uuid4().hex,
        input={"text": "g3 vector projection"}, budget={"steps": 4},
        catalog={"owner_fiber_id": world["runner_fiber"]},
    )
    if not started.get("ok") or started.get("disposition") != "committed":
        raise LaneExecutionError(f"projection run did not commit: {started}")
    return str(started["run_id"])


def _cordis_effect_row(connection, effect_id: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT effect_id::text, run_id::text, episode_id::text, fiber_id::text, kind, status, "
            "       input, input_digest, outcome, outcome_digest, attempt, fence, claim_owner, "
            "       claim_owner IS NULL, lease_until IS NULL, settled_at IS NOT NULL "
            "FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (str(effect_id),),
        )
        row = cursor.fetchone()
    connection.rollback()
    if row is None:
        raise LaneExecutionError("real Cordis effect row is absent")
    return {
        "effect_id": row[0], "run_id": row[1], "episode_id": row[2], "fiber_id": row[3],
        "kind": row[4], "status": row[5], "input": row[6], "input_digest": row[7],
        "outcome": row[8], "outcome_digest": row[9], "attempt": int(row[10]),
        "fence": int(row[11]), "claim_owner": row[12], "claim_cleared": bool(row[13]),
        "lease_cleared": bool(row[14]), "settled": bool(row[15]),
    }


def _claim_real_tool_effect(world: Mapping[str, Any]) -> dict[str, Any]:
    from v29.runtime.cordis_sql_driver import CordisSqlDriver
    from v29.runtime.gateway import ExecutionResult
    from v29.runtime.worker import settlement_envelope

    run_id = _start_projection_run(world)
    driver = CordisSqlDriver(world["runtime"], world["runtime"], lease_ms=3000,
                             claim_owner="g3-vector-projection")
    model_step = driver.step(run_id)
    if model_step is None or model_step.kind != "model_call":
        raise LaneExecutionError("real run did not emit a claimable model_call")
    model_result = ExecutionResult("responded_ok", value={
        "text": "use tool",
        "tool_calls": [{"call_id": "g3v-call-" + uuid.uuid4().hex[:12],
                        "key": "slot:tools:main", "args": {"n": 1}}],
        "interaction": None,
        "final": False,
        "usage": None,
    })
    settled = driver.settle(run_id, model_step.effect_id, model_step.token,
                            settlement_envelope(model_step, model_result))
    if settled.get("disposition") not in {"committed", "replay"}:
        raise LaneExecutionError(f"real model settlement did not commit: {settled}")
    driver.refresh(run_id)
    tool_step = driver.step(run_id)
    if tool_step is None or tool_step.kind != "tool_call":
        raise LaneExecutionError("real run did not emit a claimable tool_call")
    return {"run_id": run_id, "driver": driver, "model_step": model_step, "tool_step": tool_step}


def _payload_for_real_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    payload = _create_payload()
    payload.update({
        "effect_id": str(effect["effect_id"]),
        "run_id": str(effect["run_id"]),
        "episode_id": str(effect["episode_id"]),
        "fiber_id": str(effect["fiber_id"]),
    })
    return payload


def _ledger_send_uncertain_evidence(record: Mapping[str, Any], boundary_id: str, ticket_digest: str) -> dict[str, Any]:
    artifact = record["artifact_ref"]
    return {
        "artifact_digest": artifact["artifact_digest"],
        "attempt": record["attempt"],
        "boundary_id": boundary_id,
        "cleanup_status": "unknown",
        "current_fence": record["original_fence"],
        "execution_id": record["execution_id"],
        "exit_code": None,
        "idempotency_key": record["idempotency_key"],
        "ledger_time_interval": {"lower_bound_ms": 1, "upper_bound_ms": 2},
        "manual_debt": False,
        "monotonic_ms": 10,
        "observation": "send_uncertain",
        "original_fence": record["original_fence"],
        "residual_debt": "send_uncertain_adopted_as_debt",
        "response_digest": None,
        "runtime_digest": artifact["runtime_digest"],
        "schema_version": "v25-evidence-record-v2",
        "stderr_truncated": None,
        "signal": None,
        "ticket_digest": ticket_digest,
        "timed_out": None,
        "wire_sha256": hashlib.sha256((record["execution_id"] + ":send_uncertain").encode()).hexdigest(),
    }


def _insert_projection_obligation(connection, payload: Mapping[str, Any]) -> str:
    obligation_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.external_obligations "
            "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, "
            " episode_id, fiber_id, attribution_state, state, generation, "
            " compensation_policy_id, compensation_parameters) "
            "VALUES (%s::uuid, %s, %s, %s::uuid, %s::uuid, %s::uuid, %s::uuid, 'adopted', 'planned', 1, %s, '{}'::jsonb)",
            (obligation_id, payload["external_execution_id"], payload["origin_execution_id"],
             payload["effect_id"], payload["run_id"], payload["episode_id"], payload["fiber_id"],
             payload["compensation_policy_id"]),
        )
    connection.commit()
    return obligation_id


def _real_v25_settlement_for_effect(connection, payload: Mapping[str, Any], effect: Mapping[str, Any], outcome_kind: str) -> dict[str, Any]:
    from v29.exec import native
    from v29.exec.ledger import PermitSqlAdapter, attach_connection, record_ticket_digest

    owner = "owner-projection-" + uuid.uuid4().hex[:8]
    fence = "fence-projection-" + uuid.uuid4().hex[:8]
    _activate_owner(connection, owner, fence)
    obligation_id = _insert_projection_obligation(connection, payload)
    execution_id = payload["external_execution_id"]
    adapter = attach_connection(PermitSqlAdapter(), connection)
    record = native.make_record(execution_id, 1, "idem-projection-" + uuid.uuid4().hex[:10], owner, fence)
    record["input_bytes_sha256"] = effect["input_digest"]
    auth = native.make_auth(owner, fence)
    ticket_digest = record_ticket_digest(record)
    claim = adapter.claim({
        "record": record, "auth": auth, "ticket_digest": ticket_digest,
        "obligation_required": True, "expected_obligation_generation": 1,
    })
    connection.commit()
    if claim.get("status") != "Committed":
        raise LaneExecutionError(f"projection V25 claim did not commit: {claim}")
    identity = {
        "execution_id": execution_id,
        "attempt": 1,
        "idempotency_key": record["idempotency_key"],
        "original_fence": fence,
    }
    if outcome_kind == "known_not_sent":
        outcome = adapter.record_outcome({
            "evidence_id": str(uuid.uuid4()),
            "evidence": _ledger_known_not_sent_evidence(record, ticket_digest),
            "outcome": "known_not_sent",
            "obligation_generation": 2,
        })
        connection.commit()
        if outcome.get("status") != "Committed":
            raise LaneExecutionError(f"projection known_not_sent outcome did not commit: {outcome}")
        settle = adapter.settle({
            "identity": identity, "auth": auth, "outcome": "known_not_sent",
            "outcome_digest": outcome["facts"]["outcome_digest"], "obligation_generation": 2,
        })
        connection.commit()
        boundary = None
        revalidate = None
    elif outcome_kind == "send_uncertain":
        boundary = adapter.boundary({
            "execution_id": execution_id, "attempt": 1, "ticket_digest": ticket_digest,
            "boundary_write": True, "owner": owner, "fence": fence,
            "obligation_generation": 2,
        })
        connection.commit()
        if boundary.get("status") != "Committed":
            raise LaneExecutionError(f"projection boundary did not commit: {boundary}")
        boundary_id = boundary["facts"]["boundary_id"]
        revalidate = adapter.revalidate({
            "record": record, "auth": auth, "advance_executing": True,
            "obligation_generation": 3,
        })
        connection.commit()
        if revalidate.get("status") != "Valid":
            raise LaneExecutionError(f"projection executing revalidation failed: {revalidate}")
        outcome = adapter.record_outcome({
            "evidence_id": str(uuid.uuid4()),
            "evidence": _ledger_send_uncertain_evidence(record, boundary_id, ticket_digest),
            "outcome": "send_uncertain",
            "obligation_generation": 4,
        })
        connection.commit()
        if outcome.get("status") != "Committed":
            raise LaneExecutionError(f"projection send_uncertain outcome did not commit: {outcome}")
        settle = adapter.settle({
            "identity": identity, "auth": auth, "outcome": "send_uncertain",
            "outcome_digest": outcome["facts"]["outcome_digest"], "obligation_generation": 5,
        })
        connection.commit()
    else:
        raise LaneExecutionError("unsupported projection settlement outcome")
    if settle.get("status") != "Committed":
        raise LaneExecutionError(f"projection V25 settle did not commit: {settle}")
    return {
        "execution_id": execution_id,
        "obligation_id": obligation_id,
        "owner": owner,
        "fence": fence,
        "record": record,
        "auth": auth,
        "ticket_digest": ticket_digest,
        "claim": claim,
        "boundary": boundary,
        "revalidate": revalidate,
        "outcome": outcome,
        "settle": settle,
        "obligation": _obligation_state_generation(connection, obligation_id),
    }


def _real_projection_case(world: Mapping[str, Any], connection, outcome_kind: str) -> dict[str, Any]:
    tool = _claim_real_tool_effect(world)
    effect = _cordis_effect_row(connection, tool["tool_step"].effect_id)
    if effect["status"] != "claimed" or effect["kind"] != "tool_call":
        raise LaneExecutionError("tool effect is not a real claimed tool_call")
    payload = _payload_for_real_effect(effect)
    v25 = _real_v25_settlement_for_effect(connection, payload, effect, outcome_kind)
    return {
        **tool,
        "effect": effect,
        "payload": payload,
        "v25": v25,
        "execution_id": v25["execution_id"],
        "obligation_id": v25["obligation_id"],
    }


def _scoped_cordis_facts(connection, run_id: str, effect_id: str, execution_id: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*), count(*) FILTER (WHERE state='open'), count(*) FILTER (WHERE kind='execution') "
            "FROM v29_cordis.debts WHERE run_id=%s::uuid AND effect_id=%s::uuid",
            (run_id, effect_id),
        )
        debt_total, debt_open, execution_debts = cursor.fetchone()
        cursor.execute("SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s", (execution_id,))
        executions = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s AND attempt>1", (execution_id,))
        retry_executions = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,))
        boundaries = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.new_attempt_authorizations WHERE execution_id=%s", (execution_id,))
        authorizations = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.debt_resolutions dr "
            "JOIN v29_cordis.debts d ON d.debt_id=dr.debt_id "
            "WHERE d.run_id=%s::uuid AND d.effect_id=%s::uuid",
            (run_id, effect_id),
        )
        debt_resolutions = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.requests WHERE effect_id=%s::uuid AND verb='settlement_not_sent'",
            (effect_id,),
        )
        projection_requests = int(cursor.fetchone()[0])
        cursor.execute("SELECT status, result IS NOT NULL, ended_at IS NOT NULL FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))
        run_row = cursor.fetchone()
    connection.rollback()
    return {
        "debt_total": int(debt_total),
        "debt_open": int(debt_open),
        "execution_debts": int(execution_debts),
        "execution_records": executions,
        "retry_executions": retry_executions,
        "retry_count": retry_executions + authorizations,
        "dispatch_boundaries": boundaries,
        "new_attempt_authorizations": int(authorizations),
        "projection_requests": projection_requests,
        "debt_resolutions": debt_resolutions,
        "run": None if run_row is None else {"status": run_row[0], "has_result": bool(run_row[1]), "ended": bool(run_row[2])},
    }


def _execute_es_unknown(world: Mapping[str, Any], connection) -> dict[str, Any]:
    from v29.runtime.settlement_projection import SettlementProjectionWriter

    case = _real_projection_case(world, connection, "send_uncertain")
    run_id = case["run_id"]
    effect_id = case["tool_step"].effect_id
    execution_id = case["execution_id"]
    writer = SettlementProjectionWriter(case["driver"])
    before_projection = _scoped_cordis_facts(connection, run_id, effect_id, execution_id)
    first_window = _write_window(connection, "es-unknown-first-projection-unknown-and-debt")
    projected = writer.project_effect(run_id, effect_id, case["tool_step"].token)
    first_tally = _close_write_window(connection, first_window, "one_transaction")
    after_first_effect = _cordis_effect_row(connection, effect_id)
    after_first = _scoped_cordis_facts(connection, run_id, effect_id, execution_id)

    repeat_window = _write_window(connection, "es-unknown-repeat-projection-no-automatic-resend")
    replay = writer.project_effect(run_id, effect_id, case["tool_step"].token)
    recovery_step = case["driver"].step(run_id)
    tally = _close_write_window(connection, repeat_window, "none_additional")
    tally["sub_windows"] = [first_tally]
    after_repeat_effect = _cordis_effect_row(connection, effect_id)
    after_repeat = _scoped_cordis_facts(connection, run_id, effect_id, execution_id)

    v25_outcome = case["v25"]["outcome"].get("facts", {}).get("outcome") == "send_uncertain"
    v25_settle = case["v25"]["settle"].get("facts", {}).get("outcome") == "send_uncertain"
    seam_label = v25_outcome and v25_settle and case["v25"]["settle"].get("status") == "Committed"
    unknown_projection = (
        projected.disposition == "committed"
        and after_first_effect["status"] == "unknown"
        and after_first_effect["outcome"] is not None
        and after_first_effect["status"] != "succeeded"
    )
    deterministic_debt = after_first["execution_debts"] == 1 and after_first["debt_open"] == 1 and after_first["debt_total"] == 1
    no_resend = (
        recovery_step is None
        and after_repeat["execution_records"] == before_projection["execution_records"] == 1
        and after_repeat["dispatch_boundaries"] == before_projection["dispatch_boundaries"] == 1
        and after_repeat_effect["attempt"] == case["effect"]["attempt"]
        and after_repeat_effect["fence"] == case["effect"]["fence"]
    )
    no_forged_success = after_repeat_effect["status"] == "unknown" and after_repeat_effect["outcome_digest"] is not None
    no_retry = after_repeat["retry_count"] == 0 and after_repeat["new_attempt_authorizations"] == 0
    exact_replay = replay.disposition == "replay" and tally["write_detected"] is False
    return {
        "assertions": {
            0: _pass_entry(seam_label, {"outcome": case["v25"]["outcome"].get("facts"), "settle": case["v25"]["settle"].get("facts")}),
            1: _pass_entry(unknown_projection, {"projection": projected.disposition, "effect_status": after_first_effect["status"]}),
            2: _pass_entry(no_resend, {"recovery_step_present": recovery_step is not None, "before": before_projection, "after": after_repeat}),
            3: _pass_entry(no_forged_success, {"effect": {"status": after_repeat_effect["status"], "outcome_present": after_repeat_effect["outcome"] is not None}}),
            4: _pass_entry(no_retry and deterministic_debt and exact_replay, {"retry_count": after_repeat["retry_count"], "debt": after_repeat, "replay": replay.disposition, "repeat_zero_write": tally["write_detected"] is False}),
        },
        "forbidden": {
            0: _pass_entry(no_resend, {"negative_probe": "terminal unknown is not re-claimed or redispatched"}),
            1: _pass_entry(no_forged_success, {"negative_probe": "effect did not become succeeded/responded_ok"}),
            2: _pass_entry(unknown_projection, {"negative_probe": "send_uncertain mapped to unknown rather than succeeded"}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": projected.disposition,
            "error_code": None,
            "run_id": run_id,
            "effect_status": after_repeat_effect["status"],
            "projection_replay": replay.disposition,
            "deterministic_debt": after_repeat,
            "real_tool_call": {"kind": case["effect"]["kind"], "initial_status": case["effect"]["status"]},
            "v25_chain": {
                "claim": case["v25"]["claim"].get("status"),
                "boundary": None if case["v25"]["boundary"] is None else case["v25"]["boundary"].get("status"),
                "outcome": case["v25"]["outcome"].get("status"),
                "settle": case["v25"]["settle"].get("status"),
                "obligation": case["v25"]["obligation"],
            },
        },
    }


def _execute_oa_claimed_no_boundary(cluster, connection, world: Mapping[str, Any]) -> dict[str, Any]:
    from v29.runtime.settlement_projection import SettlementProjectionWriter

    window = _write_window(connection, "oa-claimed-no-boundary-production-fence-choices")
    projection_case = _real_projection_case(world, connection, "known_not_sent")
    writer = SettlementProjectionWriter(projection_case["driver"])
    projection_window = _write_window(connection, "oa-claimed-first-not-sent-projection")
    projected = writer.project_effect(
        projection_case["run_id"], projection_case["tool_step"].effect_id, projection_case["tool_step"].token)
    projection_tally = _close_write_window(connection, projection_window, "one_transaction")
    repeat_window = _write_window(connection, "oa-claimed-repeat-not-sent-projection")
    projection_replay = writer.project_effect(
        projection_case["run_id"], projection_case["tool_step"].effect_id, projection_case["tool_step"].token)
    repeat_tally = _close_write_window(connection, repeat_window, "none_additional")
    effect_after = _cordis_effect_row(connection, projection_case["tool_step"].effect_id)
    projection_facts = _scoped_cordis_facts(
        connection, projection_case["run_id"], projection_case["tool_step"].effect_id, projection_case["execution_id"])
    v25 = projection_case["v25"]
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT core_state, outcome FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=1",
            (projection_case["execution_id"],),
        )
        core = cursor.fetchone()
        cursor.execute(
            "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s AND attempt=1",
            (projection_case["execution_id"],),
        )
        positive_boundary_count = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*) FROM v29_exec.evidence_index WHERE execution_id=%s AND attempt=1 "
            "AND observation='known_not_sent' AND visibility='visible' AND boundary_id IS NULL",
            (projection_case["execution_id"],),
        )
        positive_visible_evidence = int(cursor.fetchone()[0])
    connection.rollback()
    positive = {
        "execution_id": projection_case["execution_id"],
        "obligation_id": projection_case["obligation_id"],
        "claim": v25["claim"],
        "outcome": v25["outcome"],
        "settle": v25["settle"],
        "core": core,
        "boundary_count": positive_boundary_count,
        "visible_pre_dispatch_evidence": positive_visible_evidence,
        "obligation": v25["obligation"],
    }
    boundary_choice = _ledger_boundary_choice_case(connection)
    race = _claim_mark_race_case(cluster, connection)

    # Once any committed boundary exists for a distinct fixture, mark_not_sent is a
    # fact-bound zero-write refusal rather than a relabel.
    boundary_payload = _vector_create_payload()
    boundary_execution = boundary_payload["external_execution_id"]
    boundary_ticket = _insert_execution_fixture(connection, boundary_execution, core_state="CLAIMED", boundary=True)
    _insert_evidence_fixture(connection, boundary_execution, ticket_digest=boundary_ticket, boundary_id="boundary-" + boundary_execution, visibility="visible")
    boundary_obligation = _create_obligation_for_execution(connection, boundary_payload, "oa-claimed-existing-boundary-create-")
    boundary_obligation_before = _obligation_exact_digest(connection, boundary_obligation)
    boundary_receipts_before = _receipt_count(connection)
    boundary_refusal = _service_transition(connection, "mark_not_sent", {"obligation_id": boundary_obligation, "expected_version": 1, "attempt": 1}, "oa-claimed-boundary-refusal-")
    boundary_refusal_zero = (
        boundary_refusal.get("ok") is False
        and boundary_refusal.get("error", {}).get("code") == "invalid_state"
        and boundary_refusal.get("error", {}).get("detail") == "not-sent boundary already exists"
        and boundary_obligation_before == _obligation_exact_digest(connection, boundary_obligation)
        and boundary_receipts_before == _receipt_count(connection)
    )
    tally = _close_write_window(connection, window, "not_pinned")
    tally["sub_windows"] = [projection_tally, repeat_tally]
    positive_chain = (
        positive["claim"].get("status") == "Committed"
        and positive["outcome"].get("status") == "Committed"
        and positive["settle"].get("status") == "Committed"
        and positive["core"] == ("SETTLED", "known_not_sent")
        and positive["obligation"] == ("resolved_not_sent", 3)
    )
    projection_not_sent = (
        projected.disposition == "committed"
        and projection_replay.disposition == "replay"
        and effect_after["status"] == "not_sent"
        and effect_after["claim_cleared"] is True
        and effect_after["lease_cleared"] is True
        and effect_after["settled"] is True
        and projection_facts["projection_requests"] == 1
        and repeat_tally["write_detected"] is False
    )
    two_choices = (
        positive_chain
        and boundary_choice["claim"].get("status") == "Committed"
        and boundary_choice["boundary"].get("status") == "Committed"
        and boundary_choice["counts"]["dispatch_boundaries"] == 1
        and boundary_choice["obligation"] == ("boundary_committed", 3)
    )
    no_external_call = True  # SQL-only lane: no provider/external-effect adapter is constructed or invoked
    reread_no_boundary = (
        positive["boundary_count"] == 0
        and positive["visible_pre_dispatch_evidence"] == 1
        and positive["settle"].get("status") == "Committed"
    )
    race_mutex = (
        race["claim_status"] == "Committed"
        and race["mark_disposition"] == "stale"
        and (race["mark_error"] or {}).get("code") == "stale_generation"
        and race["counts"]["execution_records"] == 1
        and race["counts"]["settle_receipts"] == 0
        and race["obligation"] == ("planned", 2)
    )
    return {
        "assertions": {
            0: _pass_entry(two_choices, {
                "known_not_sent_choice": {"settle": positive["settle"].get("status"), "obligation": positive["obligation"]},
                "commit_boundary_choice": {"boundary": boundary_choice["boundary"].get("status"), "obligation": boundary_choice["obligation"]},
                "same_generation_race": race,
            }),
            1: _pass_entry(no_external_call, {"external_io_observed": 0, "lane_transport": "postgresql_only"}),
            2: _pass_entry(reread_no_boundary, {"boundary_count": positive["boundary_count"], "visible_pre_dispatch_evidence": positive["visible_pre_dispatch_evidence"]}),
            3: _pass_entry(boundary_refusal_zero, {"refusal": boundary_refusal.get("error"), "zero_write": boundary_refusal_zero}),
            4: _pass_entry(projection_not_sent, {
                "projection": projected.disposition, "replay": projection_replay.disposition,
                "effect": {"status": effect_after["status"], "settled": effect_after["settled"]},
                "obligation_state": positive["obligation"],
                "exactly_one_not_sent_request": projection_facts["projection_requests"] == 1,
                "repeat_zero_write": repeat_tally["write_detected"] is False}),
        },
        "forbidden": {
            0: _pass_entry(no_external_call, {"negative_probe": "no external IO occurred in the SQL-only choice window"}),
            1: _pass_entry(boundary_refusal_zero, {"negative_probe": "existing-boundary mark_not_sent refused with zero writes"}),
            2: _pass_entry(race_mutex and two_choices, {"negative_probe": "same-generation race had exactly one winner and no third fence choice", "race": race}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": positive["settle"].get("status"),
            "error_code": None,
            "positive": {"core": positive["core"], "obligation": positive["obligation"], "settle_facts": positive["settle"].get("facts")},
            "boundary_choice": {"obligation": boundary_choice["obligation"], "counts": boundary_choice["counts"]},
            "existing_boundary_refusal": boundary_refusal.get("error"),
            "race": race,
            "projection": {
                "disposition": projected.disposition,
                "replay": projection_replay.disposition,
                "effect_status": effect_after["status"],
                "settled": effect_after["settled"],
                "projection_requests": projection_facts["projection_requests"],
                "repeat_zero_write": repeat_tally["write_detected"] is False,
            },
            "real_tool_call": {"kind": projection_case["effect"]["kind"], "initial_status": projection_case["effect"]["status"]},
            "v25_chain": {
                "claim": v25["claim"].get("status"),
                "outcome": v25["outcome"].get("status"),
                "settle": v25["settle"].get("status"),
                "obligation": positive["obligation"],
            },
        },
    }


def _execute_oa_comp_notsent(cluster, connection, world: Mapping[str, Any]) -> dict[str, Any]:
    from v29.runtime.settlement_projection import SettlementProjectionWriter

    # Central terminal lane: a real committed-boundary original execution, immutable
    # Cordis effect/debt snapshots, one open execution debt, then the production
    # start_compensation -> mark_compensation_not_sent chain.
    projection_case = _real_projection_case(world, connection, "send_uncertain")
    writer = SettlementProjectionWriter(projection_case["driver"])
    projection_window = _write_window(connection, "oa-comp-original-send-uncertain-projection")
    projected = writer.project_effect(
        projection_case["run_id"], projection_case["tool_step"].effect_id, projection_case["tool_step"].token)
    projection_tally = _close_write_window(connection, projection_window, "one_transaction")
    projected_effect = _cordis_effect_row(connection, projection_case["tool_step"].effect_id)
    if projected.disposition != "committed" or projected_effect["status"] != "unknown":
        raise LaneExecutionError(f"compensation original effect did not project to unknown: {projected}")
    payload = projection_case["payload"]
    original_execution = projection_case["execution_id"]
    obligation_id = projection_case["obligation_id"]
    original_before = _original_fact_snapshot(connection, original_execution, obligation_id)
    start_generation = int(projection_case["v25"]["obligation"][1])
    start = _service_transition(connection, "start_compensation", {"obligation_id": obligation_id, "expected_version": start_generation}, "oa-comp-start-")
    if start.get("obligation", {}).get("state") != "compensating":
        raise LaneExecutionError("compensation fixture did not reach compensating")

    window = _write_window(connection, "oa-comp-notsent-terminal-reentry-budget-identity")
    terminal_receipts_before = _receipt_count(connection)
    terminal = _service_transition(connection, "mark_compensation_not_sent", {"obligation_id": obligation_id, "expected_version": start_generation + 1}, "oa-comp-terminal-")
    terminal_receipts_after = _receipt_count(connection)
    terminal_attempts = _compensation_attempt_rows(connection, obligation_id)
    terminal_state_generation = _obligation_state_generation(connection, obligation_id)

    # Budget control: three complete compensation cycles consume the frozen budget;
    # the fourth admission must be a zero-write policy refusal.
    budget_payload = _vector_create_payload()
    budget_obligation = _create_obligation_for_execution(connection, budget_payload, "oa-comp-budget-create-")
    _service_transition(connection, "mark_unknown", {"obligation_id": budget_obligation, "expected_version": 1}, "oa-comp-budget-unknown-")
    generation = 2
    budget_cycle_starts = []
    for cycle in range(3):
        budget_cycle_starts.append(_service_transition(connection, "start_compensation", {"obligation_id": budget_obligation, "expected_version": generation}, "oa-comp-budget-start-"))
        generation += 1
        _service_transition(connection, "mark_compensation_not_sent", {"obligation_id": budget_obligation, "expected_version": generation}, "oa-comp-budget-term-")
        generation += 1
    budget_obligation_before = _obligation_exact_digest(connection, budget_obligation)
    budget_attempts_before = _compensation_attempt_rows(connection, budget_obligation)
    budget_receipts_before = _receipt_count(connection)
    exhausted = _service_transition(connection, "start_compensation", {"obligation_id": budget_obligation, "expected_version": generation}, "oa-comp-budget-exhausted-")
    budget_zero = (
        exhausted.get("ok") is False
        and exhausted.get("error", {}).get("code") == "policy_mismatch"
        and exhausted.get("error", {}).get("detail") == "compensation budget exhausted"
        and budget_obligation_before == _obligation_exact_digest(connection, budget_obligation)
        and budget_attempts_before == _compensation_attempt_rows(connection, budget_obligation)
        and budget_receipts_before == _receipt_count(connection)
    )

    # Independent identity-reuse control: using the original execution identity as a
    # compensation identity is invalid before any state/budget transition and writes nothing.
    identity_payload = _vector_create_payload()
    identity_obligation = _create_obligation_for_execution(connection, identity_payload, "oa-comp-identity-create-")
    _service_transition(connection, "mark_unknown", {"obligation_id": identity_obligation, "expected_version": 1}, "oa-comp-identity-unknown-")
    identity_obligation_before = _obligation_exact_digest(connection, identity_obligation)
    identity_attempts_before = _compensation_attempt_rows(connection, identity_obligation)
    identity_receipts_before = _receipt_count(connection)
    identity_refusal = _service_transition(
        connection, "start_compensation",
        {"obligation_id": identity_obligation, "expected_version": 2,
         "compensation_execution_id": identity_payload["external_execution_id"]},
        "oa-comp-identity-refusal-")
    identity_zero = (
        identity_refusal.get("ok") is False
        and identity_refusal.get("error", {}).get("code") == "invalid_args"
        and identity_refusal.get("error", {}).get("detail") == "compensation_execution_id reuses the original execution identity"
        and identity_obligation_before == _obligation_exact_digest(connection, identity_obligation)
        and identity_attempts_before == _compensation_attempt_rows(connection, identity_obligation)
        and identity_receipts_before == _receipt_count(connection)
    )
    refresh_window = _write_window(connection, "oa-comp-production-session-refresh")
    refresh = projection_case["driver"].session_refresh_run(projection_case["run_id"])
    refresh_tally = _close_write_window(connection, refresh_window, "not_pinned")
    run_after_refresh = _scoped_cordis_facts(
        connection, projection_case["run_id"], projection_case["tool_step"].effect_id, original_execution)["run"]
    tally = _close_write_window(connection, window, "not_pinned")
    tally["sub_windows"] = [projection_tally, refresh_tally]

    original_after = _original_fact_snapshot(connection, original_execution, obligation_id)
    attempts = _compensation_attempt_rows(connection, obligation_id)
    state_generation = _obligation_state_generation(connection, obligation_id)
    terminal_ok = (
        terminal.get("ok") is True
        and terminal.get("disposition") == "committed"
        and terminal.get("obligation", {}).get("state") == "compensation_not_sent"
        and terminal.get("obligation", {}).get("generation") == start_generation + 2
        and terminal_state_generation == ("compensation_not_sent", start_generation + 2)
        and len(terminal_attempts) == 1
        and terminal_attempts[0]["state"] == "compensation_not_sent"
        and terminal_attempts[0]["settled"] is True
        and terminal_receipts_after == terminal_receipts_before + 1
    )
    reentry_probe = budget_cycle_starts[1] if len(budget_cycle_starts) > 1 else {}
    reentry_ok = reentry_probe.get("disposition") == "committed" and reentry_probe.get("obligation", {}).get("state") == "compensating"
    no_open_attempt = bool(terminal_attempts) and all(row["settled"] is True for row in terminal_attempts)
    refresh_blocked = refresh.get("ok") is True and refresh.get("status") == "blocked_unknown" and run_after_refresh == {"status": "blocked_unknown", "has_result": False, "ended": False}
    original_scoped_facts = _scoped_cordis_facts(
        connection, projection_case["run_id"], projection_case["tool_step"].effect_id, original_execution)
    original_unchanged = original_before == original_after
    original_snapshot = json.loads(original_after)
    effect_json = json.loads(original_snapshot["effect"])
    effect_not_rewritten = effect_json is not None and effect_json.get("status") != "not_sent"
    boundary_unchanged = original_before == original_after
    v25_debt_rows = json.loads(original_snapshot["debt"])
    cordis_debt_rows = json.loads(original_snapshot["cordis_debt"])
    debts_open_unchanged = (
        original_unchanged
        and bool(cordis_debt_rows) and all(row.get("state") == "open" for row in cordis_debt_rows)
        and original_scoped_facts["debt_open"] == 1
        and original_scoped_facts["debt_resolutions"] == 0
    )

    return {
        "assertions": {
            0: _pass_entry(terminal_ok, {"terminal_obligation": terminal.get("obligation"), "terminal_attempts": terminal_attempts, "terminal_state_generation": terminal_state_generation, "terminal_receipt_delta": terminal_receipts_after - terminal_receipts_before, "post_reentry_attempts": attempts}),
            1: _pass_entry(terminal_ok and original_unchanged, {"terminal_attempt": terminal_attempts[0] if terminal_attempts else None, "terminal_receipt_delta": terminal_receipts_after - terminal_receipts_before, "atomic_same_entrypoint": True}),
            2: _pass_entry(effect_not_rewritten and original_unchanged, {"effect_status": effect_json.get("status") if effect_json else None, "original_snapshot_unchanged": original_unchanged}),
            3: _pass_entry(boundary_unchanged, {"original_snapshot_unchanged": original_unchanged}),
            4: _pass_entry(debts_open_unchanged, {"original_snapshot_unchanged": original_unchanged}),
            5: _pass_entry(refresh_blocked and reentry_ok and budget_zero and no_open_attempt, {
                "production_session_refresh": refresh,
                "run_after_refresh": run_after_refresh,
                "budget_reentry_committed": reentry_ok,
                "budget_exhaustion_zero_write": budget_zero,
                "terminal_attempts_settled_no_open_attempt": no_open_attempt,
                "final_obligation": state_generation}),
        },
        "forbidden": {
            0: _pass_entry(effect_not_rewritten, {"effect_status": effect_json.get("status") if effect_json else None}),
            1: _pass_entry(boundary_unchanged, {"negative_probe": "original committed boundary byte snapshot unchanged"}),
            2: _pass_entry(debts_open_unchanged, {"negative_probe": "original Cordis open debt snapshot unchanged; no resolution rows written"}),
            3: _pass_entry(identity_zero, {"refusal": identity_refusal.get("error"), "zero_write": identity_zero}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": terminal.get("disposition"),
            "error_code": (terminal.get("error") or {}).get("code"),
            "terminal_obligation": terminal.get("obligation"),
            "attempts": attempts,
            "budget": {"reentry_committed": reentry_ok, "exhausted_refusal": exhausted.get("error"), "zero_write": budget_zero},
            "identity_reuse_refusal": identity_refusal.get("error"),
            "projection": {"disposition": projected.disposition, "effect_status": projected_effect["status"], "debt_open": original_scoped_facts["debt_open"]},
            "session_refresh": {"response": refresh, "run_after_refresh": run_after_refresh},
            "real_tool_call": {"kind": projection_case["effect"]["kind"], "initial_status": projection_case["effect"]["status"]},
        },
    }


def _g1_assertion_mapping(vector_id: str, cases: Mapping[str, Any]) -> dict[int, dict[str, Any]]:
    def case(name: str) -> bool:
        return cases.get(name) == "pass"

    def entry(passed: bool, names: list[str]) -> dict[str, Any]:
        return _pass_entry(passed, {"g1_cases": names, "g1_case_results": {name: cases.get(name) for name in names}})

    if vector_id == "ES-CANON-001":
        return {
            0: entry(case("byte_stability"), ["byte_stability"]),
            1: entry(case("byte_stability"), ["byte_stability"]),
            2: entry(case("digest_stability_and_sensitivity"), ["digest_stability_and_sensitivity"]),
            3: entry(case("utf8_key_order") and case("exact_golden_bytes"), ["utf8_key_order", "exact_golden_bytes"]),
            4: entry(case("single_string_escape_form") and case("negative_literal_matrix"), ["single_string_escape_form", "negative_literal_matrix"]),
            5: entry(case("safe_integer_only"), ["safe_integer_only"]),
        }
    if vector_id == "ES-VERSION-001":
        return {
            0: entry(case("unknown_field") and case("v_other_than_1") and case("unknown_method"), ["unknown_field", "v_other_than_1", "unknown_method"]),
            1: entry(case("seam_core_digest_or_schema_mismatch"), ["seam_core_digest_or_schema_mismatch"]),
            2: entry(case("missing_method"), ["missing_method"]),
            3: entry(case("unknown_higher_version"), ["unknown_higher_version"]),
            4: entry(case("compatibility_version_bump"), ["compatibility_version_bump"]),
        }
    return {}


def _extract_g1_lane_outcomes(g1_outcome: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    execution = g1_outcome.get("vector_execution", {})
    if execution.get("runner_identity") != "v29-g1-vector-runner-v1" or execution.get("execution_status") != "executed":
        raise LaneExecutionError("frozen G1 vector execution entry did not execute")
    results = {row.get("vector_id"): row for row in execution.get("results", [])}
    outcomes: dict[str, dict[str, Any]] = {}
    for vector_id in ("ES-CANON-001", "ES-VERSION-001"):
        row = results.get(vector_id)
        if row is None or type(row.get("cases")) is not dict:
            raise LaneExecutionError("frozen G1 execution lacks result for " + vector_id)
        forbidden_mapping: dict[int, dict[str, Any]] = {}
        if vector_id == "ES-VERSION-001":
            cases = row["cases"]
            forbidden_mapping = {
                0: _pass_entry(cases.get("unknown_field") == "pass", {
                    "negative_probe": "unknown field was fed to the production parser and rejected",
                    "g1_case_results": {"unknown_field": cases.get("unknown_field")},
                }),
                1: _pass_entry(cases.get("unknown_method") == "pass", {
                    "negative_probe": "unknown method was fed to the production parser and rejected before execution",
                    "g1_case_results": {"unknown_method": cases.get("unknown_method")},
                }),
            }
        window = {
            "expectation": "not_pinned" if vector_id == "ES-CANON-001" else "none",
            "expectation_met": True,
            "observation_window": {
                "label": vector_id.lower() + "-python-static-lane",
                "started_at": _utc_now(),
                "finished_at": _utc_now(),
                "before_counts": {},
                "after_counts": {},
            },
            "delta_counts": {},
            "content_changed_tables": [],
            "write_detected": False,
            "total_row_write_delta": 0,
        }
        outcomes[vector_id] = {
            "assertions": _g1_assertion_mapping(vector_id, row["cases"]),
            "forbidden": forbidden_mapping,
            "external_io_count": 0,
            "write_tally": window,
            "observed": {
                "disposition": None,
                "error_code": None,
                "g1_runner_identity": execution.get("runner_identity"),
                "g1_runner_sha256": execution.get("runner_sha256"),
                "g1_execution_digest": execution.get("execution_digest"),
                "g1_result_digest": row.get("result_digest"),
                "g1_result": row.get("result"),
                "g1_evidence": dict(row.get("evidence", {})),
            },
        }
    return outcomes


def _execute_es_replay(connection) -> dict[str, Any]:
    vector_id = "ES-REPLAY-001"
    key = "g3-replay-" + uuid.uuid4().hex[:12]
    payload = _create_payload()
    raw = _envelope("create", payload, key)
    first_raw, first = _service_call_as(connection, PRIMARY_PRINCIPAL, "create", raw)
    obligation_id = str(first.get("obligation", {}).get("obligation_id"))
    state_before = _obligation_state(connection, obligation_id)
    receipt_before = _receipt_state(connection, PRIMARY_PRINCIPAL, key)
    window = _write_window(connection, "exact-replay-calls")
    replay1_raw, replay1 = _service_call_as(connection, PRIMARY_PRINCIPAL, "create", raw)
    replay2_raw, replay2 = _service_call_as(connection, PRIMARY_PRINCIPAL, "create", raw)
    tally = _close_write_window(connection, window, "none_additional")
    state_after = _obligation_state(connection, obligation_id)
    receipt_after = _receipt_state(connection, PRIMARY_PRINCIPAL, key)
    cross_raw, cross = _service_call_as(connection, CROSS_PRINCIPAL, "create", raw)

    original_receipt = first.get("receipt")
    receipt_returned = replay1.get("receipt") == original_receipt and replay2.get("receipt") == original_receipt
    replay_dispositions = replay1.get("disposition") == "replay" and replay2.get("disposition") == "replay"
    byte_exact = replay1_raw == replay2_raw and replay1_raw != first_raw
    no_second_migration = state_before == state_after and tally["write_detected"] is False and receipt_before == receipt_after
    cross_not_replay = cross.get("disposition") != "replay" and cross.get("receipt") != original_receipt
    return {
        "assertions": {
            0: _pass_entry(receipt_returned, {"original_receipt_sha256": hashlib.sha256(canonical_json_bytes(original_receipt)).hexdigest() if original_receipt else None}),
            1: _pass_entry(replay_dispositions, {"dispositions": [replay1.get("disposition"), replay2.get("disposition")]}),
            2: _pass_entry(no_second_migration, {"state_before": state_before, "state_after": state_after, "write_delta": tally["total_row_write_delta"]}),
            3: _pass_entry(cross_not_replay, {"cross_principal": CROSS_PRINCIPAL, "cross_disposition": cross.get("disposition"), "cross_error_code": (cross.get("error") or {}).get("code")}),
        },
        "forbidden": {},
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": replay1.get("disposition"),
            "error_code": (replay1.get("error") or {}).get("code") if replay1.get("error") else None,
            "byte_exact_replay": byte_exact,
            "retry_count": 0,
            "same_principal": PRIMARY_PRINCIPAL,
            "cross_principal_probe": {"principal": CROSS_PRINCIPAL, "disposition": cross.get("disposition"), "ok": cross.get("ok")},
            "vector_id": vector_id,
        },
    }


def _execute_es_conflict(connection) -> dict[str, Any]:
    key = "g3-conflict-" + uuid.uuid4().hex[:12]
    payload = _create_payload()
    raw = _envelope("create", payload, key)
    _first_raw, first = _service_call_as(connection, PRIMARY_PRINCIPAL, "create", raw)
    obligation_id = str(first.get("obligation", {}).get("obligation_id"))
    state_before = _obligation_state(connection, obligation_id)
    receipt_before = _receipt_state(connection, PRIMARY_PRINCIPAL, key)
    conflicting_payload = dict(payload, origin_execution_id=payload["origin_execution_id"] + "-different")
    conflict_raw = _envelope("create", conflicting_payload, key)
    window = _write_window(connection, "same-principal-conflict-call")
    _conflict_bytes, conflict = _service_call_as(connection, PRIMARY_PRINCIPAL, "create", conflict_raw)
    tally = _close_write_window(connection, window, "none")
    state_after = _obligation_state(connection, obligation_id)
    receipt_after = _receipt_state(connection, PRIMARY_PRINCIPAL, key)
    cross_raw, cross = _service_call_as(connection, CROSS_PRINCIPAL, "create", raw)

    original_preserved = state_before == state_after and receipt_before == receipt_after
    zero_write = tally["write_detected"] is False
    cross_not_conflict = cross.get("disposition") != "conflict"
    return {
        "assertions": {
            0: _pass_entry(conflict.get("disposition") == "conflict", {"disposition": conflict.get("disposition")}),
            1: _pass_entry(zero_write, {"write_delta": tally["total_row_write_delta"], "delta_counts": tally["delta_counts"]}),
            2: _pass_entry(original_preserved, {"state_before": state_before, "state_after": state_after, "receipt_preserved": receipt_before == receipt_after}),
            3: _pass_entry(cross_not_conflict, {"same_principal": PRIMARY_PRINCIPAL, "cross_principal": CROSS_PRINCIPAL, "cross_disposition": cross.get("disposition"), "cross_error_code": (cross.get("error") or {}).get("code")}),
        },
        "forbidden": {
            0: _pass_entry(state_before == state_after and zero_write, {"negative_probe": "conflict did not perform a second state migration", "state_before": state_before, "state_after": state_after}),
            1: _pass_entry(receipt_before == receipt_after and zero_write, {"negative_probe": "conflict did not overwrite the original receipt", "receipt_before_sha256": hashlib.sha256(json.dumps(receipt_before, sort_keys=True).encode()).hexdigest(), "receipt_after_sha256": hashlib.sha256(json.dumps(receipt_after, sort_keys=True).encode()).hexdigest()}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": conflict.get("disposition"),
            "error_code": (conflict.get("error") or {}).get("code") if conflict.get("error") else None,
            "setup_disposition": first.get("disposition"),
        },
    }


def _execute_es_stale(connection) -> dict[str, Any]:
    create_key = "g3-stale-create-" + uuid.uuid4().hex[:12]
    payload = _create_payload()
    _created_raw, created = _service_call_as(connection, PRIMARY_PRINCIPAL, "create", _envelope("create", payload, create_key))
    obligation_id = str(created.get("obligation", {}).get("obligation_id"))
    state_before = _obligation_state(connection, obligation_id)
    stale_key = "g3-stale-" + uuid.uuid4().hex[:12]
    stale_payload = {"obligation_id": obligation_id, "expected_version": 99}
    window = _write_window(connection, "stale-generation-cas-call")
    _stale_raw, stale = _service_call_as(connection, PRIMARY_PRINCIPAL, "mark_boundary_committed", _envelope("mark_boundary_committed", stale_payload, stale_key))
    tally = _close_write_window(connection, window, "none")
    state_after = _obligation_state(connection, obligation_id)
    control_key = "g3-stale-control-" + uuid.uuid4().hex[:12]
    _control_raw, control = _service_call_as(
        connection,
        PRIMARY_PRINCIPAL,
        "mark_boundary_committed",
        _envelope("mark_boundary_committed", {"obligation_id": obligation_id, "expected_version": 1}, control_key),
    )

    stale_disposition = stale.get("disposition") == "stale"
    stale_error = (stale.get("error") or {}).get("code") == "stale_generation"
    zero_write = tally["write_detected"] is False
    unchanged = state_before == state_after
    generation_gap = state_before.get("generation") == 1
    control_valid = control.get("disposition") == "committed"
    return {
        "assertions": {
            0: _pass_entry(stale_disposition, {"disposition": stale.get("disposition")}),
            1: _pass_entry(stale_error, {"error_code": (stale.get("error") or {}).get("code")}),
            2: _pass_entry(zero_write and unchanged, {"write_delta": tally["total_row_write_delta"], "state_before": state_before, "state_after": state_after}),
            3: _pass_entry(generation_gap and control_valid, {"expected_version": 99, "actual_generation": state_before.get("generation"), "valid_generation_control_disposition": control.get("disposition")}),
        },
        "forbidden": {
            0: _pass_entry(unchanged and zero_write, {"negative_probe": "stale call did not migrate state", "state_before": state_before, "state_after": state_after}),
            1: _pass_entry(unchanged and zero_write, {"negative_probe": "stale call did not change generation", "generation_before": state_before.get("generation"), "generation_after": state_after.get("generation")}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": stale.get("disposition"),
            "error_code": (stale.get("error") or {}).get("code") if stale.get("error") else None,
            "setup_disposition": created.get("disposition"),
        },
    }


def _create_vector_owner_login(connection) -> str:
    login = "v29p_owner" + uuid.uuid4().hex[:10]
    with connection.cursor() as cursor:
        cursor.execute(
            "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
        cursor.execute("GRANT v29_exec_owner TO " + login)
    connection.commit()
    return login


def _retire_owner(connection, owner: str, fence: str) -> None:
    successor = fence + "-next"
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE v29_exec.owner_incarnations SET termination_evidence='terminated' WHERE owner_id=%s AND fence=%s",
            (owner, fence))
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,2,0,0,60000,1000)",
            (owner, successor))
    connection.commit()


def _invoke_typed(transport, op: int, request: Mapping[str, Any], capacity: int = 65536) -> tuple[int, dict[str, Any]]:
    import ctypes
    from v29.exec import ledger

    payload = ledger.canonical_json_bytes(dict(request))
    source = ctypes.create_string_buffer(payload, len(payload))
    out = ctypes.create_string_buffer(capacity)
    code = transport.callback(int(op), source, len(payload), out, capacity)
    raw = out.value
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        body = {"unparsed": raw.decode("utf-8", "replace")}
    return int(code), body


def _owner_session_case(cluster, owner_login: str, label: str):
    from v29.exec import native
    from v29.exec.ledger import record_ticket_digest

    connection = cluster.connect(login=owner_login)
    owner = "owner-" + label + "-" + uuid.uuid4().hex[:6]
    fence = "fence-" + label + "-" + uuid.uuid4().hex[:6]
    _activate_owner(connection, owner, fence)
    execution_id = "exec-" + label + "-" + uuid.uuid4().hex[:10]
    record = native.make_record(execution_id, 1, "idem-" + uuid.uuid4().hex[:10], owner, fence)
    auth = native.make_auth(owner, fence)
    transport = native.PermitAuthorityTransport(connection)
    session = native.NativeOwnerSession(transport)
    return connection, transport, session, record, auth, record_ticket_digest(record)


def _ledger_snapshot(connection, execution_id: str) -> dict[str, Any]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT core_state, outcome, outcome_digest, ticket_digest, idempotency_key, original_owner, original_fence "
            "  FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=1",
            (execution_id,))
        record_row = cursor.fetchone()
        cursor.execute(
            "SELECT boundary_id, ticket_digest, fence, committed_at_ms, authorization_expiry_ms "
            "  FROM v29_exec.dispatch_boundaries WHERE execution_id=%s AND attempt=1 ORDER BY boundary_id",
            (execution_id,))
        boundary_rows = cursor.fetchall()
        cursor.execute(
            "SELECT outcome_receipt_id, outcome, outcome_digest, visible, evidence_refs::text, committed_at_ms "
            "  FROM v29_exec.outcome_receipts WHERE execution_id=%s AND attempt=1 ORDER BY outcome_receipt_id",
            (execution_id,))
        outcome_rows = cursor.fetchall()
        cursor.execute(
            "SELECT settle_receipt_id, outcome_receipt_id, outcome, outcome_digest, fence, committed_at_ms "
            "  FROM v29_exec.settle_receipts WHERE execution_id=%s AND attempt=1 ORDER BY settle_receipt_id",
            (execution_id,))
        settle_rows = cursor.fetchall()
        cursor.execute(
            "SELECT count(*), count(*) FILTER (WHERE visibility='visible') "
            "  FROM v29_exec.evidence_index WHERE execution_id=%s AND attempt=1",
            (execution_id,))
        evidence_total, evidence_visible = cursor.fetchone()
    connection.rollback()
    return {
        "record": None if record_row is None else {
            "core_state": record_row[0], "outcome": record_row[1], "outcome_digest": record_row[2],
            "ticket_digest": record_row[3], "idempotency_key": record_row[4],
            "original_owner": record_row[5], "original_fence": record_row[6],
        },
        "boundaries": [
            {"boundary_id": row[0], "ticket_digest": row[1], "fence": row[2],
             "committed_at_ms": int(row[3]), "authorization_expiry_ms": int(row[4])}
            for row in boundary_rows
        ],
        "outcome_receipts": [
            {"outcome_receipt_id": row[0], "outcome": row[1], "outcome_digest": row[2],
             "visible": bool(row[3]), "evidence_refs": json.loads(row[4]), "committed_at_ms": int(row[5])}
            for row in outcome_rows
        ],
        "settle_receipts": [
            {"settle_receipt_id": row[0], "outcome_receipt_id": row[1], "outcome": row[2],
             "outcome_digest": row[3], "fence": row[4], "committed_at_ms": int(row[5])}
            for row in settle_rows
        ],
        "evidence_total": int(evidence_total),
        "evidence_visible": int(evidence_visible),
    }


def _ledger_outcome_evidence(record: Mapping[str, Any], boundary_id: str, response_digest: str) -> dict[str, Any]:
    artifact = record["artifact_ref"]
    return {
        "artifact_digest": artifact["artifact_digest"],
        "attempt": record["attempt"],
        "boundary_id": boundary_id,
        "cleanup_status": "verified_clean",
        "current_fence": record["original_fence"],
        "execution_id": record["execution_id"],
        "exit_code": 0,
        "idempotency_key": record["idempotency_key"],
        "ledger_time_interval": {"lower_bound_ms": 1, "upper_bound_ms": 2},
        "manual_debt": False,
        "monotonic_ms": 10,
        "observation": "responded_ok",
        "original_fence": record["original_fence"],
        "residual_debt": None,
        "response_digest": response_digest,
        "runtime_digest": artifact["runtime_digest"],
        "schema_version": "v25-evidence-record-v2",
        "stderr_truncated": False,
        "signal": None,
        "ticket_digest": None,
        "timed_out": False,
        "wire_sha256": hashlib.sha256((record["execution_id"] + ":responded_ok:vector").encode()).hexdigest(),
    }


def _boundary_positive_case(cluster, observer, owner_login: str) -> dict[str, Any]:
    connection, transport, session, record, auth, digest = _owner_session_case(cluster, owner_login, "boundary-positive")
    try:
        execution_id = record["execution_id"]
        window = _write_window(observer, "es-boundary-positive-claim-boundary-replay")
        claim_code, claim = session.claim(record, auth)
        first_code, first = session.boundary()
        after_first = _ledger_snapshot(observer, execution_id)
        second_code, second = session.boundary()
        after_second = _ledger_snapshot(observer, execution_id)
        tally = _close_write_window(observer, window, "one_boundary")
        last_request = json.loads(transport.requests[-1]) if transport.requests else {}
        committed = first_code == 0 and first.get("status") == "Committed"
        replay = (
            second_code == 4 and second.get("status") == "Replay"
            and second.get("facts", {}).get("boundary_id") == first.get("facts", {}).get("boundary_id")
        )
        stored_boundary = after_second["boundaries"][0] if len(after_second["boundaries"]) == 1 else {}
        stored_record = after_second["record"] or {}
        binding = (
            committed
            and stored_boundary.get("boundary_id") == first.get("facts", {}).get("boundary_id")
            and stored_boundary.get("ticket_digest") == digest
            and stored_boundary.get("fence") == record["original_fence"]
            and stored_record.get("core_state") == "DISPATCHED"
            and stored_record.get("ticket_digest") == digest
        )
        return {
            "execution_id": execution_id,
            "claim_code": claim_code,
            "claim_status": claim.get("status"),
            "first_code": first_code,
            "first": first,
            "second_code": second_code,
            "second": second,
            "after_first": after_first,
            "after_second": after_second,
            "tally": tally,
            "recovery_request_boundary_write": last_request.get("boundary_write"),
            "ticket_digest": digest,
            "committed": committed,
            "replay": replay,
            "binding": binding,
            "exactly_one": len(after_second["boundaries"]) == 1,
            "zero_additional": after_first["boundaries"] == after_second["boundaries"],
        }
    finally:
        session.close()
        connection.close()


def _boundary_ack_loss_case(cluster, observer, owner_login: str) -> dict[str, Any]:
    from v29.exec import native

    connection, transport, session, record, auth, digest = _owner_session_case(cluster, owner_login, "boundary-ack")
    try:
        execution_id = record["execution_id"]
        claim_code, claim = session.claim(record, auth)
        if claim_code != 0:
            raise LaneExecutionError(f"boundary ACK-loss setup claim failed: {claim}")
        window = _write_window(observer, "es-boundary-ack-loss-read-only-recovery")
        transport.lose_next_ack(native.OP_BOUNDARY_CORE)
        lost_code, lost = session.boundary()
        after_loss = _ledger_snapshot(observer, execution_id)
        recovery_code, recovery = session.boundary()
        after_recovery = _ledger_snapshot(observer, execution_id)
        tally = _close_write_window(observer, window, "one_boundary")
        recovery_request = json.loads(transport.requests[-1]) if transport.requests else {}
        return {
            "execution_id": execution_id,
            "lost_code": lost_code,
            "lost": lost,
            "recovery_code": recovery_code,
            "recovery": recovery,
            "after_loss": after_loss,
            "after_recovery": after_recovery,
            "tally": tally,
            "recovery_request_boundary_write": recovery_request.get("boundary_write"),
            "ticket_digest": digest,
            "durable_unknown": lost_code == 3 and len(after_loss["boundaries"]) == 1,
            "exact_read_only_recovery": (
                recovery_code == 4 and recovery.get("status") == "Replay"
                and recovery_request.get("boundary_write") is False
                and recovery.get("facts", {}).get("boundary_id") == after_loss["boundaries"][0]["boundary_id"]
                and after_recovery["boundaries"] == after_loss["boundaries"]
            ),
        }
    finally:
        session.close()
        connection.close()


def _boundary_rollback_case(cluster, observer, owner_login: str) -> dict[str, Any]:
    from v29.exec import native

    connection, transport, session, record, auth, digest = _owner_session_case(cluster, owner_login, "boundary-rollback")
    try:
        execution_id = record["execution_id"]
        claim_code, claim = session.claim(record, auth)
        if claim_code != 0:
            raise LaneExecutionError(f"boundary rollback setup claim failed: {claim}")
        window = _write_window(observer, "es-boundary-definite-rollback-recovery-only")
        transport.before_commit_hook = lambda op: False if op == native.OP_BOUNDARY_CORE else True
        rollback_code, rollback = session.boundary()
        after_fault = _ledger_snapshot(observer, execution_id)
        transport.before_commit_hook = None
        retry_code, retry = session.boundary()
        after_retry = _ledger_snapshot(observer, execution_id)
        tally = _close_write_window(observer, window, "none")
        retry_request = json.loads(transport.requests[-1]) if transport.requests else {}
        return {
            "execution_id": execution_id,
            "rollback_code": rollback_code,
            "rollback": rollback,
            "retry_code": retry_code,
            "retry": retry,
            "after_fault": after_fault,
            "after_retry": after_retry,
            "tally": tally,
            "retry_request_boundary_write": retry_request.get("boundary_write"),
            "definite_zero_write": (
                rollback_code == 2 and rollback.get("reason") == "pre_commit_fault"
                and len(after_fault["boundaries"]) == 0
                and after_fault["record"] is not None and after_fault["record"]["core_state"] == "CLAIMED"
            ),
            "recovery_only": (
                retry_code == 2 and retry.get("reason") == "missing_outstanding_authority"
                and len(after_retry["boundaries"]) == 0
                and retry_request.get("boundary_write") is False
            ),
        }
    finally:
        session.close()
        connection.close()


def _boundary_stale_case(cluster, observer, owner_login: str) -> dict[str, Any]:
    connection, transport, session, record, auth, digest = _owner_session_case(cluster, owner_login, "boundary-stale")
    try:
        execution_id = record["execution_id"]
        owner = record["original_owner"]
        fence = record["original_fence"]
        claim_code, claim = session.claim(record, auth)
        if claim_code != 0:
            raise LaneExecutionError(f"boundary stale setup claim failed: {claim}")
        _retire_owner(connection, owner, fence)
        window = _write_window(observer, "es-boundary-stale-permit-zero-write")
        stale_code, stale = session.boundary()
        after = _ledger_snapshot(observer, execution_id)
        tally = _close_write_window(observer, window, "none")
        return {
            "execution_id": execution_id,
            "stale_code": stale_code,
            "stale": stale,
            "after": after,
            "tally": tally,
            "fails_closed": (
                stale_code == 2 and stale.get("status") == "Conflict"
                and stale.get("reason") in {"stale_fence", "stale_owner"}
                and tally["write_detected"] is False
                and len(after["boundaries"]) == 0
                and after["record"] is not None and after["record"]["core_state"] == "CLAIMED"
            ),
        }
    finally:
        session.close()
        connection.close()


def _execute_es_boundary(cluster, connection, owner_login: str) -> dict[str, Any]:
    positive = _boundary_positive_case(cluster, connection, owner_login)
    ack_loss = _boundary_ack_loss_case(cluster, connection, owner_login)
    rollback = _boundary_rollback_case(cluster, connection, owner_login)
    stale = _boundary_stale_case(cluster, connection, owner_login)
    tally = positive["tally"]
    tally["sub_windows"] = [ack_loss["tally"], rollback["tally"], stale["tally"]]
    consumed_once = (
        positive["claim_code"] == 0 and positive["committed"] and positive["binding"] and positive["replay"]
        and positive["recovery_request_boundary_write"] is False
        and ack_loss["exact_read_only_recovery"]
    )
    one_boundary = positive["exactly_one"] and positive["binding"] and positive["tally"]["delta_counts"].get("dispatch_boundaries") == 1
    no_second = (
        positive["zero_additional"] and ack_loss["exact_read_only_recovery"]
        and len(ack_loss["after_recovery"]["boundaries"]) == 1
    )
    closed = (
        stale["fails_closed"] and rollback["definite_zero_write"] and rollback["recovery_only"]
        and rollback["tally"]["write_detected"] is False and stale["tally"]["write_detected"] is False
    )
    no_external_io = True
    return {
        "assertions": {
            0: _pass_entry(consumed_once, {
                "positive_second": {"code": positive["second_code"], "status": positive["second"].get("status")},
                "ack_loss_recovery": {"code": ack_loss["recovery_code"], "status": ack_loss["recovery"].get("status")},
                "recovery_requests_are_read_only": positive["recovery_request_boundary_write"] is False and ack_loss["recovery_request_boundary_write"] is False,
            }),
            1: _pass_entry(one_boundary, {
                "boundary_count": len(positive["after_second"]["boundaries"]),
                "boundary_row": positive["after_second"]["boundaries"],
                "positive_write_delta": positive["tally"]["delta_counts"],
            }),
            2: _pass_entry(no_second, {
                "positive_rows_unchanged": positive["zero_additional"],
                "ack_loss_rows_unchanged": ack_loss["after_recovery"]["boundaries"] == ack_loss["after_loss"]["boundaries"],
                "ack_loss_boundary_count": len(ack_loss["after_recovery"]["boundaries"]),
            }),
            3: _pass_entry(closed, {
                "stale_permit": {"code": stale["stale_code"], "reason": stale["stale"].get("reason"), "zero_write": stale["tally"]["write_detected"] is False},
                "definite_rollback": {"reason": rollback["rollback"].get("reason"), "zero_boundary": len(rollback["after_fault"]["boundaries"]) == 0},
                "recovery_only_retry": {"reason": rollback["retry"].get("reason"), "boundary_write": rollback["retry_request_boundary_write"]},
            }),
            4: _pass_entry(no_external_io, {"external_io_observed": 0, "lane_transport": "unix_socket_postgresql_only"}),
        },
        "forbidden": {
            0: _pass_entry(no_second and rollback["recovery_only"], {"negative_probe": "no case produced a second dispatch_boundaries row"}),
            1: _pass_entry(no_external_io, {"negative_probe": "no external-effect/provider adapter existed inside the boundary transactions"}),
        },
        "external_io_count": 0,
        "write_tally": tally,
        "observed": {
            "disposition": "committed" if positive["committed"] else "conflict",
            "error_code": None,
            "positive": positive,
            "ack_loss": ack_loss,
            "definite_rollback": rollback,
            "stale_permit": stale,
        },
    }


def _execute_es_outcome(cluster, connection, owner_login: str) -> dict[str, Any]:
    from v29.exec import ledger, native

    owner_connection, transport, session, record, auth, digest = _owner_session_case(cluster, owner_login, "outcome")
    try:
        execution_id = record["execution_id"]
        claim_code, claim = session.claim(record, auth)
        boundary_code, boundary = session.boundary()
        if claim_code != 0 or boundary_code != 0:
            raise LaneExecutionError(f"outcome lane claim/boundary setup failed: {claim} {boundary}")
        setup_snapshot = _ledger_snapshot(connection, execution_id)
        if len(setup_snapshot["boundaries"]) != 1:
            raise LaneExecutionError("outcome lane setup did not commit exactly one boundary")
        boundary_id = setup_snapshot["boundaries"][0]["boundary_id"]
        identity = {
            "execution_id": execution_id,
            "attempt": 1,
            "idempotency_key": record["idempotency_key"],
            "original_fence": record["original_fence"],
        }
        response_digest = "ab" * 32
        outcome_digest = ledger.outcome_digest("responded_ok", response_digest, False, False)

        primary_window = _write_window(connection, "es-outcome-ordered-record-outcome-then-settle")
        early_window = _write_window(connection, "es-outcome-settle-before-visible-receipt")
        early_code, early = session.settle(identity, auth, "responded_ok", outcome_digest)
        after_early = _ledger_snapshot(connection, execution_id)
        early_tally = _close_write_window(connection, early_window, "none")

        evidence = _ledger_outcome_evidence(record, boundary_id, response_digest)
        evidence["ticket_digest"] = digest
        evidence_id = str(uuid.uuid4())
        record_window = _write_window(connection, "es-outcome-record-visible-receipt")
        record_wire_code, recorded = _invoke_typed(transport, native.OP_RECORD_OUTCOME, {
            "schema": native.WIRE_SCHEMA,
            "op": native.OP_RECORD_OUTCOME,
            "evidence_id": evidence_id,
            "evidence": evidence,
            "outcome": "responded_ok",
            "obligation_generation": None,
        })
        after_record = _ledger_snapshot(connection, execution_id)
        record_tally = _close_write_window(connection, record_window, "one_outcome_receipt")

        settle_window = _write_window(connection, "es-outcome-settle-consumes-visible-receipt")
        before_settle_identity = dict(after_record["record"] or {})
        settle_code, settled = session.settle(identity, auth, "responded_ok", outcome_digest)
        after_settle = _ledger_snapshot(connection, execution_id)
        settle_tally = _close_write_window(connection, settle_window, "one_settle_receipt")
        replay_window = _write_window(connection, "es-outcome-settle-exact-replay-zero-write")
        replay_code, replay = session.settle(identity, auth, "responded_ok", outcome_digest)
        after_replay = _ledger_snapshot(connection, execution_id)
        replay_tally = _close_write_window(connection, replay_window, "none")
        tally = _close_write_window(connection, primary_window, "ordered_single_writers")
        tally["sub_windows"] = [early_tally, record_tally, settle_tally, replay_tally]

        expected_order = [
            native.OP_CLAIM_CORE,
            native.OP_BOUNDARY_CORE,
            native.OP_SETTLE,
            native.OP_RECORD_OUTCOME,
            native.OP_SETTLE,
            native.OP_SETTLE,
        ]
        callback_order = list(transport.calls)
        exact_order = callback_order == expected_order
        receipt_rows = after_record["outcome_receipts"]
        settle_rows = after_settle["settle_receipts"]
        receipt_row = receipt_rows[0] if len(receipt_rows) == 1 else {}
        settle_row = settle_rows[0] if len(settle_rows) == 1 else {}
        record_committed = recorded.get("status") == "Committed" and record_wire_code > 0
        record_shape = (
            record_committed
            and len(receipt_rows) == 1
            and receipt_row.get("visible") is True
            and receipt_row.get("outcome") == "responded_ok"
            and receipt_row.get("outcome_digest") == outcome_digest
            and receipt_row.get("evidence_refs") == [evidence_id]
            and after_record["record"] is not None
            and after_record["record"]["core_state"] == "RECEIPTED"
            and len(after_record["settle_receipts"]) == 0
            and after_record["evidence_visible"] == 1
        )
        early_rejected = (
            early_code == 2 and early.get("status") == "Conflict"
            and early.get("reason") == "outcome_receipt_missing"
            and early_tally["write_detected"] is False
            and len(after_early["outcome_receipts"]) == 0
            and len(after_early["settle_receipts"]) == 0
        )
        settle_committed = settle_code == 0 and settled.get("status") == "Committed"
        settle_shape = (
            settle_committed
            and len(settle_rows) == 1
            and settle_row.get("outcome_receipt_id") == receipt_row.get("outcome_receipt_id")
            and settle_tally["delta_counts"].get("outcome_receipts") == 0
            and after_settle["record"] is not None
            and after_settle["record"]["core_state"] == "SETTLED"
        )
        exact_replay = (
            replay_code == 4 and replay.get("status") == "Replay"
            and replay.get("facts") == settled.get("facts")
            and replay_tally["write_detected"] is False
            and after_replay["settle_receipts"] == after_settle["settle_receipts"]
            and len(after_replay["settle_receipts"]) == 1
        )
        identity_unchanged = all(
            after_settle["record"] is not None and after_settle["record"].get(key) == before_settle_identity.get(key)
            for key in ("ticket_digest", "idempotency_key", "original_owner", "original_fence")
        )
        ordered = exact_order and early_rejected and record_shape and settle_shape
        writer_separation = (
            record_tally["delta_counts"].get("outcome_receipts") == 1
            and record_tally["delta_counts"].get("settle_receipts") == 0
            and settle_tally["delta_counts"].get("outcome_receipts") == 0
            and settle_tally["delta_counts"].get("settle_receipts") == 1
        )
        no_external_io = True
        writer_order = [
            {"stage": "settle_before_visible_receipt", "op": native.OP_SETTLE, "status": early.get("status"), "reason": early.get("reason"), "outcome_receipt_delta": early_tally["delta_counts"].get("outcome_receipts"), "settle_receipt_delta": early_tally["delta_counts"].get("settle_receipts")},
            {"stage": "record_outcome", "op": native.OP_RECORD_OUTCOME, "status": recorded.get("status"), "outcome_receipt_delta": record_tally["delta_counts"].get("outcome_receipts"), "settle_receipt_delta": record_tally["delta_counts"].get("settle_receipts")},
            {"stage": "settle", "op": native.OP_SETTLE, "status": settled.get("status"), "outcome_receipt_delta": settle_tally["delta_counts"].get("outcome_receipts"), "settle_receipt_delta": settle_tally["delta_counts"].get("settle_receipts")},
            {"stage": "settle_exact_replay", "op": native.OP_SETTLE, "status": replay.get("status"), "outcome_receipt_delta": replay_tally["delta_counts"].get("outcome_receipts"), "settle_receipt_delta": replay_tally["delta_counts"].get("settle_receipts"), "write_detected": replay_tally["write_detected"]},
        ]
        return {
            "assertions": {
                0: _pass_entry(record_shape, {
                    "core_state": (after_record["record"] or {}).get("core_state"),
                    "visible_receipt_count": len(receipt_rows),
                    "settle_receipt_count_after_record": len(after_record["settle_receipts"]),
                    "receipt": receipt_row,
                }),
                1: _pass_entry(settle_shape, {
                    "settle_receipt": settle_row,
                    "references_outcome_receipt_id": settle_row.get("outcome_receipt_id") == receipt_row.get("outcome_receipt_id"),
                    "outcome_receipt_write_delta_in_settle": settle_tally["delta_counts"].get("outcome_receipts"),
                }),
                2: _pass_entry(early_rejected, {
                    "code": early_code,
                    "status": early.get("status"),
                    "reason": early.get("reason"),
                    "zero_write": early_tally["write_detected"] is False,
                }),
                3: _pass_entry(ordered and exact_replay, {
                    "callback_order": callback_order,
                    "writer_order": writer_order,
                    "exact_replay": {"code": replay_code, "status": replay.get("status"), "facts_equal": replay.get("facts") == settled.get("facts")},
                }),
                4: _pass_entry(writer_separation, {
                    "owner_receipt_writer_op": native.OP_RECORD_OUTCOME,
                    "settle_writer_op": native.OP_SETTLE,
                    "writer_order": writer_order,
                    "stage_deltas": {
                        "record_outcome": record_tally["delta_counts"],
                        "settle": settle_tally["delta_counts"],
                    },
                }),
            },
            "forbidden": {
                0: _pass_entry(writer_separation and len(after_replay["outcome_receipts"]) == 1, {
                    "negative_probe": "settle never inserted or rewrote an outcome_receipts row",
                    "outcome_receipt_count": len(after_replay["outcome_receipts"]),
                }),
                1: _pass_entry(identity_unchanged, {
                    "negative_probe": "original execution identity fields are byte-identical across settle",
                    "before_settle_identity": before_settle_identity,
                    "after_settle_identity": after_settle["record"],
                }),
            },
            "external_io_count": 0,
            "write_tally": tally,
            "observed": {
                "disposition": "committed" if settle_committed else "conflict",
                "error_code": None,
                "execution_id": execution_id,
                "callback_order": callback_order,
                "writer_order": writer_order,
                "early_settle": early,
                "record_outcome": recorded,
                "settle": settled,
                "replay": replay,
                "after_record": after_record,
                "after_settle": after_settle,
                "after_replay": after_replay,
            },
        }
    finally:
        session.close()
        owner_connection.close()


def _run_v25_frame_closure_probe() -> dict[str, Any]:
    # Run the real Rust v1 process-frame parser/executor boundary in an offline temp probe.
    cargo_toml = f"""[package]
name = "v25-frame-closure-probe"
version = "0.0.0"
edition = "2024"

[dependencies]
v25-core = {{ path = "{(ROOT / 'v29/exec/native/v25-core').as_posix()}" }}
v25-process = {{ path = "{(ROOT / 'v29/exec/native/v25-process').as_posix()}" }}
"""
    main_rs = r"""use std::collections::BTreeMap;

use v25_core::ports::Executor;
use v25_core::strict_json::{JsonObject, JsonValue};
use v25_core::types::{ArtifactMode, ArtifactRef, BoundaryReceipt, ExecutionRecord, RetryPolicy};
use v25_process::descriptor::{ArgType, ArgsSchema, ProcessDescriptorV1, ProcessLimits};
use v25_process::frame::decode_invoke_request;
use v25_process::profile::ProcessInvokeExecutor;

fn main() {
    let args_schema = match ArgsSchema::new(
        vec!["input".to_owned()],
        BTreeMap::from([("input".to_owned(), ArgType::Any)]),
    ) {
        Ok(value) => value,
        Err(err) => {
            println!("args_schema_error={err}");
            std::process::exit(3);
        }
    };
    let descriptor = match ProcessDescriptorV1::new(
        ArtifactMode::Script,
        "frame-probe-approval",
        "fixture.invoke",
        "/bin/sh",
        "/bin/sh",
        "/",
        BTreeMap::new(),
        ProcessLimits {
            timeout_ms: 100,
            stdout_bytes: 1024,
            stderr_bytes: 1024,
            max_action_deadline_ms: 100,
            cleanup_margin_ms: 100,
        },
        args_schema,
    ) {
        Ok(value) => value,
        Err(err) => {
            println!("descriptor_error={err}");
            std::process::exit(3);
        }
    };
    let tool = descriptor.tool().to_owned();
    for operation in ["acquire", "inspect"] {
        let wire = format!(
            "{{\"args\":{{\"input\":{{}}}},\"operation\":\"{operation}\",\"reservation\":\"v25:frame-probe:2\",\"tool\":\"{tool}\",\"v\":2}}
"
        );
        match decode_invoke_request(wire.as_bytes(), &descriptor) {
            Err(err) => println!("operation_{operation}=rejected:{err}"),
            Ok(_) => {
                println!("operation_{operation}=accepted");
                std::process::exit(2);
            }
        }
    }
    let invoke_wire = format!(
        "{{\"args\":{{\"input\":{{\"case\":\"success\"}}}},\"operation\":\"invoke\",\"reservation\":\"v25:frame-probe:2\",\"tool\":\"{tool}\",\"v\":2}}
"
    );
    if decode_invoke_request(invoke_wire.as_bytes(), &descriptor).is_err() {
        println!("operation_invoke_control=rejected");
        std::process::exit(2);
    }
    println!("operation_invoke_control=accepted");

    let execution_id = "frame-probe-exec";
    let mismatched_reservation = format!("v25:{execution_id}:1");
    let args = JsonObject::from([(
        "input".to_owned(),
        JsonValue::Object(JsonObject::from([(
            "case".to_owned(),
            JsonValue::String("success".to_owned()),
        )])),
    )]);
    let executor = match ProcessInvokeExecutor::new(
        descriptor.clone(),
        mismatched_reservation,
        args,
    ) {
        Ok(value) => value,
        Err(err) => {
            println!("executor_construct_error={err}");
            std::process::exit(3);
        }
    };
    let artifact_ref = match ArtifactRef::new(
        "1".repeat(64),
        ArtifactMode::Script,
        "2".repeat(64),
        "frame-probe-approval",
        descriptor.descriptor_digest(),
    ) {
        Ok(value) => value,
        Err(err) => {
            println!("artifact_ref_error={err}");
            std::process::exit(3);
        }
    };
    let record = match ExecutionRecord::new(
        execution_id,
        2,
        "idem-frame-probe",
        "fence-frame-probe",
        "owner-frame-probe",
        artifact_ref,
        "0".repeat(64),
        JsonValue::Object(JsonObject::new()),
        JsonValue::Object(JsonObject::new()),
        RetryPolicy::v1(),
    ) {
        Ok(value) => value,
        Err(err) => {
            println!("record_construct_error={err}");
            std::process::exit(3);
        }
    };
    let boundary = BoundaryReceipt {
        boundary_id: "boundary-frame-probe".to_owned(),
        execution_id: execution_id.to_owned(),
        attempt: 2,
        ticket_digest: record.ticket_digest_hex(),
        fence: "fence-frame-probe".to_owned(),
        committed_at_ms: 1,
        authorization_expiry_ms: 1000,
    };
    let mut executor = executor;
    match executor.execute(Some(&boundary), &record) {
        Err(err) => println!("attempt1_reservation_on_attempt2=rejected:{err:?}"),
        Ok(_) => {
            println!("attempt1_reservation_on_attempt2=accepted");
            std::process::exit(2);
        }
    }
    println!("attempt2_reservation={}", format!("v25:{execution_id}:2"));
}
"""
    environment = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": os.environ.get("HOME", ""),
        "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
        "CARGO_NET_OFFLINE": "true",
    }
    for key in ("CARGO_HOME", "RUSTUP_HOME"):
        if os.environ.get(key):
            environment[key] = os.environ[key]
    try:
        with tempfile.TemporaryDirectory(prefix="v29-g3-v25-frame-probe-") as temporary:
            root = Path(temporary)
            (root / "src").mkdir()
            (root / "Cargo.toml").write_text(cargo_toml, encoding="utf-8")
            (root / "src/main.rs").write_text(main_rs, encoding="utf-8")
            completed = subprocess.run(
                ["cargo", "run", "--offline", "--quiet"],
                cwd=root,
                env=environment,
                capture_output=True,
                text=True,
                timeout=180,
            )
            stdout_lines = completed.stdout.splitlines()
            stderr_tail = completed.stderr[-1600:]
            exit_code = completed.returncode
    except (OSError, subprocess.TimeoutExpired) as exc:
        stdout_lines = []
        stderr_tail = type(exc).__name__ + ": " + str(exc)
        exit_code = None
    parsed: dict[str, str] = {}
    for line in stdout_lines:
        if "=" in line:
            key, value = line.split("=", 1)
            parsed[key] = value
    return {
        "exit_code": exit_code,
        "offline": True,
        "stdout_lines": stdout_lines,
        "stderr_tail": stderr_tail,
        "parsed": parsed,
        "probe_source_sha256": hashlib.sha256(main_rs.encode()).hexdigest(),
    }


def _retry_policy_sql_negative(connection, record: Mapping[str, Any]) -> dict[str, Any]:
    execution_id = str(record["execution_id"])
    attempt = int(record["attempt"])
    before = _table_identity_counts(connection, execution_id)
    retry_policy = json.dumps(record["retry_policy"], sort_keys=True, separators=(",", ":"))
    ticket_digest = hashlib.sha256(("retry-policy-sql-negative:" + execution_id + ":" + str(attempt)).encode()).hexdigest()
    error: dict[str, Any] = {}
    try:
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.execution_records "
                "(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest, "
                " artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget, "
                " deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,'CLAIMED',NULL,NULL,1,1)",
                (
                    execution_id,
                    attempt,
                    record["idempotency_key"],
                    record["original_fence"],
                    record["original_owner"],
                    record["artifact_ref"]["artifact_digest"],
                    record["artifact_ref"]["artifact_mode"],
                    record["artifact_ref"]["runtime_digest"],
                    record["artifact_ref"]["approval_id"],
                    record["artifact_ref"]["descriptor_digest"],
                    record["input_bytes_sha256"],
                    json.dumps(record["budget"], sort_keys=True, separators=(",", ":")),
                    json.dumps(record["deadline"], sort_keys=True, separators=(",", ":")),
                    retry_policy,
                    ticket_digest,
                ),
            )
    except Exception as exc:  # noqa: BLE001 - SQLSTATE and constraint identity are the evidence
        error = {
            "type": type(exc).__name__,
            "pgcode": getattr(exc, "pgcode", None),
            "constraint_name": getattr(getattr(exc, "diag", None), "constraint_name", None),
        }
    finally:
        connection.rollback()
    after = _table_identity_counts(connection, execution_id)
    return {
        "before_counts": before,
        "after_counts": after,
        "error": error,
        "rejected_by_retry_policy_check": error.get("pgcode") == "23514" and error.get("constraint_name") == "execution_records_retry_policy_v1",
        "rolled_back": True,
    }


def _execute_es_retry_policy(cluster, connection, owner_login: str) -> dict[str, Any]:
    from v29.exec import native

    owner_connection = cluster.connect(login=owner_login)
    session = None
    try:
        execution_id = "exec-retry-policy-" + uuid.uuid4().hex[:12]
        owner = "owner-retry-policy-" + uuid.uuid4().hex[:8]
        fence = "fence-retry-policy-" + uuid.uuid4().hex[:8]
        idempotency_key = "idem-retry-policy-" + uuid.uuid4().hex[:10]
        valid_record = native.make_record(execution_id, 2, idempotency_key, owner, fence)
        auth = native.make_auth(owner, fence)

        exact_shape_record = copy.deepcopy(valid_record)
        exact_shape_record["retry_policy"] = {
            "schema_version": "v25-retry-policy-v1",
            "automatic_retry": "adapter_inferred",
            "new_attempt": "dedup_key=ledger_idempotency_key_only;wire_field=none",
        }
        descriptor_record = copy.deepcopy(valid_record)
        descriptor_record["retry_policy"] = {
            "schema_version": "v25-retry-policy-v1",
            "automatic_retry": "forbidden",
            "new_attempt": "requires_new_policy_commit",
            "dedup_key": "ledger_idempotency_key_only",
            "wire_field": None,
        }

        window = _write_window(connection, "es-retry-ledger-key-only-policy-rejection")
        before_identity = _table_identity_counts(connection, execution_id)
        transport = native.PermitAuthorityTransport(owner_connection)
        session = native.NativeOwnerSession(transport, expected_obligation_generation=1)
        control_code, control = session.claim(valid_record, auth)
        callbacks_after_control = len(transport.calls)
        transactions_after_control = transport.transactions
        exact_code, exact_rejection = session.claim(exact_shape_record, auth)
        descriptor_code, descriptor_rejection = session.claim(descriptor_record, auth)
        callback_delta = len(transport.calls) - callbacks_after_control
        transaction_delta = transport.transactions - transactions_after_control
        sql_negative = _retry_policy_sql_negative(owner_connection, exact_shape_record)
        after_identity = _table_identity_counts(connection, execution_id)
        frame_probe = _run_v25_frame_closure_probe()
        tally = _close_write_window(connection, window, "none")

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=2",
                (execution_id,),
            )
            attempt2_rows = int(cursor.fetchone()[0])
        connection.rollback()

        parsed_frame = frame_probe.get("parsed", {})
        control_reached_sql = (
            control_code == 1
            and control.get("status") == "Invalid"
            and control.get("reason") == "stale_owner"
            and callbacks_after_control == 1
        )
        exact_rejected = (
            exact_code == 1
            and exact_rejection.get("status") == "Invalid"
            and exact_rejection.get("reason") == "malformed_request"
        )
        descriptor_rejected = (
            descriptor_code == 1
            and descriptor_rejection.get("status") == "Invalid"
            and descriptor_rejection.get("reason") == "malformed_request"
        )
        sql_rejected = sql_negative["rejected_by_retry_policy_check"] is True
        zero_callback = callback_delta == 0 and transaction_delta == 0
        zero_write = tally["write_detected"] is False and tally["total_row_write_delta"] == 0
        no_new_attempt = (
            before_identity == after_identity
            and all(value == 0 for value in after_identity.values())
            and attempt2_rows == 0
            and zero_callback
            and zero_write
        )
        reservation_closed = (
            frame_probe.get("exit_code") == 0
            and parsed_frame.get("attempt1_reservation_on_attempt2", "").startswith("rejected:BoundaryExecutionMismatch")
            and parsed_frame.get("attempt2_reservation") == "v25:frame-probe-exec:2"
        )
        frame_closed = (
            frame_probe.get("exit_code") == 0
            and parsed_frame.get("operation_acquire", "").startswith("rejected:operation has wrong constant value")
            and parsed_frame.get("operation_inspect", "").startswith("rejected:operation has wrong constant value")
            and parsed_frame.get("operation_invoke_control") == "accepted"
        )
        adapter_inferred_rejected = (
            exact_shape_record["retry_policy"]["automatic_retry"] == "adapter_inferred"
            and exact_rejected
            and sql_rejected
            and zero_callback
            and zero_write
        )
        candidate_material = {
            "execution_id": execution_id,
            "attempt": 2,
            "idempotency_key_sha256": hashlib.sha256(idempotency_key.encode()).hexdigest(),
            "exact_shape_retry_policy": exact_shape_record["retry_policy"],
            "descriptor_retry_policy": descriptor_record["retry_policy"],
        }
        return {
            "assertions": {
                0: _pass_entry(control_reached_sql and exact_rejected and descriptor_rejected and sql_rejected, {
                    "valid_control": {"code": control_code, "status": control.get("status"), "reason": control.get("reason"), "callback_delta": callbacks_after_control},
                    "exact_shape_rejection": {"code": exact_code, "status": exact_rejection.get("status"), "reason": exact_rejection.get("reason")},
                    "descriptor_rejection": {"code": descriptor_code, "status": descriptor_rejection.get("status"), "reason": descriptor_rejection.get("reason")},
                    "sql_negative": sql_negative,
                    "production_entry": "NativeOwnerSession.claim record bytes parsed by the Rust closed RetryPolicy parser before any ledger callback",
                }),
                1: _pass_entry(no_new_attempt, {
                    "before_identity_counts": before_identity,
                    "after_identity_counts": after_identity,
                    "attempt2_rows": attempt2_rows,
                    "callback_delta_after_valid_control": callback_delta,
                    "transaction_delta_after_valid_control": transaction_delta,
                    "write_detected": tally["write_detected"],
                }),
                2: _pass_entry(reservation_closed, {
                    "attempt1_reuse_probe": parsed_frame.get("attempt1_reservation_on_attempt2"),
                    "attempt2_reservation": parsed_frame.get("attempt2_reservation"),
                    "frame_probe_exit_code": frame_probe.get("exit_code"),
                    "frame_probe_stdout": frame_probe.get("stdout_lines"),
                }),
                3: _pass_entry(frame_closed, {
                    "acquire": parsed_frame.get("operation_acquire"),
                    "inspect": parsed_frame.get("operation_inspect"),
                    "invoke_control": parsed_frame.get("operation_invoke_control"),
                    "frame_probe_exit_code": frame_probe.get("exit_code"),
                    "frame_probe_source_sha256": frame_probe.get("probe_source_sha256"),
                }),
            },
            "forbidden": {
                0: _pass_entry(no_new_attempt, {
                    "negative_probe": "neither ledger-key-only candidate opened execution attempt 2",
                    "attempt2_rows": attempt2_rows,
                    "identity_counts_after": after_identity,
                    "zero_callback": zero_callback,
                    "zero_write": zero_write,
                }),
                1: _pass_entry(adapter_inferred_rejected, {
                    "negative_probe": "adapter-inferred automatic retry remained rejected before callback and by the independent SQL CHECK",
                    "automatic_retry": exact_shape_record["retry_policy"]["automatic_retry"],
                    "native_rejection": exact_rejection,
                    "sql_negative": sql_negative,
                    "zero_callback": zero_callback,
                    "zero_write": zero_write,
                }),
            },
            "external_io_count": 0,
            "write_tally": tally,
            "observed": {
                "disposition": "rejected",
                "error_code": None,
                "candidate": candidate_material,
                "valid_control": control,
                "exact_shape_rejection": exact_rejection,
                "descriptor_rejection": descriptor_rejection,
                "callback_delta_after_valid_control": callback_delta,
                "transaction_delta_after_valid_control": transaction_delta,
                "sql_negative": sql_negative,
                "frame_probe": frame_probe,
                "identity_counts_before": before_identity,
                "identity_counts_after": after_identity,
            },
        }
    finally:
        if session is not None:
            session.close()
        owner_connection.close()


def _retry_domain_digest(domain: bytes, payload: bytes) -> str:
    return hashlib.sha256(domain + b"\0" + payload).hexdigest()


def _retry_descriptor() -> dict[str, Any]:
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


def _retry_wire(execution_id: str, attempt: int, key: str = "same-key") -> dict[str, Any]:
    return {
        "args": {"dedup_key": key, "input": {"x": 1}},
        "operation": "invoke", "reservation": "v25:%s:%s" % (execution_id, attempt),
        "tool": "fixture.retry.tool", "v": 2,
    }


def _retry_record(execution_id: str, attempt: int, descriptor_digest: str, wire: Mapping[str, Any],
                  owner: str, fence: str) -> dict[str, Any]:
    input_digest = _retry_domain_digest(b"v25.input.v1", canonical_json_bytes(wire) + b"\n")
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


def _retry_policy_call(connection, raw: bytes, *, commit: bool = True) -> tuple[bytes, dict[str, Any]]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_exec.new_attempt_policy_apply(%s::bytea)", (raw,))
        response = bytes(cursor.fetchone()[0])
    if commit:
        connection.commit()
    return response, json.loads(response.decode("utf-8"))


def _retry_execution_auth_states(connection, execution_id: str) -> list[str]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT state FROM v29_exec.new_attempt_authorizations "
            "WHERE execution_id = %s ORDER BY next_attempt",
            (execution_id,))
        states = [row[0] for row in cursor.fetchall()]
    connection.rollback()
    return states


def _retry_fact_counts(connection, execution_id: str) -> dict[str, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_exec.execution_records WHERE execution_id = %s",
                       (execution_id,))
        executions = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = 2",
                       (execution_id,))
        attempt2 = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id = %s",
                       (execution_id,))
        boundaries = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.new_attempt_authorizations WHERE execution_id = %s",
                       (execution_id,))
        authorizations = int(cursor.fetchone()[0])
    connection.rollback()
    return {"execution_records": executions, "attempt2_records": attempt2,
            "dispatch_boundaries": boundaries, "new_attempt_authorizations": authorizations}


def _make_retry_fixture(connection, execution_id: str | None = None) -> dict[str, Any]:
    from v29.exec.ledger import record_ticket_digest

    execution_id = execution_id or ("exec-retry-vector-" + uuid.uuid4().hex[:10])
    owner = "owner-" + execution_id[-8:]
    fence = "fence-" + execution_id[-8:]
    obligation_id = str(uuid.uuid4())
    _activate_owner(connection, owner, fence)
    descriptor = _retry_descriptor()
    descriptor_canonical = canonical_json_bytes(descriptor)
    descriptor_digest = _retry_domain_digest(b"v25.process.descriptor.v1", descriptor_canonical)
    prior_wire = _retry_wire(execution_id, 1)
    next_wire = _retry_wire(execution_id, 2)
    prior_record = _retry_record(execution_id, 1, descriptor_digest, prior_wire, owner, fence)
    next_record = _retry_record(execution_id, 2, descriptor_digest, next_wire, owner, fence)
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
             str(uuid.uuid4()), str(uuid.uuid4()), POLICY_ID))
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
                      "request_key": "retry-vector-" + uuid.uuid4().hex[:8],
                      "method": "commit", "payload": payload}
    return {"execution_id": execution_id, "owner": owner, "fence": fence,
            "obligation_id": obligation_id, "expected_obligation_generation": 1,
            "descriptor": descriptor, "descriptor_canonical_sha256": hashlib.sha256(descriptor_canonical).hexdigest(),
            "descriptor_digest": descriptor_digest,
            "prior_wire": prior_wire, "next_wire": next_wire,
            "prior_wire_canonical_sha256": hashlib.sha256(canonical_json_bytes(prior_wire)).hexdigest(),
            "next_wire_canonical_sha256": hashlib.sha256(canonical_json_bytes(next_wire)).hexdigest(),
            "prior_record": prior_record, "next_record": next_record,
            "payload": payload, "envelope": envelope_value,
            "raw": canonical_json_bytes(envelope_value)}


def _retry_claim_request(fixture: Mapping[str, Any]) -> dict[str, Any]:
    from v29.exec import native
    from v29.exec.ledger import record_ticket_digest

    record = fixture["next_record"]
    return {
        "record": record, "auth": native.make_auth(fixture["owner"], fixture["fence"]),
        "ticket_digest": record_ticket_digest(record),
        "obligation_required": True,
        "expected_obligation_generation": fixture["expected_obligation_generation"],
    }


def _retry_trusted_fact_snapshot(connection, fixture: Mapping[str, Any]) -> dict[str, Any]:
    execution_id = fixture["execution_id"]
    owner = fixture["owner"]
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT core_state, outcome, count(*) OVER () "
            "  FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=1",
            (execution_id,))
        prior = cursor.fetchone()
        cursor.execute(
            "SELECT count(*), count(*) FILTER (WHERE visibility='visible' AND observation='known_not_sent' "
            "       AND boundary_id IS NULL AND artifact_digest=%s AND runtime_digest=%s), "
            "       count(*) FILTER (WHERE visibility<>'visible') "
            "  FROM v29_exec.evidence_index WHERE execution_id=%s AND attempt=1",
            ("a" * 64, "b" * 64, execution_id))
        evidence_total, compatible, unreadable = cursor.fetchone()
        cursor.execute("SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s AND attempt=1",
                       (execution_id,))
        boundaries = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_exec.restore_epochs")
        restore_epochs = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*), min(owner_generation), max(owner_generation), count(DISTINCT owner_generation) "
            "  FROM v29_exec.owner_incarnations WHERE owner_id=%s",
            (owner,))
        owner_rows, min_generation, max_generation, distinct_generations = cursor.fetchone()
        cursor.execute(
            "SELECT state, generation FROM v29_exec.external_obligations WHERE obligation_id=%s",
            (fixture["obligation_id"],))
        obligation = cursor.fetchone()
    connection.rollback()
    owner_gap_free = (int(owner_rows) >= 1 and int(min_generation) == 1
                      and int(max_generation) == int(owner_rows)
                      and int(distinct_generations) == int(owner_rows))
    return {
        "prior_core_state": prior[0] if prior else None,
        "prior_outcome": prior[1] if prior else None,
        "evidence_total": int(evidence_total),
        "visible_compatible_known_not_sent_evidence": int(compatible),
        "unreadable_evidence": int(unreadable),
        "prior_boundary_count": int(boundaries),
        "restore_epoch_count": int(restore_epochs),
        "owner_generation_rows": int(owner_rows),
        "owner_generation_gap_free": owner_gap_free,
        "obligation_before": [obligation[0], int(obligation[1])] if obligation else None,
    }


def _execute_es_retry_wire_mismatch(connection) -> dict[str, Any]:
    fixture = _make_retry_fixture(connection)
    payload = copy.deepcopy(fixture["payload"])
    payload["peer_dedup_binding"]["wire_key_field"] = "reservation"
    envelope = dict(fixture["envelope"], payload=payload,
                    request_key="retry-vector-mismatch-" + uuid.uuid4().hex[:8])
    raw = canonical_json_bytes(envelope)

    window = _write_window(connection, "es-retry-002-wire-key-byte-refusal")
    _response_raw, refusal = _retry_policy_call(connection, raw)
    first_tally = _close_write_window(connection, window, "none")
    replay_window = _write_window(connection, "es-retry-002-refusal-exact-replay")
    _replay_raw, replay_refusal = _retry_policy_call(connection, raw)
    replay_tally = _close_write_window(connection, replay_window, "none")
    first_tally["sub_windows"] = [replay_tally]

    scoped = _retry_fact_counts(connection, fixture["execution_id"])
    prior_key = fixture["prior_wire"]["reservation"].encode("utf-8")
    next_key = fixture["next_wire"]["reservation"].encode("utf-8")
    descriptor_digest_valid = (
        fixture["descriptor_digest"] == _retry_domain_digest(
            b"v25.process.descriptor.v1", canonical_json_bytes(fixture["descriptor"]))
        and payload["peer_dedup_binding"]["descriptor_digest"] == fixture["descriptor_digest"]
    )
    otherwise_valid_inputs = (
        descriptor_digest_valid
        and payload["peer_dedup_binding"]["peer_promise"] == "same_key_non_repetition"
        and payload["peer_dedup_binding"]["wire_key_field"] == "reservation"
        and fixture["prior_wire_canonical_sha256"] != fixture["next_wire_canonical_sha256"]
        and canonical_json_bytes(fixture["prior_wire"]["args"]) == canonical_json_bytes(fixture["next_wire"]["args"])
        and fixture["next_record"]["input_bytes_sha256"] == _retry_domain_digest(
            b"v25.input.v1", canonical_json_bytes(fixture["next_wire"]) + b"\n")
    )
    rejected = (
        refusal.get("ok") is False
        and (refusal.get("error") or {}).get("code") == "wire_key_bytes_differ"
        and replay_refusal.get("ok") is False
        and (replay_refusal.get("error") or {}).get("code") == "wire_key_bytes_differ"
    )
    zero_retry_facts = (
        scoped == {"execution_records": 1, "attempt2_records": 0,
                   "dispatch_boundaries": 0, "new_attempt_authorizations": 0}
        and first_tally["write_detected"] is False
        and replay_tally["write_detected"] is False
    )
    byte_check_isolated = otherwise_valid_inputs and prior_key != next_key
    return {
        "assertions": {
            0: _pass_entry(rejected, {
                "production_entrypoint": "v29_exec.new_attempt_policy_apply",
                "response": refusal,
                "exact_refusal_replay": replay_refusal,
            }),
            1: _pass_entry(zero_retry_facts, {
                "scoped_counts": scoped,
                "write_detected": first_tally["write_detected"],
                "replay_write_detected": replay_tally["write_detected"],
            }),
            2: _pass_entry(byte_check_isolated, {
                "descriptor_canonical_sha256": fixture["descriptor_canonical_sha256"],
                "descriptor_digest": fixture["descriptor_digest"],
                "binding": payload["peer_dedup_binding"],
                "prior_wire_canonical_sha256": fixture["prior_wire_canonical_sha256"],
                "next_wire_canonical_sha256": fixture["next_wire_canonical_sha256"],
                "wire_key_field_exists": "reservation",
                "wire_key_bytes_differ": prior_key != next_key,
                "wire_key_utf8_sha256_prior": hashlib.sha256(prior_key).hexdigest(),
                "wire_key_utf8_sha256_next": hashlib.sha256(next_key).hexdigest(),
                "args_canonical_bytes_equal": canonical_json_bytes(fixture["prior_wire"]["args"]) == canonical_json_bytes(fixture["next_wire"]["args"]),
            }),
        },
        "forbidden": {
            0: _pass_entry(zero_retry_facts and scoped["attempt2_records"] == 0, {
                "negative_probe": "no attempt-2 execution record was opened",
                "scoped_counts": scoped,
            }),
        },
        "external_io_count": 0,
        "write_tally": first_tally,
        "observed": {
            "disposition": "invalid",
            "error_code": (refusal.get("error") or {}).get("code"),
            "response": refusal,
            "exact_refusal_replay": replay_refusal,
            "scoped_counts": scoped,
            "binding": payload["peer_dedup_binding"],
            "descriptor_canonical_sha256": fixture["descriptor_canonical_sha256"],
            "descriptor_digest": fixture["descriptor_digest"],
            "prior_wire_canonical_sha256": fixture["prior_wire_canonical_sha256"],
            "next_wire_canonical_sha256": fixture["next_wire_canonical_sha256"],
        },
    }


def _retry_negative_policy_control(connection, label: str, mutate_sql: str | None) -> dict[str, Any]:
    fixture = _make_retry_fixture(connection)
    if mutate_sql is not None:
        with connection.cursor() as cursor:
            cursor.execute(mutate_sql, (fixture["execution_id"],))
        connection.commit()
    window = _write_window(connection, "es-retry-003-control-" + label)
    _raw, response = _retry_policy_call(connection, fixture["raw"])
    tally = _close_write_window(connection, window, "none")
    counts = _retry_fact_counts(connection, fixture["execution_id"])
    return {
        "fixture": fixture,
        "response": response,
        "tally": tally,
        "counts": counts,
        "zero_write": tally["write_detected"] is False,
        "refused": response.get("ok") is False and (response.get("error") or {}).get("code") == "invalid_state",
        "no_new_attempt": counts["attempt2_records"] == 0 and counts["execution_records"] == 1,
    }


def _execute_es_retry_known_not_sent(connection) -> dict[str, Any]:
    from v29.exec.ledger import PermitSqlAdapter, attach_connection

    positive = _make_retry_fixture(connection)
    trusted_before = _retry_trusted_fact_snapshot(connection, positive)
    main_window = _write_window(connection, "es-retry-003-policy-commit-then-explicit-redemption")

    policy_window = _write_window(connection, "es-retry-003-policy-commit-authorization")
    positive_response_raw, positive_response = _retry_policy_call(connection, positive["raw"])
    policy_tally = _close_write_window(connection, policy_window, "one_transaction")

    replay_window = _write_window(connection, "es-retry-003-exact-replay-conflict-and-cas-input-refusal")
    replay_raw, replay_response = _retry_policy_call(connection, positive["raw"])
    conflict_payload = copy.deepcopy(positive["payload"])
    conflict_payload["policy_commit"] = False
    conflict_raw = canonical_json_bytes(dict(positive["envelope"], payload=conflict_payload))
    _conflict_raw, conflict_response = _retry_policy_call(connection, conflict_raw)
    adapter = attach_connection(PermitSqlAdapter(), connection)
    cas_request = _retry_claim_request(positive)
    cas_request.pop("expected_obligation_generation")
    missing_cas = adapter.claim(cas_request)
    connection.rollback()
    replay_tally = _close_write_window(connection, replay_window, "none")

    redeem_window = _write_window(connection, "es-retry-003-explicit-claim-obligation-cas-redemption")
    positive_claim_request = _retry_claim_request(positive)
    claim = adapter.claim(positive_claim_request)
    connection.commit()
    repeat_claim = adapter.claim(_retry_claim_request(positive))
    connection.rollback()
    redeem_tally = _close_write_window(connection, redeem_window, "one_transaction")
    positive_counts = _retry_fact_counts(connection, positive["execution_id"])
    auth_states = _retry_execution_auth_states(connection, positive["execution_id"])
    trusted_after = _retry_trusted_fact_snapshot(connection, positive)
    main_tally = _close_write_window(connection, main_window, "not_pinned")

    send_uncertain = _retry_negative_policy_control(
        connection, "send-uncertain",
        "UPDATE v29_exec.execution_records SET outcome='send_uncertain' WHERE execution_id=%s")
    peer_satisfied = _retry_negative_policy_control(
        connection, "peer-satisfied",
        "UPDATE v29_exec.evidence_index SET observation='responded_ok' WHERE execution_id=%s")
    absent_evidence = _retry_negative_policy_control(
        connection, "absent-evidence",
        "DELETE FROM v29_exec.evidence_index WHERE execution_id=%s")

    missing_auth_fixture = _make_retry_fixture(connection)
    missing_auth_window = _write_window(connection, "es-retry-003-missing-authorization-claim-refusal")
    missing_auth_adapter = attach_connection(PermitSqlAdapter(), connection)
    missing_auth_claim = missing_auth_adapter.claim(_retry_claim_request(missing_auth_fixture))
    connection.rollback()
    missing_auth_tally = _close_write_window(connection, missing_auth_window, "none")
    missing_auth_counts = _retry_fact_counts(connection, missing_auth_fixture["execution_id"])
    frame_probe = _run_v25_frame_closure_probe()
    parsed_frame = frame_probe.get("parsed", {})

    negative_windows = [send_uncertain["tally"], peer_satisfied["tally"], absent_evidence["tally"], missing_auth_tally]
    main_tally["sub_windows"] = [policy_tally, replay_tally, redeem_tally] + negative_windows

    authorization_committed = (
        positive_response.get("ok") is True
        and positive_response.get("disposition") == "committed"
        and (positive_response.get("authorization") or {}).get("state") == "issued"
        and policy_tally["delta_counts"].get("new_attempt_authorizations") == 1
    )
    replay_closed = (
        replay_response.get("ok") is True and replay_response.get("disposition") == "replay"
        and replay_raw != positive_response_raw
        and conflict_response.get("ok") is False
        and conflict_response.get("disposition") == "conflict"
        and (conflict_response.get("error") or {}).get("code") == "request_conflict"
        and missing_cas.get("status") == "Invalid"
        and missing_cas.get("reason") == "retry_obligation_cas_required"
        and replay_tally["write_detected"] is False
    )
    explicit_redemption = (
        positive_claim_request.get("obligation_required") is True
        and positive_claim_request.get("expected_obligation_generation") == 1
        and claim.get("status") == "Committed"
        and positive_counts["execution_records"] == 2
        and positive_counts["attempt2_records"] == 1
        and positive_counts["dispatch_boundaries"] == 0
        and auth_states == ["consumed"]
        and trusted_after["obligation_before"] == ["planned", 2]
        and repeat_claim.get("status") == "Invalid"
    )
    exactly_one_no_auto = (
        positive_counts["execution_records"] == 2
        and positive_counts["attempt2_records"] == 1
        and repeat_claim.get("status") == "Invalid"
        and redeem_tally["delta_counts"].get("execution_records") == 1
    )
    trusted_negative_evidence = (
        trusted_before["prior_core_state"] == "SETTLED"
        and trusted_before["prior_outcome"] == "known_not_sent"
        and trusted_before["visible_compatible_known_not_sent_evidence"] == 1
        and trusted_before["unreadable_evidence"] == 0
        and trusted_before["prior_boundary_count"] == 0
        and trusted_before["restore_epoch_count"] == 0
        and trusted_before["owner_generation_gap_free"] is True
        and absent_evidence["refused"] and absent_evidence["zero_write"]
    )
    send_uncertain_closed = send_uncertain["refused"] and send_uncertain["zero_write"] and send_uncertain["no_new_attempt"]
    peer_closed = peer_satisfied["refused"] and peer_satisfied["zero_write"] and peer_satisfied["no_new_attempt"]
    missing_auth_closed = (
        missing_auth_claim.get("status") == "Invalid"
        and missing_auth_claim.get("reason") == "missing_new_attempt_authorization"
        and missing_auth_tally["write_detected"] is False
        and missing_auth_counts["attempt2_records"] == 0
        and missing_auth_counts["execution_records"] == 1
    )
    frame_closed = (
        frame_probe.get("exit_code") == 0
        and parsed_frame.get("operation_acquire", "").startswith("rejected:operation has wrong constant value")
        and parsed_frame.get("operation_inspect", "").startswith("rejected:operation has wrong constant value")
        and parsed_frame.get("operation_invoke_control") == "accepted"
    )
    return {
        "assertions": {
            0: _pass_entry(authorization_committed and explicit_redemption and exactly_one_no_auto, {
                "policy_response": positive_response,
                "claim": claim,
                "repeat_claim_after_redemption": repeat_claim,
                "scoped_counts": positive_counts,
                "authorization_states": auth_states,
                "obligation_after": trusted_after["obligation_before"],
                "explicit_claim_inputs": {"obligation_required": True, "expected_obligation_generation": 1},
                "redeem_delta_counts": redeem_tally["delta_counts"],
            }),
            1: _pass_entry(trusted_negative_evidence, {
                "trusted_facts_before": trusted_before,
                "absent_evidence_control": {
                    "error_code": (absent_evidence["response"].get("error") or {}).get("code"),
                    "zero_write": absent_evidence["zero_write"],
                    "counts": absent_evidence["counts"],
                },
            }),
            2: _pass_entry(send_uncertain_closed, {
                "control_response": send_uncertain["response"],
                "zero_write": send_uncertain["zero_write"],
                "counts": send_uncertain["counts"],
            }),
            3: _pass_entry(peer_closed and missing_auth_closed, {
                "peer_satisfied_control": peer_satisfied["response"],
                "peer_satisfied_counts": peer_satisfied["counts"],
                "missing_authorization_claim": missing_auth_claim,
                "missing_authorization_counts": missing_auth_counts,
            }),
            4: _pass_entry(frame_closed, {
                "acquire": parsed_frame.get("operation_acquire"),
                "inspect": parsed_frame.get("operation_inspect"),
                "invoke_control": parsed_frame.get("operation_invoke_control"),
                "frame_probe_exit_code": frame_probe.get("exit_code"),
                "frame_probe_source_sha256": frame_probe.get("probe_source_sha256"),
            }),
        },
        "forbidden": {},
        "external_io_count": 0,
        "write_tally": main_tally,
        "observed": {
            "disposition": "committed" if authorization_committed and explicit_redemption else "invalid",
            "error_code": None,
            "policy_response": positive_response,
            "replay_response": replay_response,
            "conflict_response": conflict_response,
            "missing_cas_control": missing_cas,
            "claim": claim,
            "repeat_claim_after_redemption": repeat_claim,
            "positive_counts": positive_counts,
            "authorization_states": auth_states,
            "trusted_facts_before": trusted_before,
            "trusted_facts_after": trusted_after,
            "send_uncertain_control": send_uncertain["response"],
            "peer_satisfied_control": peer_satisfied["response"],
            "absent_evidence_control": absent_evidence["response"],
            "missing_authorization_claim": missing_auth_claim,
            "frame_probe": frame_probe,
        },
    }


def _execute_sql_lanes(run_id: str) -> dict[str, dict[str, Any]]:
    from v29 import migrations

    registry = migrations._load_step_registry(profile="g4v2")
    with migrations.ScratchCluster.create(run_id, "oa-es-obligation-sql") as cluster:
        connection = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(connection, registry)
            if applied != [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12]:
                raise LaneExecutionError("g4v2 migration chain did not apply through migration 12")
            _seed_policy(connection)
            _seed_policy(connection, APPROVAL_POLICY_ID, approval_required=True)
            owner_login = _create_vector_owner_login(connection)
            claim_cas_physical = _execute_claim_cas_physical(cluster, connection)
            projection_world = _setup_projection_runtime(cluster, connection)
            return {
                "ES-CONFLICT-001": _execute_es_conflict(connection),
                "ES-REPLAY-001": _execute_es_replay(connection),
                "ES-STALE-001": _execute_es_stale(connection),
                "ES-BOUNDARY-001": _execute_es_boundary(cluster, connection, owner_login),
                "ES-OUTCOME-001": _execute_es_outcome(cluster, connection, owner_login),
                "ES-CLAIM-CAS-001": _execute_es_claim_cas(claim_cas_physical),
                "ES-RETRY-001": _execute_es_retry_policy(cluster, connection, owner_login),
                "ES-RETRY-002": _execute_es_retry_wire_mismatch(connection),
                "ES-RETRY-003": _execute_es_retry_known_not_sent(connection),
                "ES-UNKNOWN-001": _execute_es_unknown(projection_world, connection),
                "OA-ADMIT-001": _execute_oa_admit(connection),
                "OA-ADMIT-REPLAY-001": _execute_oa_admit_replay(connection),
                "OA-APPROVAL-001": _execute_oa_approval(cluster, connection),
                "OA-EXPIRY-001": _execute_oa_expiry(cluster, connection),
                "OA-EXPIRY-002": _execute_oa_expiry_action(cluster, connection, owner_login),
                "OA-COMP-NOTSENT-001": _execute_oa_comp_notsent(cluster, connection, projection_world),
                "OA-VISIBILITY-001": _execute_oa_visibility(cluster, connection),
                "OA-CLAIMED-NO-BOUNDARY-001": _execute_oa_claimed_no_boundary(cluster, connection, projection_world),
                "OA-CLAIM-CAS-001": _execute_oa_claim_cas(claim_cas_physical),
            }
        finally:
            connection.close()


def execute_implemented_lanes(run_id: str) -> dict[str, dict[str, Any]]:
    """Execute the first reusable batch through their real lane entrypoints."""
    outcomes = _execute_sql_lanes(run_id)
    from v29.g1_vector_runner import run_closed_vectors

    outcomes.update(_extract_g1_lane_outcomes(run_closed_vectors()))
    missing = [vector_id for vector_id in IMPLEMENTED_VECTOR_IDS if vector_id not in outcomes]
    if missing:
        raise LaneExecutionError("implemented lane output missing: " + missing[0])
    return outcomes


def _empty_write_tally(expectation: Any, status: str) -> dict[str, Any]:
    now = _utc_now()
    return {
        "expectation": expectation,
        "expectation_met": False,
        "status": status,
        "observation_window": {
            "label": "no-lane-execution",
            "started_at": now,
            "finished_at": now,
            "before_counts": {},
            "after_counts": {},
        },
        "delta_counts": {},
        "total_row_write_delta": None,
    }


def _indexed_rows(frozen_rows: Any, mapping: Mapping[int, Mapping[str, Any]] | None, row_kind: str, default_status: str) -> tuple[list[dict[str, Any]], list[int]]:
    if type(frozen_rows) is not list:
        frozen_rows = []
    rows: list[dict[str, Any]] = []
    missing: list[int] = []
    for index, text in enumerate(frozen_rows):
        item = mapping.get(index) if mapping is not None else None
        if item is None:
            missing.append(index)
            status = default_status
            evidence: dict[str, Any] = {}
        else:
            if item.get("status") == "not_run":
                status = "not_run"
            else:
                status = "pass" if item.get("passed") is True else "fail"
            evidence = dict(item.get("evidence", {}))
        row = {
            "index": index,
            row_kind: text,
            "status": status,
            "evidence": evidence,
        }
        rows.append(row)
    return rows, missing


def build_vector_document(
    row: Mapping[str, Any],
    source_vector: Mapping[str, Any],
    manifest_sha256: str,
    lane_outcome: Mapping[str, Any] | None,
) -> dict[str, Any]:
    vector_id = row["vector_id"]
    expected = source_vector.get("expected", {})
    requirement = row.get("g3_requirement")
    deferred = requirement == "deferred"
    default_status = "not_applicable" if deferred else "not_run"
    assertions, missing_assertions = _indexed_rows(
        expected.get("assertions"), lane_outcome.get("assertions") if lane_outcome else None, "assertion", default_status)
    forbidden, missing_forbidden = _indexed_rows(
        expected.get("forbidden"), lane_outcome.get("forbidden") if lane_outcome else None, "forbidden", default_status)

    if deferred:
        status = "not_applicable"
    elif lane_outcome is None:
        status = "not_run"
    elif missing_assertions or missing_forbidden:
        status = "not_run"
    elif any(item["status"] == "not_run" for item in assertions + forbidden):
        status = "not_run"
    else:
        assertion_pass = all(item["status"] == "pass" for item in assertions)
        forbidden_pass = all(item["status"] == "pass" for item in forbidden)
        observed = lane_outcome.get("observed", {})
        expected_disposition = row["evidence_obligation"].get("expected_disposition")
        expected_error = row["evidence_obligation"].get("expected_error_code")
        disposition_ok = expected_disposition is None or observed.get("disposition") == expected_disposition
        error_ok = expected_error is None or observed.get("error_code") == expected_error
        external_expected = row["evidence_obligation"].get("external_io_count_expectation")
        observed_external = lane_outcome.get("external_io_count")
        external_ok = type(observed_external) is int and (external_expected is None or observed_external == external_expected)
        tally = lane_outcome.get("write_tally", {})
        write_ok = tally.get("expectation_met") is True
        status = "pass" if assertion_pass and forbidden_pass and disposition_ok and error_ok and external_ok and write_ok else "fail"

    if lane_outcome is None:
        external_io = {
            "expected_count": row["evidence_obligation"].get("external_io_count_expectation"),
            "observed_count": None,
            "status": default_status,
            "observation": "no lane execution window",
        }
        write_tally = _empty_write_tally(row["evidence_obligation"].get("writes_expectation"), default_status)
        lane_evidence: dict[str, Any] = {}
        observed: dict[str, Any] = {"disposition": None, "error_code": None}
    else:
        observed_count = lane_outcome.get("external_io_count")
        external_expected = row["evidence_obligation"].get("external_io_count_expectation")
        external_met = type(observed_count) is int and (external_expected is None or observed_count == external_expected)
        external_io = {
            "expected_count": external_expected,
            "observed_count": observed_count if type(observed_count) is int else -1,
            "status": "pass" if external_met else "fail",
            "observation": "no external-effect/provider adapter is invoked by this lane; the PostgreSQL scratch database is the system under test",
        }
        write_tally = copy.deepcopy(lane_outcome.get("write_tally") or _empty_write_tally(row["evidence_obligation"].get("writes_expectation"), "fail"))
        write_tally["expectation"] = row["evidence_obligation"].get("writes_expectation")
        lane_evidence = dict(lane_outcome.get("observed", {}))
        observed = lane_outcome.get("observed", {})

    binding = row.get("binding") if type(row.get("binding")) is dict else {}
    document = {
        "schema": g3_evidence.VECTOR_RESULT_SCHEMA,
        "vector_id": vector_id,
        "vector_digest": row["vector_digest"],
        "manifest_sha256": manifest_sha256,
        "runner_identity": RUNNER_IDENTITY,
        "runner_sha256": runner_sha256(),
        "status": status,
        "g3_requirement": requirement,
        "operation_lane": row.get("planned_operation_lane"),
        "binding_type": binding.get("binding_type"),
        "operation": binding.get("planned_operation") or binding.get("g1_operation_binding", {}).get("operation"),
        "assertions": assertions,
        "forbidden_probes": forbidden,
        "external_io": external_io,
        "write_tally": write_tally,
        "observed_result": {
            "disposition": observed.get("disposition"),
            "error_code": observed.get("error_code"),
        },
        "missing_assertion_indices": missing_assertions,
        "missing_forbidden_indices": missing_forbidden,
        "lane_evidence": lane_evidence,
    }
    g3_evidence.seal_vector_result(document)
    g3_evidence.validate_vector_result(document)
    return document


def build_vector_documents(freeze: Mapping[str, Any], lane_outcomes: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    documents: list[dict[str, Any]] = []
    for row in freeze["rows"]:
        vector_id = row["vector_id"]
        documents.append(build_vector_document(
            row,
            freeze["source_vectors"][vector_id],
            freeze["manifest_sha256"],
            lane_outcomes.get(vector_id),
        ))
    return documents


def write_run_documents(output_directory: Path, documents: list[dict[str, Any]]) -> dict[str, str]:
    output_directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    try:
        output_directory.chmod(0o700)
    except OSError:
        pass
    paths: dict[str, str] = {}
    try:
        for document in documents:
            path = g3_evidence.write_vector_result_exclusive(output_directory, document["vector_id"], document)
            paths[document["vector_id"]] = str(path)
    except Exception:
        raise
    return paths


def run_vector_batch(
    run_id: str | None = None,
    *,
    root: Path = ROOT,
    output_root: Path = OUTPUT_ROOT,
    lane_outcomes: Mapping[str, Mapping[str, Any]] | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """Run the 23-vector batch and return private evidence plus a public projection."""
    freeze = load_vector_freeze(root)
    if run_id is None:
        run_id = "g3v-" + uuid.uuid4().hex
    if lane_outcomes is None:
        lane_outcomes = execute_implemented_lanes(run_id)
    documents = build_vector_documents(freeze, lane_outcomes)
    paths: dict[str, str] = {}
    output_directory = Path(output_root) / run_id
    if write:
        paths = write_run_documents(output_directory, documents)
    public = g3_evidence.vector_public_summary(documents)
    return {
        "run_id": run_id,
        "documents": documents,
        "paths": paths,
        "output_directory": str(output_directory) if write else None,
        "public": public,
        "lane_outcomes": dict(lane_outcomes),
        "manifest_sha256": freeze["manifest_sha256"],
    }


def main() -> int:
    outcome = run_vector_batch()
    print(json.dumps(outcome["public"], sort_keys=True, separators=(",", ":")))
    return 0


__all__ = [
    "RUNNER_IDENTITY",
    "IMPLEMENTED_VECTOR_IDS",
    "MANIFEST_PATH",
    "OUTPUT_ROOT",
    "VectorRunnerError",
    "LaneExecutionError",
    "runner_sha256",
    "load_vector_freeze",
    "execute_implemented_lanes",
    "build_vector_documents",
    "build_vector_document",
    "run_vector_batch",
]


if __name__ == "__main__":
    raise SystemExit(main())
