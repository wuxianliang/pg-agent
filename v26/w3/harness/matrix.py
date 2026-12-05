"""W3 case matrix, cell vocabulary, and valid-iteration accounting.

This module is the Lane-C plug-in point for later execution lanes.  It does not
execute faults itself; it defines the frozen case/cell accounting shape and the
strict four-state vocabulary (`pass`, `fail`, `not-applicable`, `missing`).
Missing prerequisite inputs are never coerced into pass.
"""
from __future__ import annotations

from dataclasses import dataclass
import platform
from typing import Any, Iterable, Mapping

from .evidence import AUTHORIZATION_BOUNDARY, EVIDENCE_SCHEMA, SUMMARY_SCHEMA, sha256_json, utc_now

CELL_STATES = frozenset({"pass", "fail", "not-applicable", "missing"})
ATTEMPT_KINDS = frozenset({"valid", "invalid_timing", "repair_rerun"})
ABI_VERSION = "w3-pgagent-fiber-step-v1"

TYPED_ERROR_CODES = (
    "budget_exhausted",
    "guest_trap",
    "business_error",
    "host_sql_error",
    "load_rejected",
    "authorization_denied",
    "capacity_denied",
)

BUDGET_CONTEXT_FIELDS = (
    "wall_clock_deadline",
    "fuel_limit",
    "guest_memory_limit",
    "table_limit",
    "host_sql_time_limit",
    "host_sql_row_limit",
    "host_sql_bytes_limit",
    "input_bytes_limit",
    "output_bytes_limit",
    "compile_time_limit",
    "instantiation_time_limit",
    "serialization_bytes_limit",
    "max_nesting_depth",
)

REQUIRED_EVENT_NAMES = (
    "admission_begin",
    "admission_end",
    "budget_validated",
    "artifact_validated",
    "compile_begin",
    "compile_end",
    "instantiate_begin",
    "instantiate_end",
    "fuel_armed",
    "epoch_deadline_armed",
    "guest_entered",
    "fault_armed",
    "fault_hit",
    "host_boundary_enter",
    "pg_try_enter",
    "subxact_begin",
    "sqlstate_captured",
    "pg_catch_enter",
    "subxact_rollback_begin",
    "subxact_rollback_end",
    "stable_error_copy_end",
    "trap_observed",
    "cancel_pending_observed",
    "classification",
    "instance_drop_begin",
    "store_drop_begin",
    "instance_drop_end",
    "store_drop_end",
)

PREAUTHORIZED_MISSING: dict[str, dict[str, str]] = {
    "W3-MISS-01": {"status": "missing", "item": "ordinary PG ERROR production actual entry"},
    "W3-MISS-02": {"status": "missing", "item": "PG memory context/RSS production thresholds and tolerated ranges"},
    "W3-MISS-03": {"status": "pending_measurement", "item": "safe backend-visible pending-cancel observation mechanism"},
    "W3-MISS-04": {"status": "pending_measurement", "item": "machine-distinguishable statement-timeout versus explicit-cancel interrupt source"},
    "W3-MISS-05": {"status": "missing", "item": "machine encoding/entrypoint for hard-wall-clock requests"},
    "W3-MISS-06": {"status": "pending_measurement", "item": "deterministic compile/instantiation timeout constructions"},
    "W3-MISS-07": {"status": "missing", "item": "production applicability and entrypoint for host SQL time/rows/bytes caps"},
    "W3-MISS-08": {"status": "missing", "item": "production epoch ticker enablement and corroboration matrix"},
    "W3-MISS-09": {"status": "closed_not_constructed", "item": "nested/reentry and in-backend threaded worker fibers"},
    "W3-MISS-10": {"status": "out_of_scope", "item": "FATAL/crash/postmaster restart/termination matrix"},
    "W3-MISS-11": {"status": "missing", "item": "native heap/OOM killer/real memory exhaustion"},
    "W3-MISS-12": {"status": "missing", "item": "production SQLSTATE/typed-error metadata exact mapping"},
    "W3-MISS-13": {"status": "missing", "item": "production host import/capability/resource transfer/handle lifecycle"},
    "W3-MISS-14": {"status": "missing", "item": "multi-backend epoch+fuel, signal/mask hardening, ticker pathology, soak/load, platform matrix"},
    "W3-MISS-15": {"status": "pending_measurement", "item": "cancel behavior in blocked host import/host call paths"},
}


