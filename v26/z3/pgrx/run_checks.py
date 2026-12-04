#!/usr/bin/env python3
"""Candidate-local executable evidence gate for the v26-Z3 pgrx/Rust spike."""
from __future__ import annotations

import ctypes
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

CANDIDATE_DIR = Path(__file__).resolve().parent
Z3_DIR = CANDIDATE_DIR.parent
REPO_ROOT = Z3_DIR.parents[1]
EVIDENCE_DIR = CANDIDATE_DIR / "evidence"
BUILD_EVIDENCE_DIR = EVIDENCE_DIR / "build"
LOG_EVIDENCE_DIR = EVIDENCE_DIR / "logs"
INSTALL_EVIDENCE_DIR = EVIDENCE_DIR / "install"
sys.path.insert(0, str(Z3_DIR))

from shared.evidence import EvidenceLog, compact_text, sha256_bytes, sha256_file, write_json  # noqa: E402
from shared.pg_scratch import ScratchPostgres  # noqa: E402
from shared.pq_ctypes import (  # noqa: E402
    PGRES_TUPLES_OK,
    SUCCESS_STATUSES,
    CopiedLibpq,
    LibpqConnection,
    QueryResult,
    query_result_fields,
)
from shared.toolchain import offline_env  # noqa: E402

PG_DIAG_SQLSTATE = ord("C")
EXPECTED_LIBPQ_VERSION = 180004
COMPONENT_NAMES = (
    "z3-hello-component.wasm",
    "z3-trap-component.wasm",
    "z3-host-import-component.wasm",
)


def result_with_sqlstate(conn: LibpqConnection, sql: str) -> tuple[QueryResult, str]:
    started = time.monotonic()
    handle = conn.owner.lib.PQexec(conn.handle, sql.encode("utf-8"))
    if not handle:
        message = conn.owner.lib.PQerrorMessage(conn.handle)
        text = message.decode("utf-8", errors="replace") if message else ""
        return (
            QueryResult(
                status=-1,
                rows=[],
                error_message=text,
                command_status="",
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                connection_error_message=text,
            ),
            "",
        )
    try:
        status = int(conn.owner.lib.PQresultStatus(handle))
        raw_sqlstate = conn.owner.lib.PQresultErrorField(handle, PG_DIAG_SQLSTATE)
        sqlstate = raw_sqlstate.decode("ascii", errors="replace") if raw_sqlstate else ""
        rows: list[list[str | None]] = []
        if status == PGRES_TUPLES_OK:
            for row_index in range(int(conn.owner.lib.PQntuples(handle))):
                row: list[str | None] = []
                for field_index in range(int(conn.owner.lib.PQnfields(handle))):
                    if int(conn.owner.lib.PQgetisnull(handle, row_index, field_index)):
                        row.append(None)
                    else:
                        value = conn.owner.lib.PQgetvalue(handle, row_index, field_index)
                        row.append(value.decode("utf-8", errors="replace") if value else "")
                rows.append(row)
        error = conn.owner.lib.PQresultErrorMessage(handle)
        conn_error = conn.owner.lib.PQerrorMessage(conn.handle)
        cmd = conn.owner.lib.PQcmdStatus(handle)
        return (
            QueryResult(
                status=status,
                rows=rows,
                error_message=error.decode("utf-8", errors="replace") if error else "",
                command_status=cmd.decode("utf-8", errors="replace") if cmd else "",
                duration_ms=round((time.monotonic() - started) * 1000, 3),
                connection_error_message=conn_error.decode("utf-8", errors="replace") if conn_error else "",
            ),
            sqlstate,
        )
    finally:
        conn.owner.lib.PQclear(handle)


def exec_sql(evidence: EvidenceLog, conn: LibpqConnection, label: str, sql: str) -> tuple[QueryResult, str]:
    result, sqlstate = result_with_sqlstate(conn, sql)
    fields = query_result_fields(result)
    fields["sqlstate"] = sqlstate
    fields["error_sha256"] = sha256_bytes((result.error_message + "\n" + result.connection_error_message).encode())
    evidence.sql(label, sql, "ok" if result.ok else "error", **fields)
    return result, sqlstate


def connect_worker(libpq: CopiedLibpq, pg: ScratchPostgres, name: str) -> LibpqConnection:
    return libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name=name)


def load_libpq(pg: ScratchPostgres) -> CopiedLibpq:
    path = pg.install_dir / "lib" / "libpq.5.dylib"
    libpq = CopiedLibpq(path)
    libpq.lib.PQresultErrorField.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpq.lib.PQresultErrorField.restype = ctypes.c_char_p
    return libpq


def cargo_command(evidence: EvidenceLog, argv_tail: list[str], artifact_name: str | None, timeout: int = 120):
    argv = ["rustup", "run", "1.96.0"] + argv_tail
    result = evidence.run(argv, cwd=CANDIDATE_DIR, env=offline_env(), timeout=timeout)
    if artifact_name:
        BUILD_EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
        out = BUILD_EVIDENCE_DIR / artifact_name
        out.write_bytes(result.stdout)
        evidence.artifact(out, role="cargo-command-full-stdout", repo_root=REPO_ROOT)
    return result


def capture_cargo_facts(evidence: EvidenceLog) -> dict[str, Any]:
    facts: dict[str, Any] = {"offline_patch_manifest": []}
    cargo_toml = (CANDIDATE_DIR / "Cargo.toml").read_text(encoding="utf-8")
    facts["offline_patch_manifest"] = re.findall(r'^([A-Za-z0-9_-]+) = \{ path = "vendor/[^"]+" \}$', cargo_toml, re.M)
    for key, tail, artifact in (
        ("rustc_version", ["rustc", "--version"], None),
        ("cargo_version", ["cargo", "--version"], None),
        ("cargo_pgrx_version", ["cargo", "pgrx", "--version"], None),
        ("cargo_metadata", ["cargo", "metadata", "--format-version", "1"], "cargo-metadata.json"),
        ("cargo_tree_features", ["cargo", "tree", "-e", "features"], "cargo-tree-features.txt"),
    ):
        result = cargo_command(evidence, tail, artifact, timeout=120)
        facts[key] = {
            "exit_code": result.exit_code,
            "stdout_preview": result.stdout_text.strip()[:500],
            "stderr_preview": result.stderr_text.strip()[:500],
            "duration_ms": result.record["duration_ms"],
        }
    metadata_file = BUILD_EVIDENCE_DIR / "cargo-metadata.json"
    if metadata_file.is_file():
        try:
            metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
            packages = metadata.get("packages", [])
            wanted = {}
            for package in packages:
                if package.get("name") in {"pgrx", "pgrx-pg-sys", "wasmtime", "bitflags"}:
                    wanted[package["name"]] = {
                        "version": package.get("version"),
                        "manifest_path": package.get("manifest_path"),
                        "features": package.get("features", {}),
                    }
            facts["selected_package_facts"] = wanted
        except Exception as exc:  # noqa: BLE001
            facts["metadata_parse_error"] = f"{type(exc).__name__}: {exc}"
    lock = CANDIDATE_DIR / "Cargo.lock"
    if lock.is_file():
        evidence.artifact(lock, role="cargo-lockfile", repo_root=REPO_ROOT)
    return facts


