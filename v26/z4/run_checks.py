#!/usr/bin/env python3
"""Z4 harness/runner skeleton.

WI2 scope: validates artifact integrity, offline build/install mechanics, and a
minimal hello/trap smoke in a copied scratch PostgreSQL 18.4 cluster.  Formal
L/S/P matrix runners are deliberately present only as non-mutating skeletons;
this script does not mark any pre-registered case pass/fail.
"""
from __future__ import annotations

import argparse
import ctypes
import json
from pathlib import Path
import shutil
import sys
import threading
import time
from typing import Any

Z4_DIR = Path(__file__).resolve().parent
REPO_ROOT = Z4_DIR.parents[1]
PGRX_DIR = Z4_DIR / "pgrx"
REGISTRY_PATH = Z4_DIR / "case-registry.json"
DEFAULT_RUN_ROOT = Z4_DIR / "evidence" / "runs"
sys.path.insert(0, str(Z4_DIR))

from shared.evidence import EvidenceLog, compact_bytes, sha256_bytes, sha256_file, write_json  # noqa: E402
from shared.pg_scratch import ScratchPostgres  # noqa: E402
from shared.pq_ctypes import CopiedLibpq, LibpqConnection, QueryResult, query_result_fields  # noqa: E402
from shared.toolchain import offline_env  # noqa: E402

PG_DIAG_SQLSTATE = ord("C")
EXPECTED_LIBPQ_VERSION = 180004


class HarnessError(RuntimeError):
    pass


def utc_run_id() -> str:
    return time.strftime("wi2-smoke-%Y%m%dT%H%M%SZ", time.gmtime())


def result_with_sqlstate(conn: LibpqConnection, sql: str) -> tuple[QueryResult, str]:
    started = time.monotonic()
    handle = conn.owner.lib.PQexec(conn.handle, sql.encode("utf-8"))
    if not handle:
        text = conn.owner.lib.PQerrorMessage(conn.handle)
        msg = text.decode("utf-8", errors="replace") if text else ""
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
    fields["error_sha256"] = sha256_bytes((result.error_message + "\n" + result.connection_error_message).encode())
    evidence.sql(label, sql, "ok" if result.ok else "error", **fields)
    return result, sqlstate


def load_libpq(pg: ScratchPostgres) -> CopiedLibpq:
    path = pg.install_dir / "lib" / "libpq.5.dylib"
    libpq = CopiedLibpq(path)
    libpq.lib.PQresultErrorField.argtypes = [ctypes.c_void_p, ctypes.c_int]
    libpq.lib.PQresultErrorField.restype = ctypes.c_char_p
    if libpq.version() != EXPECTED_LIBPQ_VERSION:
        raise HarnessError(f"copied libpq version mismatch: {libpq.version()}")
    return libpq


def connect(libpq: CopiedLibpq, pg: ScratchPostgres, name: str) -> LibpqConnection:
    return libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name=name)


def sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def run_concurrent_backend_sql(libpq: CopiedLibpq, pg: ScratchPostgres, statements: dict[str, str], timeout_s: float = 10.0) -> dict[str, Any]:
    """Small helper for future L8/S2 runners; not used by the WI2 smoke."""
    out: dict[str, Any] = {}
    lock = threading.Lock()

    def worker(name: str, sql: str) -> None:
        row: dict[str, Any] = {"started_unix_ms": int(time.time() * 1000)}
        try:
            with connect(libpq, pg, "z4-concurrent-" + name) as conn:
                result, sqlstate = result_with_sqlstate(conn, sql)
                row.update(ok=result.ok, sqlstate=sqlstate, rows=result.rows, error=result.error_message.strip()[:300], duration_ms=result.duration_ms)
        except Exception as exc:  # noqa: BLE001 - spike evidence captures infrastructure exceptions
            row.update(ok=False, infrastructure_error=f"{type(exc).__name__}: {exc}")
        row["ended_unix_ms"] = int(time.time() * 1000)
        with lock:
            out[name] = row

    threads = [threading.Thread(target=worker, args=(name, sql), name=f"z4-harness-{name}", daemon=False) for name, sql in statements.items()]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + timeout_s
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    out["_join"] = {thread.name: {"alive_after_join": thread.is_alive()} for thread in threads}
    return out


