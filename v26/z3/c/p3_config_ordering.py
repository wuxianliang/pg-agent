"""Focused in-PostgreSQL wasmtime macOS configuration-ordering evidence."""
from __future__ import annotations

import ctypes
from pathlib import Path
import re
import time
from typing import Any

from z3c_harness import (
    EXPECTED_LIBPQ_VERSION,
    EVIDENCE_DIR,
    copied_libpq,
    copy_postgres_log,
    evidence_log,
    install_candidate,
    log_text,
    scan_log,
)
from shared.evidence import compact_text, sha256_bytes
from shared.pg_scratch import ScratchPostgres
from shared.pq_ctypes import QueryResult, query_result_fields, _decode
from shared.toolchain import pg_clean_env

PG_DIAG_SEVERITY = ord("S")
PG_DIAG_SQLSTATE = ord("C")
EXPECTED_HELLO_HEX = "7a332d68656c6c6f3a41424300ff"
MIXED_INPUT_SQL = "decode('41424300ff','hex')"

ORDERING_CASES = [
    {
        "name": "all_default_hello_then_trap",
        "short": "dd",
        "hello_config": "default",
        "trap_config": "default",
        "hello_sql": f"SELECT encode(z3_probe({MIXED_INPUT_SQL}), 'hex');",
        "trap_sql": f"SELECT z3_trap_probe({MIXED_INPUT_SQL});",
    },
    {
        "name": "all_conservative_hello_then_trap",
        "short": "cc",
        "hello_config": "conservative",
        "trap_config": "conservative",
        "hello_sql": f"SELECT encode(z3_probe_conservative({MIXED_INPUT_SQL}), 'hex');",
        "trap_sql": f"SELECT z3_trap_probe_conservative({MIXED_INPUT_SQL});",
    },
    {
        "name": "conservative_hello_then_default_trap",
        "short": "cd",
        "hello_config": "conservative",
        "trap_config": "default",
        "hello_sql": f"SELECT encode(z3_probe_conservative({MIXED_INPUT_SQL}), 'hex');",
        "trap_sql": f"SELECT z3_trap_probe({MIXED_INPUT_SQL});",
    },
    {
        "name": "default_hello_then_conservative_trap",
        "short": "dc",
        "hello_config": "default",
        "trap_config": "conservative",
        "hello_sql": f"SELECT encode(z3_probe({MIXED_INPUT_SQL}), 'hex');",
        "trap_sql": f"SELECT z3_trap_probe_conservative({MIXED_INPUT_SQL});",
    },
]


def configure_error_field_api(libpq) -> None:
    lib = libpq.lib
    lib.PQresultErrorField.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.PQresultErrorField.restype = ctypes.c_char_p


def execute_with_error_fields(conn, sql: str) -> tuple[QueryResult, dict[str, str]]:
    """Execute one query and retain SQLSTATE/severity before PQclear."""
    configure_error_field_api(conn.owner)
    started = time.monotonic()
    result_handle = conn.owner.lib.PQexec(conn.handle, sql.encode("utf-8"))
    if not result_handle:
        connection_error = _decode(conn.owner.lib.PQerrorMessage(conn.handle))
        result = QueryResult(
            status=-1,
            rows=[],
            error_message=connection_error,
            command_status="",
            duration_ms=round((time.monotonic() - started) * 1000, 3),
            connection_error_message=connection_error,
        )
        return result, {"severity": "", "sqlstate": ""}
    try:
        status = int(conn.owner.lib.PQresultStatus(result_handle))
        rows: list[list[str | None]] = []
        if status == 2:  # PGRES_TUPLES_OK
            ntuples = int(conn.owner.lib.PQntuples(result_handle))
            nfields = int(conn.owner.lib.PQnfields(result_handle))
            for row_index in range(ntuples):
                row: list[str | None] = []
                for field_index in range(nfields):
                    if int(conn.owner.lib.PQgetisnull(result_handle, row_index, field_index)):
                        row.append(None)
                    else:
                        row.append(_decode(conn.owner.lib.PQgetvalue(result_handle, row_index, field_index)))
                rows.append(row)
        severity = _decode(conn.owner.lib.PQresultErrorField(result_handle, PG_DIAG_SEVERITY))
        sqlstate = _decode(conn.owner.lib.PQresultErrorField(result_handle, PG_DIAG_SQLSTATE))
        result = QueryResult(
            status=status,
            rows=rows,
            error_message=_decode(conn.owner.lib.PQresultErrorMessage(result_handle)),
            command_status=_decode(conn.owner.lib.PQcmdStatus(result_handle)),
            duration_ms=round((time.monotonic() - started) * 1000, 3),
            connection_error_message=_decode(conn.owner.lib.PQerrorMessage(conn.handle)),
        )
        return result, {"severity": severity, "sqlstate": sqlstate}
    finally:
        conn.owner.lib.PQclear(result_handle)


