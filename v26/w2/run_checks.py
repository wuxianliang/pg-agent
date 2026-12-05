#!/usr/bin/env python3
"""v26 W2 Lane C gate entrypoint.

This runner is a checker only.  It never edits Lane A/Lane B inputs and never
rewrites an existing evidence run.  If cross-lane inputs are absent or the
fixture protocol is not machine-readable, every affected required cell remains
explicitly `missing` and the gate is red.
"""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

W2_DIR = Path(__file__).resolve().parent
REPO_ROOT = W2_DIR.parents[1]
sys.path.insert(0, str(W2_DIR))

from harness.cbor_commitment import OUTPUT_COMMITMENT_CONTRACT  # noqa: E402
from harness.comparator import (  # noqa: E402
    CASE_ORDER,
    CASE_SPECS,
    make_case_document,
    make_missing_case_document,
    missing_observation,
    summarize_case_documents,
    write_case_document,
)
from harness.evidence import EvidenceLog, sha256_file, utc_now, write_json  # noqa: E402
from harness.install_cache import InstallCache  # noqa: E402
from harness.pg_scratch import ScratchPostgres  # noqa: E402
from harness.pq_ctypes import CopiedLibpq, LibpqConnection, QueryResult, query_result_fields  # noqa: E402
from harness.probe_contract import ABI_VERSION, derive_marker8, load_probe_contract, probe_input  # noqa: E402
from harness.toolchain import offline_env  # noqa: E402

PG_DIAG_SQLSTATE = ord("C")
EXPECTED_LIBPQ_VERSION = 180004
AUTHORITATIVE_DDL = REPO_ROOT / "v26/contracts/schema/0002_pgagent_wasm_catalog.sql"
PGRX_DIR = W2_DIR / "pgrx"
FIXTURES_DIR = W2_DIR / "fixtures"
SQL_DIR = W2_DIR / "sql"
EVIDENCE_ROOT = W2_DIR / "evidence"


class GateInfrastructureError(RuntimeError):
    pass