def verify_component_artifacts(evidence: EvidenceLog) -> dict[str, Any]:
    manifest_path = Z3_DIR / "component" / "artifacts" / "digest-manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows = {}
    ok = True
    for name in COMPONENT_NAMES:
        shared = Z3_DIR / "component" / "artifacts" / name
        local = CANDIDATE_DIR / "components" / name
        expected = manifest["artifacts"][name]
        shared_hash = sha256_file(shared)
        local_hash = sha256_file(local)
        row = {
            "expected_sha256": expected["sha256"],
            "expected_bytes": expected["bytes"],
            "shared_sha256": shared_hash,
            "local_sha256": local_hash,
            "shared_match": shared_hash == expected["sha256"],
            "local_match": local_hash == expected["sha256"],
        }
        row["pass"] = row["shared_match"] and row["local_match"]
        ok = ok and row["pass"]
        rows[name] = row
    result = {"pass": ok, "artifacts": rows, "manifest_sha256": sha256_file(manifest_path)}
    evidence.event("component-artifact-hash-verification", **result)
    return result


def memory_sql() -> str:
    return (
        "select coalesce(sum(total_bytes), 0)::text, count(*)::text, "
        "coalesce(sum(used_bytes), 0)::text, coalesce(sum(free_bytes), 0)::text "
        "from pg_catalog.pg_backend_memory_contexts"
    )


def memory_snapshot(conn: LibpqConnection, evidence: EvidenceLog, label: str) -> dict[str, int] | None:
    result, _ = exec_sql(evidence, conn, label, memory_sql())
    if not result.ok or not result.rows or len(result.rows[0]) != 4:
        return None
    try:
        total, count, used, free = (int(value or "0") for value in result.rows[0])
    except ValueError:
        return None
    return {"total_bytes": total, "context_count": count, "used_bytes": used, "free_bytes": free}


def scalar_json(conn: LibpqConnection, evidence: EvidenceLog, label: str, sql: str) -> Any:
    result, _ = exec_sql(evidence, conn, label, sql)
    if not result.ok or not result.rows or not result.rows[0] or result.rows[0][0] is None:
        return {"query_failed": True, "error_preview": result.error_message.strip()[:300]}
    try:
        return json.loads(result.rows[0][0])
    except json.JSONDecodeError:
        return {"json_parse_failed": result.rows[0][0][:300]}


def residue_snapshot(worker: LibpqConnection, observer: LibpqConnection, evidence: EvidenceLog, pid: int, prefix: str = "e4-residue") -> dict[str, Any]:
    activity_sql = f"""select coalesce((select to_jsonb(a)::text from (
select state, backend_xid is not null as has_backend_xid, backend_xmin is not null as has_backend_xmin,
xact_start is not null as has_xact_start, wait_event_type, wait_event, backend_type, query
from pg_catalog.pg_stat_activity where pid = {pid}) as a), '{{}}'::text);"""
    locks_sql = f"""select coalesce(jsonb_agg(to_jsonb(l)), '[]'::jsonb)::text from (
select locktype, mode, granted, fastpath, count(*)::integer as count from pg_catalog.pg_locks
where pid = {pid} group by locktype, mode, granted, fastpath order by locktype, mode, granted, fastpath) as l;"""
    subxact_sql = f"""select coalesce((select to_jsonb(s)::text from (
select sub.subxact_count, sub.subxact_overflowed from pg_stat_get_backend_idset() as id
join lateral pg_stat_get_backend_subxact(id) as sub on true where pg_stat_get_backend_pid(id) = {pid}) as s), '{{}}'::text);"""
    prepared_sql = "select count(*)::text from pg_catalog.pg_prepared_xacts;"
    activity = scalar_json(observer, evidence, prefix + "-activity", activity_sql)
    locks = scalar_json(observer, evidence, prefix + "-locks", locks_sql)
    subxact = scalar_json(observer, evidence, prefix + "-subxact", subxact_sql)
    prepared_result, _ = exec_sql(evidence, observer, prefix + "-prepared-xacts", prepared_sql)
    debug_result, _ = exec_sql(evidence, worker, prefix + "-debug-xact-state", "select z3_debug_xact_state();")
    lock_count = sum(int(row.get("count", 0)) for row in locks) if isinstance(locks, list) else -1
    prepared_count = int(prepared_result.rows[0][0]) if prepared_result.ok and prepared_result.rows else -1
    checks = {
        "activity_row_present": bool(activity),
        "target_idle": isinstance(activity, dict) and activity.get("state") == "idle",
        "no_backend_xid": isinstance(activity, dict) and activity.get("has_backend_xid") is False,
        "no_backend_xmin": isinstance(activity, dict) and activity.get("has_backend_xmin") is False,
        "no_xact_start": isinstance(activity, dict) and activity.get("has_xact_start") is False,
        "no_non_client_wait": isinstance(activity, dict) and (activity.get("wait_event") is None or activity.get("wait_event_type") in (None, "Client")),
        "no_locks": lock_count == 0,
        "prepared_xacts_zero": prepared_count == 0,
        "subxact_row_present": bool(subxact),
        "subxact_count_zero": isinstance(subxact, dict) and subxact.get("subxact_count") == 0,
        "subxact_not_overflowed": isinstance(subxact, dict) and subxact.get("subxact_overflowed") is False,
        "debug_xact_available": debug_result.ok,
    }
    return {
        "activity": activity,
        "locks": locks,
        "lock_count": lock_count,
        "subxact": subxact,
        "prepared_xacts_count": prepared_count,
        "debug_xact_state": debug_result.rows[0][0] if debug_result.ok and debug_result.rows else debug_result.error_message.strip(),
        "wait_event_exact": activity.get("wait_event") if isinstance(activity, dict) else None,
        "wait_event_type_exact": activity.get("wait_event_type") if isinstance(activity, dict) else None,
        "wait_event_note": "idle client backends normally report Client/ClientRead in PostgreSQL 18; the residue gate rejects non-client waits rather than treating that normal idle read wait as corruption",
        "checks": checks,
        "pass": all(checks.values()),
    }


def round_kind(round_no: int) -> str:
    return ("error", "trap", "cancel")[round_no % 3]