def result_facts(result: QueryResult, fields: dict[str, str]) -> dict[str, Any]:
    error_text = result.error_message + "\n" + result.connection_error_message
    return {
        **query_result_fields(result),
        "severity": fields.get("severity", ""),
        "sqlstate": fields.get("sqlstate", ""),
        "error_sha256": sha256_bytes(error_text.encode("utf-8", errors="replace")),
    }


def interesting_log_lines(text: str) -> list[str]:
    needles = (
        "server process",
        "was terminated by signal",
        "database system was interrupted",
        "database system was not properly shut down",
        "automatic recovery in progress",
        "redo starts",
        "redo done",
        "database system is ready to accept connections",
        "FATAL:",
        "PANIC:",
        "terminating connection",
    )
    return [line for line in text.splitlines() if any(needle in line for needle in needles)]


def monitor_recovery(libpq, pg, evidence, case_name: str) -> dict[str, Any]:
    attempts: list[dict[str, Any]] = []
    for attempt in range(1, 21):
        try:
            with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name=f"z3-c-order-{case_name}-monitor") as monitor:
                result = monitor.execute("SELECT 1;")
                success = result.ok and result.rows == [["1"]]
                attempts.append(
                    {
                        "attempt": attempt,
                        "connect": "ok",
                        "select1_ok": success,
                        "server_version": monitor.server_version(),
                    }
                )
                return {"outcome": "recovered_or_alive" if success else "connected_but_select1_failed", "attempts": attempts}
        except Exception as exc:  # noqa: BLE001 - recovery timing is evidence
            attempts.append({"attempt": attempt, "connect": "error", "error_preview": compact_text(str(exc), 240)})
            time.sleep(0.1)
    return {"outcome": "monitor_never_connected", "attempts": attempts}


def signal_death_facts(lines: list[str]) -> dict[str, Any]:
    for line in lines:
        match = re.search(r"was terminated by signal (\d+): (.+?)\s*$", line)
        if match:
            return {
                "terminated_by_signal": True,
                "signal_number": int(match.group(1)),
                "signal_description": match.group(2),
                "log_line": line,
            }
    return {"terminated_by_signal": False, "signal_number": None, "signal_description": "", "log_line": ""}


def recovery_facts(lines: list[str], monitor_outcome: str, pg_ctl_exit: int) -> dict[str, Any]:
    def first_index(needle: str) -> int:
        for index, line in enumerate(lines):
            if needle in line:
                return index
        return -1

    reinitializing = first_index("all server processes terminated; reinitializing")
    interrupted = first_index("database system was interrupted")
    automatic = first_index("automatic recovery in progress")
    redo_done = first_index("redo done")
    ready_indices = [index for index, line in enumerate(lines) if "database system is ready to accept connections" in line]
    ready_after_recovery = automatic >= 0 and any(index > automatic for index in ready_indices)
    if reinitializing >= 0 and automatic >= 0 and ready_after_recovery and monitor_outcome == "recovered_or_alive" and pg_ctl_exit == 0:
        classification = "postmaster_reinitialized_automatic_recovery_completed"
    elif monitor_outcome == "recovered_or_alive" and pg_ctl_exit == 0:
        classification = "postmaster_alive_no_crash_recovery_observed"
    else:
        classification = "recovery_incomplete_or_unproven"
    return {
        "classification": classification,
        "postmaster_reinitializing_line_present": reinitializing >= 0,
        "interrupted_line_present": interrupted >= 0,
        "automatic_recovery_line_present": automatic >= 0,
        "redo_done_line_present": redo_done >= 0,
        "ready_after_recovery_line_present": ready_after_recovery,
        "monitor_outcome": monitor_outcome,
        "pg_ctl_status_exit": pg_ctl_exit,
    }