def residue_snapshot(worker: LibpqConnection, observer: LibpqConnection, evidence: EvidenceLog, pid: int) -> dict[str, Any]:
    queries = {
        "activity": f"select coalesce((select to_jsonb(a)::text from (select state, backend_xid is not null as has_backend_xid, backend_xmin is not null as has_backend_xmin, xact_start is not null as has_xact_start, wait_event_type, wait_event, backend_type from pg_stat_activity where pid={pid}) a), '{{}}'::text)",
        "locks": f"select count(*)::text from pg_locks where pid={pid}",
        "prepared": "select count(*)::text from pg_prepared_xacts",
        "memory": "select coalesce(sum(total_bytes),0)::text, count(*)::text, coalesce(sum(used_bytes),0)::text from pg_backend_memory_contexts",
    }
    values: dict[str, Any] = {}
    for label, sql in queries.items():
        result, _ = exec_sql(evidence, observer, "residue-" + label, sql)
        values[label] = result.rows[0] if result.ok and result.rows else {"error": result.error_message.strip()[:200]}
    debug, _ = exec_sql(evidence, worker, "residue-debug-xact", "select z4_debug_xact_state();")
    activity_row = values.get("activity")
    activity_text = activity_row[0] if isinstance(activity_row, list) and activity_row else None
    try:
        activity = json.loads(activity_text or "{}")
    except json.JSONDecodeError:
        activity = {"parse_error": activity_text}
    locks_row = values.get("locks")
    prepared_row = values.get("prepared")
    lock_count = int(locks_row[0]) if isinstance(locks_row, list) and locks_row else -1
    prepared_count = int(prepared_row[0]) if isinstance(prepared_row, list) and prepared_row else -1
    checks = {
        "target_idle": activity.get("state") == "idle",
        "no_backend_xid": activity.get("has_backend_xid") is False,
        "no_backend_xmin": activity.get("has_backend_xmin") is False,
        "no_xact_start": activity.get("has_xact_start") is False,
        "no_locks": lock_count == 0,
        "prepared_xacts_zero": prepared_count == 0,
        "debug_xact_available": debug.ok,
    }
    return {"activity": activity, "lock_count": lock_count, "prepared_count": prepared_count, "memory_row": values.get("memory"), "debug": debug.rows if debug.ok else debug.error_message, "checks": checks, "pass": all(checks.values())}


def scan_log(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"pass": False, "error": "missing postgres log"}
    data = path.read_bytes()
    text = data.decode("utf-8", errors="replace")
    unexpected = []
    for needle in ("PANIC", "unexpected EOF", "signal 4", "signal 6", "deadlock", "memory context", "SPI stack"):
        if needle.lower() in text.lower():
            unexpected.append(needle)
    return {"bytes": len(data), "sha256": sha256_bytes(data), "unexpected_markers": unexpected, "pass": not unexpected}


def machine_matrix_snapshot(registry: Path, output: Path) -> dict[str, Any]:
    doc = json.loads(registry.read_text(encoding="utf-8"))
    states = {case["case_id"]: case["state"] for case in doc["cases"]}
    snapshot = {
        "schema": "v26-z4-machine-matrix-update-skeleton-v1",
        "source_registry": str(registry),
        "source_registry_sha256": sha256_file(registry),
        "states": states,
        "state_counts": {state: list(states.values()).count(state) for state in sorted(set(states.values()))},
        "mutated_source_registry": False,
        "update_logic": "formal runners must call stage_case_result(); WI2 leaves every row unchanged",
    }
    write_json(output, snapshot)
    return snapshot


def stage_case_result(registry: Path, case_id: str, state: str, reason: str, result_path: Path, output: Path, *, apply: bool = False) -> dict[str, Any]:
    """Machine matrix update logic. WI2 calls it only with apply=False."""
    if state not in {"pass", "fail", "not-applicable", "not-executed/missing"}:
        raise HarnessError(f"invalid case state {state!r}")
    doc = json.loads(registry.read_text(encoding="utf-8"))
    matches = [case for case in doc["cases"] if case["case_id"] == case_id]
    if len(matches) != 1:
        raise HarnessError(f"case id absent or duplicated: {case_id}")
    staged = {"case_id": case_id, "old_state": matches[0]["state"], "new_state": state, "reason": reason, "result_path": str(result_path), "apply": apply}
    write_json(output, {"schema": "v26-z4-case-update-staging-v1", "updates": [staged], "source_mutated": False})
    if apply:
        raise HarnessError("WI2 forbids applying formal matrix state updates")
    return staged