def run_mixed_e4(worker: LibpqConnection, observer: LibpqConnection, evidence: EvidenceLog) -> dict[str, Any]:
    pid_result, _ = exec_sql(evidence, worker, "e4-worker-pid", "select pg_backend_pid()::text;")
    pid = int(pid_result.rows[0][0]) if pid_result.ok and pid_result.rows else -1
    for label, sql in (
        ("e4-warmup-error", "select z3_error_probe();"),
        ("e4-warmup-trap", "select z3_trap_probe(decode('41424300ff','hex'));"),
    ):
        exec_sql(evidence, worker, label, sql)
        exec_sql(evidence, worker, label + "-liveness", "select 1;")
    exec_sql(evidence, worker, "e4-warmup-cancel-set-timeout", "SET statement_timeout = '30ms';")
    exec_sql(evidence, worker, "e4-warmup-cancel", "select z3_cancel_probe();")
    exec_sql(evidence, worker, "e4-warmup-cancel-reset-timeout", "RESET statement_timeout;")
    exec_sql(evidence, worker, "e4-warmup-cancel-liveness", "select 1;")
    memory_snapshot(worker, evidence, "e4-memory-warmup1")
    baseline = memory_snapshot(worker, evidence, "e4-memory-warmup2-baseline")

    rounds: list[dict[str, Any]] = []
    expected_mismatches: list[dict[str, Any]] = []
    liveness_failures: list[int] = []
    for round_no in range(100):
        kind = round_kind(round_no)
        prefix = f"e4-round-{round_no:03d}-{kind}"
        round_info: dict[str, Any] = {"round_no": round_no, "kind": kind}
        if kind == "error":
            result, sqlstate = exec_sql(evidence, worker, prefix, "select z3_error_probe();")
            expected_ok = (not result.ok) and sqlstate == "22012"
        elif kind == "trap":
            result, sqlstate = exec_sql(evidence, worker, prefix, "select z3_trap_probe(decode('41424300ff','hex'));")
            expected_ok = (not result.ok) and sqlstate == "38000"
        else:
            set_result, _ = exec_sql(evidence, worker, prefix + "-set-timeout", "SET statement_timeout = '30ms';")
            result, sqlstate = exec_sql(evidence, worker, prefix, "select z3_cancel_probe();")
            reset_result, _ = exec_sql(evidence, worker, prefix + "-reset-timeout", "RESET statement_timeout;")
            expected_ok = set_result.ok and (not result.ok) and sqlstate == "57014" and reset_result.ok
            round_info["set_timeout_ok"] = set_result.ok
            round_info["reset_timeout_ok"] = reset_result.ok
        round_info.update(
            status=result.status_name,
            ok=result.ok,
            sqlstate=sqlstate,
            error_preview=result.error_message.strip()[:300],
            connection_error_preview=result.connection_error_message.strip()[:300],
            expected_ok=expected_ok,
        )
        live, _ = exec_sql(evidence, worker, prefix + "-liveness", "select 1;")
        live_ok = live.ok and live.rows == [["1"]]
        round_info["liveness_ok"] = live_ok
        if not expected_ok:
            expected_mismatches.append({"round_no": round_no, "kind": kind, "sqlstate": sqlstate, "error": result.error_message.strip()[:180]})
        if not live_ok:
            liveness_failures.append(round_no)
        rounds.append(round_info)

    final_memory = memory_snapshot(worker, evidence, "e4-memory-final")
    final_live, _ = exec_sql(evidence, worker, "e4-final-liveness", "select 1;")
    residue = residue_snapshot(worker, observer, evidence, pid)
    memory_delta = None
    memory_within = False
    if baseline and final_memory:
        delta = final_memory["total_bytes"] - baseline["total_bytes"]
        memory_within = abs(delta) * 100 <= baseline["total_bytes"] * 10
        memory_delta = {
            "delta_bytes": delta,
            "abs_delta_percent": (abs(delta) * 100.0 / baseline["total_bytes"]) if baseline["total_bytes"] else 0.0,
            "within_strict_integer_10_percent": memory_within,
        }
    checks = {
        "exactly_100_rounds": len(rounds) == 100,
        "deterministic_cycle": all(row["kind"] == round_kind(row["round_no"]) for row in rounds),
        "expected_classifications": not expected_mismatches,
        "per_round_liveness": not liveness_failures,
        "final_liveness": final_live.ok and final_live.rows == [["1"]],
        "memory_baseline_available": baseline is not None,
        "memory_final_available": final_memory is not None,
        "memory_within_10_percent_integer_gate": memory_within,
        "residue_pass": residue["pass"],
    }
    return {
        "method": "fresh wasmtime engine/store/component instance per SQL probe call; mixed error/trap/cancel rounds on one worker libpq connection",
        "baseline": baseline,
        "final_memory": final_memory,
        "memory_delta": memory_delta,
        "rounds": rounds,
        "expected_mismatches": expected_mismatches,
        "liveness_failures": liveness_failures,
        "residue": residue,
        "checks": checks,
        "pass": all(checks.values()),
    }


def install_manually(pg: ScratchPostgres, dylib: Path) -> None:
    control = (INSTALL_EVIDENCE_DIR / "z3_pgrx.control").read_text(encoding="utf-8")
    sql = (INSTALL_EVIDENCE_DIR / "z3_pgrx--0.1.0.sql").read_text(encoding="utf-8")
    pg.install_extension_files("z3_pgrx", control=control, sql_files={"z3_pgrx--0.1.0.sql": sql})
    pg.install_shared_library(dylib, dest_name="z3_pgrx.dylib")



def controlled_function_residue_probe(
    pg: ScratchPostgres,
    libpq: CopiedLibpq,
    evidence: EvidenceLog,
    label: str,
    sql: str,
) -> dict[str, Any]:
    """Run a controlled SQL function on a fresh worker and collect backend/xact residue."""
    row: dict[str, Any] = {"label": label, "statement": sql}
    try:
        with connect_worker(libpq, pg, "z3-pgrx-" + label) as worker, connect_worker(libpq, pg, "z3-pgrx-" + label + "-observer") as observer:
            pid_result, _ = exec_sql(evidence, worker, label + "-pid", "select pg_backend_pid()::text;")
            pid = int(pid_result.rows[0][0]) if pid_result.ok and pid_result.rows else -1
            result, sqlstate = exec_sql(evidence, worker, label, sql)
            live, _ = exec_sql(evidence, worker, label + "-same-backend-liveness", "select 1;")
            residue = residue_snapshot(worker, observer, evidence, pid, prefix=label + "-residue") if pid >= 0 else {"pass": False, "error": "missing pid"}
            first_text = result.rows[0][0] if result.rows and result.rows[0] and result.rows[0][0] is not None else ""
            row.update(
                status=result.status_name,
                outer_sql_ok=result.ok,
                rows=result.rows,
                sqlstate=sqlstate,
                error_preview=result.error_message.strip()[:500],
                connection_error_preview=result.connection_error_message.strip()[:500],
                same_backend_liveness=live.ok and live.rows == [["1"]],
                component_controlled_error_indicated=isinstance(first_text, str) and "host-call-error=" in first_text,
                protected_conversion_indicated=isinstance(first_text, str) and "converted inside host callback" in first_text,
                caught_panic_conversion_indicated=isinstance(first_text, str) and "host Rust panic caught inside host callback" in first_text,
                residue=residue,
            )
    except Exception as exc:  # noqa: BLE001
        row.update(exception=f"{type(exc).__name__}: {compact_text(str(exc), 240)}")
    time.sleep(0.2)
    try:
        with connect_worker(libpq, pg, "z3-pgrx-post-" + label) as conn:
            fresh, _ = exec_sql(evidence, conn, label + "-fresh-backend-validation", "select 1;")
            row["fresh_backend_validation"] = fresh.ok and fresh.rows == [["1"]]
    except Exception as exc:  # noqa: BLE001
        row["fresh_backend_validation"] = False
        row["fresh_backend_exception"] = f"{type(exc).__name__}: {compact_text(str(exc), 240)}"
    return row

def probe_in_fresh_backend(pg: ScratchPostgres, libpq: CopiedLibpq, evidence: EvidenceLog, label: str, sql: str) -> dict[str, Any]:
    row: dict[str, Any] = {"label": label, "statement": sql}
    try:
        with connect_worker(libpq, pg, "z3-pgrx-" + label) as conn:
            result, sqlstate = exec_sql(evidence, conn, label, sql)
            live, _ = exec_sql(evidence, conn, label + "-same-backend-liveness", "select 1;")
            row.update(
                status=result.status_name,
                ok=result.ok,
                rows=result.rows,
                sqlstate=sqlstate,
                error_preview=result.error_message.strip()[:500],
                connection_error_preview=result.connection_error_message.strip()[:500],
                same_backend_liveness=live.ok and live.rows == [["1"]],
            )
    except Exception as exc:  # noqa: BLE001
        row.update(exception=f"{type(exc).__name__}: {compact_text(str(exc), 240)}")
    time.sleep(0.2)
    try:
        with connect_worker(libpq, pg, "z3-pgrx-post-" + label) as conn:
            fresh, _ = exec_sql(evidence, conn, label + "-fresh-backend-validation", "select 1;")
            row["fresh_backend_validation"] = fresh.ok and fresh.rows == [["1"]]
    except Exception as exc:  # noqa: BLE001
        row["fresh_backend_validation"] = False
        row["fresh_backend_exception"] = f"{type(exc).__name__}: {compact_text(str(exc), 240)}"
    return row