@dataclass(frozen=True)
class CaseSpec:
    case_id: str
    vector: str
    injection_kind: str
    required_valid_iterations: int
    required_cells: tuple[str, ...]
    preauthorized_missing_cells: tuple[tuple[str, str], ...] = ()
    constructs: tuple[str, ...] = ()
    max_invalid_timing_attempts: int = 5
    max_recorded_attempts: int | None = None
    authority: str = "docs/plans/v26-w3-firewall-budget-plan-repoprompt-2026-12-05.md §10"

    @property
    def preauthorized_missing_map(self) -> dict[str, str]:
        return dict(self.preauthorized_missing_cells)


COMMON_EXECUTION_CELLS = (
    "executor_surface_available",
    "artifact_registry_binding",
    "fault_spec_closed",
    "injection_hit_confirmed",
)

FOUR_DIMENSIONAL_SURVIVAL_CELLS = (
    "survival_process",
    "survival_connection",
    "survival_residue",
    "survival_next_request",
)


def _cells(*groups: Iterable[str]) -> tuple[str, ...]:
    seen: list[str] = []
    for group in groups:
        for cell_id in group:
            if cell_id not in seen:
                seen.append(cell_id)
    return tuple(seen)


CASE_SPECS: dict[str, CaseSpec] = {
    "W3-01": CaseSpec(
        case_id="W3-01",
        vector="trap",
        injection_kind="guest_trap",
        required_valid_iterations=30,
        required_cells=_cells(
            COMMON_EXECUTION_CELLS,
            (
                "classification_guest_trap_typed",
                "no_output_bytes_after_trap",
                "fresh_instance_after_failure",
                "no_unauthorized_effects",
            ),
            FOUR_DIMENSIONAL_SURVIVAL_CELLS,
        ),
    ),
    "W3-02A": CaseSpec(
        case_id="W3-02A",
        vector="protected_pg_error",
        injection_kind="protected_pg_error",
        required_valid_iterations=30,
        required_cells=_cells(
            COMMON_EXECUTION_CELLS,
            (
                "classification_host_sql_error_typed",
                "source_sqlstate_preserved",
                "protected_subtransaction_rolled_back",
            ),
            FOUR_DIMENSIONAL_SURVIVAL_CELLS,
        ),
        preauthorized_missing_cells=(("production_actual_entry", "W3-MISS-01"),),
    ),
    "W3-02B": CaseSpec(
        case_id="W3-02B",
        vector="outer_pg_error",
        injection_kind="outer_pg_error",
        required_valid_iterations=30,
        required_cells=_cells(
            COMMON_EXECUTION_CELLS,
            (
                "raw_outer_sqlstate_observed",
                "not_typed_outcome",
                "outer_rethrow_or_transaction_failed",
                "zero_authorized_fact_residue",
            ),
            FOUR_DIMENSIONAL_SURVIVAL_CELLS,
        ),
    ),
    "W3-03A": CaseSpec(
        case_id="W3-03A",
        vector="cancel",
        injection_kind="cancel_barrier",
        required_valid_iterations=30,
        required_cells=_cells(
            COMMON_EXECUTION_CELLS,
            (
                "budget_not_exhausted_before_cancel",
                "cancel_checkpoint_before_trap",
                "classification_sqlstate_57014",
                "not_typed_outcome",
                "no_guest_output_after_cancel",
            ),
            FOUR_DIMENSIONAL_SURVIVAL_CELLS,
        ),
        preauthorized_missing_cells=(("injection_hit_confirmed", "W3-MISS-03"),),
    ),
    "W3-03B": CaseSpec(
        case_id="W3-03B",
        vector="statement_timeout",
        injection_kind="statement_timeout",
        required_valid_iterations=30,
        required_cells=_cells(
            COMMON_EXECUTION_CELLS,
            (
                "timeout_window_controlled",
                "budget_not_exhausted_before_cancel",
                "cancel_checkpoint_before_trap",
                "classification_sqlstate_57014",
                "not_typed_outcome",
            ),
            FOUR_DIMENSIONAL_SURVIVAL_CELLS,
        ),
        preauthorized_missing_cells=(("timeout_interrupt_source_machine_distinction", "W3-MISS-04"),),
    ),
    "W3-03C": CaseSpec(
        case_id="W3-03C",
        vector="cancel",
        injection_kind="classification_barrier",
        required_valid_iterations=0,
        max_recorded_attempts=10,
        required_cells=(
            "executor_surface_available",
            "artifact_registry_binding",
            "fault_spec_closed",
            "overlap_constructed",
            "cancel_priority_over_budget",
            "no_budget_misclassification",
        ),
        preauthorized_missing_cells=(("overlap_constructed", "W3-MISS-03"), ("cancel_priority_over_budget", "W3-MISS-03"), ("no_budget_misclassification", "W3-MISS-03")),
    ),
    "W3-04A": CaseSpec(
        case_id="W3-04A",
        vector="fuel_exhaustion",
        injection_kind="budget_validation",
        required_valid_iterations=3,
        constructs=("missing_fuel", "nonfinite_fuel"),
        required_cells=(
            "executor_surface_available",
            "budget_context_validation",
            "admission_fail_closed",
            "no_guest_entry",
        ),
    ),
    "W3-04B": CaseSpec(
        case_id="W3-04B",
        vector="fuel_exhaustion",
        injection_kind="fuel_exhaustion",
        required_valid_iterations=3,
        required_cells=_cells(
            COMMON_EXECUTION_CELLS,
            (
                "classification_budget_exhausted_typed",
                "fuel_measurement_recorded",
                "fresh_instance_after_failure",
            ),
            FOUR_DIMENSIONAL_SURVIVAL_CELLS,
        ),
    ),
    "W3-04C": CaseSpec(
        case_id="W3-04C",
        vector="budget_cap",
        injection_kind="budget_cap",
        required_valid_iterations=3,
        constructs=("invalid_finite_deadline", "nonfinite_deadline", "hard_wall_clock_request"),
        required_cells=(
            "executor_surface_available",
            "deadline_floor_tick_accounting",
            "invalid_deadline_fail_closed",
            "hard_wall_clock_request_rejected",
            "no_guest_entry_for_invalid_deadline",
        ),
        preauthorized_missing_cells=(
            ("injection_hit_confirmed", "W3-MISS-05"),
            ("deadline_floor_tick_accounting", "W3-MISS-05"),
            ("hard_wall_clock_request_rejected", "W3-MISS-05"),
            ("production_epoch_enablement", "W3-MISS-08"),
        ),
    ),
    "W3-04D": CaseSpec(
        case_id="W3-04D",
        vector="budget_cap",
        injection_kind="budget_cap",
        required_valid_iterations=3,
        constructs=("guest_memory_limit", "table_limit", "input_bytes_limit", "output_bytes_limit", "serialization_bytes_limit"),
        required_cells=(
            "executor_surface_available",
            "artifact_registry_binding",
            "correct_first_failing_stage",
            "classification_budget_exhausted_typed",
            "no_guest_entry_when_required",
            "no_unauthorized_effects",
        ),
    ),
    "W3-04E": CaseSpec(
        case_id="W3-04E",
        vector="budget_cap",
        injection_kind="budget_cap",
        required_valid_iterations=3,
        constructs=("compile_time_limit", "instantiation_time_limit"),
        required_cells=(
            "executor_surface_available",
            "artifact_registry_binding",
            "correct_first_failing_stage",
            "backend_not_blocked",
            "classification_budget_exhausted_typed",
        ),
        preauthorized_missing_cells=(("injection_hit_confirmed", "W3-MISS-06"), ("deterministic_timeout_construction", "W3-MISS-06")),
    ),
    "W3-04F": CaseSpec(
        case_id="W3-04F",
        vector="budget_cap",
        injection_kind="budget_cap",
        required_valid_iterations=3,
        constructs=("host_sql_time_limit", "host_sql_row_limit", "host_sql_bytes_limit"),
        required_cells=(
            "executor_surface_available",
            "artifact_registry_binding",
            "test_only_host_boundary",
            "correct_first_failing_stage",
            "classification_budget_exhausted_typed",
        ),
        preauthorized_missing_cells=(("production_host_sql_applicability", "W3-MISS-07"),),
    ),
    "W3-04G": CaseSpec(
        case_id="W3-04G",
        vector="budget_cap",
        injection_kind="budget_cap",
        required_valid_iterations=3,
        constructs=("max_nesting_depth",),
        required_cells=(
            "executor_surface_available",
            "nested_reentry_request_shape",
            "nested_reentry_closed",
        ),
        preauthorized_missing_cells=(("injection_hit_confirmed", "W3-MISS-09"), ("nested_reentry_closed", "W3-MISS-09")),
    ),
    "W3-05": CaseSpec(
        case_id="W3-05",
        vector="observation",
        injection_kind="none",
        required_valid_iterations=0,
        required_cells=(
            "warm_baseline_captured",
            "iteration_memory_rss_samples_present",
            "cross_iteration_trend_report_present",
        ),
        preauthorized_missing_cells=(("production_memory_rss_threshold", "W3-MISS-02"), ("native_heap_real_exhaustion", "W3-MISS-11")),
    ),
}

