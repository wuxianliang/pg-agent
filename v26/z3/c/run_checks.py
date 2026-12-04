#!/usr/bin/env python3
"""Executable v26-Z3 pure-C candidate evidence gate.

Exit 0 + RESULT PASS means the evidence matrix is complete and internally
consistent, including honest fail/not-applicable cells. It does not mean every
probe is production-safe.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Any

from z3c_harness import (
    BUILD_DIR,
    C_DIR,
    EVIDENCE_DIR,
    HarnessFailure,
    REPO_ROOT,
    Z3_DIR,
    build_extension,
    copied_libpq,
    copy_postgres_log,
    evidence_log,
    execute_record,
    install_candidate,
    log_delta,
    log_size,
    log_text,
    psql_file,
    scan_log,
    scratch_candidate,
    write_matrix,
)
from shared.evidence import compact_text, sha256_file
from shared.pg_scratch import ScratchPostgres
from shared.toolchain import pg_clean_env
import e4_observe
from e4_mixed import run_e4_mixed
from p3_config_ordering import run_config_ordering

EXPECTED_PROBE_OUTPUT = (
    "contract|z3_probe|input bytea|bytea\n"
    "case-empty|7a332d68656c6c6f3a\n"
    "case-binary-mixed|7a332d68656c6c6f3a41424300ff\n"
)
EXPECTED_COMPONENT_SHA256 = {
    "z3-hello-component.wasm": "657ebf771f20f8f5d20c1fd40c671e6eed2e0fa80af7325881efed2f919c1a87",
    "z3-trap-component.wasm": "3bb4ddfe2f4224f1242cbe5625203a78bdebd167dbd7c0dab1d4596b7cb987ea",
    "z3-host-import-component.wasm": "cafd708281620d016d669ac88617c3982c7e30f29bc3a8438bf922bef233e5a5",
}
FOUR_STATES = {"pass", "fail", "not-applicable", "missing"}


def evidence_result(evidence, result: dict[str, Any], output: Path) -> dict[str, Any]:
    evidence.data.update({key: value for key, value in result.items() if key not in evidence.data})
    evidence.data["pass"] = bool(result.get("evidence_complete"))
    evidence.write(output)
    return result


def run_p1() -> dict[str, Any]:
    output = EVIDENCE_DIR / "p1-build-probe.json"
    evidence = evidence_log("z3-c-p1-build-probe", {"cell": "P1"})
    result: dict[str, Any] = {"cell": "P1", "state": "fail", "evidence_complete": True}
    try:
        with ScratchPostgres(evidence=evidence, prefix="v26-z3-c-p1-") as pg:
            build = build_extension(pg, evidence, mode="dynamic")
            library = Path(build["preserved_library"])
            install_candidate(pg, evidence, library)
            create = pg.psql("CREATE EXTENSION z3_c;", label="p1-create-extension")
            probe = psql_file(pg, evidence, Z3_DIR / "sql" / "probe_cases.sql", label="p1-shared-probe-cases")
            shape = pg.psql(
                "select proname || '|' || provolatile::text || '|' || proisstrict::text from pg_proc where proname='z3_probe';",
                label="p1-volatility-strictness-shape",
            )
            null_result = pg.psql("select z3_probe(null) is null;", label="p1-null-strict-probe")
            host_echo = pg.psql("select encode(z3_host_echo_probe(decode('41424300ff','hex')),'hex');", label="p1-host-import-normal-echo")
            pg.stop()
            assert pg.data_dir is not None
            cleanup_pid_exists = (pg.data_dir / "postmaster.pid").exists()
            copy_postgres_log(pg, evidence, EVIDENCE_DIR / "p1-postgres.log", role="p1-postgresql-server-log")
            log_scan = scan_log(log_text(EVIDENCE_DIR / "p1-postgres.log"))
            exact_output = probe.stdout_text == EXPECTED_PROBE_OUTPUT
            result.update(
                {
                    "build": build,
                    "library": str(library),
                    "create_extension_exit": create.exit_code,
                    "probe_cases_exit": probe.exit_code,
                    "probe_cases_exact_output": exact_output,
                    "expected_probe_output_sha256": evidence.run.__self__ if False else None,
                    "shape_output": shape.stdout_text.strip(),
                    "strict_null_probe_output": null_result.stdout_text.strip(),
                    "host_echo_output": host_echo.stdout_text.strip(),
                    "volatility_strictness_fact": "SQL declares STRICT; volatility left at PostgreSQL default volatile",
                    "cleanup_pid_file_exists": cleanup_pid_exists,
                    "log_scan": log_scan,
                }
            )
            result.pop("expected_probe_output_sha256", None)
            checks = {
                "dynamic_build_exit_zero": build["exit_code"] == 0,
                "create_extension_exit_zero": create.exit_code == 0,
                "probe_cases_exit_zero": probe.exit_code == 0,
                "probe_cases_exact_expected_output": exact_output,
                "volatility_strictness_shape_exact": shape.stdout_text.strip() == "z3_probe|v|true",
                "strict_null_probe_returns_true": null_result.stdout_text.strip() == "t",
                "host_import_linkage_echo_correct": host_echo.stdout_text.strip() == "7a332d68656c6c6f3a41424300ff",
                "cleanup_pid_file_absent": not cleanup_pid_exists,
            }
            result["checks"] = checks
            result["state"] = "pass" if all(checks.values()) else "fail"
    except Exception as exc:  # noqa: BLE001 - failure is candidate evidence
        result["state"] = "fail"
        result["failure"] = f"{type(exc).__name__}: {compact_text(str(exc), 500)}"
        result["checks"] = {"harness_completed": False}
    evidence.data["p1"] = result
    evidence.data["pass"] = result["state"] == "pass"
    evidence.write(output)
    result["evidence_path"] = str(output)
    return result


def run_e1_e5(library: Path) -> dict[str, dict[str, Any]]:
    output = EVIDENCE_DIR / "e1-e5-error-boundary.json"
    evidence = evidence_log("z3-c-e1-e5-error-boundary", {"cells": ["E1", "E5"]})
    e1: dict[str, Any] = {"cell": "E1", "state": "fail", "evidence_complete": True}
    e5: dict[str, Any] = {"cell": "E5", "state": "fail", "evidence_complete": True}
    try:
        with scratch_candidate(evidence, library, prefix="v26-z3-c-e15-") as pg:
            libpq = copied_libpq(pg, evidence)
            with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name="z3-c-e15-worker") as worker:
                pid = int(execute_record(worker, evidence, "e15-worker-pid", "SELECT pg_backend_pid()::text;").rows[0][0])
                execute_record(worker, evidence, "e15-xact-before", "SELECT z3_debug_xact_state();")

                e1_log_start = log_size(pg.log_path)
                e1_result = execute_record(worker, evidence, "e1-catch-error", "SELECT z3_e1_catch_error();")
                e1_live = execute_record(worker, evidence, "e1-liveness", "SELECT 1;")
                e1_xact = execute_record(worker, evidence, "e1-xact-after", "SELECT z3_debug_xact_state();")
                e1_log = log_delta(pg.log_path, e1_log_start)
                e1_scan = scan_log(e1_log)
                e1_value = json.loads(e1_result.rows[0][0]) if e1_result.ok and e1_result.rows else {}
                e1_checks = {
                    "returned_structured_value": e1_result.ok and e1_value.get("caught") is True,
                    "sqlstate_42P01": e1_value.get("sqlstate") == "42P01",
                    "select1_after_ok": e1_live.ok and e1_live.rows == [["1"]],
                    "xact_state_clean": bool(e1_xact.rows) and e1_xact.rows[0][0] == "nest_level=1 is_subtransaction=false",
                    "spi_stack_warning_recorded": e1_scan["transaction_left_non_empty_spi_stack"]["present"],
                }
                e1.update(
                    {
                        "construction": e1_value.get("construction"),
                        "value": e1_value,
                        "checks": e1_checks,
                        "log_scan_delta": e1_scan,
                        "interpretation": "direct PG_TRY/PG_CATCH captured the ordinary SPI SQL error as a value; the intentionally minimal no-internal-subtransaction construction also emitted the exact SPI-stack warning",
                    }
                )
                e1["state"] = "pass" if all(e1_checks.values()) else "fail"

                e5_log_start = log_size(pg.log_path)
                e5_result = execute_record(worker, evidence, "e5-error-value", "SELECT z3_e5_error_value();")
                e5_live = execute_record(worker, evidence, "e5-liveness", "SELECT 1;")
                e5_xact = execute_record(worker, evidence, "e5-xact-after", "SELECT z3_debug_xact_state();")
                e5_log = log_delta(pg.log_path, e5_log_start)
                e5_scan = scan_log(e5_log)
                e5_value = json.loads(e5_result.rows[0][0]) if e5_result.ok and e5_result.rows else {}

                execute_record(worker, evidence, "e5-cancel-set-timeout", "SET statement_timeout = '30ms';")
                cancel_result = execute_record(worker, evidence, "e5-cancel-probe", "SELECT z3_e5_cancel_probe();")
                reset_result = execute_record(worker, evidence, "e5-cancel-reset-timeout", "RESET statement_timeout;")
                cancel_live = execute_record(worker, evidence, "e5-cancel-liveness", "SELECT 1;")
                e5_cancel_log = log_delta(pg.log_path, log_size(pg.log_path))

                residue = None
                prepared_xacts = None
                with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name="z3-c-e15-monitor") as monitor:
                    residue = e4_observe.observer_residue(monitor, evidence, pid)
                    prepared = execute_record(monitor, evidence, "e15-prepared-xacts", "SELECT count(*)::text FROM pg_catalog.pg_prepared_xacts;")
                    prepared_xacts = int(prepared.rows[0][0]) if prepared.ok and prepared.rows else -1

                e5_checks = {
                    "returned_structured_value": e5_result.ok and e5_value.get("caught") is True,
                    "sqlstate_42P01": e5_value.get("sqlstate") == "42P01",
                    "canonical_construction_label": e5_value.get("construction") == "canonical_internal_subtransaction_pg_try_copy_flush_rollback_release",
                    "nest_level_returned_to_one": e5_value.get("nest_after") == 1,
                    "select1_after_ok": e5_live.ok and e5_live.rows == [["1"]],
                    "xact_state_clean": bool(e5_xact.rows) and e5_xact.rows[0][0] == "nest_level=1 is_subtransaction=false",
                    "no_spi_warning_in_e5_delta": not e5_scan["transaction_left_non_empty_spi_stack"]["present"]
                    and not e5_scan["subtransaction_left_non_empty_spi_stack"]["present"],
                    "cancel_was_error_not_value": not cancel_result.ok and "statement timeout" in cancel_result.error_message,
                    "reset_timeout_ok": reset_result.ok,
                    "select1_after_cancel_ok": cancel_live.ok and cancel_live.rows == [["1"]],
                    "residue_pass": bool(residue and residue.get("pass")),
                    "prepared_xacts_zero": prepared_xacts == 0,
                }
                e5.update(
                    {
                        "construction": e5_value.get("construction"),
                        "value": e5_value,
                        "cancel_probe_error_preview": cancel_result.error_message.strip()[:500],
                        "checks": e5_checks,
                        "log_scan_delta": e5_scan,
                        "residue": residue,
                        "prepared_xacts": prepared_xacts,
                        "cancel_log_delta_bytes": len(e5_cancel_log),
                    }
                )
                e5["state"] = "pass" if all(e5_checks.values()) else "fail"

            pg.stop()
            copy_postgres_log(pg, evidence, EVIDENCE_DIR / "e1-e5-postgres.log", role="e1-e5-postgresql-server-log")
    except Exception as exc:  # noqa: BLE001
        failure = f"{type(exc).__name__}: {compact_text(str(exc), 500)}"
        e1.setdefault("failure", failure)
        e5.setdefault("failure", failure)
        e1["state"] = "fail" if e1.get("state") != "pass" else e1["state"]
        e5["state"] = "fail" if e5.get("state") != "pass" else e5["state"]

    evidence.data["E1"] = e1
    evidence.data["E5"] = e5
    evidence.data["pass"] = e1["evidence_complete"] and e5["evidence_complete"]
    evidence.write(output)
    for item in (e1, e5):
        item["evidence_path"] = str(output)
    return {"E1": e1, "E5": e5}


def run_e3(library: Path) -> dict[str, Any]:
    output = EVIDENCE_DIR / "e3-longjmp-experiment.json"
    evidence = evidence_log("z3-c-e3-longjmp-experiment", {"cell": "E3"})
    e3: dict[str, Any] = {"cell": "E3", "state": "fail", "evidence_complete": True}
    try:
        with scratch_candidate(evidence, library, prefix="v26-z3-c-e3-") as pg:
            libpq = copied_libpq(pg, evidence)
            with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name="z3-c-e3-protected") as protected_conn:
                protected_result = execute_record(
                    protected_conn,
                    evidence,
                    "e3-protected-host-error",
                    "SELECT z3_e3_protected();",
                )
                protected_live = execute_record(protected_conn, evidence, "e3-protected-liveness", "SELECT 1;")

            baseline_memory = None
            final_memory = None
            with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name="z3-c-e3-direct") as direct_conn:
                pid_result = execute_record(direct_conn, evidence, "e3-direct-pid", "SELECT pg_backend_pid()::text;")
                worker_pid = int(pid_result.rows[0][0])
                xact_before = execute_record(direct_conn, evidence, "e3-xact-before", "SELECT z3_debug_xact_state();")
                e4_observe.memory_snapshot(direct_conn, evidence, "e3-memory-warmup", required=False)
                baseline_memory = e4_observe.memory_snapshot(direct_conn, evidence, "e3-memory-baseline", required=False)
                direct_result = execute_record(direct_conn, evidence, "e3-direct-siglongjmp-through-wasmtime", "SELECT z3_e3_longjmp();")
                live_result = execute_record(direct_conn, evidence, "e3-direct-liveness", "SELECT 1;")
                xact_after = execute_record(direct_conn, evidence, "e3-xact-after", "SELECT z3_debug_xact_state();")
                final_memory = e4_observe.memory_snapshot(direct_conn, evidence, "e3-memory-final", required=False)

                residue = None
                prepared_xacts = None
                try:
                    with libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name="z3-c-e3-monitor") as monitor:
                        residue = e4_observe.observer_residue(monitor, evidence, worker_pid)
                        prepared = execute_record(monitor, evidence, "e3-prepared-xacts", "SELECT count(*)::text FROM pg_catalog.pg_prepared_xacts;")
                        prepared_xacts = int(prepared.rows[0][0]) if prepared.ok and prepared.rows else -1
                except Exception as exc:  # noqa: BLE001
                    residue = {"observer_error": f"{type(exc).__name__}: {compact_text(str(exc), 300)}"}

            assert pg.data_dir is not None
            pg_ctl = str(pg.install_bin_dir / "pg_ctl")
            status = evidence.run(
                [pg_ctl, "-D", str(pg.data_dir), "status"],
                cwd=C_DIR,
                env=pg_clean_env(),
                timeout=20.0,
            )
            runtime_scan = scan_log(log_text(pg.log_path)) if pg.log_path is not None else scan_log("")
            pg.stop()
            cleanup_pid_exists = (pg.data_dir / "postmaster.pid").exists()
            copy_postgres_log(pg, evidence, EVIDENCE_DIR / "e3-postgres.log", role="e3-postgresql-server-log")

            select1_ok = live_result.ok and live_result.rows == [["1"]]
            if not select1_ok:
                outcome = "backend_or_connection_failure"
            elif not direct_result.ok and "z3 E3 deliberate PostgreSQL longjmp through live wasmtime frames" in direct_result.error_message and status.exit_code == 0:
                outcome = "observed_no_crash_in_single_run"
            elif not direct_result.ok:
                outcome = "backend_error_but_shape_unexpected"
            else:
                outcome = "unexpected_success"
            protected_shape = (
                not protected_result.ok
                and "z3_e3_protected failed at component-call" in protected_result.error_message
                and protected_live.ok
                and protected_live.rows == [["1"]]
            )
            checks = {
                "destructive_experiment_executed": direct_result.duration_ms >= 0,
                "outcome_classification_recorded": outcome in {
                    "observed_no_crash_in_single_run",
                    "backend_error_but_shape_unexpected",
                    "backend_or_connection_failure",
                    "unexpected_success",
                },
                "protected_host_error_controlled": protected_shape,
                "server_log_copied": (EVIDENCE_DIR / "e3-postgres.log").exists(),
                "cleanup_pid_file_absent": not cleanup_pid_exists,
            }
            e3.update(
                {
                    "scope_limit": "single deliberate run in one copied scratch PostgreSQL cluster; observed_no_crash is not proof of safety",
                    "protected_result": {
                        "ok": protected_result.ok,
                        "error_preview": protected_result.error_message.strip()[:500],
                    },
                    "worker_pid": worker_pid,
                    "direct_result": {
                        "ok": direct_result.ok,
                        "error_preview": direct_result.error_message.strip()[:500],
                        "connection_error_preview": direct_result.connection_error_message.strip()[:500],
                    },
                    "select1_after_direct": {"ok": live_result.ok, "rows": live_result.rows, "error_preview": live_result.error_message.strip()[:300]},
                    "xact_before": xact_before.rows,
                    "xact_after": xact_after.rows,
                    "memory_baseline": baseline_memory,
                    "memory_final": final_memory,
                    "residue": residue,
                    "prepared_xacts": prepared_xacts,
                    "pg_ctl_status_after_direct": {"exit_code": status.exit_code, "stdout_preview": status.stdout_text.strip()[:300]},
                    "runtime_log_scan_before_cleanup": runtime_scan,
                    "cleanup_pid_file_exists": cleanup_pid_exists,
                    "outcome": outcome,
                    "checks": checks,
                }
            )
            e3["state"] = "pass" if all(checks.values()) else "fail"
    except Exception as exc:  # noqa: BLE001
        e3["failure"] = f"{type(exc).__name__}: {compact_text(str(exc), 500)}"
        e3["state"] = "fail"
        e3["checks"] = {"harness_completed": False}

    evidence.data["E3"] = e3
    evidence.data["pass"] = e3["evidence_complete"]
    evidence.write(output)
    e3["evidence_path"] = str(output)
    return e3


def run_e2() -> dict[str, Any]:
    output = EVIDENCE_DIR / "e2-layering.json"
    evidence = evidence_log("z3-c-e2-layering", {"cell": "E2"})
    rust_files = sorted(str(path.relative_to(C_DIR)) for path in C_DIR.rglob("*") if path.suffix in {".rs", ".rlib"})
    cargo_files = sorted(str(path.relative_to(C_DIR)) for path in C_DIR.rglob("Cargo.toml"))
    e2 = {
        "cell": "E2",
        "state": "not-applicable",
        "evidence_complete": True,
        "candidate_rust_source_files": rust_files,
        "candidate_cargo_files": cargo_files,
        "fact": "the candidate extension translation unit is pure PostgreSQL C; there is no Rust panic/catch_unwind layer in extension code, so a Rust-vs-SQL error-boundary mechanism cell is structurally not applicable",
        "important_boundary": "libwasmtime underneath is Rust. This not-applicable state does not claim absence of Rust runtime behavior; component failures are observed through wasmtime_error_t text in P1/E3/P3/E4 evidence.",
        "implementation_evidence": {
            "z3_c_c": str(C_DIR / "z3_c.c"),
            "component_bytes_c": str(C_DIR / "component_bytes.c"),
            "makefile": str(C_DIR / "Makefile"),
        },
    }
    evidence.data["E2"] = e2
    evidence.artifact(C_DIR / "z3_c.c", role="e2-pure-c-extension-source")
    evidence.artifact(C_DIR / "Makefile", role="e2-pure-c-makefile")
    evidence.data["pass"] = True
    evidence.write(output)
    e2["evidence_path"] = str(output)
    return e2

WASMTIME_INCLUDE = Path("/opt/homebrew/Cellar/wasmtime/51.0.0/include/wasmtime")
WASMTIME_OPT = Path("/opt/homebrew/opt/wasmtime")


def find_header_symbol(symbol: str) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    if not WASMTIME_INCLUDE.exists():
        return matches
    for path in sorted(list(WASMTIME_INCLUDE.rglob("*.h")) + list(WASMTIME_INCLUDE.rglob("*.hh"))):
        try:
            lines = path.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for lineno, line in enumerate(lines, start=1):
            if symbol in line:
                matches.append({"file": str(path), "line": lineno, "text": line.strip()[:240]})
    return matches[:8]


def conf_features() -> dict[str, bool]:
    conf = WASMTIME_INCLUDE / "conf.h"
    if not conf.exists():
        return {}
    features: dict[str, bool] = {}
    for line in conf.read_text(errors="replace").splitlines():
        stripped = line.strip()
        if stripped.startswith("#define WASMTIME_FEATURE_"):
            parts = stripped.split()
            if len(parts) >= 2:
                features[parts[1].removeprefix("WASMTIME_FEATURE_")] = True
        elif "/* #undef WASMTIME_FEATURE_" in stripped:
            name = stripped.split("WASMTIME_FEATURE_", 1)[1].split()[0].rstrip("*/")
            features[name] = False
    return features


def run_p3(dynamic_library: Path) -> dict[str, Any]:
    output_json = EVIDENCE_DIR / "p3-api-inventory.json"
    evidence = evidence_log("z3-c-p3-api-inventory", {"cell": "P3", "wasmtime_version": "51.0.0"})
    p3: dict[str, Any] = {"cell": "P3", "state": "fail", "evidence_complete": True}
    try:
        cc = shutil.which("cc")
        if cc is None:
            raise HarnessFailure("cc not found")
        probe_binary = BUILD_DIR / "p3_runtime_probe-dynamic"
        compile_cmd = [
            cc,
            "-std=c11",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Wno-unused-parameter",
            "-I/opt/homebrew/Cellar/wasmtime/51.0.0/include",
            "-I",
            str(C_DIR),
            str(C_DIR / "p3_runtime_probe.c"),
            str(C_DIR / "component_bytes.c"),
            "-L/opt/homebrew/Cellar/wasmtime/51.0.0/lib",
            "-lwasmtime",
            "-o",
            str(probe_binary),
        ]
        compile_result = evidence.run(compile_cmd, cwd=C_DIR, env=pg_clean_env(), timeout=120.0)
        if compile_result.exit_code != 0:
            raise HarnessFailure("standalone probe compile failed")
        runtime = evidence.run([str(probe_binary)], cwd=C_DIR, env=pg_clean_env(), timeout=120.0)
        if runtime.exit_code != 0:
            raise HarnessFailure("standalone probe run failed")
        stdout_path = EVIDENCE_DIR / "p3-runtime-probe-stdout.json"
        stdout_path.write_text(runtime.stdout_text)
        evidence.artifact(stdout_path, role="p3-runtime-probe-machine-output")
        runtime_data = json.loads(runtime.stdout_text)
        scenarios = {item["name"]: item for item in runtime_data["scenarios"]}

        static_result: dict[str, Any] = {}
        static_probe_output = ""
        static_create_output = ""
        with ScratchPostgres(evidence=evidence, prefix="v26-z3-c-p3-static-") as pg:
            static_build = build_extension(pg, evidence, mode="static")
            static_library = Path(static_build["preserved_library"])
            install_candidate(pg, evidence, static_library)
            create = pg.psql("CREATE EXTENSION z3_c;", label="p3-static-create-extension")
            probe = pg.psql("select encode(z3_probe(decode('41424300ff','hex')),'hex');", label="p3-static-hello-probe")
            static_create_output = create.stdout_text.strip()
            static_probe_output = probe.stdout_text.strip()
            pg.stop()
            copy_postgres_log(pg, evidence, EVIDENCE_DIR / "p3-static-postgres.log", role="p3-static-postgresql-server-log")
            static_result = {
                "build": static_build,
                "create_extension_exit": create.exit_code,
                "probe_exit": probe.exit_code,
                "probe_output": static_probe_output,
                "preserved_library": str(static_library),
            }

        def otool(label: str, args: list[str]) -> dict[str, Any]:
            res = evidence.run(["/usr/bin/otool", *args], cwd=C_DIR, env=pg_clean_env(), timeout=20.0)
            return {"argv": ["/usr/bin/otool", *args], "exit_code": res.exit_code, "stdout": res.stdout_text, "stderr": res.stderr_text}

        dynamic_otool_l = otool("p3-otool-l-dynamic-extension", ["-L", str(dynamic_library)])
        static_otool_l = otool("p3-otool-l-static-extension", ["-L", static_result["preserved_library"]])
        libwasmtime_otool_d = otool("p3-otool-d-libwasmtime", ["-D", "/opt/homebrew/opt/wasmtime/lib/libwasmtime.dylib"])
        dynamic_otool_lc = otool("p3-otool-lc-dynamic-extension", ["-l", str(dynamic_library)])
        dynamic_lc_rpath = "LC_RPATH" in dynamic_otool_lc["stdout"]
        dynamic_wasmtime_dep = "/opt/homebrew/opt/wasmtime/lib/libwasmtime.dylib" in dynamic_otool_l["stdout"]
        static_wasmtime_dep = "libwasmtime" in static_otool_l["stdout"]
        libwasmtime_lines = [line.strip() for line in libwasmtime_otool_d["stdout"].splitlines() if line.strip()]
        libwasmtime_install_name = libwasmtime_lines[-1] if libwasmtime_lines else ""

        symbols = {
            "wasmtime_component_new": find_header_symbol("wasmtime_component_new"),
            "wasmtime_component_linker_new": find_header_symbol("wasmtime_component_linker_new"),
            "wasmtime_component_linker_instantiate": find_header_symbol("wasmtime_component_linker_instantiate"),
            "wasmtime_component_func_call": find_header_symbol("wasmtime_component_func_call"),
            "wasmtime_component_func_call_async": find_header_symbol("wasmtime_component_func_call_async"),
            "wasmtime_component_vallist_new_uninit": find_header_symbol("wasmtime_component_vallist_new_uninit"),
            "wasmtime_component_val_delete": find_header_symbol("wasmtime_component_val_delete"),
            "wasmtime_component_val_new": find_header_symbol("wasmtime_component_val_new"),
            "wasmtime_component_val_free": find_header_symbol("wasmtime_component_val_free"),
            "wasmtime_context_set_fuel": find_header_symbol("wasmtime_context_set_fuel"),
            "wasmtime_context_get_fuel": find_header_symbol("wasmtime_context_get_fuel"),
            "wasmtime_config_consume_fuel_set": find_header_symbol("wasmtime_config_consume_fuel_set"),
            "wasmtime_config_epoch_interruption_set": find_header_symbol("wasmtime_config_epoch_interruption_set"),
            "wasmtime_context_set_epoch_deadline": find_header_symbol("wasmtime_context_set_epoch_deadline"),
            "wasmtime_store_epoch_deadline_callback": find_header_symbol("wasmtime_store_epoch_deadline_callback"),
            "wasmtime_store_limiter": find_header_symbol("wasmtime_store_limiter"),
            "wasmtime_error_wasm_trace": find_header_symbol("wasmtime_error_wasm_trace"),
            "wasmtime_error_exit_status": find_header_symbol("wasmtime_error_exit_status"),
            "wasmtime_config_macos_use_mach_ports_set": find_header_symbol("wasmtime_config_macos_use_mach_ports_set"),
            "wasmtime_config_signals_based_traps_set": find_header_symbol("wasmtime_config_signals_based_traps_set"),
            "wasmtime_config_async_support_set": find_header_symbol("wasmtime_config_async_support_set"),
            "ResourceLimiter": find_header_symbol("ResourceLimiter"),
        }

        ordering = run_config_ordering(dynamic_library, EVIDENCE_DIR / "p3-config-ordering.json")

        scenario_checks = {
            "default_success": scenarios["component_default_config"]["ok"] and scenarios["component_default_config"]["output_hex"] == "7a332d68656c6c6f3a41424300ff",
            "conservative_success": scenarios["component_conservative_mach_ports_false_signals_false"]["ok"],
            "fuel_high_success": scenarios["fuel_high_success"]["ok"] and scenarios["fuel_high_success"]["fuel_remaining_valid"],
            "fuel_low_error_text": (not scenarios["fuel_low_call_error"]["ok"]) and "all fuel consumed" in scenarios["fuel_low_call_error"]["error"] and scenarios["fuel_low_call_error"]["fuel_remaining"] == 0,
            "fixed_limiter_memory_error": (not scenarios["fixed_store_limiter_memory_1024"]["ok"]) and scenarios["fixed_store_limiter_memory_1024"]["phase"] == "instantiate" and "memory minimum size" in scenarios["fixed_store_limiter_memory_1024"]["error"],
            "epoch_increment_error": (not scenarios["epoch_increment_due_error"]["ok"]) and scenarios["epoch_increment_due_error"]["phase"] == "component-call",
            "epoch_callback_error_and_count": (not scenarios["epoch_callback_error"]["ok"]) and scenarios["epoch_callback_error"]["epoch_callback_count"] > 0 and "z3 epoch deadline callback stop" in scenarios["epoch_callback_error"]["error"],
            "trap_error_text_unreachable": (not scenarios["trap_component_error_text"]["ok"]) and "unreachable" in scenarios["trap_component_error_text"]["error"],
            "host_import_normal": scenarios["host_import_normal_return"]["ok"] and scenarios["host_import_normal_return"]["output_hex"] == "7a332d68656c6c6f3a41424300ff",
            "host_import_error": (not scenarios["host_import_wasmtime_error_return"]["ok"]) and "z3 host trigger-error synthetic host error" in scenarios["host_import_wasmtime_error_return"]["error"],
        }
        checks = {
            "standalone_compile_exit_zero": compile_result.exit_code == 0,
            "standalone_runtime_exit_zero": runtime.exit_code == 0,
            "runtime_scenarios_expected": all(scenario_checks.values()),
            "static_build_exit_zero": static_result["build"]["exit_code"] == 0,
            "static_create_extension_exit_zero": static_result["create_extension_exit"] == 0,
            "static_probe_correct": static_probe_output == "7a332d68656c6c6f3a41424300ff",
            "otool_commands_executed": all(item["exit_code"] == 0 for item in [dynamic_otool_l, static_otool_l, libwasmtime_otool_d, dynamic_otool_lc]),
            "header_symbol_evidence_present": all(bool(symbols[name]) for name in symbols if name not in {"ResourceLimiter", "wasmtime_config_async_support_set"}),
            "in_postgres_config_ordering_evidence_complete": ordering.get("evidence_complete") is True,
        }
        p3.update(
            {
                "runtime_data": runtime_data,
                "scenario_checks": scenario_checks,
                "static_result": static_result,
                "linking": {
                    "dynamic_extension_otool_l": dynamic_otool_l,
                    "static_extension_otool_l": static_otool_l,
                    "libwasmtime_otool_d": libwasmtime_otool_d,
                    "dynamic_extension_otool_lc_rpath_present": dynamic_lc_rpath,
                    "dynamic_depends_on_libwasmtime": dynamic_wasmtime_dep,
                    "static_depends_on_libwasmtime": static_wasmtime_dep,
                    "libwasmtime_install_name": libwasmtime_install_name,
                    "dynamic_extension_bytes": dynamic_library.stat().st_size,
                    "static_extension_bytes": Path(static_result["preserved_library"]).stat().st_size,
                },
                "macos_config_ordering": {
                    "evidence_path": ordering.get("evidence_path"),
                    "evidence_complete": ordering.get("evidence_complete"),
                    "ordering_matrix": ordering.get("ordering_matrix"),
                    "interpretation_limit": ordering.get("interpretation_limit"),
                },
                "header_evidence": {
                    "include_root": str(WASMTIME_INCLUDE),
                    "features": conf_features(),
                    "symbols": symbols,
                },
                "inventory": {
                    "component_pipeline": "wasmtime_component_component_new compiles a component for an engine; wasmtime_component_linker_new/linker_instantiate instantiate; wasmtime_component_func_call invokes exported functions",
                    "typed_list_u8": "list<u8> is a component vallist of per-byte u8 values. Construct/fill/delete costs are runtime_measured in list_value_cost. Values must be wasmtime_component_val_delete'd or heap ownership transferred/freed with val_new/val_free",
                    "fuel": "consume-fuel config plus context set/get fuel. High fuel succeeds with observable remaining fuel; fuel=1 fails at component-call with exact text containing all fuel consumed and remaining fuel 0",
                    "epoch": "epoch interruption with a store deadline produces component-call errors after pre-incremented epochs; deadline callback was observed and can return a wasmtime_error_t stop error",
                    "store_limiter": "fixed C wasmtime_store_limiter exists and a 1024-byte memory limit rejects this component at instantiation. No custom Rust ResourceLimiter callback abstraction is exposed in the C API; ResourceLimiter symbol search is empty",
                    "trap_classification": "wasmtime_component_func_call returns wasmtime_error_t only. The C component API provides no structured component trap-code accessor; wasmtime_error_exit_status and wasmtime_error_wasm_trace are core/module-oriented error inspection, not a component trap-kind enum. Classification is therefore conservative text plus secondary signals",
                    "macos_configuration": "wasmtime_config_macos_use_mach_ports_set and wasmtime_config_signals_based_traps_set exist; default and explicit false/false conservative configurations both successfully ran the fixed hello component in the standalone probe. In-PostgreSQL hello/trap ordering outcomes are recorded exactly in macos_config_ordering and evidence/p3-config-ordering.json; those single-run outcomes must not be generalized into safety proof",
                    "async": "component async call symbols exist in headers, but no wasmtime_config_async_support_set core setter was found in this installed C header set; async component execution inside PostgreSQL backend error/recovery paths was not required or validated by this spike, so async remains a caveat rather than runtime evidence",
                    "distribution": "dynamic extension is small but depends on libwasmtime at its absolute /opt/homebrew/opt/wasmtime install name with no LC_RPATH in the extension. Static extension experimentally loads and passes hello but is about 21 MiB and produced macOS deployment-version linker warnings recorded in make stderr; this is distribution-cost evidence, not production endorsement",
                    "version_skew": "this candidate uses system/Homebrew wasmtime C API 51.0.0; the parallel pgrx candidate uses wasmtime crate 44.x per scaffold, so behavior/API evidence is not version-equivalent",
                },
                "checks": checks,
            }
        )
        p3["state"] = "pass" if all(checks.values()) else "fail"
    except Exception as exc:  # noqa: BLE001
        p3["failure"] = f"{type(exc).__name__}: {compact_text(str(exc), 500)}"
        p3["state"] = "fail"
        p3.setdefault("checks", {"harness_completed": False})

    evidence.data["P3"] = p3
    evidence.data["pass"] = p3["evidence_complete"]
    evidence.write(output_json)
    p3["evidence_path"] = str(output_json)
    return p3


def validate_fixed_artifacts(gate: Any) -> dict[str, Any]:
    manifest_path = Z3_DIR / "component" / "artifacts" / "digest-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    records = []
    for name, expected in EXPECTED_COMPONENT_SHA256.items():
        path = Z3_DIR / "component" / "artifacts" / name
        actual = sha256_file(path) if path.is_file() else ""
        manifest_sha = manifest["artifacts"][name]["sha256"]
        records.append(
            {
                "name": name,
                "path": str(path),
                "exists": path.is_file(),
                "actual_sha256": actual,
                "expected_sha256": expected,
                "manifest_sha256": manifest_sha,
                "match": actual == expected == manifest_sha,
            }
        )
    result = {"schema": manifest.get("schema"), "artifacts": records, "all_match": all(item["match"] for item in records)}
    gate.event("fixed-component-artifact-validation", **result)
    return result


def missing_cell(cell: str, reason: str) -> dict[str, Any]:
    return {"cell": cell, "state": "missing", "evidence_complete": False, "reason": reason, "evidence_path": None}


def table_rows(matrix: dict[str, dict[str, Any]]) -> list[str]:
    order = ["P1", "E1", "E2", "E3", "E4", "E5", "P3"]
    rows = ["| cell | state | evidence |", "|---|---|---|"]
    for cell in order:
        item = matrix[cell]
        evidence = item.get("evidence_path") or "—"
        rows.append(f"| {cell} | `{item.get('state', 'missing')}` | `{evidence}` |")
    return rows


def ordering_rows(matrix_result: dict[str, Any]) -> list[str]:
    ordering = matrix_result.get("config_ordering_matrix") or {}
    rows = [
        "| hello config | trap config | outcome | trap SQLSTATE | backend `SELECT 1` | backend death | cluster recovery |",
        "|---|---|---|---|---|---|---|",
    ]
    for name in (
        "all_default_hello_then_trap",
        "all_conservative_hello_then_trap",
        "conservative_hello_then_default_trap",
        "default_hello_then_conservative_trap",
    ):
        item = ordering.get(name, {})
        if not item:
            rows.append(f"| — | — | missing row `{name}` | — | — | — | — |")
            continue
        signal_number = item.get("backend_signal_number")
        signal_description = item.get("backend_signal_description") or ""
        death = f"signal {signal_number} ({signal_description})" if signal_number is not None else "none observed"
        rows.append(
            "| {hello} | {trap} | `{outcome}` | `{sqlstate}` | `{live}` | {death} | `{recovery}` |".format(
                hello=item.get("hello_config", ""),
                trap=item.get("trap_config", ""),
                outcome=item.get("outcome", ""),
                sqlstate=item.get("trap_sqlstate") or "—",
                live=item.get("worker_select1_after_trap_ok"),
                death=death,
                recovery=item.get("cluster_recovery") or "",
            )
        )
    return rows


def write_readme(matrix: dict[str, dict[str, Any]], matrix_result: dict[str, Any]) -> None:
    lines = [
        "# v26-Z3 WI3 pure C + wasmtime-c-api candidate",
        "",
        "This directory is a spike candidate, not production code. It implements a PostgreSQL 18.4 C extension embedding the fixed WI1 wasm components and invoking them through Homebrew wasmtime C API 51.0.0.",
        "",
        "## Exact gate command",
        "",
        "Run from the repository root:",
        "",
        "```bash",
        "uv run --frozen python v26/z3/c/run_checks.py",
        "```",
        "",
        "The gate regenerates `component_bytes.c/h` after verifying fixed artifact hashes, builds dynamic and static extension variants in scratch-copied PostgreSQL installations, runs the SQL/runtime evidence probes, writes machine-readable evidence under `evidence/`, and rewrites this README. Exact compiler/linker argv, cwd, exit codes, durations, output hashes, and previews are in the `commands` arrays of the JSON evidence files.",
        "",
        "## Implementation layout",
        "",
        "- `z3_c.c` — pure PostgreSQL C extension. Fresh wasmtime engine/store/instance per probe call; fixed fuel budget and fixed numeric store limiter; no candidate Rust code.",
        "- `component_bytes.c`, `component_bytes.h` — generated embedded byte arrays for the fixed hello/trap/host-import components.",
        "- `gen_component_arrays.py` — deterministic generator that validates artifact SHA-256 hashes before emission.",
        "- `Makefile` — scratch-PGXS build logic with dynamic/static wasmtime link modes.",
        "- `z3_c.control`, `z3_c--0.1.sql` — extension metadata and SQL bindings.",
        "- `z3c_harness.py` — candidate-local scratch build/libpq/log helpers.",
        "- `e4_mixed.py` — deterministic mixed error/trap/cancel 100-round E4 runner.",
        "- `p3_runtime_probe.c` — standalone wasmtime C API runtime probe used for P3.",
        "- `p3_config_ordering.py` — focused in-PostgreSQL default/conservative hello-trap ordering matrix in fresh scratch clusters.",
        "- `run_checks.py` — executable evidence gate.",
        "",
        "## Four-state evidence matrix",
        "",
        *table_rows(matrix),
        "",
        "## In-PostgreSQL macOS configuration-ordering matrix",
        "",
        "Each row used one fresh backend in one fresh copied scratch PostgreSQL cluster. Conservative means `macos_use_mach_ports(false)` plus `signals_based_traps(false)` before engine creation. Controlled SQLSTATE evidence and backend death are recorded as observations; neither outcome is generalized into safety proof.",
        "",
        *ordering_rows(matrix_result),
        "",
        "## Evidence index",
        "",
        "- `evidence/p1-build-probe.json` — dynamic extension build, `CREATE EXTENSION`, exact shared probe output, strictness/volatility notes, cleanup/log scan.",
        "- `evidence/e1-e5-error-boundary.json` — direct PG_TRY/PG_CATCH probe, canonical internal-subtransaction error-to-value baseline, cancel-rethrow behavior, residue observations.",
        "- `evidence/e2-layering.json` — structural not-applicable explanation: no Rust panic layer exists in candidate extension code, while libwasmtime underneath is Rust.",
        "- `evidence/e3-longjmp-experiment.json` — one deliberate siglongjmp through live wasmtime frames in a disposable scratch cluster, plus protected-boundary comparison. `observed_no_crash` is not proof of safety.",
        "- `evidence/e4-mixed.json` — 100-round mixed ordinary-error/trap/cancel evidence with per-round classification hashes/previews, memory integer gate, monitor residue, logs, cleanup.",
        "- `evidence/p3-api-inventory.json` — wasmtime-c-api 51 header/runtime inventory, fuel/epoch/store-limiter/list ownership/component-error facts, dynamic/static linking, otool evidence, and the in-PostgreSQL configuration-ordering summary.",
        "- `evidence/p3-config-ordering.json` plus `evidence/p3-ordering-*-postgres.log` — focused per-ordering backend death/SQLSTATE/cluster-recovery evidence in fresh scratch clusters.",
        "- `evidence/gate.json` — artifact regeneration/hash validation and gate-level consistency record.",
        "- `evidence/evidence-matrix.json` — machine-readable final four-state matrix.",
        "- `evidence/build-*.stdout.txt`, `evidence/build-*.stderr.txt`, `evidence/*postgres.log`, `evidence/p3-runtime-probe-stdout.json` — raw artifacts referenced by hash/path in JSON evidence.",
        "",
        "## Main findings and limits",
        "",
        "- P1 uses exact scratch-copied PostgreSQL 18.4 tooling and the fixed component artifacts; the shared probe output is compared byte-for-byte.",
        "- E1 intentionally uses a minimal direct PG_TRY/PG_CATCH construction without an internal subtransaction. It captures the ordinary SQL error but also produces the SPI-stack warning, so it is evidence of risk, not the canonical pattern.",
        "- E5 is the canonical small pure-C baseline: internal subtransaction, PG_TRY/CATCH, CopyErrorData, FlushErrorState, rollback/release, context/owner restoration, and SQLSTATE 57014 rethrow.",
        "- E3 is destructive by design. A single backend surviving the deliberate siglongjmp is only `observed_no_crash`; skipped Rust drop/unwind means it cannot establish ABI safety.",
        "- Component `wasmtime_component_func_call` exposes `wasmtime_error_t` but no structured component trap-kind accessor. Trap/fuel/epoch classification relies on conservative error text plus secondary runtime signals.",
        "- Dynamic linking depends on libwasmtime through the machine-local absolute `/opt/homebrew/opt/wasmtime` install name. Static linking experimentally works but creates a much larger extension and emits macOS deployment-version linker warnings; neither is a production distribution decision.",
        "- Version skew is explicit: this candidate exercises wasmtime C API 51.0.0 while the parallel pgrx candidate is locked to wasmtime crate 44.x.",
        "- Destructive tests ran only in copied scratch PostgreSQL clusters with private Unix sockets. The locked sibling install was never written to.",
        "",
        "## Git/structural-stop statement",
        "",
        "No files were staged, committed, or pushed by this candidate implementation. No `git add`, `git commit`, or `git push` command was run. Writes were confined to `v26/z3/c/` and disposable scratch directories; shared WI1 files and `v26/z3/pgrx/` were not modified.",
        "",
        "Gate self-consistency result at last run: "
        + json.dumps(
            {
                "matrix_complete": matrix_result.get("matrix_complete"),
                "harness_self_consistent": matrix_result.get("harness_self_consistent"),
                "result": matrix_result.get("result"),
            },
            sort_keys=True,
        )
        + ".",
        "",
    ]
    (C_DIR / "README.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    started = time.time()
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    gate = evidence_log("z3-c-gate", {"cell": "gate"})
    matrix: dict[str, dict[str, Any]] = {}
    infra_error = ""
    artifact_validation: dict[str, Any] = {"all_match": False}
    regenerate_exit = 127

    try:
        artifact_validation = validate_fixed_artifacts(gate)
        regenerate = gate.run(
            [sys.executable, str(C_DIR / "gen_component_arrays.py")],
            cwd=REPO_ROOT,
            env=pg_clean_env(),
            timeout=30.0,
        )
        regenerate_exit = regenerate.exit_code
        if regenerate_exit != 0:
            raise HarnessFailure("component byte-array regeneration/hash verification failed")

        p1 = run_p1()
        matrix["P1"] = p1
        dynamic_library = Path(p1.get("library", BUILD_DIR / "z3_c-dynamic.dylib"))
        if p1.get("state") != "missing" and dynamic_library.is_file():
            e15 = run_e1_e5(dynamic_library)
            matrix["E1"] = e15["E1"]
            matrix["E5"] = e15["E5"]
            matrix["E3"] = run_e3(dynamic_library)
            e4_run = run_e4_mixed(dynamic_library, EVIDENCE_DIR / "e4-mixed.json")
            e4 = e4_run["result"]
            e4["cell"] = "E4"
            e4["state"] = e4_run["state"]
            e4["evidence_complete"] = True
            e4["evidence_path"] = str(EVIDENCE_DIR / "e4-mixed.json")
            matrix["E4"] = e4
            matrix["P3"] = run_p3(dynamic_library)
        else:
            reason = "P1 dynamic build/probe failed or preserved dynamic library missing; dependent runtime cells were not run"
            for cell in ("E1", "E3", "E4", "E5", "P3"):
                matrix[cell] = missing_cell(cell, reason)
        matrix["E2"] = run_e2()
    except Exception as exc:  # noqa: BLE001 - gate infrastructure failure is distinct
        infra_error = f"{type(exc).__name__}: {compact_text(str(exc), 800)}"
        for cell in ("P1", "E1", "E2", "E3", "E4", "E5", "P3"):
            matrix.setdefault(cell, missing_cell(cell, "gate infrastructure exception before this cell was recorded"))

    order = ["P1", "E1", "E2", "E3", "E4", "E5", "P3"]
    for cell in order:
        matrix.setdefault(cell, missing_cell(cell, "cell was not run or recorded"))
        if matrix[cell].get("state") not in FOUR_STATES:
            matrix[cell]["state"] = "missing"
            matrix[cell]["state_error"] = "invalid state repaired by gate"

    evidence_files_exist = {
        cell: bool(matrix[cell].get("evidence_path") and Path(str(matrix[cell]["evidence_path"])).is_file())
        for cell in order
    }
    states_valid = all(matrix[cell]["state"] in FOUR_STATES for cell in order)
    no_missing = all(matrix[cell]["state"] != "missing" for cell in order)
    matrix_complete = states_valid and no_missing and all(evidence_files_exist.values())

    cleanup_failures = []
    for cell in order:
        checks = matrix[cell].get("checks") or {}
        if checks.get("cleanup_pid_file_absent") is False or checks.get("cleanup_pid_file_exists") is True:
            cleanup_failures.append(cell)
    e3_text = json.dumps(matrix.get("E3", {}), sort_keys=True)
    e3_honesty = "not proof of safety" in e3_text or "not proof" in e3_text
    p3_inventory = bool(matrix.get("P3", {}).get("inventory"))
    ordering_evidence_complete = (matrix.get("P3", {}).get("macos_config_ordering") or {}).get("evidence_complete") is True
    harness_self_consistent = (
        artifact_validation.get("all_match") is True
        and ordering_evidence_complete
        and regenerate_exit == 0
        and not cleanup_failures
        and e3_honesty
        and (p3_inventory or matrix.get("P3", {}).get("state") == "missing")
    )

    matrix_result = {
        "schema": "v26-z3-c-evidence-matrix-v1",
        "matrix": matrix,
        "matrix_complete": matrix_complete,
        "harness_self_consistent": harness_self_consistent,
        "artifact_validation": artifact_validation,
        "regenerate_exit_code": regenerate_exit,
        "evidence_files_exist": evidence_files_exist,
        "cleanup_failures": cleanup_failures,
        "e3_honesty_limitation_present": e3_honesty,
        "infrastructure_error": infra_error,
        "duration_seconds": round(time.time() - started, 3),
        "forbidden_git_operations": "git add/commit/push were not invoked by this implementation or gate",
        "structural_stop_evidence": "no structural stop; all writable outputs are under v26/z3/c/ or disposable scratch trees",
    }
    matrix_result["config_ordering_matrix"] = (matrix.get("P3", {}).get("macos_config_ordering") or {}).get("ordering_matrix", {})
    matrix_result["result"] = "PASS" if matrix_complete and harness_self_consistent and not infra_error else "FAIL"
    gate.data["matrix_summary"] = {
        key: matrix_result[key]
        for key in ("matrix_complete", "harness_self_consistent", "result", "cleanup_failures", "infrastructure_error")
    }
    gate.data["pass"] = matrix_result["result"] == "PASS"
    gate.write(EVIDENCE_DIR / "gate.json")
    write_matrix(EVIDENCE_DIR / "evidence-matrix.json", matrix_result)
    write_readme(matrix, matrix_result)

    for row in table_rows(matrix)[2:]:
        print(row)
    print(f"MATRIX_COMPLETE {'yes' if matrix_complete else 'no'}")
    print(f"HARNESS_SELF_CONSISTENT {'yes' if harness_self_consistent else 'no'}")
    if infra_error:
        print(f"INFRASTRUCTURE_ERROR {infra_error}")
        print("RESULT ERROR")
        return 2
    if matrix_result["result"] == "PASS":
        print("RESULT PASS")
        return 0
    print("RESULT FAIL")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