def sequence_in_fresh_backend(
    pg: ScratchPostgres,
    libpq: CopiedLibpq,
    evidence: EvidenceLog,
    label: str,
    statements: list[str],
) -> dict[str, Any]:
    row: dict[str, Any] = {"label": label, "statements": statements, "results": []}
    try:
        with connect_worker(libpq, pg, "z3-pgrx-" + label) as conn:
            for index, sql in enumerate(statements):
                result, sqlstate = exec_sql(evidence, conn, f"{label}-{index}", sql)
                row["results"].append(
                    {
                        "index": index,
                        "status": result.status_name,
                        "ok": result.ok,
                        "rows": result.rows,
                        "sqlstate": sqlstate,
                        "error_preview": result.error_message.strip()[:500],
                        "connection_error_preview": result.connection_error_message.strip()[:500],
                    }
                )
                if result.status == -1 or "server closed the connection" in result.connection_error_message:
                    break
            live, _ = exec_sql(evidence, conn, label + "-same-backend-liveness", "select 1;")
            row["same_backend_liveness"] = live.ok and live.rows == [["1"]]
    except Exception as exc:  # noqa: BLE001
        row["exception"] = f"{type(exc).__name__}: {compact_text(str(exc), 240)}"
    time.sleep(0.3)
    try:
        with connect_worker(libpq, pg, "z3-pgrx-post-" + label) as conn:
            fresh, _ = exec_sql(evidence, conn, label + "-fresh-backend-validation", "select 1;")
            row["fresh_backend_validation"] = fresh.ok and fresh.rows == [["1"]]
    except Exception as exc:  # noqa: BLE001
        row["fresh_backend_validation"] = False
        row["fresh_backend_exception"] = f"{type(exc).__name__}: {compact_text(str(exc), 240)}"
    return row


def copy_log(pg: ScratchPostgres, filename: str, evidence: EvidenceLog) -> dict[str, Any]:
    if pg.log_path is None or not pg.log_path.is_file():
        return {"copied": False}
    LOG_EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    dest = LOG_EVIDENCE_DIR / filename
    shutil.copy2(pg.log_path, dest)
    entry = evidence.artifact(dest, role="postgresql-server-log", repo_root=REPO_ROOT)
    text = dest.read_text(encoding="utf-8", errors="replace")
    return {
        "copied": True,
        "artifact": entry,
        "sha256": sha256_file(dest),
        "contains_spi_stack_warning": "non-empty SPI stack" in text,
        "contains_crash_or_signal": any(fragment in text for fragment in ("was terminated by signal", "server process exited", "database system was interrupted", "crash recovery")),
        "tail_preview": text[-1000:],
    }


def probe_cases_expected(stdout: str) -> dict[str, Any]:
    raw_lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    # psql emits a harmless "Output format is unaligned." metacommand notice
    # when -f is used without interactive-quiet mode. Preserve the raw lines
    # but apply the README's exact contract to the tuple lines themselves.
    lines = [line for line in raw_lines if line.startswith("contract|") or line.startswith("case-")]
    expected = [
        "contract|z3_probe|input bytea|bytea",
        "case-empty|7a332d68656c6c6f3a",
        "case-binary-mixed|7a332d68656c6c6f3a41424300ff",
    ]
    return {"expected": expected, "actual": lines, "raw_actual": raw_lines, "pass": lines == expected}


def classify_generated_sql(sql_text: str) -> dict[str, Any]:
    probe_match = re.search(r'CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+"z3_probe"\((.*?)\)\s*RETURNS\s+bytea(?P<tail>.*?);', sql_text, re.I | re.S)
    tail = probe_match.group("tail") if probe_match else ""
    return {
        "z3_probe_statement_found": probe_match is not None,
        "strict": bool(re.search(r"\bSTRICT\b", tail, re.I)),
        "volatility": "IMMUTABLE" if re.search(r"\bIMMUTABLE\b", tail, re.I) else ("STABLE" if re.search(r"\bSTABLE\b", tail, re.I) else "VOLATILE-or-default"),
        "tail_preview": " ".join(tail.split())[:500],
    }



def sequence_result(row: dict[str, Any], index: int) -> dict[str, Any]:
    results = row.get("results") or []
    return results[index] if len(results) > index else {}


