#!/usr/bin/env python3
"""v26 W3 Lane C authoritative gate entrypoint (WI1 scaffold).

This runner starts a disposable scratch PostgreSQL cluster, creates the frozen
artifact registry, opens independent target/observer libpq connections, captures
survival-sampler baselines, and writes schema-valid red evidence.  WI1 does not
execute Lane A artifacts or Lane B executor code; absent cross-lane inputs and
unimplemented matrix execution remain explicit missing cells, never green.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

W3_DIR = Path(__file__).resolve().parent
REPO_ROOT = W3_DIR.parents[1]
sys.path.insert(0, str(W3_DIR))
sys.dont_write_bytecode = True

from harness.evidence import EvidenceLog, EvidenceWriteError, EvidenceWriter, sha256_file, utc_now  # noqa: E402
from harness.fault_catalog import discover_fault_catalog  # noqa: E402
from harness.execution_adapter import W3ExecutionAdapter  # noqa: E402
from harness.install_cache import InstallCache  # noqa: E402
from harness.matrix import (  # noqa: E402
    CASE_ORDER,
    CASE_SPECS,
    default_environment,
    make_scaffold_iteration_document,
    summarize_case_documents,
    validate_iteration_document,
)
from harness.pg_scratch import ScratchPostgres  # noqa: E402
from harness.pq_ctypes import CopiedLibpq, LibpqConnection  # noqa: E402
from harness.sampler import SurvivalSampler, unavailable_sample  # noqa: E402
from harness.sql_surface import create_artifact_registry, inspect_required_functions, register_artifact_catalog, verify_artifact_registry  # noqa: E402
from harness.toolchain import load_toolchain, offline_env  # noqa: E402

EXPECTED_LIBPQ_VERSION = 180004
EVIDENCE_ROOT = W3_DIR / "evidence"
PGRX_DIR = W3_DIR / "pgrx"


class GateInfrastructureError(RuntimeError):
    pass


def new_run_id() -> str:
    return time.strftime("w3-%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}x{time.time_ns() % 1_000_000:06d}"


def load_libpq(pg: ScratchPostgres) -> CopiedLibpq:
    if pg.install_dir is None:
        raise GateInfrastructureError("scratch PostgreSQL installation is not initialized")
    path = pg.install_dir / "lib" / "libpq.5.dylib"
    libpq = CopiedLibpq(path)
    if libpq.version() != EXPECTED_LIBPQ_VERSION:
        raise GateInfrastructureError(f"copied libpq version mismatch: expected {EXPECTED_LIBPQ_VERSION}, got {libpq.version()}")
    return libpq


def connect(libpq: CopiedLibpq, pg: ScratchPostgres, name: str) -> LibpqConnection:
    if pg.socket_dir is None or pg.port is None:
        raise GateInfrastructureError("scratch PostgreSQL socket is not initialized")
    return libpq.connect(socket_dir=pg.socket_dir, port=pg.port, application_name=name)


def close_connection(conn: LibpqConnection | None, evidence: EvidenceLog, label: str) -> str | None:
    if conn is None:
        return None
    try:
        conn.close()
        evidence.event(f"w3-{label}-connection-closed")
        return None
    except Exception as exc:  # noqa: BLE001
        error = f"{label} connection close failed: {type(exc).__name__}: {exc}"
        evidence.event("w3-connection-close-error", label=label, error=error)
        return error


def concise_missing_surface(sql_surface: dict[str, Any]) -> str:
    missing = sql_surface.get("missing") or []
    ambiguous = sql_surface.get("ambiguous") or []
    pieces = []
    if missing:
        pieces.append("missing SQL function(s): " + ", ".join(str(x) for x in missing))
    if ambiguous:
        pieces.append("ambiguous SQL function(s): " + ", ".join(str(x) for x in ambiguous))
    if not pieces:
        pieces.append("required SQL surface inspection did not prove availability")
    return "; ".join(pieces)



def build_w7_handoff(*, summary: dict[str, Any], summary_sha256: str, catalog_document: dict[str, Any] | None) -> dict[str, Any]:
    artifacts = catalog_document.get("artifacts", {}) if isinstance(catalog_document, dict) else {}
    echo = artifacts.get("echo-control", {}) if isinstance(artifacts, dict) else {}
    green = summary.get("result") == "pass"
    supported = [
        "zero_import_echo_control_success_control",
        "guest_trap_typed_guest_trap_no_output_fresh_store_instance_and_four_dimensional_survival",
        "protected_test_only_host_pg_error_preserves_source_sqlstate_rolls_back_internal_subtransaction_and_types_host_sql_error",
        "outer_pg_error_raw_sqlstate_reaches_client_after_cleanup_never_typed_and_leaves_zero_authorized_residue",
        "explicit_pg_cancel_during_guest_spin_reaches_client_as_sqlstate_57014_not_typed_no_guest_output_after_cancel_and_survives",
        "statement_timeout_during_guest_spin_reaches_client_as_sqlstate_57014_not_typed_within_controlled_spike_window_and_survives",
        "fuel_exhaustion_types_budget_exhausted_records_measurement_requires_fresh_instance_and_survives",
        "missing_or_nonfinite_fuel_and_invalid_or_nonfinite_deadline_fail_closed_before_guest_entry",
        "guest_memory_table_input_output_and_serialization_caps_fail_closed_at_correct_spike_stage_as_budget_exhausted",
        "compile_and_instantiation_cap_mechanisms_fail_closed_at_correct_stage_without_blocking_backend_but_deterministic_timeout_construction_remains_missing",
        "test_only_host_sql_time_row_and_byte_caps_fail_closed_at_host_sql_stage_as_budget_exhausted",
        "scratch_backend_rss_observation_and_cross_iteration_trend_report_present_without_production_threshold",
    ] if green else []
    warmup_input = b"w3-warmup"
    return {
        "schema_version": "w3-to-w7-v1",
        "run_id": summary.get("run_id"),
        "summary_sha256": summary_sha256,
        "gate_result": "pass_green_spike_only" if green else "fail_red_stop_not_green",
        "usable_zero_import_success_control": {
            "artifact_digest": echo.get("artifact_digest"),
            "abi_version": "w3-pgagent-fiber-step-v1",
            "input_hash_or_spike_preimage_ref": "sha256:" + hashlib.sha256(warmup_input).hexdigest() + "; spike preimage ascii:w3-warmup",
        },
        "supported_spike_invariants": supported,
        "forbidden_dependencies": [
            "hard_wall_clock_guarantee",
            "production_epoch_enablement",
            "production_host_import_or_capability_or_resource_transfer",
            "production_memory_rss_threshold",
            "native_heap_real_exhaustion",
            "nested_reentry_or_threaded_fibers",
            "fatal_crash_recovery",
            "multi_backend_or_platform_soak_matrix",
            "deterministic_cancel_fuel_epoch_overlap_construction",
            "timeout_interrupt_source_machine_distinction",
            "production_sqlstate_typed_error_metadata_mapping",
        ],
        "preauthorized_missing": list(summary.get("preauthorized_missing", [])),
        "fresh_instance_required_after": ["guest_trap", "budget_exhausted", "outer_abort"],
        "cancel_contract": {
            "sqlstate": "57014",
            "never_swallowable_as_typed_outcome": True,
            "priority_over_budget_classification": True,
            "w3_evidence_status": "spike_green_for_explicit_cancel_and_statement_timeout; deterministic_overlap_remains_preauthorized_missing",
        },
        "wall_clock_contract": {
            "strength": "coarse_nondeterministic_best_effort_epoch_interruption",
            "hard_wall_clock_guarantee": False,
            "fuel_mandatory": True,
            "production_epoch_enablement_approved": False,
            "w3_evidence_status": "spike_green_for_invalid_deadline_fail_closed_and_coarse_epoch_placeholder_only",
        },
        "authorization_boundary": "spike_only_not_production",
        "handoff_generation": "generated_by_authoritative_gate_run_checks",
    }


def write_w7_handoff(handoff: dict[str, Any]) -> Path:
    handoff_dir = W3_DIR / "handoff"
    handoff_dir.mkdir(parents=True, exist_ok=True)
    path = handoff_dir / "w3-to-w7.json"
    tmp = handoff_dir / ".w3-to-w7.json.tmp"
    tmp.write_text(json.dumps(handoff, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path

def main() -> int:
    run_id = new_run_id()
    run_dir = EVIDENCE_ROOT / run_id
    try:
        run_dir.mkdir(parents=True, exist_ok=False, mode=0o700)
    except FileExistsError:
        print(f"evidence run directory already exists: {run_dir}")
        print("RESULT FAIL")
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"cannot create evidence run directory {run_dir}: {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        return 2

    evidence = EvidenceLog("v26-w3-gate", repo_root=REPO_ROOT, metadata={"run_id": run_id, "integration_state": "minimal-w3-01-vertical-slice"})
    environment = default_environment()
    environment["python"] = sys.version.split()[0]
    environment["offline_env"] = {
        key: offline_env().get(key)
        for key in ("UV_OFFLINE", "UV_PYTHON_DOWNLOADS", "CARGO_NET_OFFLINE", "RUSTUP_AUTO_INSTALL")
    }

    target: LibpqConnection | None = None
    observer: LibpqConnection | None = None
    pg: ScratchPostgres | None = None
    sampler: SurvivalSampler | None = None
    scratch_facts: dict[str, Any] = {"started": False}
    registry_facts: dict[str, Any] = {}
    registry_registration_facts: dict[str, Any] = {"status": "not_attempted", "reason": "Lane A catalog unavailable or invalid"}
    sql_surface_facts: dict[str, Any] = {"status": "not_inspected", "missing": sorted(["w3_execute_step", "w3_debug_take_events", "w3_debug_internal_state"])}
    target_observer_facts: dict[str, Any] = {}
    install_facts: dict[str, Any] = {"status": "not_attempted"}
    adapter: W3ExecutionAdapter | None = None
    adapter_facts: dict[str, Any] = {"status": "not_available"}
    matrix_documents_w3_01: list[dict[str, Any]] = []
    matrix_documents_w3_04b: list[dict[str, Any]] = []
    matrix_documents_w3_02b: list[dict[str, Any]] = []
    matrix_documents_w3_02a: list[dict[str, Any]] = []
    matrix_documents_w3_03a: list[dict[str, Any]] = []
    matrix_documents_w3_03b: list[dict[str, Any]] = []
    matrix_documents_budget: dict[str, list[dict[str, Any]]] = {case_id: [] for case_id in ("W3-04A", "W3-04C", "W3-04D", "W3-04E", "W3-04F", "W3-04G")}
    matrix_documents_w3_03c: list[dict[str, Any]] = []
    matrix_documents_w3_05: list[dict[str, Any]] = []
    catalog_document: dict[str, Any] | None = None
    infra_errors: list[str] = []
    close_errors: list[str] = []

    catalog_discovery = discover_fault_catalog(W3_DIR)
    catalog_facts = catalog_discovery.as_dict()
    evidence.event("w3-lane-a-catalog-discovery", **catalog_facts)

    warm_sample = unavailable_sample("S_WARM", "scratch PostgreSQL or target/observer connections unavailable")
    final_sample = unavailable_sample("S_FINAL", "scratch PostgreSQL or target/observer connections unavailable")

    try:
        toolchain = load_toolchain(REPO_ROOT)
        evidence.event(
            "w3-toolchain-loaded",
            lock_path=str(toolchain.lock_path),
            pg_bin_dir=str(toolchain.pg_bin_dir),
            pg_version=toolchain.pg_version,
        )
        pg = ScratchPostgres(
            toolchain=toolchain,
            evidence=evidence,
            prefix="v26-w3-pg-",
            extra_conf={"log_min_messages": "warning"},
        )
        pg.start()
        scratch_facts = {
            "started": True,
            "postmaster_pid": pg.postmaster_pid(),
            "socket_dir": str(pg.socket_dir),
            "port": pg.port,
            "copy_mode": pg.copy_mode,
            "layout_facts": pg.layout_facts,
        }
        evidence.event("w3-scratch-postgres-ready", **scratch_facts)

        try:
            install_cache = InstallCache(REPO_ROOT, EVIDENCE_ROOT / "build-cache", PGRX_DIR)
            install_facts = install_cache.install_into(evidence, pg)
            install_facts["status"] = "installed"
            evidence.event("w3-pgrx-extension-files-installed", **install_facts)
        except Exception as exc:  # noqa: BLE001 - continue into honest red evidence collection
            error = f"pgrx install-cache build/install failed: {type(exc).__name__}: {exc}"
            install_facts = {"status": "error", "error": error}
            infra_errors.append(error)
            evidence.event("w3-pgrx-install-error", error=error)

        libpq = load_libpq(pg)
        target = connect(libpq, pg, "w3-target")
        observer = connect(libpq, pg, "w3-observer")
        target_pid_text = target.scalar("SELECT pg_backend_pid()::text")
        observer_pid_text = observer.scalar("SELECT pg_backend_pid()::text")
        target_observer_facts = {
            "target_backend_pid": int(target_pid_text),
            "observer_backend_pid": int(observer_pid_text),
            "distinct_backend_connections": target_pid_text != observer_pid_text,
            "target_application_name": target.application_name,
            "observer_application_name": observer.application_name,
            "libpq_version": libpq.version(),
        }
        if not target_observer_facts["distinct_backend_connections"]:
            raise GateInfrastructureError("target and observer unexpectedly share one backend connection")
        evidence.event("w3-target-observer-connected", **target_observer_facts)

        environment["postgres_version"] = target.scalar("SELECT version()")
        create_artifact_registry(target)
        registry_facts = verify_artifact_registry(target)
        evidence.event("w3-artifact-registry-verified", **registry_facts)
        if not registry_facts.get("ddl_match"):
            raise GateInfrastructureError("artifact registry does not match the frozen interface shape")

        if install_facts.get("status") == "installed":
            create_extension = target.execute("CREATE EXTENSION w3_pgrx")
            evidence.event(
                "w3-create-extension",
                ok=create_extension.ok,
                sqlstate=create_extension.sqlstate,
                error_preview=create_extension.error_message.strip()[:400],
            )
            if not create_extension.ok:
                error = f"CREATE EXTENSION w3_pgrx failed: sqlstate={create_extension.sqlstate!r}, error={create_extension.error_message.strip()[:400]!r}"
                infra_errors.append(error)

        if catalog_discovery.status == "available" and catalog_discovery.path is not None:
            try:
                catalog_document = json.loads(Path(catalog_discovery.path).read_text(encoding="utf-8"))
                registry_registration_facts = register_artifact_catalog(target, catalog_document, repo_root=REPO_ROOT)
                evidence.event("w3-artifact-registry-registered", **registry_registration_facts)
            except Exception as exc:  # noqa: BLE001 - record honest infrastructure failure and continue red evidence collection
                error = f"artifact registry registration failed: {type(exc).__name__}: {exc}"
                registry_registration_facts = {"status": "error", "error": error, "registered_count": 0}
                infra_errors.append(error)
                evidence.event("w3-artifact-registry-registration-error", error=error)

        sql_surface_facts = inspect_required_functions(observer)
        evidence.event("w3-sql-surface-discovery", **sql_surface_facts)

        sampler = SurvivalSampler(target=target, observer=observer)
        if sql_surface_facts.get("status") == "available" and isinstance(catalog_document, dict):
            adapter = W3ExecutionAdapter(
                target=target,
                observer=observer,
                sampler=sampler,
                catalog=catalog_document,
                sql_surface_facts=sql_surface_facts,
                environment=environment,
                warm_sample=unavailable_sample("S_WARM", "warmup not captured yet"),
            )
            warmup_runs = [adapter.warmup() for _ in range(3)]
            warmup_facts = dict(warmup_runs[-1])
            warmup_facts["warmup_count"] = len(warmup_runs)
            warmup_facts["all_warmups_passed"] = all(row.get("status") == "pass" for row in warmup_runs)
            warmup_facts["status"] = "pass" if warmup_facts["all_warmups_passed"] else warmup_facts.get("status")
            adapter_facts = {"status": "available", "implemented_cases": ["W3-01", "W3-02A", "W3-02B", "W3-03A", "W3-03B", "W3-04A", "W3-04B", "W3-04C", "W3-04D", "W3-04E", "W3-04F", "W3-04G"], "warmup": warmup_facts}
            evidence.event("w3-success-control-warmup", **warmup_facts)
            warm_sample = sampler.capture("S_WARM")
            adapter.warm_sample = warm_sample
        else:
            adapter_facts = {"status": "unavailable", "reason": concise_missing_surface(sql_surface_facts)}
            warm_sample = sampler.capture("S_WARM")
        evidence.event("w3-warm-sample-captured", sample_point="S_WARM")

        if adapter is not None and adapter.warmup_facts.get("status") == "pass":
            for attempt_index in range(1, CASE_SPECS["W3-01"].required_valid_iterations + 1):
                document = adapter.execute_iteration(case=CASE_SPECS["W3-01"], construct=None, iteration=attempt_index - 1, attempt_index=attempt_index)
                document["run_id"] = run_id
                matrix_documents_w3_01.append(document)
                if not document.get("injection", {}).get("hit_confirmed"):
                    break
            for attempt_index in range(1, CASE_SPECS["W3-04B"].required_valid_iterations + 1):
                document = adapter.execute_iteration(case=CASE_SPECS["W3-04B"], construct=None, iteration=attempt_index - 1, attempt_index=100 + attempt_index)
                document["run_id"] = run_id
                matrix_documents_w3_04b.append(document)
                if not document.get("injection", {}).get("hit_confirmed"):
                    break
            for attempt_index in range(1, CASE_SPECS["W3-02A"].required_valid_iterations + 1):
                document = adapter.execute_iteration(case=CASE_SPECS["W3-02A"], construct=None, iteration=attempt_index - 1, attempt_index=300 + attempt_index)
                document["run_id"] = run_id
                matrix_documents_w3_02a.append(document)
                if not document.get("injection", {}).get("hit_confirmed"):
                    break
            for attempt_index in range(1, CASE_SPECS["W3-02B"].required_valid_iterations + 1):
                document = adapter.execute_iteration(case=CASE_SPECS["W3-02B"], construct=None, iteration=attempt_index - 1, attempt_index=200 + attempt_index)
                document["run_id"] = run_id
                matrix_documents_w3_02b.append(document)
                if not document.get("injection", {}).get("hit_confirmed"):
                    break
            for interrupt_case_id, interrupt_docs, attempt_base in (
                ("W3-03A", matrix_documents_w3_03a, 400),
                ("W3-03B", matrix_documents_w3_03b, 500),
            ):
                spec = CASE_SPECS[interrupt_case_id]
                valid_count = 0
                invalid_count = 0
                local_attempt = 0
                while valid_count < spec.required_valid_iterations and invalid_count <= spec.max_invalid_timing_attempts and local_attempt < spec.required_valid_iterations + spec.max_invalid_timing_attempts:
                    local_attempt += 1
                    document = adapter.execute_iteration(case=spec, construct=None, iteration=valid_count, attempt_index=attempt_base + local_attempt)
                    document["run_id"] = run_id
                    interrupt_docs.append(document)
                    if document.get("injection", {}).get("hit_confirmed"):
                        valid_count += 1
                    elif document.get("attempt_kind") == "invalid_timing":
                        invalid_count += 1
                    else:
                        break
            for budget_case_id in ("W3-04A", "W3-04C", "W3-04D", "W3-04E", "W3-04F", "W3-04G"):
                spec = CASE_SPECS[budget_case_id]
                docs = matrix_documents_budget[budget_case_id]
                for construct_index, construct in enumerate(spec.constructs or (None,)):
                    for valid_iteration in range(spec.required_valid_iterations):
                        attempt_index = 600 + 100 * list(matrix_documents_budget).index(budget_case_id) + 20 * construct_index + valid_iteration + 1
                        document = adapter.execute_iteration(case=spec, construct=construct, iteration=valid_iteration, attempt_index=attempt_index)
                        document["run_id"] = run_id
                        docs.append(document)
            if matrix_documents_w3_03a:
                overlap_document = adapter.overlap_observation_document(case=CASE_SPECS["W3-03C"], source_document=matrix_documents_w3_03a[0])
                overlap_document["run_id"] = run_id
                matrix_documents_w3_03c.append(overlap_document)
            all_iteration_documents = matrix_documents_w3_01 + matrix_documents_w3_02a + matrix_documents_w3_02b + matrix_documents_w3_03a + matrix_documents_w3_03b + matrix_documents_w3_04b + [doc for docs in matrix_documents_budget.values() for doc in docs]
            memory_document = adapter.memory_observation_document(case=CASE_SPECS["W3-05"], source_documents=all_iteration_documents)
            memory_document["run_id"] = run_id
            matrix_documents_w3_05.append(memory_document)
            evidence.event(
                "w3-deterministic-matrix-executed",
                w3_01_attempts=len(matrix_documents_w3_01),
                w3_02a_attempts=len(matrix_documents_w3_02a),
                w3_02b_attempts=len(matrix_documents_w3_02b),
                w3_03a_attempts=len(matrix_documents_w3_03a),
                w3_03b_attempts=len(matrix_documents_w3_03b),
                w3_04b_attempts=len(matrix_documents_w3_04b),
                w3_budget_attempts={case_id: len(docs) for case_id, docs in matrix_documents_budget.items()},
                w3_03c_attempts=len(matrix_documents_w3_03c),
                w3_05_attempts=len(matrix_documents_w3_05),
            )
        elif adapter is not None:
            evidence.event("w3-warmup-failed-matrix-skipped", warmup=adapter.warmup_facts)
    except Exception as exc:  # noqa: BLE001
        error = f"infrastructure error: {type(exc).__name__}: {exc}"
        infra_errors.append(error)
        evidence.event("w3-infrastructure-error", error=error)
    finally:
        if sampler is not None:
            try:
                final_sample = sampler.capture("S_FINAL")
                if adapter is not None:
                    adapter.final_sample.clear()
                    adapter.final_sample.update(final_sample)
                evidence.event("w3-final-sample-captured", sample_point="S_FINAL")
            except Exception as exc:  # noqa: BLE001
                error = f"final sampler error: {type(exc).__name__}: {exc}"
                infra_errors.append(error)
                final_sample = unavailable_sample("S_FINAL", error)
                evidence.event("w3-final-sample-error", error=error)
        for label, conn in (("target", target), ("observer", observer)):
            error = close_connection(conn, evidence, label)
            if error:
                close_errors.append(error)
        if pg is not None:
            try:
                pg.close()
                evidence.event("w3-scratch-postgres-closed")
            except Exception as exc:  # noqa: BLE001
                error = f"scratch PostgreSQL close failed: {type(exc).__name__}: {exc}"
                close_errors.append(error)
                evidence.event("w3-scratch-postgres-close-error", error=error)

    prerequisite_reasons: list[str] = []
    prerequisite_reasons.extend(infra_errors)
    if catalog_facts.get("status") != "available":
        prerequisite_reasons.append(str(catalog_facts.get("missing_reason") or "Lane A fault catalog is unavailable or invalid"))
    if sql_surface_facts.get("status") != "available":
        prerequisite_reasons.append(concise_missing_surface(sql_surface_facts))
    if adapter is None:
        prerequisite_reasons.append("fault-matrix execution adapter unavailable because Lane B SQL surface/catalog prerequisites are incomplete")
    else:
        prerequisite_reasons.append("minimal integration vertical slice implements W3-01/W3-02A/W3-02B/W3-03A/W3-03B/W3-04A/W3-04B/W3-04C/W3-04D/W3-04E/W3-04F/W3-04G plus W3-03C/W3-05 observation rows")

    # The plan's S_WARM/S_FINAL names are fixed, but WI1 has not run the
    # success-control warmup or any fault iterations.  Keep the real observed
    # scratch baseline while explicitly preventing it from being read as a
    # post-warmup/post-matrix sample.
    matrix_executed = bool(matrix_documents_w3_01 or matrix_documents_w3_02a or matrix_documents_w3_02b or matrix_documents_w3_03a or matrix_documents_w3_03b or matrix_documents_w3_04b or matrix_documents_w3_03c or matrix_documents_w3_05 or any(matrix_documents_budget.values()))
    warm_sample["wi1_scaffold_only"] = not matrix_executed
    warm_sample["warmup_executed"] = bool(adapter is not None and adapter.warmup_facts.get("status") == "pass")
    warm_sample["interpretation"] = "post-success-control warmup sample" if warm_sample["warmup_executed"] else "scratch baseline only; no success-control warmup executed"
    final_sample["wi1_scaffold_only"] = not matrix_executed
    final_sample["fault_iterations_executed"] = matrix_executed
    final_sample["fault_iteration_count_w3_01"] = len(matrix_documents_w3_01)
    final_sample["fault_iteration_count_w3_04b"] = len(matrix_documents_w3_04b)
    final_sample["fault_iteration_count_w3_02b"] = len(matrix_documents_w3_02b)
    final_sample["fault_iteration_count_w3_02a"] = len(matrix_documents_w3_02a)
    final_sample["fault_iteration_count_w3_03a"] = len(matrix_documents_w3_03a)
    final_sample["fault_iteration_count_w3_03b"] = len(matrix_documents_w3_03b)
    final_sample["fault_iteration_counts_budget"] = {case_id: len(docs) for case_id, docs in matrix_documents_budget.items()}
    final_sample["fault_iteration_count_w3_03c"] = len(matrix_documents_w3_03c)
    final_sample["fault_iteration_count_w3_05"] = len(matrix_documents_w3_05)
    final_sample["interpretation"] = "post-matrix final sample" if matrix_executed else "scratch final baseline only; no fault iterations executed"

    samples = {"S_WARM": warm_sample, "S_FINAL": final_sample}
    documents_by_case: dict[str, list[dict[str, Any]]] = {}
    for case_id in CASE_ORDER:
        spec = CASE_SPECS[case_id]
        if case_id == "W3-01" and matrix_documents_w3_01:
            documents_by_case[case_id] = matrix_documents_w3_01
            continue
        if case_id == "W3-04B" and matrix_documents_w3_04b:
            documents_by_case[case_id] = matrix_documents_w3_04b
            continue
        if case_id == "W3-02B" and matrix_documents_w3_02b:
            documents_by_case[case_id] = matrix_documents_w3_02b
            continue
        if case_id == "W3-02A" and matrix_documents_w3_02a:
            documents_by_case[case_id] = matrix_documents_w3_02a
            continue
        if case_id == "W3-03A" and matrix_documents_w3_03a:
            documents_by_case[case_id] = matrix_documents_w3_03a
            continue
        if case_id == "W3-03B" and matrix_documents_w3_03b:
            documents_by_case[case_id] = matrix_documents_w3_03b
            continue
        if case_id in matrix_documents_budget and matrix_documents_budget[case_id]:
            documents_by_case[case_id] = matrix_documents_budget[case_id]
            continue
        if case_id == "W3-03C" and matrix_documents_w3_03c:
            documents_by_case[case_id] = matrix_documents_w3_03c
            continue
        if case_id == "W3-05" and matrix_documents_w3_05:
            documents_by_case[case_id] = matrix_documents_w3_05
            continue
        document = make_scaffold_iteration_document(
            run_id=run_id,
            spec=spec,
            iteration=0,
            prerequisite_reasons=prerequisite_reasons,
            samples=samples,
            environment=environment,
            construct=None,
        )
        documents_by_case[case_id] = [document]

    connections = [conn for conn in (target, observer) if conn is not None]
    writer = EvidenceWriter(run_dir, connections=connections, iteration_validator=validate_iteration_document)
    evidence_sha256: dict[str, str] = {}
    evidence_write_errors: list[str] = []
    for case_id in CASE_ORDER:
        for document_index, document in enumerate(documents_by_case[case_id]):
            label = "000000" if len(documents_by_case[case_id]) == 1 else f"{document_index + 1:06d}"
            try:
                path = writer.write_iteration(case_id, label, document)
                evidence_sha256[str(path.relative_to(run_dir))] = sha256_file(path)
            except (EvidenceWriteError, OSError) as exc:
                evidence_write_errors.append(f"{case_id}/{label}: {type(exc).__name__}: {exc}")

    scratch_summary = dict(scratch_facts)
    # Scratch paths are temporary and are removed during close; keep facts but
    # do not imply they remain inspectable after the run.
    scratch_summary["temporary_paths_removed_after_close"] = True

    summary_extra = {
        "wi1_scaffold_only": not matrix_executed,
        "lane_inputs": {
            "fault_catalog": catalog_facts,
            "sql_surface": sql_surface_facts,
            "execution_adapter": adapter_facts,
        },
        "artifact_registry": {**registry_facts, "registration": registry_registration_facts},
        "pgrx_install": install_facts,
        "target_observer": target_observer_facts,
        "scratch_postgres": scratch_summary,
        "infrastructure_errors": infra_errors,
        "close_errors": close_errors,
        "evidence_write_errors": evidence_write_errors,
        "sample_capture": {
            "S_WARM_status": warm_sample.get("status", "observed"),
            "S_FINAL_status": final_sample.get("status", "observed"),
        },
    }
    summary = summarize_case_documents(
        run_id=run_id,
        documents_by_case=documents_by_case,
        evidence_sha256=evidence_sha256,
        environment=environment,
        extra=summary_extra,
    )
    if evidence_write_errors and not any("evidence write error" in reason for reason in summary["result_reasons"]):
        summary["result"] = "fail"
        summary["result_reasons"].insert(0, f"{len(evidence_write_errors)} evidence write error(s)")

    summary_written = False
    harness_log_written = False
    handoff_written = False
    try:
        summary_path = writer.write_summary(summary)
        summary_written = True
        handoff = build_w7_handoff(summary=summary, summary_sha256=sha256_file(summary_path), catalog_document=catalog_document)
        handoff_path = write_w7_handoff(handoff)
        handoff_written = True
        evidence.event("w3-handoff-written", path=str(handoff_path), gate_result=handoff.get("gate_result"), supported_invariant_count=len(handoff.get("supported_spike_invariants", [])))
    except (EvidenceWriteError, OSError) as exc:
        evidence_write_errors.append(f"summary/handoff: {type(exc).__name__}: {exc}")
        evidence.event("w3-summary-write-error", error=f"{type(exc).__name__}: {exc}")
    try:
        writer.write_harness_log(evidence)
        harness_log_written = True
    except (EvidenceWriteError, OSError) as exc:
        evidence_write_errors.append(f"harness-log: {type(exc).__name__}: {exc}")

    result_pass = summary.get("result") == "pass" and summary_written and handoff_written and harness_log_written and not evidence_write_errors
    print(f"run_id: {run_id}")
    print(f"evidence_dir: {run_dir}")
    print("cell_counts: " + json.dumps(summary.get("cell_counts", {}), sort_keys=True))
    print(f"unexpected_missing_cells: {len(summary.get('unexpected_missing', []))}")
    print(f"preauthorized_missing: {json.dumps(summary.get('preauthorized_missing', []), sort_keys=True)}")
    print(f"handoff_written: {handoff_written}")
    print(f"evidence_write_errors: {len(evidence_write_errors)}")
    if summary.get("result_reasons"):
        print("first_result_reason: " + str(summary["result_reasons"][0])[:500])
    print("RESULT PASS" if result_pass else "RESULT FAIL")
    return 0 if result_pass else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - the authoritative gate must always end stdout with an honest result line
        print(f"unexpected gate error: {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        raise SystemExit(1)