def new_run_id() -> str:
    return time.strftime("w2-%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}x{time.time_ns() % 1_000_000:06d}"


def sql_literal(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def bytea_sql(data: bytes) -> str:
    return f"decode('{data.hex()}','hex')"


def jsonb_sql(value: Any) -> str:
    return sql_literal(json.dumps(value, ensure_ascii=False, separators=(",", ":"))) + "::jsonb"


def load_libpq(pg: ScratchPostgres) -> CopiedLibpq:
    path = pg.install_dir / "lib" / "libpq.5.dylib"
    libpq = CopiedLibpq(path)
    libpq.lib.PQresultErrorField.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpq.lib.PQresultErrorField.restype = ctypes.c_char_p
    if libpq.version() != EXPECTED_LIBPQ_VERSION:
        raise GateInfrastructureError(f"copied libpq version mismatch: {libpq.version()}")
    return libpq


def connect(libpq: CopiedLibpq, pg: ScratchPostgres, name: str) -> LibpqConnection:
    return libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name=name)


def result_with_sqlstate(conn: LibpqConnection, sql: str) -> tuple[QueryResult, str]:
    started = time.monotonic()
    handle = conn.owner.lib.PQexec(conn.handle, sql.encode("utf-8"))
    if not handle:
        raw = conn.owner.lib.PQerrorMessage(conn.handle)
        msg = raw.decode("utf-8", errors="replace") if raw else ""
        return QueryResult(status=-1, rows=[], error_message=msg, command_status="", duration_ms=round((time.monotonic() - started) * 1000, 3), connection_error_message=msg), ""
    try:
        status = int(conn.owner.lib.PQresultStatus(handle))
        raw_state = conn.owner.lib.PQresultErrorField(handle, PG_DIAG_SQLSTATE)
        sqlstate = raw_state.decode("ascii", errors="replace") if raw_state else ""
        rows: list[list[str | None]] = []
        if status == 2:
            for r in range(int(conn.owner.lib.PQntuples(handle))):
                row: list[str | None] = []
                for c in range(int(conn.owner.lib.PQnfields(handle))):
                    if int(conn.owner.lib.PQgetisnull(handle, r, c)):
                        row.append(None)
                    else:
                        value = conn.owner.lib.PQgetvalue(handle, r, c)
                        row.append(value.decode("utf-8", errors="replace") if value else "")
                rows.append(row)
        err = conn.owner.lib.PQresultErrorMessage(handle)
        conn_err = conn.owner.lib.PQerrorMessage(conn.handle)
        cmd = conn.owner.lib.PQcmdStatus(handle)
        return QueryResult(
            status=status,
            rows=rows,
            error_message=err.decode("utf-8", errors="replace") if err else "",
            command_status=cmd.decode("utf-8", errors="replace") if cmd else "",
            duration_ms=round((time.monotonic() - started) * 1000, 3),
            connection_error_message=conn_err.decode("utf-8", errors="replace") if conn_err else "",
        ), sqlstate
    finally:
        conn.owner.lib.PQclear(handle)


def exec_sql(evidence: EvidenceLog, conn: LibpqConnection, label: str, sql: str) -> tuple[QueryResult, str]:
    result, sqlstate = result_with_sqlstate(conn, sql)
    fields = query_result_fields(result)
    fields["sqlstate"] = sqlstate
    evidence.sql(label, sql, "ok" if result.ok else "error", **fields)
    return result, sqlstate


def scalar_text(conn: LibpqConnection, sql: str) -> str:
    result = conn.execute(sql)
    if not result.ok or not result.rows or not result.rows[0] or result.rows[0][0] is None:
        raise GateInfrastructureError(f"scalar SQL failed: {result.error_message[:240]!r}")
    return result.rows[0][0]


def receipt_count(conn: LibpqConnection) -> int:
    return int(scalar_text(conn, "SELECT count(*)::text FROM pgagent_wasm.step_receipt"))


def receipt_projection(conn: LibpqConnection, execution_id: str, attempt: int) -> tuple[dict[str, Any] | None, int]:
    sql = (
        "SELECT coalesce(jsonb_agg(row_to_json(r)::jsonb)::text, '[]') FROM ("
        "SELECT artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest, "
        "approval_id::text, build_attestation_id::text, abi_version, execution_id::text, attempt, input_hash, output_hash, "
        "output_commitment_contract, fuel_consumed::text, budget_usage FROM pgagent_wasm.step_receipt "
        f"WHERE execution_id = {sql_literal(execution_id)}::uuid AND attempt = {int(attempt)}"
        ") r"
    )
    text = scalar_text(conn, sql)
    rows = json.loads(text)
    return (rows[0] if len(rows) == 1 else None), len(rows)


def catalog_counts(conn: LibpqConnection) -> dict[str, int]:
    tables = ["artifact", "artifact_build", "artifact_approval", "artifact_build_attestation", "step_receipt"]
    return {name: int(scalar_text(conn, f"SELECT count(*)::text FROM pgagent_wasm.{name}")) for name in tables}


def budget_context() -> dict[str, Any]:
    deadline = datetime.now(timezone.utc) + timedelta(seconds=60)
    return {
        "wall_clock_deadline": deadline.isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "fuel_limit": 1_000_000,
        "guest_memory_limit": 4 * 1024 * 1024,
        "table_limit": 16,
        "host_sql_time_limit": 5_000_000,
        "host_sql_row_limit": 1024,
        "host_sql_bytes_limit": 4 * 1024 * 1024,
        "input_bytes_limit": 4096,
        "output_bytes_limit": 4096,
        "compile_time_limit": 10_000_000,
        "instantiation_time_limit": 5_000_000,
        "serialization_bytes_limit": 1_000_000,
        "max_nesting_depth": 0,
    }


def fixture_manifest_candidates() -> list[Path]:
    return [
        FIXTURES_DIR / "catalog-coordinates.json",
        FIXTURES_DIR / "harness-manifest.json",
        FIXTURES_DIR / "digest-manifest.json",
        FIXTURES_DIR / "manifest.json",
    ]


def load_fixture_plan() -> tuple[dict[str, Any] | None, str | None]:
    """Load Lane A's generated machine coordinate index.

    Lane A's authoritative generated protocol is `fixtures/catalog-coordinates.json`:
    `seed_order` lists catalog seeds and `cases` carries exact per-case artifact
    coordinates.  `fixtures/manifest.json` is a payload digest inventory, not the
    execution protocol.  Lane C does not run Lane A's generator because doing so
    would write into Lane-A-owned paths.
    """
    coordinates_path = FIXTURES_DIR / "catalog-coordinates.json"
    manifest_path = FIXTURES_DIR / "manifest.json"
    if not coordinates_path.is_file():
        return None, "Lane A generated catalog-coordinates.json is absent; Lane C must not run Lane A's generator because it writes Lane-A-owned fixture files"
    try:
        coordinates = json.loads(coordinates_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return None, f"Lane A catalog coordinates are unreadable: {exc}"
    if not isinstance(coordinates, dict) or coordinates.get("schema") != "v26-w2-catalog-coordinates-v1":
        return None, "Lane A catalog coordinates are absent or have an unrecognized schema"
    cases_raw = coordinates.get("cases")
    seed_order = coordinates.get("seed_order")
    if not isinstance(cases_raw, dict) or not isinstance(seed_order, list):
        return None, "Lane A catalog coordinates lack object cases/list seed_order"
    required_runtime = {"W2-POS-01", "W2-ZI-01", "W2-01B", "W2-02B", "W2-02C", "W2-03A", "W2-03B", "W2-03C"}
    missing = sorted(required_runtime - set(cases_raw))
    for ddl_case in ("W2-01A", "W2-02A", "W2-02C-DDL"):
        if ddl_case not in cases_raw:
            missing.append(ddl_case)
    artifact_digests = {
        case_id: row.get("artifact_digest")
        for case_id, row in cases_raw.items()
        if isinstance(row, dict) and isinstance(row.get("artifact_digest"), str)
    }
    plan = {
        "path": str(coordinates_path),
        "sha256": sha256_file(coordinates_path),
        "manifest_path": str(manifest_path) if manifest_path.is_file() else None,
        "manifest_sha256": sha256_file(manifest_path) if manifest_path.is_file() else None,
        "raw": coordinates,
        "setup_sql": [str(x) for x in seed_order],
        "cases": cases_raw,
        "missing_case_entries": missing,
        "artifact_digests": artifact_digests,
    }
    return plan, None

def sql_paths_from_value(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(x) for x in value]
    return []


def case_sql_paths(plan: dict[str, Any], case_id: str) -> list[str]:
    row = plan["cases"].get(case_id, {})
    for key in ("sql", "fixture_sql", "seed_sql", "ddl_sql"):
        paths = sql_paths_from_value(row.get(key))
        if paths:
            return paths
    return []


def read_sql(path_text: str) -> str:
    path = REPO_ROOT / path_text
    if not path.is_file():
        raise GateInfrastructureError(f"fixture SQL file absent: {path_text}")
    text = path.read_text(encoding="utf-8")
    text = text.replace("@W2_REPO_ROOT@", str(REPO_ROOT))
    fixture_root = os.environ.get("W2_FIXTURE_ROOT")
    if fixture_root:
        text = text.replace(str((FIXTURES_DIR / "external").resolve()), fixture_root)
    return text


def apply_sql_file(evidence: EvidenceLog, conn: LibpqConnection, label: str, path_text: str) -> dict[str, Any]:
    sql = read_sql(path_text)
    result, sqlstate = exec_sql(evidence, conn, label, sql)
    row = {"path": path_text, "ok": result.ok, "sqlstate": sqlstate, "error_message": result.error_message, **query_result_fields(result)}
    if not result.ok:
        # DDL-negative templates intentionally use BEGIN and expect the write-time
        # error.  Return the connection to a usable state without hiding the error.
        rollback, _ = exec_sql(evidence, conn, label + "-rollback", "ROLLBACK;")
        row["rollback_ok"] = rollback.ok
    return row


def artifact_digest_for(plan: dict[str, Any], case_id: str, default: str) -> str:
    row = plan["cases"].get(case_id, {})
    explicit = row.get("artifact_digest")
    if isinstance(explicit, str) and explicit:
        return explicit
    key = row.get("artifact_key") or row.get("artifact_role")
    artifacts = plan.get("artifact_digests") or {}
    if isinstance(key, str) and isinstance(artifacts, dict):
        value = artifacts.get(key)
        if isinstance(value, dict):
            value = value.get("artifact_digest") or value.get("sha256")
        if isinstance(value, str) and value:
            return value
    return default


def invoke_execute_step(
    evidence: EvidenceLog,
    conn: LibpqConnection,
    *,
    run_id: str,
    case_id: str,
    label: str,
    execution_id: str,
    attempt: int,
    step_label: str,
    artifact_digest: str,
    expect_receipt: bool = True,
) -> dict[str, Any]:
    marker = derive_marker8(run_id, case_id, execution_id, attempt, step_label)
    input_bytes = probe_input(marker)
    before = receipt_count(conn)
    sql = (
        "SELECT w2_execute_step("
        + sql_literal(artifact_digest)
        + ", " + sql_literal(execution_id)
        + f", {int(attempt)}, " + sql_literal(step_label)
        + ", " + sql_literal(ABI_VERSION)
        + ", " + bytea_sql(input_bytes)
        + ", " + jsonb_sql(budget_context())
        + ")::text;"
    )
    result, sqlstate = exec_sql(evidence, conn, f"{case_id}-{label}-execute", sql)
    parsed: dict[str, Any] = {}
    parse_error = None
    if result.ok and result.rows and result.rows[0] and result.rows[0][0]:
        try:
            parsed = json.loads(result.rows[0][0])
        except json.JSONDecodeError as exc:
            parse_error = str(exc)
    else:
        parse_error = result.error_message.strip()[:500]
    after = receipt_count(conn)
    projection, count_for_attempt = receipt_projection(conn, execution_id, attempt)
    return {
        "label": label,
        "execution_id": execution_id,
        "attempt": attempt,
        "step_label": step_label,
        "artifact_digest": artifact_digest,
        "marker8_hex": marker.hex(),
        "input_hex": input_bytes.hex(),
        "sqlstate": sqlstate,
        "sql_ok": result.ok,
        "sql_error": result.error_message,
        "parse_error": parse_error,
        "result": parsed,
        "receipt_before_count": before,
        "receipt_after_count": after,
        "receipt_delta": after - before,
        "receipt_projection": projection,
        "receipt_count_for_attempt": count_for_attempt,
        "expect_receipt": expect_receipt,
    }


def invoke_known_reuse(evidence: EvidenceLog, conn: LibpqConnection, *, run_id: str, artifact_digest: str) -> dict[str, Any]:
    case_id = "W2-04D"
    execution_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"pg-agent-w2:{run_id}:{case_id}"))
    step1 = "control-reuse-step1"
    step2 = "control-reuse-step2"
    m1 = derive_marker8(run_id, case_id, execution_id, 1, step1)
    m2 = derive_marker8(run_id, case_id, execution_id, 1, step2)
    sql = (
        "SELECT w2_known_reuse_control("
        + sql_literal(artifact_digest)
        + ", " + bytea_sql(probe_input(m1))
        + ", " + bytea_sql(probe_input(m2))
        + ")::text;"
    )
    result, sqlstate = exec_sql(evidence, conn, "W2-04D-known-reuse-control", sql)
    parsed: dict[str, Any] = {}
    parse_error = None
    if result.ok and result.rows and result.rows[0] and result.rows[0][0]:
        try:
            parsed = json.loads(result.rows[0][0])
        except json.JSONDecodeError as exc:
            parse_error = str(exc)
    else:
        parse_error = result.error_message.strip()[:500]
    call1 = parsed.get("call1") if isinstance(parsed.get("call1"), dict) else {}
    call2 = parsed.get("call2") if isinstance(parsed.get("call2"), dict) else {}
    invocations = [
        {"label": "reuse-call1", "marker8_hex": m1.hex(), "result": {"output_hex": call1.get("output_hex") or parsed.get("output1_hex"), "events": parsed.get("events", [])}},
        {"label": "reuse-call2", "marker8_hex": m2.hex(), "result": {"output_hex": call2.get("output_hex") or parsed.get("output2_hex"), "events": parsed.get("events", [])}},
    ]
    return {
        "control": {
            "reuse_flag": parsed.get("reuse_flag") or parsed.get("reuse_control"),
            "writes_receipt": parsed.get("writes_receipt"),
            "uses_candidate_execute_step": parsed.get("candidate_path"),
            "raw_status": parsed.get("status"),
        },
        "result": parsed,
        "sqlstate": sqlstate,
        "sql_ok": result.ok,
        "parse_error": parse_error,
        "invocations": invocations,
        "executed": result.ok,
    }