def followup_evidence_summary(details: dict[str, Any]) -> dict[str, Any]:
    destructive = details.get("destructive_unwind_probes", {})
    protected = destructive.get("f2_protected_host_pg_error", {})
    caught = destructive.get("host_panic_caught_locally", {})
    uncaught = destructive.get("host_panic_unwind", {})
    conservative_fresh = destructive.get("p3_conservative_trap_fresh", {})
    all_conservative = destructive.get("p3_all_conservative_hello_then_trap", {})
    mixed = destructive.get("p3_conservative_first_then_trap", {})
    default = destructive.get("p3_default_first_then_trap", {})
    classification_rows = details.get("basic_probes", {}).get("trap_classification", {}).get("rows", [])
    classification_text = json.dumps(classification_rows)

    protected_text = json.dumps(protected.get("rows", []))
    protected_controlled = bool(
        protected.get("outer_sql_ok") is True
        and protected.get("component_controlled_error_indicated") is True
        and protected.get("protected_conversion_indicated") is True
        and protected.get("same_backend_liveness") is True
        and protected.get("fresh_backend_validation") is True
        and protected.get("residue", {}).get("pass") is True
    )
    protected_facts = {
        "controlled_error_to_extension_and_sql_success": protected_controlled,
        "outer_sql_ok": protected.get("outer_sql_ok"),
        "sqlstate": protected.get("sqlstate"),
        "same_backend_liveness": protected.get("same_backend_liveness"),
        "fresh_backend_validation": protected.get("fresh_backend_validation"),
        "residue_pass": protected.get("residue", {}).get("pass"),
        "copied_sqlstate_present": "ERRCODE_DIVISION_BY_ZERO" in protected_text,
        "copied_sqlstate_22012_present": "sqlstate=22012" in protected_text,
        "copied_message_present": "division by zero" in protected_text,
        "nest_level_restored_text_present": "before_nest=1; after_nest=1" in protected_text,
        "rows": protected.get("rows"),
        "exception": protected.get("exception"),
    }

    caught_controlled = bool(
        caught.get("outer_sql_ok") is True
        and caught.get("component_controlled_error_indicated") is True
        and caught.get("caught_panic_conversion_indicated") is True
        and caught.get("same_backend_liveness") is True
        and caught.get("fresh_backend_validation") is True
        and caught.get("residue", {}).get("pass") is True
    )
    caught_facts = {
        "controlled_error_to_extension_and_sql_success": caught_controlled,
        "outer_sql_ok": caught.get("outer_sql_ok"),
        "sqlstate": caught.get("sqlstate"),
        "same_backend_liveness": caught.get("same_backend_liveness"),
        "fresh_backend_validation": caught.get("fresh_backend_validation"),
        "residue_pass": caught.get("residue", {}).get("pass"),
        "rows": caught.get("rows"),
        "exception": caught.get("exception"),
        "uncaught_contrast": {
            "sqlstate": uncaught.get("sqlstate"),
            "ok": uncaught.get("ok"),
            "same_backend_liveness": uncaught.get("same_backend_liveness"),
            "meaning": "uncaught host panic bypassed the typed-call error return path and became PostgreSQL XX000 at the SQL boundary",
        },
    }

    cons0 = sequence_result(conservative_fresh, 0)
    ac0 = sequence_result(all_conservative, 0)
    ac1 = sequence_result(all_conservative, 1)
    mix1 = sequence_result(mixed, 1)
    d0 = sequence_result(default, 0)
    d1 = sequence_result(default, 1)
    conservative_fresh_controlled = cons0.get("sqlstate") == "38000" and conservative_fresh.get("same_backend_liveness") is True
    all_conservative_controlled = bool(
        ac0.get("ok") is True
        and ac1.get("sqlstate") == "38000"
        and all_conservative.get("same_backend_liveness") is True
        and all_conservative.get("fresh_backend_validation") is True
    )
    default_controlled = bool(
        d0.get("ok") is True
        and d1.get("sqlstate") == "38000"
        and default.get("same_backend_liveness") is True
        and default.get("fresh_backend_validation") is True
    )
    mixed_backend_lost = bool(
        mixed.get("same_backend_liveness") is False
        or "server closed the connection" in str(mix1.get("connection_error_preview", ""))
    )
    if all_conservative_controlled and default_controlled and mixed_backend_lost:
        ordering_interpretation = "mixed conservative/default ordering crash reproduced; all-conservative and all-default sequences were controlled in this run"
    elif mixed_backend_lost:
        ordering_interpretation = "mixed ordering backend loss reproduced, but one or more controls did not establish the clean comparison"
    else:
        ordering_interpretation = "mixed ordering backend loss was not reproduced in this run"
    sequence_facts = {
        "conservative_trap_fresh_controlled": conservative_fresh_controlled,
        "all_conservative_controlled": all_conservative_controlled,
        "all_default_controlled": default_controlled,
        "mixed_conservative_then_default_backend_lost": mixed_backend_lost,
        "ordering_interpretation": ordering_interpretation,
        "conservative_trap_fresh": conservative_fresh,
        "all_conservative": all_conservative,
        "mixed_conservative_then_default": mixed,
        "all_default": default,
    }

    typed_out_of_fuel_budgets = re.findall(
        r"out-of-fuel-budget-(\d+): stage=typed-call error-returned=true downcast_trap=OutOfFuel root_cause_is_trap=true",
        classification_text,
    )
    instantiation_out_of_fuel_budgets = re.findall(
        r"out-of-fuel-budget-(\d+): stage=instantiate error-returned=true downcast_trap=OutOfFuel root_cause_is_trap=true",
        classification_text,
    )
    classification_facts = {
        "api_compile_evidence": "src/lib.rs uses wasmtime::Error::downcast_ref::<wasmtime::Trap>(), Error::root_cause().is::<wasmtime::Trap>(), and public wasmtime::Trap enum variants",
        "probe_ok": details.get("basic_probes", {}).get("trap_classification", {}).get("ok"),
        "unreachable_typed_call_structured": "unreachable: stage=typed-call error-returned=true downcast_trap=UnreachableCodeReached root_cause_is_trap=true" in classification_text,
        "out_of_fuel_typed_call_structured": bool(typed_out_of_fuel_budgets),
        "out_of_fuel_instantiate_structured": bool(instantiation_out_of_fuel_budgets),
        "typed_out_of_fuel_budgets": typed_out_of_fuel_budgets,
        "instantiation_out_of_fuel_budgets": instantiation_out_of_fuel_budgets,
        "epoch_interrupt_typed_call_structured": "epoch-interrupt: stage=typed-call error-returned=true downcast_trap=Interrupt root_cause_is_trap=true" in classification_text,
        "string_matching_not_needed_for_variants": True,
        "rows": classification_rows,
    }

    return {
        "schema": "v26-z3-pgrx-followup-evidence-v1",
        "protected_host_import_pg_error": protected_facts,
        "locally_caught_host_import_panic": caught_facts,
        "macos_conservative_sequences": sequence_facts,
        "structured_trap_classification": classification_facts,
        "probe_execution_complete": bool(
            bool(protected)
            and bool(caught)
            and protected.get("exception") is None
            and caught.get("exception") is None
            and classification_facts["probe_ok"] is True
            and bool(conservative_fresh)
            and bool(all_conservative)
            and bool(default)
        ),
    }