def run_formal_case_skeleton(case_id: str, run_dir: Path) -> int:
    registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    if case_id not in {case["case_id"] for case in registry["cases"]}:
        raise HarnessError(f"unknown Z4 case id {case_id}")
    case_dir = run_dir / "cases" / case_id.lower()
    case_dir.mkdir(parents=True, exist_ok=True)
    result = {
        "schema": "v26-z4-formal-case-runner-skeleton-v1",
        "case_id": case_id,
        "state": "not-executed/missing",
        "reason": "WI2 implements harness mechanics only; formal L/S/P matrix execution is explicitly out of scope",
        "reserved_case_evidence_dir": str(case_dir),
    }
    write_json(case_dir / "result.json", result)
    stage_case_result(REGISTRY_PATH, case_id, "not-executed/missing", result["reason"], case_dir / "result.json", case_dir / "matrix-update-preview.json", apply=False)
    print(f"case {case_id}: runner skeleton present, intentionally not executed")
    return 2


def smoke(run_dir: Path) -> int:
    artifacts = run_dir / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    evidence = EvidenceLog("z4-wi2-harness-smoke", repo_root=REPO_ROOT, metadata={"scope": "harness validation only; not a formal matrix case"})
    details: dict[str, Any] = {}
    pass_checks: dict[str, bool] = {}
    try:
        machine_matrix_snapshot(REGISTRY_PATH, artifacts / "machine-matrix-before-smoke.json")
        with ScratchPostgres(evidence=evidence, prefix="v26-z4-smoke-") as pg:
            install_argv = [
                "rustup", "run", "1.96.0", "cargo", "pgrx", "install",
                "--manifest-path", str(PGRX_DIR / "Cargo.toml"),
                "--pg-config", str(pg.install_bin_dir / "pg_config"),
            ]
            install = evidence.run(install_argv, cwd=PGRX_DIR, env=offline_env(), timeout=300)
            details["install"] = {"exit_code": install.exit_code, "duration_ms": install.record["duration_ms"], "stderr_preview": install.stderr_text[-500:]}
            pass_checks["cargo_pgrx_install_exit_0"] = install.exit_code == 0
            if install.exit_code != 0:
                raise HarnessError("cargo pgrx install failed")
            for name in ("z4_epoch_probe.control", "z4_epoch_probe--0.1.0.sql"):
                src = pg.extension_dir / name
                dst = artifacts / name
                shutil.copy2(src, dst)
                evidence.artifact(dst, role="generated-install-file", repo_root=REPO_ROOT)
            dylib = pg.pkglib_dir / "z4_epoch_probe.dylib"
            details["dylib"] = {"sha256": sha256_file(dylib), "bytes": dylib.stat().st_size}
            libpq = load_libpq(pg)
            with connect(libpq, pg, "z4-wi2-smoke-setup") as setup:
                create, _ = exec_sql(evidence, setup, "create-extension", "CREATE EXTENSION z4_epoch_probe;")
                pass_checks["create_extension"] = create.ok
                if not create.ok:
                    raise HarnessError("CREATE EXTENSION failed: " + create.error_message[:300])
            with connect(libpq, pg, "z4-wi2-smoke-worker") as worker, connect(libpq, pg, "z4-wi2-smoke-observer") as observer:
                conf, _ = exec_sql(evidence, worker, "configure-evidence-dir", f"select z4_configure_evidence_dir({sql_literal(str(artifacts))});")
                pass_checks["evidence_dir_configured"] = conf.ok
                before, _ = exec_sql(evidence, worker, "inspect-before-first-use", "select z4_inspect();")
                pass_checks["inspect_before_ok"] = before.ok and before.rows and "runtime_exists\":false" in before.rows[0][0]
                input_bytes = bytes.fromhex("41424300ff")
                expected_hex = (b"z3-hello:" + input_bytes).hex()
                hello, _ = exec_sql(evidence, worker, "hello-smoke", "select encode(z4_hello(decode('41424300ff','hex')),'hex');")
                actual_hex = hello.rows[0][0] if hello.ok and hello.rows else ""
                pass_checks["hello_exact_bytes"] = hello.ok and actual_hex == expected_hex
                details["hello"] = {"expected_hex": expected_hex, "actual_hex": actual_hex}
                after, _ = exec_sql(evidence, worker, "inspect-after-hello", "select z4_persistent_info();")
                pass_checks["persistent_info_ok"] = after.ok and "runtime_exists\":true" in (after.rows[0][0] if after.rows else "")
                trap, trap_sqlstate = exec_sql(evidence, worker, "trap-smoke", "select z4_trap(decode('41424300ff','hex'));")
                pass_checks["trap_sqlstate_38000"] = (not trap.ok) and trap_sqlstate == "38000"
                live, _ = exec_sql(evidence, worker, "same-backend-liveness", "select 1;")
                pass_checks["same_backend_liveness"] = live.ok and live.rows == [["1"]]
                pid_result, _ = exec_sql(evidence, worker, "worker-pid", "select pg_backend_pid()::text;")
                pid = int(pid_result.rows[0][0]) if pid_result.ok and pid_result.rows else -1
                residue = residue_snapshot(worker, observer, evidence, pid) if pid >= 0 else {"pass": False}
                details["residue"] = residue
                pass_checks["basic_residue"] = bool(residue.get("pass"))
            time.sleep(0.8)
            exit_files = sorted(artifacts.glob("z4-exit-pid*-boot*.jsonl"))
            exit_events = []
            for path in exit_files:
                evidence.artifact(path, role="backend-exit-jsonl", repo_root=REPO_ROOT)
                exit_events.extend(json.loads(line) for line in path.read_text().splitlines() if line.strip())
            details["exit_events"] = exit_events
            pass_checks["exit_jsonl_present"] = bool(exit_files)
            pass_checks["exit_join_event_present"] = any(row.get("event") == "join_end_or_join_error" for row in exit_events)
            log_copy = artifacts / "postgres.log"
            shutil.copy2(pg.log_path, log_copy)
            evidence.artifact(log_copy, role="scratch-postgres-log", repo_root=REPO_ROOT)
            details["log_scan"] = scan_log(log_copy)
            pass_checks["server_log_scan"] = bool(details["log_scan"]["pass"])
        evidence.event("wi2-smoke-finished", checks=pass_checks, details=details)
    except Exception as exc:  # noqa: BLE001
        evidence.event("wi2-smoke-infrastructure-error", error=f"{type(exc).__name__}: {exc}")
        pass_checks["infrastructure_error_absent"] = False
    evidence.data["pass_checks"] = pass_checks
    evidence.data["details"] = details
    evidence.data["pass"] = bool(pass_checks) and all(pass_checks.values())
    evidence.write(run_dir / "result.json")
    write_json(run_dir / "summary.json", {"pass": evidence.data["pass"], "checks": pass_checks, "run_dir": str(run_dir), "scope": "harness validation only; formal matrix untouched"})
    print("RESULT PASS" if evidence.data["pass"] else "RESULT FAIL")
    print(json.dumps({"run_dir": str(run_dir), "checks": pass_checks}, indent=2, sort_keys=True))
    return 0 if evidence.data["pass"] else 1