CASE_ORDER = tuple(CASE_SPECS)

REQUIRED_EVIDENCE_TOP_LEVEL_KEYS = (
    "schema_version",
    "run_id",
    "case_id",
    "iteration",
    "attempt_kind",
    "vector",
    "artifact",
    "fault_spec_digest",
    "injection",
    "classification",
    "budget",
    "four_dimensional_survival",
    "samples",
    "events",
    "pg_deltas",
    "cells",
    "environment",
    "authorization_boundary",
)

REQUIRED_SAMPLE_KEYS = ("S_WARM", "S_PRE", "S_ARMED", "S_DURING", "S_POST_ERROR", "S_POST_RECOVERY", "S_NEXT", "S_FINAL")


class MatrixError(ValueError):
    pass


def make_cell(cell_id: str, state: str, expected: Any, observed: Any, reason: str, **extra: Any) -> dict[str, Any]:
    if state not in CELL_STATES:
        raise MatrixError(f"invalid cell state {state!r}")
    value = {
        "cell_id": cell_id,
        "state": state,
        "expected": expected,
        "observed": observed,
        "reason": reason,
    }
    value.update(extra)
    return value


def missing_cell(cell_id: str, reason: str, *, preauthorized_missing_id: str | None = None) -> dict[str, Any]:
    extra: dict[str, Any] = {}
    if preauthorized_missing_id is not None:
        if preauthorized_missing_id not in PREAUTHORIZED_MISSING:
            raise MatrixError(f"unknown preauthorized missing id {preauthorized_missing_id!r}")
        extra["preauthorized_missing_id"] = preauthorized_missing_id
    return make_cell(
        cell_id,
        "missing",
        "case-specific machine observation required by the W3 plan",
        "not observed",
        reason,
        **extra,
    )