def main() -> int:
    for directory in (EVIDENCE_DIR, BUILD_EVIDENCE_DIR, LOG_EVIDENCE_DIR, INSTALL_EVIDENCE_DIR):
        directory.mkdir(parents=True, exist_ok=True)
    evidence = EvidenceLog(
        "z3-pgrx-candidate-gate",
        repo_root=REPO_ROOT,
        metadata={"candidate": "pgrx", "rust_toolchain": "1.96.0", "pgrx": "0.19.1", "wasmtime_crate": "44.0.0"},
    )
    matrix = {key: {"state": "missing", "summary": "not run"} for key in ("P1", "E1", "E2", "E3", "E4", "E5", "P3")}
    details: dict[str, Any] = {}
    artifact_check = {"pass": False}
    infrastructure_error = None
    gate_inconsistencies: list[str] = []

    try:
        artifact_check = verify_component_artifacts(evidence)
        cargo_facts = capture_cargo_facts(evidence)
        details["cargo_facts"] = cargo_facts

        with ScratchPostgres(evidence=evidence, prefix="z3-pgrx-primary-") as pg:
            install_argv = [
                "rustup", "run", "1.96.0", "cargo", "pgrx", "install",
                "--manifest-path", str(CANDIDATE_DIR / "Cargo.toml"),
                "--pg-config", str(pg.install_bin_dir / "pg_config"),
            ]
            install = evidence.run(install_argv, cwd=CANDIDATE_DIR, env=offline_env(), timeout=300)
            details["primary_install"] = {
                "exit_code": install.exit_code,
                "duration_ms": install.record["duration_ms"],
                "stderr_preview": install.stderr_text[-800:],
                "stdout_preview": install.stdout_text[-800:],
                "profile": "dev/unwind",
            }
            if install.exit_code != 0:
                for key in matrix:
                    matrix[key] = {"state": "fail", "summary": "primary cargo pgrx install failed", "install_exit_code": install.exit_code}
                raise RuntimeError("primary cargo pgrx install failed")

            scratch_sql = pg.extension_dir / "z3_pgrx--0.1.0.sql"
            scratch_control = pg.extension_dir / "z3_pgrx.control"
            scratch_dylib = pg.pkglib_dir / "z3_pgrx.dylib"
            shutil.copy2(scratch_sql, INSTALL_EVIDENCE_DIR / "z3_pgrx--0.1.0.sql")
            shutil.copy2(scratch_control, INSTALL_EVIDENCE_DIR / "z3_pgrx.control")
            evidence.artifact(INSTALL_EVIDENCE_DIR / "z3_pgrx--0.1.0.sql", role="generated-extension-sql", repo_root=REPO_ROOT)
            evidence.artifact(INSTALL_EVIDENCE_DIR / "z3_pgrx.control", role="extension-control", repo_root=REPO_ROOT)
            generated_sql_text = scratch_sql.read_text(encoding="utf-8")
            details["generated_sql_facts"] = classify_generated_sql(generated_sql_text)
            details["primary_dylib"] = {"sha256": sha256_file(scratch_dylib), "bytes": scratch_dylib.stat().st_size}
            otool = evidence.run(["otool", "-L", str(scratch_dylib)], cwd=REPO_ROOT, env=offline_env(), timeout=20)
            (BUILD_EVIDENCE_DIR / "otool-primary.txt").write_bytes(otool.stdout + b"\n--- stderr ---\n" + otool.stderr)
            evidence.artifact(BUILD_EVIDENCE_DIR / "otool-primary.txt", role="primary-dylib-otool", repo_root=REPO_ROOT)

            libpq = load_libpq(pg)
            transport = {
                "libpq_version": libpq.version(),
                "libpq_path": str(pg.install_dir / "lib" / "libpq.5.dylib"),
                "libpq_sha256": sha256_file(pg.install_dir / "lib" / "libpq.5.dylib"),
            }
            evidence.event("copied-libpq-transport", **transport)
            details["transport"] = transport

            with connect_worker(libpq, pg, "z3-pgrx-setup") as setup:
                create, _ = exec_sql(evidence, setup, "create-extension", "CREATE EXTENSION z3_pgrx;")
                if not create.ok:
                    raise RuntimeError("CREATE EXTENSION failed: " + create.error_message.strip()[:300])

            probe_argv = [
                str(pg.install_bin_dir / "psql"), "-h", str(pg.socket_dir), "-p", str(pg.port),
                "-U", "postgres", "-d", "postgres", "-XAt", "-v", "ON_ERROR_STOP=1",
                "-f", str(Z3_DIR / "sql" / "probe_cases.sql"),
            ]
            probe_cmd = evidence.run(probe_argv, cwd=REPO_ROOT, env=offline_env(), timeout=30)
            probe_cases = probe_cases_expected(probe_cmd.stdout_text)
            probe_cases["exit_code"] = probe_cmd.exit_code
            probe_cases["pass"] = probe_cases["pass"] and probe_cmd.exit_code == 0
            details["probe_cases"] = probe_cases

            with connect_worker(libpq, pg, "z3-pgrx-basic") as basic:
                null_result, _ = exec_sql(evidence, basic, "p1-null-behavior", "select z3_probe(NULL) is null;")
                trap, trap_sqlstate = exec_sql(evidence, basic, "p1-trap-preprobe", "select z3_trap_probe(decode('41424300ff','hex'));")
                error_probe, error_sqlstate = exec_sql(evidence, basic, "error-probe-preprobe", "select z3_error_probe();")
                e1, _ = exec_sql(evidence, basic, "e1-safe-spi-catch", "select z3_e1_catch_error();")
                e1_live, _ = exec_sql(evidence, basic, "e1-safe-spi-liveness", "select 1;")
                e5, _ = exec_sql(evidence, basic, "e5-error-value", "select z3_e5_error_value();")
                e5_live, _ = exec_sql(evidence, basic, "e5-liveness", "select 1;")
                e2catch, _ = exec_sql(evidence, basic, "e2-catch-unwind", "select z3_e2_catch_unwind();")
                e2panic, e2panic_sqlstate = exec_sql(evidence, basic, "e2-normal-panic", "select z3_e2_panic();")
                e2panic_live, _ = exec_sql(evidence, basic, "e2-normal-panic-liveness", "select 1;")
                p3probe, _ = exec_sql(evidence, basic, "p3-runtime-api-probe", "select z3_p3_api_probe();")
                trapclass, _ = exec_sql(evidence, basic, "p3-structured-trap-classification", "select z3_p3_trap_classification();")

                exec_sql(evidence, basic, "e5-cancel-set-timeout", "SET statement_timeout = '30ms';")
                e5cancel, e5cancel_sqlstate = exec_sql(evidence, basic, "e5-cancel-rethrow", "select z3_e5_cancel_rethrow_probe();")
                e5cancel_reset, _ = exec_sql(evidence, basic, "e5-cancel-reset-timeout", "RESET statement_timeout;")
                e5cancel_live, _ = exec_sql(evidence, basic, "e5-cancel-liveness", "select 1;")

            details["basic_probes"] = {
                "null_behavior_rows": null_result.rows,
                "trap": {"ok": trap.ok, "sqlstate": trap_sqlstate, "error_preview": trap.error_message.strip()[:400]},
                "error_probe": {"ok": error_probe.ok, "sqlstate": error_sqlstate, "error_preview": error_probe.error_message.strip()[:300]},
                "e1": {"ok": e1.ok, "rows": e1.rows, "liveness": e1_live.ok},
                "e5": {"ok": e5.ok, "rows": e5.rows, "liveness": e5_live.ok},
                "e2catch": {"ok": e2catch.ok, "rows": e2catch.rows},
                "e2panic": {"ok": e2panic.ok, "sqlstate": e2panic_sqlstate, "error_preview": e2panic.error_message.strip()[:300], "liveness": e2panic_live.ok},
                "p3probe": {"ok": p3probe.ok, "rows": p3probe.rows},
                "trap_classification": {"ok": trapclass.ok, "rows": trapclass.rows},
                "e5cancel": {
                    "ok": e5cancel.ok,
                    "sqlstate": e5cancel_sqlstate,
                    "error_preview": e5cancel.error_message.strip()[:300],
                    "reset_ok": e5cancel_reset.ok,
                    "liveness": e5cancel_live.ok and e5cancel_live.rows == [["1"]],
                },
            }

            with connect_worker(libpq, pg, "z3-pgrx-e4-worker") as worker, connect_worker(libpq, pg, "z3-pgrx-e4-observer") as observer:
                details["e4"] = run_mixed_e4(worker, observer, evidence)
            # Preserve the E4 log slice before deliberate post-E4 destructive
            # probes add intentional crash/SPI-residue evidence to the primary log.
            details["e4_log"] = copy_log(pg, "e4-postgres.log", evidence)

            destructive_main: dict[str, Any] = {}
            destructive_main["f2_protected_host_pg_error"] = controlled_function_residue_probe(
                pg, libpq, evidence, "f2-protected-host-pg-error", "select z3_f2_host_pg_error_protected();"
            )
            destructive_main["host_panic_caught_locally"] = controlled_function_residue_probe(
                pg, libpq, evidence, "e2-host-panic-caught-locally", "select z3_e2_host_panic_caught();"
            )
            destructive_main["host_panic_unwind"] = probe_in_fresh_backend(pg, libpq, evidence, "e2-host-panic-unwind", "select z3_e2_host_panic();")
            destructive_main["e3_natural_pgrx"] = probe_in_fresh_backend(pg, libpq, evidence, "e3-natural-pgrx", "select z3_e3_host_error_natural();")
            destructive_main["e1_raw_pgsys"] = probe_in_fresh_backend(pg, libpq, evidence, "e1-raw-pgsys", "select z3_e1_raw_pgsys_catch_error();")
            destructive_main["e3_raw_longjmp"] = probe_in_fresh_backend(pg, libpq, evidence, "e3-raw-longjmp", "select z3_e3_longjmp();")
            destructive_main["p3_conservative_hello"] = sequence_in_fresh_backend(
                pg,
                libpq,
                evidence,
                "p3-conservative-hello",
                ["select encode(z3_probe_conservative(decode('41424300ff','hex')), 'hex');"],
            )
            destructive_main["p3_conservative_first_then_trap"] = sequence_in_fresh_backend(
                pg,
                libpq,
                evidence,
                "p3-conservative-first-then-trap",
                [
                    "select z3_probe_conservative(decode('41','hex'));",
                    "select z3_trap_probe(decode('41424300ff','hex'));",
                ],
            )
            destructive_main["p3_default_first_then_trap"] = sequence_in_fresh_backend(
                pg,
                libpq,
                evidence,
                "p3-default-first-then-trap",
                [
                    "select z3_probe(decode('41','hex'));",
                    "select z3_trap_probe(decode('41424300ff','hex'));",
                ],
            )
            destructive_main["p3_conservative_trap_fresh"] = sequence_in_fresh_backend(
                pg,
                libpq,
                evidence,
                "p3-conservative-trap-fresh",
                ["select z3_trap_probe_conservative(decode('41424300ff','hex'));"],
            )
            destructive_main["p3_all_conservative_hello_then_trap"] = sequence_in_fresh_backend(
                pg,
                libpq,
                evidence,
                "p3-all-conservative-hello-then-trap",
                [
                    "select z3_probe_conservative(decode('41','hex'));",
                    "select z3_trap_probe_conservative(decode('41424300ff','hex'));",
                ],
            )
            details["destructive_unwind_probes"] = destructive_main
            details["primary_log"] = copy_log(pg, "primary-postgres.log", evidence)

        # Separate scratch cluster and abort-profile build for the destructive negative control.
        with ScratchPostgres(evidence=evidence, prefix="z3-pgrx-abort-") as abort_pg:
            abort_argv = [
                "rustup", "run", "1.96.0", "cargo", "pgrx", "install",
                "--manifest-path", str(CANDIDATE_DIR / "Cargo.toml"),
                "--pg-config", str(abort_pg.install_bin_dir / "pg_config"),
                "--profile", "abort",
            ]
            abort_install = evidence.run(abort_argv, cwd=CANDIDATE_DIR, env=offline_env(), timeout=420)
            abort_detail: dict[str, Any] = {
                "install_exit_code": abort_install.exit_code,
                "duration_ms": abort_install.record["duration_ms"],
                "stderr_preview": abort_install.stderr_text[-800:],
                "profile": "custom abort: inherits dev, panic=abort",
            }
            if abort_install.exit_code == 0:
                abort_libpq = load_libpq(abort_pg)
                with connect_worker(abort_libpq, abort_pg, "z3-pgrx-abort-setup") as setup:
                    exec_sql(evidence, setup, "abort-create-extension", "CREATE EXTENSION z3_pgrx;")
                abort_detail["panic_probe"] = probe_in_fresh_backend(
                    abort_pg, abort_libpq, evidence, "e2-panic-abort-negative-control", "select z3_e2_panic();"
                )
            details["abort_negative_control"] = abort_detail
            details["abort_log"] = copy_log(abort_pg, "abort-postgres.log", evidence)

        bp = details.get("basic_probes", {})
        p1_pass = bool(
            details.get("probe_cases", {}).get("pass")
            and bp.get("trap", {}).get("sqlstate") == "38000"
        )
        matrix["P1"] = {
            "state": "pass" if p1_pass else "fail",
            "summary": "CREATE EXTENSION plus shared probe_cases exact-output contract; trap converts to controlled SQLSTATE 38000",
            "probe_cases_pass": details.get("probe_cases", {}).get("pass"),
            "null_behavior_rows": bp.get("null_behavior_rows"),
            "generated_sql_facts": details.get("generated_sql_facts"),
        }

        e1_text = json.dumps(bp.get("e1", {}).get("rows", []))
        raw_text = json.dumps(details.get("destructive_unwind_probes", {}).get("e1_raw_pgsys", {}).get("rows", []))
        e1_pass = "ERRCODE_DIVISION_BY_ZERO" in e1_text and bp.get("e1", {}).get("liveness") is True
        matrix["E1"] = {
            "state": "pass" if e1_pass else "fail",
            "summary": "PgTryBuilder captures pgrx Spi division-by-zero as structured value; raw pg_sys probe is separate and intentionally leaves SPI-stack warnings",
            "safe_output": bp.get("e1", {}).get("rows"),
            "raw_output": details.get("destructive_unwind_probes", {}).get("e1_raw_pgsys", {}).get("rows"),
            "raw_probe_backend_survived": details.get("destructive_unwind_probes", {}).get("e1_raw_pgsys", {}).get("same_backend_liveness"),
            "raw_sqlstate_present": "ERRCODE_DIVISION_BY_ZERO" in raw_text,
            "spi_stack_warning_in_log": details.get("primary_log", {}).get("contains_spi_stack_warning"),
        }

        hostpanic = details.get("destructive_unwind_probes", {}).get("host_panic_unwind", {})
        abortprobe = details.get("abort_negative_control", {}).get("panic_probe", {})
        e2_primary_ok = (
            bp.get("e2catch", {}).get("ok") is True
            and bp.get("e2panic", {}).get("ok") is False
            and bp.get("e2panic", {}).get("liveness") is True
            and hostpanic.get("same_backend_liveness") is True
            and hostpanic.get("fresh_backend_validation") is True
        )
        matrix["E2"] = {
            "state": "pass" if e2_primary_ok and details.get("abort_negative_control", {}).get("install_exit_code") == 0 else "fail",
            "summary": "panic=unwind normal and host-import panics become PostgreSQL ERRORs without backend loss in observed runs; panic=abort negative control built and was executed destructively",
            "catch_unwind": bp.get("e2catch", {}).get("rows"),
            "normal_panic": bp.get("e2panic"),
            "host_panic_unwind": hostpanic,
            "abort_negative_control": abortprobe,
        }

        natural = details.get("destructive_unwind_probes", {}).get("e3_natural_pgrx", {})
        raw = details.get("destructive_unwind_probes", {}).get("e3_raw_longjmp", {})
        e3_pass = natural.get("same_backend_liveness") is True and natural.get("fresh_backend_validation") is True
        matrix["E3"] = {
            "state": "pass" if e3_pass else "fail",
            "summary": "natural pgrx path converts PG error before siglongjmp crosses wasmtime frames; raw bypass reached PostgreSQL error recovery with one observed no-crash, which is not ABI-safety proof",
            "natural_pgrx": natural,
            "raw_longjmp": raw,
            "raw_observed_no_crash": raw.get("fresh_backend_validation") is True,
            "primary_log_crash_evidence": details.get("primary_log", {}).get("contains_crash_or_signal"),
        }

        e4pass = bool(details.get("e4", {}).get("pass"))
        matrix["E4"] = {
            "state": "pass" if e4pass else "fail",
            "summary": "100 deterministic mixed error/trap/cancel rounds with per-round SELECT 1, memory and residue gates",
            "checks": details.get("e4", {}).get("checks"),
            "memory_delta": details.get("e4", {}).get("memory_delta"),
            "expected_mismatch_count": len(details.get("e4", {}).get("expected_mismatches", [])),
            "liveness_failures": details.get("e4", {}).get("liveness_failures"),
            "e4_log": {
                "contains_crash_or_signal": details.get("e4_log", {}).get("contains_crash_or_signal"),
                "contains_spi_stack_warning": details.get("e4_log", {}).get("contains_spi_stack_warning"),
                "artifact": details.get("e4_log", {}).get("artifact", {}).get("path"),
            },
        }

        e5rows = json.dumps(bp.get("e5", {}).get("rows", []))
        e5pass = (
            "ERRCODE_DIVISION_BY_ZERO" in e5rows
            and "after_nest=1" in e5rows
            and bp.get("e5cancel", {}).get("sqlstate") == "57014"
            and bp.get("e5cancel", {}).get("reset_ok") is True
            and bp.get("e5cancel", {}).get("liveness") is True
        )
        matrix["E5"] = {
            "state": "pass" if e5pass else "fail",
            "summary": "internal-subtransaction error-to-value prototype preserves sqlstate/message, rolls back/releases, restores nest level, and rethrows 57014 after cleanup",
            "error_value": bp.get("e5", {}).get("rows"),
            "cancel_rethrow": bp.get("e5cancel"),
        }

        followups = followup_evidence_summary(details)
        details["followup_evidence"] = followups
        matrix["E2"]["followup_locally_caught_host_panic"] = followups["locally_caught_host_import_panic"]
        matrix["E3"]["followup_protected_host_import_pg_error"] = followups["protected_host_import_pg_error"]
        matrix["P3"]["followup_macos_conservative_sequences"] = followups["macos_conservative_sequences"]
        matrix["P3"]["followup_structured_trap_classification"] = followups["structured_trap_classification"]

    except Exception as exc:  # noqa: BLE001
        infrastructure_error = f"{type(exc).__name__}: {compact_text(str(exc), 500)}"
        evidence.event("candidate-gate-infrastructure-exception", error=infrastructure_error)

    # P3 is compile/runtime inventory evidence and can still be complete if runtime cells failed honestly.
    try:
        p3inventory = {
            "schema": "v26-z3-pgrx-p3-api-inventory-v1",
            "component_api": {
                "compile_evidence": "src/lib.rs uses wasmtime::component::{Component, Linker}, Linker::root().func_wrap, Linker::instantiate, Instance::get_typed_func, synchronous TypedFunc::call",
                "runtime_evidence": details.get("basic_probes", {}).get("p3probe", {}),
            },
            "fuel": {
                "compile_evidence": "Config::consume_fuel(true), Store::set_fuel, Store::get_fuel compile in wasmtime 44.0.0",
                "runtime_evidence": details.get("basic_probes", {}).get("p3probe", {}).get("rows"),
            },
            "epoch_interruption": {
                "compile_evidence": "Config::epoch_interruption(true), Store::set_epoch_deadline, Store::epoch_deadline_callback compile",
                "runtime_evidence": details.get("basic_probes", {}).get("p3probe", {}).get("rows"),
            },
            "resource_limits": {
                "compile_evidence": "custom AuditLimiter implements wasmtime::ResourceLimiter and delegates to StoreLimitsBuilder limits; Store::limiter installs it",
                "runtime_evidence": details.get("basic_probes", {}).get("p3probe", {}).get("rows"),
            },
            "store_data_lifecycle": {
                "compile_evidence": "fresh HostState/Store per invocation; limiter counters read through store.data() before drop",
                "baseline": "no global reusable engine/store/instance in probe path",
            },
            "macos_signal_axes": {
                "compile_evidence": "Config::macos_use_mach_ports(false) and Config::signals_based_traps(false) compile in conservative probe",
                "runtime_evidence": details.get("destructive_unwind_probes", {}).get("p3_conservative_hello"),
                "ordering_interaction_evidence": {
                    "conservative_first_then_default_trap": details.get("destructive_unwind_probes", {}).get("p3_conservative_first_then_trap"),
                    "default_first_then_trap": details.get("destructive_unwind_probes", {}).get("p3_default_first_then_trap"),
                    "conservative_trap_fresh": details.get("destructive_unwind_probes", {}).get("p3_conservative_trap_fresh"),
                    "all_conservative_hello_then_trap": details.get("destructive_unwind_probes", {}).get("p3_all_conservative_hello_then_trap"),
                    "summary": details.get("followup_evidence", {}).get("macos_conservative_sequences"),
                },
            },
            "host_import_error_containment_followup": details.get("followup_evidence", {}).get("protected_host_import_pg_error"),
            "host_import_panic_containment_followup": details.get("followup_evidence", {}).get("locally_caught_host_import_panic"),
            "structured_trap_classification": details.get("followup_evidence", {}).get("structured_trap_classification"),
            "sync_async_caveats": {
                "compile_evidence": "synchronous TypedFunc::call used; wasmtime async/component-model-async feature not enabled",
                "resolved_features_command": "evidence/build/cargo-tree-features.txt",
            },
            "linkage_distribution": {
                "otool_artifact": "evidence/build/otool-primary.txt",
                "primary_dylib": details.get("primary_dylib"),
                "install": details.get("primary_install"),
            },
            "cargo_resolution": details.get("cargo_facts"),
            "version_skew": "wasmtime crate exactly 44.0.0 is used as required; the locked wasmtime C API/CLI fact is 51.0.0, so crate/API/CLI behavior cannot be treated as the same version",
            "offline_patch_deviation": "several exact crate archives were absent from the offline cargo cache although extracted sources were present; candidate-local vendor/ patches use those exact cached sources, documented in evidence/offline-patch.log",
        }
        write_json(EVIDENCE_DIR / "p3-api-inventory.json", p3inventory)
        evidence.artifact(EVIDENCE_DIR / "p3-api-inventory.json", role="p3-api-inventory", repo_root=REPO_ROOT)
        p3rows = json.dumps(details.get("basic_probes", {}).get("p3probe", {}).get("rows", []))
        conservative_rows = json.dumps(details.get("destructive_unwind_probes", {}).get("p3_conservative_hello", {}).get("results", []))
        p3pass = re.search(r"remaining-fuel=[0-9]+", p3rows) is not None and "7a332d68656c6c6f3a41424300ff" in conservative_rows
        matrix["P3"] = {
            "state": "pass" if p3pass else "fail",
            "summary": "wasmtime 44 component/fuel/epoch/ResourceLimiter/macOS axes compile; fuel/conservative runtime paths observed; crate 44 vs C API/CLI 51 skew recorded",
            "inventory": "evidence/p3-api-inventory.json",
        }
    except Exception as exc:  # noqa: BLE001
        matrix["P3"] = {"state": "fail", "summary": f"P3 inventory generation failed: {type(exc).__name__}: {exc}"}

    if not artifact_check.get("pass"):
        gate_inconsistencies.append("component artifact/hash mismatch")
    followup_evidence = details.get("followup_evidence")
    if followup_evidence is not None and followup_evidence.get("probe_execution_complete") is not True:
        gate_inconsistencies.append("follow-up probe execution incomplete")
    for event in evidence.data.get("events", []):
        if event.get("kind") == "scratch-postgres-fast-stop-incomplete" and (
            event.get("immediate_exit") != 0 or event.get("pid_file_exists") is True
        ):
            gate_inconsistencies.append("scratch cleanup incomplete after immediate stop")

    missing = [key for key, value in matrix.items() if value.get("state") == "missing"]
    if missing and infrastructure_error is None:
        for key in missing:
            matrix[key] = {"state": "fail", "summary": "cell was not reached because an earlier candidate failure aborted the normal probe sequence"}

    summary = {
        "schema": "v26-z3-pgrx-matrix-v1",
        "matrix": matrix,
        "artifact_check": artifact_check,
        "gate_inconsistencies": gate_inconsistencies,
        "infrastructure_error": infrastructure_error,
        "details_index": "evidence/z3-pgrx-evidence.json",
        "followup_evidence": details.get("followup_evidence"),
    }
    evidence.data["matrix"] = matrix
    evidence.data["artifact_check"] = artifact_check
    evidence.data["details"] = details
    evidence.data["gate_inconsistencies"] = gate_inconsistencies
    evidence.data["pass"] = infrastructure_error is None and not gate_inconsistencies and not any(value.get("state") == "missing" for value in matrix.values())
    write_json(EVIDENCE_DIR / "matrix.json", summary)
    evidence.artifact(EVIDENCE_DIR / "matrix.json", role="four-state-evidence-matrix", repo_root=REPO_ROOT)
    evidence.write(EVIDENCE_DIR / "z3-pgrx-evidence.json")

    if infrastructure_error is not None:
        print(f"RESULT ERROR: {infrastructure_error}")
        return 2
    if gate_inconsistencies:
        print("RESULT FAIL: " + "; ".join(gate_inconsistencies))
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
