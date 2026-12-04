"""Candidate-local mixed ERROR/trap/cancel 100-round E4 runner."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import sys
import time
from typing import Any

from z3c_harness import (
    EXPECTED_LIBPQ_VERSION,
    EVIDENCE_DIR,
    HarnessFailure,
    REPO_ROOT,
    copied_libpq,
    copy_postgres_log,
    evidence_log,
    execute_record,
    log_text,
    scan_log,
    scratch_candidate,
)
from shared.evidence import compact_text
from shared.pq_ctypes import QueryResult, query_result_fields

import e4_observe


def digest_result(result: QueryResult) -> dict[str, str]:
    rows_text = json.dumps(result.rows, ensure_ascii=False, separators=(",", ":"))
    error_text = result.error_message + "\n" + result.connection_error_message
    return {
        "rows_sha256": sha256(rows_text.encode("utf-8", errors="replace")).hexdigest(),
        "error_sha256": sha256(error_text.encode("utf-8", errors="replace")).hexdigest(),
    }


def result_record(result: QueryResult) -> dict[str, Any]:
    return {**query_result_fields(result), **digest_result(result)}


def memory_within_integer_tolerance(baseline: int, final: int) -> tuple[bool, float]:
    delta = final - baseline
    percent = (abs(delta) * 100.0 / baseline) if baseline else 0.0
    # Strict integer gate equivalent to abs(delta) <= floor?  Use exact rational
    # comparison rather than rounding the percentage first.
    return abs(delta) * 100 <= baseline * 10, percent


def round_kind(round_no: int) -> str:
    # Zero-based round_no exactly implements error, trap, cancel repeated.
    return ("error", "trap", "cancel")[round_no % 3]


def run_round(conn, evidence, round_no: int) -> dict[str, Any]:
    kind = round_kind(round_no)
    record: dict[str, Any] = {"round_no": round_no, "kind": kind, "not_executed": False}
    if kind == "error":
        result = execute_record(conn, evidence, f"e4-round-{round_no:03d}-error", "SELECT z3_error_probe();")
        record["round"] = result_record(result)
        record["classification_match"] = (
            not result.ok and "z3 deliberate ordinary SQL ERROR" in result.error_message
        )
        record["classification"] = "ordinary_sql_error" if record["classification_match"] else "unexpected"
    elif kind == "trap":
        result = execute_record(
            conn,
            evidence,
            f"e4-round-{round_no:03d}-trap",
            "SELECT z3_trap_probe(decode('41424300ff','hex'));",
        )
        record["round"] = result_record(result)
        record["classification_match"] = (
            not result.ok
            and "z3_trap_probe failed at component-call" in result.error_message
            and "unreachable" in result.error_message
        )
        record["classification"] = "controlled_wasm_trap_sql_error" if record["classification_match"] else "unexpected"
    else:
        set_result = execute_record(conn, evidence, f"e4-round-{round_no:03d}-set-timeout", "SET statement_timeout = '30ms';")
        cancel_result = execute_record(conn, evidence, f"e4-round-{round_no:03d}-cancel", "SELECT z3_cancel_probe();")
        reset_result = execute_record(conn, evidence, f"e4-round-{round_no:03d}-reset-timeout", "RESET statement_timeout;")
        record["set_timeout"] = result_record(set_result)
        record["round"] = result_record(cancel_result)
        record["reset_timeout"] = result_record(reset_result)
        record["classification_match"] = (
            set_result.ok
            and not cancel_result.ok
            and "statement timeout" in cancel_result.error_message
            and reset_result.ok
        )
        record["classification"] = "statement_timeout_cancel" if record["classification_match"] else "unexpected"

    live = execute_record(conn, evidence, f"e4-round-{round_no:03d}-liveness", "SELECT 1;")
    live_ok = live.ok and live.rows == [["1"]]
    record["liveness"] = {**result_record(live), "exact_select_one": live_ok}
    if not live_ok:
        record["outcome"] = "incomplete"
    elif record["classification_match"]:
        record["outcome"] = "expected-error"
    else:
        record["outcome"] = "unexpected-shape"
    return record


def run_e4_mixed(library_path: Path, output_path: Path = EVIDENCE_DIR / "e4-mixed.json") -> dict[str, Any]:
    evidence = evidence_log(
        "z3-c-e4-mixed-100",
        {
            "rounds": 100,
            "cycle": "zero-based round_no % 3: error, trap, cancel repeated",
            "statement_timeout": "30ms",
            "memory_gate": "pg_backend_memory_contexts sum(total_bytes), exact integer rational ±10%",
        },
    )
    result: dict[str, Any] = {"rounds": [], "pass": False}
    try:
        with scratch_candidate(evidence, library_path, prefix="v26-z3-c-e4-") as pg:
            libpq = copied_libpq(pg, evidence)
            with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name="z3-c-e4-worker") as worker:
                server_version = worker.server_version()
                if server_version != EXPECTED_LIBPQ_VERSION:
                    raise HarnessFailure(f"server version {server_version}, expected {EXPECTED_LIBPQ_VERSION}")
                pid_result = execute_record(worker, evidence, "e4-worker-pid", "SELECT pg_backend_pid()::text;")
                worker_pid = int(pid_result.rows[0][0])

                # Warm the probe shapes before taking the fixed memory baseline.
                execute_record(worker, evidence, "e4-warmup-hello", "SELECT encode(z3_probe(decode('41424300ff','hex')),'hex');")
                execute_record(worker, evidence, "e4-warmup-error", "SELECT z3_error_probe();")
                execute_record(worker, evidence, "e4-warmup-trap", "SELECT z3_trap_probe(decode('41424300ff','hex'));")
                execute_record(worker, evidence, "e4-warmup-set-timeout", "SET statement_timeout = '30ms';")
                execute_record(worker, evidence, "e4-warmup-cancel", "SELECT z3_cancel_probe();")
                execute_record(worker, evidence, "e4-warmup-reset-timeout", "RESET statement_timeout;")

                warmup1 = e4_observe.memory_snapshot(worker, evidence, "e4-memory-warmup1", required=True)
                baseline = e4_observe.memory_snapshot(worker, evidence, "e4-memory-warmup2-baseline", required=True)

                rounds: list[dict[str, Any]] = []
                stopped = False
                for round_no in range(100):
                    if stopped:
                        rounds.append(
                            {
                                "round_no": round_no,
                                "kind": round_kind(round_no),
                                "not_executed": True,
                                "outcome": "incomplete",
                                "error_preview": "not executed after prior liveness failure",
                            }
                        )
                        continue
                    item = run_round(worker, evidence, round_no)
                    rounds.append(item)
                    if not item["liveness"]["exact_select_one"]:
                        stopped = True

                final_live = execute_record(worker, evidence, "e4-final-liveness", "SELECT 1;")
                final_live_ok = final_live.ok and final_live.rows == [["1"]]
                final_memory = e4_observe.memory_snapshot(worker, evidence, "e4-memory-final", required=False)
                xact_state_result = execute_record(worker, evidence, "e4-debug-xact-state", "SELECT z3_debug_xact_state();")
                xact_state = xact_state_result.rows[0][0] if xact_state_result.ok and xact_state_result.rows else ""

                residue = None
                residue_error = ""
                prepared_xacts = None
                try:
                    with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name="z3-c-e4-monitor") as monitor:
                        residue = e4_observe.observer_residue(monitor, evidence, worker_pid)
                        prepared_result = execute_record(
                            monitor, evidence, "e4-monitor-prepared-xacts", "SELECT count(*)::text FROM pg_catalog.pg_prepared_xacts;"
                        )
                        if prepared_result.ok and prepared_result.rows:
                            prepared_xacts = int(prepared_result.rows[0][0])
                except Exception as exc:  # noqa: BLE001 - observer failure is evidence
                    residue_error = f"{type(exc).__name__}: {compact_text(str(exc), 240)}"

                executed = sum(1 for item in rounds if not item.get("not_executed"))
                exact_liveness = all(item.get("liveness", {}).get("exact_select_one") is True for item in rounds if not item.get("not_executed"))
                classifications = [item.get("classification") for item in rounds if not item.get("not_executed")]
                classification_match = all(item.get("classification_match") is True for item in rounds if not item.get("not_executed"))
                memory_ok = False
                memory_delta = None
                if baseline is not None and final_memory is not None:
                    memory_ok, percent = memory_within_integer_tolerance(baseline["total_bytes"], final_memory["total_bytes"])
                    memory_delta = {
                        "baseline_total_bytes": baseline["total_bytes"],
                        "final_total_bytes": final_memory["total_bytes"],
                        "delta_bytes": final_memory["total_bytes"] - baseline["total_bytes"],
                        "abs_delta_percent": percent,
                        "within_integer_10_percent_gate": memory_ok,
                    }

                # Scan runtime evidence before the deliberate fast shutdown: fast shutdown
                # itself emits FATAL/terminating-connection lines for still-open scratch
                # connections and must not be confused with a probe-time backend crash.
                runtime_log_scan = scan_log(log_text(pg.log_path)) if pg.log_path is not None else scan_log("")
                # Stop the cluster before copying the log so shutdown/cleanup lines are included.
                pg.stop()
                assert pg.data_dir is not None
                cleanup = {
                    "stop_invoked": True,
                    "postmaster_pid_file_exists_after_stop": (pg.data_dir / "postmaster.pid").exists(),
                }
                log_artifact = copy_postgres_log(pg, evidence, EVIDENCE_DIR / "e4-postgres.log", role="e4-postgresql-server-log")
                shutdown_log_scan = scan_log(log_text(EVIDENCE_DIR / "e4-postgres.log"))

                checks = {
                    "all_100_rounds_executed": executed == 100,
                    "round_classifications_all_expected": classification_match and len(classifications) == 100,
                    "per_round_liveness_all_ok": exact_liveness,
                    "final_liveness_ok": final_live_ok,
                    "memory_baseline_available": baseline is not None,
                    "memory_final_available": final_memory is not None,
                    "memory_total_within_integer_10_percent": memory_ok,
                    "residue_available": residue is not None,
                    "residue_pass": bool(residue and residue.get("pass")),
                    "prepared_xacts_zero": prepared_xacts == 0,
                    "debug_xact_state_clean": xact_state == "nest_level=1 is_subtransaction=false",
                    "no_spi_stack_warnings": not runtime_log_scan["transaction_left_non_empty_spi_stack"]["present"]
                    and not runtime_log_scan["subtransaction_left_non_empty_spi_stack"]["present"],
                    "no_fatal_panic_or_termination_before_cleanup": not runtime_log_scan["fatal"]["present"]
                    and not runtime_log_scan["panic"]["present"]
                    and not runtime_log_scan["terminating_connection"]["present"],
                    "cleanup_pid_file_absent": not cleanup["postmaster_pid_file_exists_after_stop"],
                    "exact_libpq_server_versions": server_version == EXPECTED_LIBPQ_VERSION,
                }
                result.update(
                    {
                        "method": {
                            "worker_connection": "one persistent synchronous copied-libpq connection",
                            "monitor_connection": "separate copied-libpq connection while worker remains open",
                            "cycle": "zero-based round_no % 3: error, trap, cancel repeated",
                            "timeout_shape": "SET statement_timeout; SELECT z3_cancel_probe(); RESET statement_timeout as separate statements",
                            "freshness": "fresh wasmtime engine/store/instance for every SQL probe call in z3_c.c",
                        },
                        "backend": {"worker_pid": worker_pid, "server_version": server_version},
                        "memory": {"warmup1": warmup1, "baseline": baseline, "final": final_memory, "delta": memory_delta},
                        "rounds_executed": executed,
                        "classification_counts": {
                            "ordinary_sql_error": classifications.count("ordinary_sql_error"),
                            "controlled_wasm_trap_sql_error": classifications.count("controlled_wasm_trap_sql_error"),
                            "statement_timeout_cancel": classifications.count("statement_timeout_cancel"),
                            "unexpected": classifications.count("unexpected"),
                        },
                        "rounds": rounds,
                        "final_liveness": result_record(final_live),
                        "debug_xact_state": xact_state,
                        "residue": residue,
                        "residue_error": residue_error,
                        "prepared_xacts": prepared_xacts,
                        "postgres_log": log_artifact,
                        "runtime_log_scan_before_cleanup": runtime_log_scan,
                        "shutdown_log_scan": shutdown_log_scan,
                        "cleanup": cleanup,
                        "checks": checks,
                    }
                )
                result["pass"] = all(checks.values())
    except Exception as exc:  # noqa: BLE001 - preserve failure evidence rather than hiding it
        result["harness_exception"] = f"{type(exc).__name__}: {compact_text(str(exc), 500)}"
        result.setdefault("checks", {})["harness_completed"] = False

    result["state"] = "pass" if result.get("pass") else "fail"
    evidence.data["e4"] = result
    evidence.data["pass"] = bool(result.get("pass"))
    evidence.write(output_path)
    return {"state": "pass" if result.get("pass") else "fail", "result": result, "evidence": evidence.data}