def classify_case(hello: QueryResult, trap: QueryResult, live: QueryResult, trap_fields: dict[str, str], trap_function: str) -> dict[str, Any]:
    combined_trap_error = trap.error_message + "\n" + trap.connection_error_message
    hello_exact = hello.ok and hello.rows == [[EXPECTED_HELLO_HEX]]
    controlled_trap = (
        not trap.ok
        and trap_fields.get("sqlstate") == "38000"
        and trap_fields.get("severity") == "ERROR"
        and trap_function in trap.error_message
        and "unreachable" in trap.error_message
    )
    connection_loss_text = any(
        fragment in combined_trap_error
        for fragment in (
            "server closed the connection unexpectedly",
            "no connection to the server",
            "terminating connection",
        )
    )
    liveness_ok = live.ok and live.rows == [["1"]]
    if controlled_trap and liveness_ok:
        outcome = "controlled_sqlstate_38000_backend_alive"
    elif connection_loss_text or not liveness_ok:
        outcome = "backend_death_or_connection_loss"
    elif not trap.ok:
        outcome = "noncontrolled_error"
    else:
        outcome = "unexpected_trap_success"
    return {
        "hello_exact_output": hello_exact,
        "controlled_trap_sqlstate_38000": controlled_trap,
        "worker_select1_after_trap_ok": liveness_ok,
        "connection_loss_text_present": connection_loss_text,
        "outcome": outcome,
    }


def run_ordering_case(spec: dict[str, str], library_path: Path, evidence) -> dict[str, Any]:
    case: dict[str, Any] = {
        **spec,
        "scope": "one fresh backend in one fresh copied scratch PostgreSQL cluster; a no-crash outcome is only an observation, not proof of safety",
        "evidence_complete": False,
    }
    log_destination = EVIDENCE_DIR / f"p3-ordering-{spec['name']}-postgres.log"
    try:
        with ScratchPostgres(evidence=evidence, prefix=f"v26z3co-{spec['short']}-") as pg:
            install_candidate(pg, evidence, library_path)
            create = pg.psql("CREATE EXTENSION z3_c;", label=f"ordering-{spec['name']}-create-extension")
            if create.exit_code != 0:
                raise RuntimeError("CREATE EXTENSION failed for ordering case")
            libpq = copied_libpq(pg, evidence)
            with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name=f"z3-c-order-{spec['name']}") as worker:
                server_version = worker.server_version()
                pid_result = worker.execute("SELECT pg_backend_pid()::text;")
                worker_pid = int(pid_result.rows[0][0]) if pid_result.ok and pid_result.rows else -1
                hello, hello_fields = execute_with_error_fields(worker, spec["hello_sql"])
                trap, trap_fields = execute_with_error_fields(worker, spec["trap_sql"])
                live, live_fields = execute_with_error_fields(worker, "SELECT 1;")
                trap_function = "z3_trap_probe_conservative" if spec["trap_config"] == "conservative" else "z3_trap_probe"
                classification = classify_case(hello, trap, live, trap_fields, trap_function)
                hello_facts = result_facts(hello, hello_fields)
                trap_facts = result_facts(trap, trap_fields)
                live_facts = result_facts(live, live_fields)
                evidence.sql(f"ordering-{spec['name']}-hello", spec["hello_sql"], "ok" if hello.ok else "error", **hello_facts)
                evidence.sql(f"ordering-{spec['name']}-trap", spec["trap_sql"], "ok" if trap.ok else "error", **trap_facts)
                evidence.sql(f"ordering-{spec['name']}-select1-after-trap", "SELECT 1;", "ok" if live.ok else "error", **live_facts)

            monitor = monitor_recovery(libpq, pg, evidence, spec["name"])
            pg_ctl = str(pg.install_bin_dir / "pg_ctl")
            status = evidence.run(
                [pg_ctl, "-D", str(pg.data_dir), "status"],
                cwd=Path.cwd(),
                env=pg_clean_env(),
                timeout=20.0,
            )
            runtime_log = log_text(pg.log_path) if pg.log_path is not None else ""
            runtime_scan = scan_log(runtime_log)
            interesting_before_shutdown = interesting_log_lines(runtime_log)
            monitor_outcome = monitor.get("outcome", "")
            death_facts = signal_death_facts(interesting_before_shutdown)
            cluster_recovery = recovery_facts(interesting_before_shutdown, monitor_outcome, status.exit_code)
            pg.stop()
            cleanup_pid_exists = (pg.data_dir / "postmaster.pid").exists() if pg.data_dir is not None else True
            artifact = copy_postgres_log(pg, evidence, log_destination, role=f"p3-ordering-{spec['name']}-postgresql-log")
            case.update(
                {
                    "backend": {"worker_pid": worker_pid, "server_version": server_version, "exact_server_version": server_version == EXPECTED_LIBPQ_VERSION},
                    "hello": hello_facts,
                    "trap": trap_facts,
                    "select1_after_trap": live_facts,
                    "classification": classification,
                    "monitor_after_sequence": monitor,
                    "pg_ctl_status_after_sequence": {"exit_code": status.exit_code, "stdout_preview": status.stdout_text.strip()[:300]},
                    "runtime_log_scan_before_cleanup": runtime_scan,
                    "interesting_log_lines_before_shutdown": interesting_before_shutdown,
                    "backend_death": death_facts,
                    "cluster_recovery": cluster_recovery,
                    "postgres_log_artifact": artifact,
                    "cleanup": {"stop_invoked": True, "postmaster_pid_file_exists_after_stop": cleanup_pid_exists},
                }
            )
            case["evidence_complete"] = artifact is not None
    except Exception as exc:  # noqa: BLE001 - record harness failure without hiding it
        case["harness_error"] = f"{type(exc).__name__}: {compact_text(str(exc), 500)}"
    return case