def preflight() -> dict[str, Any]:
    contract = load_probe_contract(REPO_ROOT)
    positive_rel = "v26/w2/components/artifacts/w2-state-probe.component.wasm"
    positive = REPO_ROOT / positive_rel
    entries: dict[str, Any] = {
        "probe_contract": {"path": "v26/w2/components/probe-contract.json", "sha256": sha256_file(REPO_ROOT / "v26/w2/components/probe-contract.json")},
        "authoritative_ddl": {"path": "v26/contracts/schema/0002_pgagent_wasm_catalog.sql", "sha256": sha256_file(AUTHORITATIVE_DDL)},
    }
    missing = []
    if positive.is_file():
        entries["positive_component"] = {"path": positive_rel, "sha256": sha256_file(positive), "bytes": positive.stat().st_size}
        expected = contract.get("artifacts", {}).get("w2-state-probe.component.wasm", {}).get("sha256")
        entries["positive_component"]["matches_contract"] = entries["positive_component"]["sha256"] == expected
    else:
        missing.append("positive component artifact absent")
    for rel in ["v26/w2/pgrx/Cargo.toml", "v26/w2/pgrx/Cargo.lock", "v26/w2/pgrx/src/lib.rs", "v26/w2/pgrx/w2_pgrx.control", "v26/w2/pgrx/runtime-manifest.json"]:
        path = REPO_ROOT / rel
        if path.is_file():
            entries[rel] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
        else:
            missing.append(f"Lane B input absent: {rel}")
    plan, plan_error = load_fixture_plan()
    if plan_error:
        missing.append(plan_error)
    elif plan:
        entries["lane_a_catalog_coordinates"] = {"path": plan["path"], "sha256": plan["sha256"], "missing_case_entries": plan["missing_case_entries"]}
        if plan["missing_case_entries"]:
            missing.append("Lane A manifest lacks case entries: " + ",".join(plan["missing_case_entries"]))
    return {"files": entries, "missing": missing, "fixture_plan_error": plan_error, "probe_positive_sha256": entries.get("positive_component", {}).get("sha256")}