def validate_iteration_document(document: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(document, dict):
        return ["iteration evidence is not a JSON object"]
    for key in REQUIRED_EVIDENCE_TOP_LEVEL_KEYS:
        if key not in document:
            errors.append(f"missing top-level key {key}")
    if document.get("schema_version") != EVIDENCE_SCHEMA:
        errors.append(f"schema_version must be {EVIDENCE_SCHEMA!r}")
    if document.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        errors.append(f"authorization_boundary must be {AUTHORIZATION_BOUNDARY!r}")
    if document.get("attempt_kind") not in ATTEMPT_KINDS:
        errors.append("attempt_kind is not in the frozen vocabulary")
    if not isinstance(document.get("iteration"), int):
        errors.append("iteration must be an integer")

    artifact = document.get("artifact")
    if not isinstance(artifact, dict):
        errors.append("artifact is not an object")
    else:
        for key in ("artifact_digest", "component_sha256", "abi_version", "spike_only"):
            if key not in artifact:
                errors.append(f"artifact missing {key}")
        if artifact.get("spike_only") is not True:
            errors.append("artifact.spike_only must be true")

    injection = document.get("injection")
    if not isinstance(injection, dict):
        errors.append("injection is not an object")
    else:
        for key in ("kind", "binding", "armed_at_event_seq", "hit_confirmed", "hit_evidence_event_seq", "invalid_reason"):
            if key not in injection:
                errors.append(f"injection missing {key}")

    classification = document.get("classification")
    if not isinstance(classification, dict):
        errors.append("classification is not an object")
    else:
        for key in (
            "outer_sqlstate",
            "typed_error",
            "parent_swallowable",
            "f5_rethrown_or_transaction_failed",
            "cancel_precedence_applied",
            "guest_output_after_cancel_observed",
        ):
            if key not in classification:
                errors.append(f"classification missing {key}")
        typed_error = classification.get("typed_error")
        if typed_error is not None:
            if not isinstance(typed_error, dict) or typed_error.get("code") not in TYPED_ERROR_CODES:
                errors.append("classification.typed_error is null or an object with a closed-set code")

    budget = document.get("budget")
    if not isinstance(budget, dict):
        errors.append("budget is not an object")
    else:
        for key in ("declared_context", "finite_deadline", "floor_tick_budget", "armed_fuel", "actual_measurements", "first_failing_stage", "fail_closed"):
            if key not in budget:
                errors.append(f"budget missing {key}")

    survival = document.get("four_dimensional_survival")
    if not isinstance(survival, dict):
        errors.append("four_dimensional_survival is not an object")
    else:
        for key in ("process", "connection", "residue", "next_request"):
            if key not in survival:
                errors.append(f"four_dimensional_survival missing {key}")

    samples = document.get("samples")
    if not isinstance(samples, dict):
        errors.append("samples is not an object")
    else:
        for key in REQUIRED_SAMPLE_KEYS:
            if key not in samples:
                errors.append(f"samples missing {key}")
        if "S_DURING" in samples and not isinstance(samples["S_DURING"], list):
            errors.append("samples.S_DURING must be a list")

    if not isinstance(document.get("events"), list):
        errors.append("events must be a list")
    pg_deltas = document.get("pg_deltas")
    if not isinstance(pg_deltas, dict):
        errors.append("pg_deltas is not an object")
    else:
        for key in ("receipt_delta", "effect_delta", "unexpected_rows"):
            if key not in pg_deltas:
                errors.append(f"pg_deltas missing {key}")

    cells = document.get("cells")
    if not isinstance(cells, list):
        errors.append("cells must be a list")
    else:
        for index, cell in enumerate(cells):
            if not isinstance(cell, dict):
                errors.append(f"cells[{index}] is not an object")
                continue
            for key in ("cell_id", "state", "expected", "observed", "reason"):
                if key not in cell:
                    errors.append(f"cells[{index}] missing {key}")
            if cell.get("state") not in CELL_STATES:
                errors.append(f"cells[{index}] has invalid state {cell.get('state')!r}")
            missing_id = cell.get("preauthorized_missing_id")
            if missing_id is not None and missing_id not in PREAUTHORIZED_MISSING:
                errors.append(f"cells[{index}] has unknown preauthorized missing id {missing_id!r}")
    return errors


def closed_fault_spec(kind: str, params: Mapping[str, Any] | None = None) -> dict[str, Any]:
    allowed = {
        "none",
        "guest_trap",
        "protected_pg_error",
        "outer_pg_error",
        "cancel_barrier",
        "fuel_exhaustion",
        "budget_cap",
        "classification_barrier",
    }
    if kind not in allowed:
        # Statement timeout is session-controlled in the plan rather than a
        # distinct frozen fault-spec kind; represent its unexecuted scaffold as
        # the neutral control spec instead of inventing a new fault enum.
        kind = "none"
    return {"kind": kind, "spike_only": True, "params": dict(params or {})}


def scaffold_fault_spec(spec: CaseSpec) -> dict[str, Any]:
    return closed_fault_spec(spec.injection_kind)


def default_environment() -> dict[str, Any]:
    return {
        "os": platform.system(),
        "arch": platform.machine(),
        "postgres_version": "unavailable",
        "wasmtime_version": "not_observed_in_wi1",
        "epoch_enabled": False,
    }


def empty_samples() -> dict[str, Any]:
    return {
        "S_WARM": {},
        "S_PRE": {},
        "S_ARMED": {},
        "S_DURING": [],
        "S_POST_ERROR": {},
        "S_POST_RECOVERY": {},
        "S_NEXT": {},
        "S_FINAL": {},
    }


def scaffold_cells(spec: CaseSpec, prerequisite_reasons: list[str]) -> list[dict[str, Any]]:
    prefix = "WI1 harness scaffold did not execute this cell"
    if prerequisite_reasons:
        prefix += ": " + "; ".join(prerequisite_reasons)
    else:
        prefix += ": the WI1 fault-matrix execution adapter is not yet implemented"
    preauthorized = spec.preauthorized_missing_map
    cells: list[dict[str, Any]] = []
    for cell_id in spec.required_cells:
        cells.append(missing_cell(cell_id, prefix, preauthorized_missing_id=preauthorized.get(cell_id)))
    for cell_id, missing_id in spec.preauthorized_missing_cells:
        if cell_id in spec.required_cells:
            continue
        item = PREAUTHORIZED_MISSING[missing_id]["item"]
        cells.append(
            missing_cell(
                cell_id,
                f"preauthorized by plan §13 as {missing_id} ({item}); not a production fact",
                preauthorized_missing_id=missing_id,
            )
        )
    return cells


def make_scaffold_iteration_document(
    *,
    run_id: str,
    spec: CaseSpec,
    iteration: int,
    prerequisite_reasons: list[str],
    samples: Mapping[str, Any] | None,
    environment: Mapping[str, Any] | None,
    construct: str | None = None,
    attempt_kind: str = "valid",
) -> dict[str, Any]:
    fault_spec = scaffold_fault_spec(spec)
    sample_values = empty_samples()
    if samples:
        for key in REQUIRED_SAMPLE_KEYS:
            if key in samples:
                sample_values[key] = samples[key]
    reason = "not executed in WI1 scaffold"
    if prerequisite_reasons:
        reason += ": " + "; ".join(prerequisite_reasons)
    env = default_environment()
    env.update(dict(environment or {}))
    doc = {
        "schema_version": EVIDENCE_SCHEMA,
        "run_id": run_id,
        "case_id": spec.case_id,
        "iteration": int(iteration),
        "attempt_kind": attempt_kind,
        "vector": spec.vector,
        "artifact": {
            "artifact_digest": "",
            "component_sha256": "",
            "abi_version": ABI_VERSION,
            "spike_only": True,
        },
        "fault_spec_digest": sha256_json(fault_spec),
        "injection": {
            "kind": spec.injection_kind,
            "binding": "wi1_unexecuted_scaffold",
            "armed_at_event_seq": 0,
            "hit_confirmed": False,
            "hit_evidence_event_seq": [],
            "invalid_reason": reason,
        },
        "classification": {
            "outer_sqlstate": None,
            "typed_error": None,
            "parent_swallowable": None,
            "f5_rethrown_or_transaction_failed": None,
            "cancel_precedence_applied": None,
            "guest_output_after_cancel_observed": False,
        },
        "budget": {
            "declared_context": {},
            "finite_deadline": None,
            "floor_tick_budget": None,
            "armed_fuel": None,
            "actual_measurements": {},
            "first_failing_stage": None,
            "fail_closed": None,
        },
        "four_dimensional_survival": {
            "process": {"state": "missing", "reason": reason},
            "connection": {"state": "missing", "reason": reason},
            "residue": {"state": "missing", "reason": reason},
            "next_request": {"state": "missing", "reason": reason},
        },
        "samples": sample_values,
        "events": [],
        "pg_deltas": {"receipt_delta": [], "effect_delta": [], "unexpected_rows": []},
        "cells": scaffold_cells(spec, prerequisite_reasons),
        "environment": env,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "wi1_scaffold_only": True,
        "construct": construct,
        "fault_spec_intent": fault_spec,
        "prerequisite_missing": list(prerequisite_reasons),
    }
    return doc


def hit_confirmation_preauthorized_missing(document: Mapping[str, Any], spec: CaseSpec) -> bool:
    cells = document.get("cells")
    if not isinstance(cells, list):
        return False
    expected_missing_id = spec.preauthorized_missing_map.get("injection_hit_confirmed")
    if expected_missing_id is None:
        return False
    for cell in cells:
        if not isinstance(cell, dict):
            continue
        if (
            cell.get("cell_id") == "injection_hit_confirmed"
            and cell.get("state") == "missing"
            and cell.get("preauthorized_missing_id") == expected_missing_id
        ):
            return True
    return False


def is_valid_iteration(document: Mapping[str, Any], spec: CaseSpec) -> bool:
    if document.get("wi1_scaffold_only") is True:
        return False
    if document.get("attempt_kind") != "valid":
        return False
    injection = document.get("injection")
    if isinstance(injection, Mapping) and injection.get("hit_confirmed") is True:
        return True
    return hit_confirmation_preauthorized_missing(document, spec)


def count_iterations(documents: Iterable[Mapping[str, Any]], spec: CaseSpec) -> tuple[dict[str, int], int]:
    if spec.constructs:
        valid = {construct: 0 for construct in spec.constructs}
    else:
        valid = {"total": 0}
    invalid = 0
    for document in documents:
        if document.get("attempt_kind") == "invalid_timing":
            invalid += 1
        if not is_valid_iteration(document, spec):
            continue
        construct = document.get("construct")
        key = str(construct) if spec.constructs and construct in valid else "total"
        if key not in valid:
            valid[key] = 0
        valid[key] += 1
    return valid, invalid


def required_iterations_met(spec: CaseSpec, valid_counts: Mapping[str, int]) -> bool:
    if spec.required_valid_iterations == 0:
        return True
    if spec.constructs:
        return all(valid_counts.get(construct, 0) >= spec.required_valid_iterations for construct in spec.constructs)
    return valid_counts.get("total", 0) >= spec.required_valid_iterations


def summarize_case_documents(
    *,
    run_id: str,
    documents_by_case: Mapping[str, list[dict[str, Any]]],
    evidence_sha256: Mapping[str, str],
    environment: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    cell_counts = {"pass": 0, "fail": 0, "not_applicable": 0, "missing": 0}
    case_states: dict[str, Any] = {}
    valid_iteration_counts: dict[str, Any] = {}
    invalid_attempt_counts: dict[str, int] = {}
    preauthorized_missing: set[str] = set()
    unexpected_missing: list[dict[str, str]] = []
    failures: list[dict[str, str]] = []
    schema_errors: list[dict[str, str]] = []
    result_reasons: list[str] = []

    for case_id in CASE_ORDER:
        spec = CASE_SPECS[case_id]
        docs = list(documents_by_case.get(case_id, []))
        if not docs:
            schema_errors.append({"case_id": case_id, "error": "no iteration evidence document was written"})
        case_fail = 0
        case_unexpected_missing = 0
        emitted_required_cell_ids: set[str] = set()
        for document_index, document in enumerate(docs):
            for error in validate_iteration_document(document):
                schema_errors.append({"case_id": case_id, "error": f"document {document_index}: {error}"})
            if document.get("attempt_kind") == "invalid_timing":
                continue
            cells = document.get("cells") if isinstance(document.get("cells"), list) else []
            for cell in cells:
                if not isinstance(cell, dict):
                    continue
                state = cell.get("state")
                if state == "not-applicable":
                    count_key = "not_applicable"
                elif state in {"pass", "fail", "missing"}:
                    count_key = str(state)
                else:
                    continue
                cell_counts[count_key] += 1
                cell_ref = {
                    "case_id": case_id,
                    "cell_id": str(cell.get("cell_id", "")),
                    "reason": str(cell.get("reason", "")),
                }
                if cell.get("cell_id") in spec.required_cells:
                    emitted_required_cell_ids.add(str(cell.get("cell_id")))
                if state == "fail":
                    case_fail += 1
                    failures.append(cell_ref)
                elif state == "missing":
                    missing_id = cell.get("preauthorized_missing_id")
                    expected_missing_id = spec.preauthorized_missing_map.get(str(cell.get("cell_id", "")))
                    if isinstance(missing_id, str) and missing_id == expected_missing_id:
                        preauthorized_missing.add(missing_id)
                    else:
                        case_unexpected_missing += 1
                        unexpected_missing.append(cell_ref)

        # Silence is never pass.  If a later adapter omits a required cell from
        # every iteration document, synthesize unexpected missing accounting for
        # it here rather than allowing absence to disappear from the summary.
        for required_cell_id in spec.required_cells:
            if required_cell_id in emitted_required_cell_ids:
                continue
            cell_counts["missing"] += 1
            case_unexpected_missing += 1
            unexpected_missing.append(
                {
                    "case_id": case_id,
                    "cell_id": required_cell_id,
                    "reason": "required cell absent from all iteration evidence documents",
                }
            )

        valid_counts, invalid_count = count_iterations(docs, spec)
        valid_iteration_counts[case_id] = dict(valid_counts)
        invalid_attempt_counts[case_id] = invalid_count
        iterations_met = required_iterations_met(spec, valid_counts)
        if not iterations_met:
            result_reasons.append(
                f"{case_id} has insufficient valid iterations: required {spec.required_valid_iterations} per "
                f"{'construct' if spec.constructs else 'case'}, observed {dict(valid_counts)}"
            )
        state = "pass" if docs and not case_fail and not case_unexpected_missing and iterations_met else "fail"
        case_states[case_id] = {
            "state": state,
            "required_valid_iterations": spec.required_valid_iterations,
            "constructs": list(spec.constructs),
            "valid_iterations": dict(valid_counts),
            "invalid_timing_attempts": invalid_count,
            "fail_cells": case_fail,
            "unexpected_missing_cells": case_unexpected_missing,
        }

    if failures:
        result_reasons.insert(0, f"{len(failures)} explicit fail cell(s)")
    if unexpected_missing:
        result_reasons.insert(0, f"{len(unexpected_missing)} unexpected missing cell(s)")
    if schema_errors:
        result_reasons.insert(0, f"{len(schema_errors)} evidence schema error(s)")

    result = "pass" if not failures and not unexpected_missing and not schema_errors and not result_reasons else "fail"
    summary: dict[str, Any] = {
        "schema_version": SUMMARY_SCHEMA,
        "run_id": run_id,
        "result": result,
        "case_states": case_states,
        "cell_counts": cell_counts,
        "valid_iteration_counts": valid_iteration_counts,
        "invalid_attempt_counts": invalid_attempt_counts,
        "preauthorized_missing": sorted(preauthorized_missing),
        "unexpected_missing": unexpected_missing,
        "evidence_sha256": dict(evidence_sha256),
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "generated_at": utc_now(),
        "environment": dict(environment or {}),
        "schema_errors": schema_errors,
        "result_reasons": result_reasons,
    }
    summary.update(dict(extra or {}))
    return summary