def run_config_ordering(library_path: Path, output_path: Path = EVIDENCE_DIR / "p3-config-ordering.json") -> dict[str, Any]:
    evidence = evidence_log(
        "z3-c-p3-config-ordering",
        {
            "cell": "P3",
            "purpose": "in-PostgreSQL default/conservative wasmtime macOS configuration ordering matrix",
            "conservative_meaning": "wasmtime_config_macos_use_mach_ports(false) plus wasmtime_config_signals_based_traps(false) before engine creation",
        },
    )
    cases = [run_ordering_case(spec, library_path, evidence) for spec in ORDERING_CASES]
    matrix = {
        item["name"]: {
            "hello_config": item["hello_config"],
            "trap_config": item["trap_config"],
            "outcome": item.get("classification", {}).get("outcome", "harness_error"),
            "trap_sqlstate": item.get("trap", {}).get("sqlstate", ""),
            "worker_select1_after_trap_ok": item.get("classification", {}).get("worker_select1_after_trap_ok"),
            "monitor_outcome": item.get("monitor_after_sequence", {}).get("outcome"),
            "pg_ctl_status_exit": item.get("pg_ctl_status_after_sequence", {}).get("exit_code"),
            "backend_signal_number": item.get("backend_death", {}).get("signal_number"),
            "backend_signal_description": item.get("backend_death", {}).get("signal_description"),
            "cluster_recovery": item.get("cluster_recovery", {}).get("classification"),
        }
        for item in cases
    }
    result = {
        "cases": cases,
        "ordering_matrix": matrix,
        "evidence_complete": all(item.get("evidence_complete") is True for item in cases),
        "interpretation_limit": "each row is one fresh backend in one fresh scratch cluster; neither survival nor a single crash generalizes into a proof about all backends or safety",
    }
    result["pass"] = bool(result["evidence_complete"])
    evidence.data["config_ordering"] = result
    evidence.data["pass"] = result["pass"]
    evidence.write(output_path)
    result["evidence_path"] = str(output_path)
    return result