def execution_uuid(run_id: str, case_id: str, label: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"pg-agent-w2:{run_id}:{case_id}:{label}"))


def run_integrated(run_id: str, run_dir: Path, evidence: EvidenceLog, integrity: dict[str, Any]) -> dict[str, dict[str, Any]]:
    plan, plan_error = load_fixture_plan()
    if plan is None:
        raise GateInfrastructureError(plan_error or "fixture plan unavailable")
    observations: dict[str, dict[str, Any]] = {}
    positive_default = str((plan.get("cases", {}).get("W2-POS-01") or {}).get("artifact_digest") or integrity.get("probe_positive_sha256") or "")

    fixture_root = run_dir / "external-fixture-root"
    source_external = FIXTURES_DIR / "external"
    if not source_external.is_dir():
        raise GateInfrastructureError("Lane A external fixture directory is absent")
    shutil.copytree(source_external, fixture_root, symlinks=False)
    os.environ["W2_FIXTURE_ROOT"] = str(fixture_root.resolve())
    evidence.event(
        "w2-external-fixture-root-staged",
        source=str(source_external.resolve()),
        run_private_root=str(fixture_root.resolve()),
    )

    with ScratchPostgres(evidence=evidence, prefix="v26-w2-gate-") as pg:
        cache = InstallCache(REPO_ROOT, EVIDENCE_ROOT / "build-cache", PGRX_DIR)
        install_facts = cache.install_into(evidence, pg)
        evidence.event("w2-extension-install-facts", **install_facts)
        libpq = load_libpq(pg)
        with connect(libpq, pg, "w2-target-main") as target, connect(libpq, pg, "w2-observer") as observer:
            create, _ = exec_sql(evidence, target, "create-extension", "CREATE EXTENSION w2_pgrx;")
            if not create.ok:
                raise GateInfrastructureError("CREATE EXTENSION w2_pgrx failed: " + create.error_message[:400])
            ddl_text = AUTHORITATIVE_DDL.read_text(encoding="utf-8")
            ddl, _ = exec_sql(evidence, target, "load-authoritative-0002-ddl-unchanged", ddl_text)
            if not ddl.ok:
                raise GateInfrastructureError("authoritative 0002 DDL failed: " + ddl.error_message[:400])

            for index, path in enumerate(plan["setup_sql"]):
                row = apply_sql_file(evidence, target, f"fixture-setup-{index}", str(path))
                if not row["ok"]:
                    raise GateInfrastructureError(f"Lane A setup SQL failed for {path}: {row['error_message'][:300]}")

            # DDL-negative cases are write-time-only and do not call execute_step.
            ddl_negative_results: dict[str, dict[str, Any]] = {}
            for case_id, constraint in (("W2-01A", "artifact_source_blob_digest_match"), ("W2-02A", "artifact_build_cwasm_blob_digest_match"), ("W2-02C-DDL", "artifact_build_attestation_exact_build_fk")):
                before = catalog_counts(observer)
                rows = [apply_sql_file(evidence, target, case_id + "-ddl", p) for p in case_sql_paths(plan, case_id)]
                after = catalog_counts(observer)
                ddl_negative_results[case_id] = {"executed": bool(rows), "ddl_results": rows, "catalog_counts": {"before": before, "after": after}, "expected_constraint": constraint, "invocations": []}
            observations["W2-01A"] = ddl_negative_results["W2-01A"]
            observations["W2-02A"] = ddl_negative_results["W2-02A"]

            def invoke_case(case_id: str, label: str = "call1", artifact_default: str | None = None, conn: LibpqConnection = target, execution_id: str | None = None, attempt: int = 1, expect_receipt: bool = True) -> dict[str, Any]:
                eid = execution_id or execution_uuid(run_id, case_id, label)
                digest = artifact_digest_for(plan, case_id, artifact_default or positive_default)
                return invoke_execute_step(evidence, conn, run_id=run_id, case_id=case_id, label=label, execution_id=eid, attempt=attempt, step_label=label, artifact_digest=digest, expect_receipt=expect_receipt)

            observations["W2-POS-01"] = {"executed": True, "invocations": [invoke_case("W2-POS-01")]}
            observations["W2-ZI-01"] = {"executed": True, "invocations": [invoke_case("W2-ZI-01", artifact_default=positive_default)]}
            for case_id in ("W2-01B", "W2-02B", "W2-02C", "W2-03A", "W2-03B", "W2-03C"):
                observations[case_id] = {"executed": True, "invocations": [invoke_case(case_id)]}
            ddl_02c = dict(ddl_negative_results.get("W2-02C-DDL", {}))
            runtime_invocations = observations["W2-02C"].get("invocations", [])
            ddl_02c.pop("invocations", None)
            ddl_02c.pop("executed", None)
            observations["W2-02C"].update(ddl_02c)
            observations["W2-02C"]["invocations"] = runtime_invocations
            observations["W2-02C"]["executed"] = bool(runtime_invocations)

            # W2-04A: two steps on the same backend connection.
            a1 = invoke_case("W2-04A", "fiber-alpha-step1")
            a2 = invoke_case("W2-04A", "fiber-alpha-step2")
            observations["W2-04A"] = {"executed": True, "invocations": [a1, a2]}

            # W2-04B: same execution_id, attempt 1 rolled back at top level; attempt 2 fresh transaction.
            eid_b = execution_uuid(run_id, "W2-04B", "same-execution")
            begin, _ = exec_sql(evidence, target, "W2-04B-begin", "BEGIN;")
            b1 = invoke_case("W2-04B", "attempt1", execution_id=eid_b, attempt=1, expect_receipt=False) if begin.ok else {"label": "attempt1", "execution_id": eid_b, "attempt": 1, "result": {}, "parse_error": "BEGIN failed"}
            rollback, _ = exec_sql(evidence, target, "W2-04B-rollback", "ROLLBACK;")
            residual_count, _ = receipt_projection(target, eid_b, 1)[1], None
            b2 = invoke_case("W2-04B", "attempt2", execution_id=eid_b, attempt=2)
            observations["W2-04B"] = {"executed": True, "rollback_ok": rollback.ok, "attempt1_receipt_rows_after_rollback": residual_count, "invocations": [b1, b2]}

            # W2-04C: separate target backends.  They are sequential for deterministic evidence;
            # backend identity separation is the reference point, not concurrency.
            with connect(libpq, pg, "w2-target-second") as target2:
                c1 = invoke_case("W2-04C", "backend-a", conn=target)
                c2 = invoke_case("W2-04C", "backend-b", conn=target2)
            observations["W2-04C"] = {"executed": True, "invocations": [c1, c2], "backend_pid_pair": [result_of_safe(c1), result_of_safe(c2)]}

            control = invoke_known_reuse(evidence, target, run_id=run_id, artifact_digest=artifact_digest_for(plan, "W2-04D", positive_default))
            observations["W2-04D"] = control
    return observations