def inventory(output: Path) -> int:
    rows = {
        "registry": sha256_file(REGISTRY_PATH),
        "z4_manifest": sha256_file(Z4_DIR / "component/artifacts/z4-digest-manifest.json"),
        "extension_source": sha256_file(PGRX_DIR / "src/lib.rs"),
        "host_probe_source": sha256_file(PGRX_DIR / "src/bin/z4_s1_host_probe.rs"),
        "formal_matrix_execution": "not executed in WI2",
    }
    write_json(output, rows)
    print(json.dumps(rows, indent=2, sort_keys=True))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=None, help="per-run evidence directory; default is unique under v26/z4/evidence/runs")
    parser.add_argument("--inventory-only", action="store_true")
    parser.add_argument("--case", help="materialize the non-executing formal runner skeleton for one registered case")
    parser.add_argument("--matrix", action="store_true", help="execute the formal pre-registered matrix rows implemented by matrix_runner")
    parser.add_argument("--matrix-case", action="append", default=[], help="execute one formal matrix case id; repeatable or comma-separated")
    args = parser.parse_args()
    run_dir = args.run_dir or DEFAULT_RUN_ROOT / utc_run_id()
    run_dir.mkdir(parents=True, exist_ok=True)
    if args.inventory_only:
        return inventory(run_dir / "inventory.json")
    if args.matrix or args.matrix_case:
        import matrix_runner
        if args.matrix_case:
            requested = []
            for item in args.matrix_case:
                requested.extend(part.strip() for part in item.split(",") if part.strip())
            return matrix_runner.run_matrix_cases(requested)
        order = getattr(matrix_runner, "MATRIX_CASE_ORDER", None)
        if order is None:
            registry = json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
            order = [case["case_id"] for case in registry["cases"]]
        return matrix_runner.run_matrix_cases(list(order))
    if args.case:
        return run_formal_case_skeleton(args.case, run_dir)
    return smoke(run_dir)


if __name__ == "__main__":
    raise SystemExit(main())