def result_of_safe(invocation: dict[str, Any]) -> Any:
    result = invocation.get("result") if isinstance(invocation.get("result"), dict) else {}
    return result.get("backend_pid")


def write_missing_all(run_id: str, run_dir: Path, reason: str) -> list[dict[str, Any]]:
    docs = []
    for case_id in CASE_ORDER:
        doc = make_missing_case_document(run_id, case_id, reason, inputs={"missing_prerequisite": reason})
        write_case_document(run_dir, doc)
        docs.append(doc)
    return docs


def main() -> int:
    run_id = new_run_id()
    run_dir = EVIDENCE_ROOT / run_id
    try:
        run_dir.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        print(f"RESULT FAIL: evidence run directory already exists: {run_dir}", file=sys.stderr)
        return 2
    evidence = EvidenceLog("v26-w2-gate", repo_root=REPO_ROOT, metadata={"run_id": run_id})
    environment = {
        "run_id": run_id,
        "started_at": utc_now(),
        "python": sys.version.split()[0],
        "offline_env": {key: offline_env().get(key) for key in ("UV_OFFLINE", "UV_PYTHON_DOWNLOADS", "CARGO_NET_OFFLINE", "RUSTUP_AUTO_INSTALL")},
    }
    documents: list[dict[str, Any]] = []
    try:
        integrity = preflight()
    except Exception as exc:  # noqa: BLE001
        integrity = {"files": {}, "missing": [f"preflight infrastructure error: {type(exc).__name__}: {exc}"]}
    evidence.event("w2-preflight", **integrity)

    if integrity.get("missing"):
        reason = "; ".join(str(x) for x in integrity["missing"])
        documents = write_missing_all(run_id, run_dir, reason)
    else:
        observations: dict[str, dict[str, Any]] = {}
        try:
            observations = run_integrated(run_id, run_dir, evidence, integrity)
        except Exception as exc:  # noqa: BLE001
            evidence.event("w2-integrated-infrastructure-error", error=f"{type(exc).__name__}: {exc}")
            observations["__infrastructure_error__"] = missing_observation(f"integrated gate infrastructure error: {type(exc).__name__}: {exc}")
        infra_error = observations.pop("__infrastructure_error__", None)
        control_inherited = None
        control_obs = observations.get("W2-04D")
        if control_obs:
            # Recompute the control sensitivity fact once here so candidate-path
            # freshness cells can be honestly downgraded when the control is insensitive.
            try:
                from harness.comparator import sensitivity_control_cell

                control_inherited = sensitivity_control_cell(control_obs).get("observed", {}).get("inherited")
            except Exception:  # noqa: BLE001
                control_inherited = None
        for case_id in CASE_ORDER:
            obs = observations.get(case_id)
            if obs is None:
                reason = infra_error.get("missing_reason") if infra_error else "case was not executed; Lane A/B interface artifact missing or incomplete"
                doc = make_missing_case_document(run_id, case_id, reason)
            else:
                if case_id in {"W2-04A", "W2-04B", "W2-04C"}:
                    obs["control_inherited"] = control_inherited
                try:
                    doc = make_case_document(run_id, case_id, obs)
                except Exception as exc:  # noqa: BLE001
                    doc = make_missing_case_document(run_id, case_id, f"comparator infrastructure error: {type(exc).__name__}: {exc}")
            write_case_document(run_dir, doc)
            documents.append(doc)

    summary = summarize_case_documents(run_id, documents, environment=environment, fixture_integrity=integrity)
    write_json(run_dir / "summary.json", summary)
    evidence.data["pass"] = summary["pass"]
    evidence.write(run_dir / "harness-log.json")
    print("RESULT PASS" if summary["pass"] else "RESULT FAIL")
    print(json.dumps({"run_id": run_id, "evidence_dir": str(run_dir), "red_cases": summary["red_cases"], "cell_counts": summary["cell_counts"]}, sort_keys=True))
    return 0 if summary["pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
