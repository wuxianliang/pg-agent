"""W4 case matrix, strict four-state cells, and evidence-summary accounting.

Silence is never pass.  Missing Lane A/B inputs and unimplemented schedules are
materialized as `missing` cells; only cells tied to plan §13 identifiers may be
counted as preauthorized missing.  The four states are exactly `pass`, `fail`,
`not-applicable`, and `missing`.
"""
from __future__ import annotations

from dataclasses import dataclass
import platform
import sys
from typing import Any, Iterable, Mapping

from .evidence import AUTHORIZATION_BOUNDARY, EVIDENCE_SCHEMA, SUMMARY_SCHEMA, sha256_json, utc_now

CELL_STATES = frozenset({"pass", "fail", "not-applicable", "missing"})
ATTEMPT_KINDS = frozenset({"valid", "invalid_timing", "repair_rerun", "infrastructure_error"})
OBLIGATION_CLASSES = frozenset({"contract_required", "spike_local"})

HARD_ASSERTIONS = (
    "uncovered_write_surfaces",
    "absent_approved_write_surfaces",
    "manifest_mismatch",
    "unauthorized_accepted",
    "unauthorized_committed_delta",
    "ddl_write_surface_probes_closed",
    "detector_positive_controls_all_detected",
    "writes_without_required_lock",
    "required_lock_tier_edges_bound",
    "unexplained_committed_rows",
    "expected_write_sets_exact",
    "post_commit_observer_exact",
    "lock_after_reread_exact",
    "invalid_root_accepted",
    "valid_concurrent_roots_rejected",
    "seal_active_intent_bypass",
    "compensation_intent_seal_shape_exact",
    "unloading_precondition_enforced",
    "authority_free_not_lifecycle_coverage",
    "post_seal_forward_inverse_append",
    "inverse_prefix_exact",
    "inverse_identity_exact",
    "inverse_success_atomic",
    "authority_lock_retained_through_failure_commit",
    "inverse_failed_not_auto_retried",
    "corrupt_stop_exact",
    "ordinary_status_view_hides_inverse_prefix",
    "evidence_write_outside_transaction",
    "unexpected_missing",
)

PREAUTHORIZED_MISSING: dict[str, dict[str, str]] = {
    "W4-MISS-01": {"status": "missing", "item": "production composition-plane physical schema/columns/naming/migration"},
    "W4-MISS-02": {"status": "missing", "item": "production CordisTxOwner physical role, GRANT/RLS, owner authorization carrier"},
    "W4-MISS-03": {"status": "missing", "item": "production authority_scope value domain and multi-scope model"},
    "W4-MISS-04": {"status": "pending_measurement", "item": "PostgreSQL 18.4 row-lock holder/mode general visibility"},
    "W4-MISS-05": {"status": "pending_measurement", "item": "general equivalence of PL/pgSQL EXCEPTION subboundary and contract compensation boundary"},
    "W4-MISS-06": {"status": "missing", "item": "compensated_unknown owner authorization, safe settlement/isolation evidence format, degraded terminal unlock"},
    "W4-MISS-07": {"status": "missing", "item": "isolated_lost_intent owner authorization / late-settle fence physical carrier"},
    "W4-MISS-08": {"status": "missing", "item": "external/provider/process inverse CompensationSpan control/settle/reconcile and acquisition lifecycle"},
    "W4-MISS-09": {"status": "missing", "item": "complete RetirementTx, A→B→C stale-inverse counterexample, final L-Unload/close"},
    "W4-MISS-10": {"status": "missing", "item": "production observation isolation across all ordinary readers/components"},
    "W4-MISS-11": {"status": "missing", "item": "retention window, archive/tombstone, GC authority"},
    "W4-MISS-12": {"status": "missing/not-applicable", "item": "StepCheckpoint, complete AdmissionState, PinC, CAD lease/release, publication control plane"},
    "W4-MISS-13": {"status": "missing", "item": "complete lifecycle inverse/effect/progress merged shape and PinC/relied-guard retirement constraints"},
    "W4-MISS-14": {"status": "missing", "item": "multi-fiber/multi-episode/multi-authority-scope concurrency matrix"},
    "W4-MISS-15": {"status": "missing", "item": "production visibility isolation of partially restored effect_target state"},
    "W4-MISS-16": {"status": "missing", "item": "compensation intent cross-attempt retry, settle-unknown reconcile, owner repair/reconcile identity chain"},
    "W4-MISS-17": {"status": "missing", "item": "direct successful append holder × seal scanner overlap (unreachable under retained Active-only admission); replaced by append → transition_unloading drain → seal causal-chain evidence"},
    "W4-MISS-18": {"status": "missing", "item": "direct successful acquisition-intent holder × seal scanner overlap (unreachable under retained Active-only admission); replaced by intent → transition_unloading drain → seal causal-chain evidence"},
}

BOUNDARY_TEXT = (
    "本证据仅支持 P3/v26 W4 在 spike schema、PostgreSQL 18.4、命名角色与显式调度下的 "
    "pass/fail/not-applicable/missing 判断；证据等级为闸门级，执行状态为实际状态，未覆盖项逐项列举；"
    "对应总计划 §6 条目 4（组合面/锁/写面停止条件）已核对；不授权生产实现或启用、Q2 的 C1 实现批准、"
    "组合面生产验收、合同升版、范围扩张或停止条件豁免。"
)


@dataclass(frozen=True)
class CaseSpec:
    case_id: str
    title: str
    required_cells: tuple[str, ...]
    required_valid_iterations: int = 1
    constructs: tuple[str, ...] = ()
    construct_required_iterations: Mapping[str, int] | None = None
    preauthorized_missing_cells: tuple[tuple[str, str], ...] = ()
    max_invalid_timing_attempts: int = 5
    authority: str = "docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md §9"

    @property
    def preauthorized_missing_map(self) -> dict[str, str]:
        return dict(self.preauthorized_missing_cells)


W401_CELLS = (
    "lane_a_sql_available",
    "lane_a_fixture_manifest_available",
    "catalog_baseline_scan_completed",
    "uncovered_write_surfaces",
    "absent_approved_write_surfaces",
    "manifest_mismatch",
    "unauthorized_accepted",
    "unauthorized_committed_delta",
    "ddl_write_surface_probes_closed",
    "detector_positive_controls_all_detected",
    "select_grant_closure_exact",
    "default_acl_zero_rows",
    "function_acl_source_digest_inventory_exact",
    "implicit_write_surface_zero_rows",
)

W402_CELLS = (
    "lane_b_pq_ctypes_available",
    "lane_b_concurrency_available",
    "writes_without_required_lock",
    "required_lock_tier_edges_bound",
    "lock_after_reread_exact",
    "post_commit_observer_exact",
    "invalid_root_accepted",
    "valid_concurrent_roots_rejected",
    "unloading_precondition_enforced",
    "authority_lock_retained_through_failure_commit",
)

W403_CELLS = (
    "inverse_fixture_execution_available",
    "seal_active_intent_bypass",
    "compensation_intent_seal_shape_exact",
    "authority_free_not_lifecycle_coverage",
    "post_seal_forward_inverse_append",
    "inverse_prefix_exact",
    "inverse_identity_exact",
    "inverse_success_atomic",
    "inverse_failed_not_auto_retried",
    "corrupt_stop_exact",
    "expected_write_sets_exact",
    "unexplained_committed_rows",
)

W404_CELLS = (
    "ordinary_observation_execution_available",
    "ordinary_status_view_hides_inverse_prefix",
    "observer_base_table_select_closed",
    "auditor_projection_complete",
    "production_observation_isolation_applicability",
)

W4_02_CONSTRUCTS = (
    "authority-reread:COMMIT",
    "authority-reread:ROLLBACK",
    "consumer-episode-share:COMMIT",
    "consumer-episode-share:ROLLBACK",
    "canonical-key-order:COMMIT",
    "canonical-key-order:ROLLBACK",
    "append-vs-seal:COMMIT",
    "append-vs-seal:ROLLBACK",
    "intent-vs-seal:COMMIT",
    "intent-vs-seal:ROLLBACK",
    "valid-concurrent-roots:COMMIT",
    "valid-concurrent-roots:ROLLBACK",
    "lower-tier-lock-probes:COMMIT",
    "lower-tier-lock-probes:ROLLBACK",
    "inverse-consumers:COMMIT",
    "inverse-consumers:ROLLBACK",
    "inverse-error-lock-retention:COMMIT",
    "inverse-error-lock-retention:ROLLBACK",
    "invalid-root",
    "unloading-transition-matrix",
)

W4_02_REQUIRED = {construct: 10 for construct in W4_02_CONSTRUCTS if construct.endswith(":COMMIT") or construct.endswith(":ROLLBACK")}
W4_02_REQUIRED.update({"invalid-root": 1, "unloading-transition-matrix": 1})

W4_03_CONSTRUCTS = (
    "healthy_gap_roster",
    "active_intent_seal_matrix",
    "terminal_intents_seal",
    "post_seal_forward_append_reject",
    "post_seal_acquisition_reject",
    "post_seal_compensation_planned",
    "compensation_reject_identity_fence_ownership",
    "concurrent_compensation_adopt_conflict",
    "exact_consumed_retry",
    "wrong_input_hash_or_descriptor",
    "prefix_gap",
    "consumed_below_pending",
    "consumed_below_inverse_failed",
    "consumed_below_compensated_unknown",
    "duplicate_effect_identity",
    "duplicate_settlement_evidence",
    "inverse_failed_frontier",
    "owner_effect_id_mismatch",
    "owner_effect_version_mismatch",
    "observed_domain_mismatch",
    "missing_target",
    "deterministic_local_inverse_error",
    "compensated_unknown_frontier",
    "inverse-consumers-race:COMMIT",
    "inverse-consumers-race:ROLLBACK",
)
W4_03_REQUIRED = {construct: 1 for construct in W4_03_CONSTRUCTS}
W4_03_REQUIRED["inverse-consumers-race:COMMIT"] = 10
W4_03_REQUIRED["inverse-consumers-race:ROLLBACK"] = 10

CASE_SPECS: dict[str, CaseSpec] = {
    "W4-00": CaseSpec(
        case_id="W4-00",
        title="fixture/source/environment control",
        required_valid_iterations=1,
        required_cells=(
            "postgres_version_exact",
            "scratch_layout_exact",
            "copied_libpq_exact",
            "coordinator_manifest_readable",
            "lane_a_fixture_manifest_available",
            "lane_a_sql_available",
            "schema_roles_installed",
            "entrypoint_inventory_exact",
            "fixture_inventory_exact",
            "check_literal_domains_exact",
            "derived_digest_version_rules_exact",
            "positive_control_delta_identifiable",
            "evidence_write_outside_transaction",
        ),
    ),
    "W4-01": CaseSpec(
        case_id="W4-01",
        title="write surface bypass",
        required_valid_iterations=1,
        required_cells=W401_CELLS,
    ),
    "W4-02": CaseSpec(
        case_id="W4-02",
        title="authority row locks and concurrency schedules",
        required_valid_iterations=0,
        constructs=W4_02_CONSTRUCTS,
        construct_required_iterations=W4_02_REQUIRED,
        required_cells=W402_CELLS,
        preauthorized_missing_cells=(
            ("postgresql_row_lock_holder_mode_general_visibility", "W4-MISS-04"),
            ("append_successful_holder_seal_scan_direct_overlap", "W4-MISS-17"),
            ("intent_successful_holder_seal_scan_direct_overlap", "W4-MISS-18"),
        ),
    ),
    "W4-03": CaseSpec(
        case_id="W4-03",
        title="inverse ledger deterministic matrix",
        required_valid_iterations=0,
        constructs=W4_03_CONSTRUCTS,
        construct_required_iterations=W4_03_REQUIRED,
        required_cells=W403_CELLS,
        preauthorized_missing_cells=(
            ("compensated_unknown_degraded_terminal_unlock", "W4-MISS-06"),
            ("external_compensation_span", "W4-MISS-08"),
            ("complete_retirement_tx", "W4-MISS-09"),
            ("compensation_cross_attempt_reconcile", "W4-MISS-16"),
        ),
    ),
    "W4-04": CaseSpec(
        case_id="W4-04",
        title="preliminary observation isolation",
        required_valid_iterations=1,
        required_cells=W404_CELLS,
        preauthorized_missing_cells=(
            ("production_observation_isolation_applicability", "W4-MISS-10"),
            ("production_effect_target_visibility_isolation", "W4-MISS-15"),
        ),
    ),
}

CASE_ORDER = tuple(CASE_SPECS)

REQUIRED_EVIDENCE_TOP_LEVEL_KEYS = (
    "schema_version",
    "run_id",
    "case_id",
    "iteration",
    "attempt_kind",
    "roles",
    "fixture",
    "catalog_observation",
    "lock_observation",
    "transaction_observation",
    "inverse_observation",
    "ordinary_observation",
    "pg_deltas",
    "cells",
    "environment",
    "boundary_text",
    "authorization_boundary",
)


class MatrixError(ValueError):
    pass


def make_cell(
    cell_id: str,
    state: str,
    expected: Any,
    observed: Any,
    reason: str,
    *,
    obligation_class: str = "spike_local",
    **extra: Any,
) -> dict[str, Any]:
    if state not in CELL_STATES:
        raise MatrixError(f"invalid cell state {state!r}")
    if obligation_class not in OBLIGATION_CLASSES:
        raise MatrixError(f"invalid obligation class {obligation_class!r}")
    value = {
        "cell_id": cell_id,
        "state": state,
        "obligation_class": obligation_class,
        "expected": expected,
        "observed": observed,
        "reason": reason,
    }
    value.update(extra)
    return value


def missing_cell(
    cell_id: str,
    reason: str,
    *,
    preauthorized_missing_id: str | None = None,
    obligation_class: str = "spike_local",
) -> dict[str, Any]:
    extra: dict[str, Any] = {}
    if preauthorized_missing_id is not None:
        if preauthorized_missing_id not in PREAUTHORIZED_MISSING:
            raise MatrixError(f"unknown preauthorized missing id {preauthorized_missing_id!r}")
        extra["preauthorized_missing_id"] = preauthorized_missing_id
    return make_cell(
        cell_id,
        "missing",
        "case-specific machine observation required by the W4 plan",
        "not observed",
        reason,
        obligation_class=obligation_class,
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
    if document.get("boundary_text") != BOUNDARY_TEXT:
        errors.append("boundary_text does not match the filled W4 non-authorization boundary")

    for key in ("roles", "fixture", "catalog_observation", "lock_observation", "transaction_observation", "inverse_observation", "ordinary_observation", "pg_deltas", "environment"):
        if key in document and not isinstance(document.get(key), dict):
            errors.append(f"{key} must be an object")
    fixture = document.get("fixture")
    if isinstance(fixture, dict) and fixture.get("spike_only") is not True:
        errors.append("fixture.spike_only must be true")
    transaction = document.get("transaction_observation")
    if isinstance(transaction, dict):
        for key in ("begin_isolation", "commit_order", "returned_outcomes", "before_after_projections", "committed_deltas", "outcome_write_sets", "post_commit_observer", "nontransactional_sequence_effects"):
            if key not in transaction:
                errors.append(f"transaction_observation missing {key}")
    inverse = document.get("inverse_observation")
    if isinstance(inverse, dict):
        for key in ("seal", "seq_desc_roster", "positional_prefix", "identity_comparisons", "selection", "failure"):
            if key not in inverse:
                errors.append(f"inverse_observation missing {key}")
    lock = document.get("lock_observation")
    if isinstance(lock, dict):
        for key in ("actors", "wait_edges", "tuple_coordinates", "pg_locks_samples", "blocking_pids_samples", "holder_outcome"):
            if key not in lock:
                errors.append(f"lock_observation missing {key}")

    cells = document.get("cells")
    if not isinstance(cells, list):
        errors.append("cells must be a list")
    else:
        for index, cell in enumerate(cells):
            if not isinstance(cell, dict):
                errors.append(f"cells[{index}] is not an object")
                continue
            for key in ("cell_id", "state", "obligation_class", "expected", "observed", "reason"):
                if key not in cell:
                    errors.append(f"cells[{index}] missing {key}")
            if cell.get("state") not in CELL_STATES:
                errors.append(f"cells[{index}] has invalid state {cell.get('state')!r}")
            if cell.get("obligation_class") not in OBLIGATION_CLASSES:
                errors.append(f"cells[{index}] has invalid obligation_class {cell.get('obligation_class')!r}")
            missing_id = cell.get("preauthorized_missing_id")
            if missing_id is not None and missing_id not in PREAUTHORIZED_MISSING:
                errors.append(f"cells[{index}] has unknown preauthorized missing id {missing_id!r}")
    return errors


def default_environment() -> dict[str, Any]:
    return {
        "postgres_version": "unavailable",
        "server_version_num": "0",
        "os": platform.system(),
        "arch": platform.machine(),
        "python": sys.version.split()[0],
    }


def empty_catalog_observation() -> dict[str, Any]:
    return {"write_surfaces": [], "uncovered_write_surfaces": [], "absent_approved_write_surfaces": []}


def empty_lock_observation() -> dict[str, Any]:
    return {"actors": [], "wait_edges": [], "tuple_coordinates": [], "pg_locks_samples": [], "blocking_pids_samples": [], "holder_outcome": None}


def empty_transaction_observation() -> dict[str, Any]:
    return {
        "begin_isolation": "read committed",
        "commit_order": [],
        "returned_outcomes": [],
        "before_after_projections": {},
        "committed_deltas": {},
        "outcome_write_sets": {},
        "post_commit_observer": {},
        "nontransactional_sequence_effects": [],
    }


def empty_inverse_observation() -> dict[str, Any]:
    return {"seal": {}, "seq_desc_roster": [], "positional_prefix": {}, "identity_comparisons": [], "selection": None, "failure": None}


def empty_ordinary_observation() -> dict[str, Any]:
    return {"observer_projection": {}, "auditor_projection_digest": ""}


def scaffold_cells(spec: CaseSpec, prerequisite_reasons: list[str]) -> list[dict[str, Any]]:
    prefix = "W4 harness scaffold did not execute this cell"
    if prerequisite_reasons:
        prefix += ": " + "; ".join(prerequisite_reasons)
    else:
        prefix += ": the required lane input or schedule implementation is unavailable"
    preauthorized = spec.preauthorized_missing_map
    cells: list[dict[str, Any]] = []
    for cell_id in spec.required_cells:
        obligation = "contract_required" if cell_id in HARD_ASSERTIONS else "spike_local"
        cells.append(missing_cell(cell_id, prefix, preauthorized_missing_id=preauthorized.get(cell_id), obligation_class=obligation))
    for cell_id, missing_id in spec.preauthorized_missing_cells:
        if cell_id in spec.required_cells:
            continue
        item = PREAUTHORIZED_MISSING[missing_id]["item"]
        cells.append(
            missing_cell(
                cell_id,
                f"preauthorized by plan §13 as {missing_id} ({item}); not a production fact",
                preauthorized_missing_id=missing_id,
                obligation_class="contract_required",
            )
        )
    return cells


def make_scaffold_iteration_document(
    *,
    run_id: str,
    spec: CaseSpec,
    iteration: int,
    prerequisite_reasons: list[str],
    environment: Mapping[str, Any] | None,
    construct: str | None = None,
    attempt_kind: str = "valid",
    lane_facts: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    env = default_environment()
    env.update(dict(environment or {}))
    reason = "not executed because required lane inputs or implementation are incomplete"
    if prerequisite_reasons:
        reason += ": " + "; ".join(prerequisite_reasons)
    fixture = {
        "manifest_sha256": "",
        "fixture_ids": [],
        "spike_only": True,
    }
    if lane_facts:
        fixture.update({key: value for key, value in lane_facts.items() if key in {"manifest_sha256", "fixture_ids"}})
    return {
        "schema_version": EVIDENCE_SCHEMA,
        "run_id": run_id,
        "case_id": spec.case_id,
        "iteration": int(iteration),
        "attempt_kind": attempt_kind,
        "construct": construct,
        "execution_observed": False,
        "scaffold_missing_only": True,
        "roles": {"actor": "unavailable", "session_user": "unavailable", "current_user": "unavailable"},
        "fixture": fixture,
        "catalog_observation": empty_catalog_observation(),
        "lock_observation": empty_lock_observation(),
        "transaction_observation": empty_transaction_observation(),
        "inverse_observation": empty_inverse_observation(),
        "ordinary_observation": empty_ordinary_observation(),
        "pg_deltas": {"expected": [], "unexpected": [], "unexplained_committed_rows": []},
        "cells": scaffold_cells(spec, prerequisite_reasons),
        "environment": env,
        "boundary_text": BOUNDARY_TEXT,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "prerequisite_missing": list(prerequisite_reasons),
    }


def is_valid_iteration(document: Mapping[str, Any], spec: CaseSpec) -> bool:
    if document.get("attempt_kind") != "valid":
        return False
    if document.get("scaffold_missing_only") is True:
        return False
    return document.get("execution_observed") is True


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
    if spec.construct_required_iterations is not None:
        return all(valid_counts.get(construct, 0) >= required for construct, required in spec.construct_required_iterations.items())
    if spec.required_valid_iterations == 0:
        return True
    if spec.constructs:
        return all(valid_counts.get(construct, 0) >= spec.required_valid_iterations for construct in spec.constructs)
    return valid_counts.get("total", 0) >= spec.required_valid_iterations


def derive_hard_assertions(documents_by_case: Mapping[str, list[dict[str, Any]]]) -> dict[str, dict[str, Any]]:
    by_assertion: dict[str, list[dict[str, Any]]] = {name: [] for name in HARD_ASSERTIONS}
    for docs in documents_by_case.values():
        for document in docs:
            for cell in document.get("cells", []) if isinstance(document.get("cells"), list) else []:
                if isinstance(cell, dict) and cell.get("cell_id") in by_assertion:
                    by_assertion[str(cell["cell_id"])].append(cell)
    derived: dict[str, dict[str, Any]] = {}
    for name, cells in by_assertion.items():
        if not cells:
            derived[name] = {"state": "missing", "reason": "hard assertion absent from all case evidence", "pass_count": 0, "fail_count": 0, "missing_count": 0}
            continue
        counts = {state: 0 for state in CELL_STATES}
        for cell in cells:
            counts[str(cell.get("state"))] = counts.get(str(cell.get("state")), 0) + 1
        if counts.get("fail", 0):
            state = "fail"
            reason = "at least one hard-assertion cell failed"
        elif counts.get("missing", 0):
            state = "missing"
            reason = "at least one hard-assertion cell is missing"
        elif counts.get("pass", 0) and not counts.get("not-applicable", 0):
            state = "pass"
            reason = "all observed hard-assertion cells passed"
        elif counts.get("pass", 0):
            state = "pass"
            reason = "hard-assertion cells passed where applicable"
        else:
            state = "missing"
            reason = "hard assertion has no pass/fail observation"
        derived[name] = {
            "state": state,
            "reason": reason,
            "pass_count": counts.get("pass", 0),
            "fail_count": counts.get("fail", 0),
            "missing_count": counts.get("missing", 0),
            "not_applicable_count": counts.get("not-applicable", 0),
        }
    # ``unexpected_missing`` is a global matrix assertion, not a cell that any
    # lane can predeclare.  Derive it directly from all non-preauthorized
    # missing cells; otherwise the meta-assertion itself would paradoxically be
    # reported missing merely because no evidence cell uses that id.
    unexpected_rows: list[dict[str, str]] = []
    for case_id, docs in documents_by_case.items():
        for document in docs:
            for cell in document.get("cells", []) if isinstance(document.get("cells"), list) else []:
                if isinstance(cell, dict) and cell.get("state") == "missing" and not cell.get("preauthorized_missing_id"):
                    unexpected_rows.append({"case_id": str(case_id), "construct": str(document.get("construct") or "total"), "cell_id": str(cell.get("cell_id"))})
    derived["unexpected_missing"] = {
        "state": "fail" if unexpected_rows else "pass",
        "reason": "unexpected missing cells present" if unexpected_rows else "no unexpected missing cells",
        "pass_count": 0 if unexpected_rows else 1,
        "fail_count": len(unexpected_rows),
        "missing_count": 0,
        "not_applicable_count": 0,
        "unexpected_missing_cells": unexpected_rows[:100],
    }
    return derived


def summarize_case_documents(
    *,
    run_id: str,
    documents_by_case: Mapping[str, list[dict[str, Any]]],
    evidence_sha256: Mapping[str, str],
    environment: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    cell_counts = {"pass": 0, "fail": 0, "not_applicable": 0, "missing": 0}
    obligation_class_counts = {
        "contract_required": {"pass": 0, "fail": 0, "not_applicable": 0, "missing": 0},
        "spike_local": {"pass": 0, "fail": 0, "not_applicable": 0, "missing": 0},
    }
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
            cells = document.get("cells") if isinstance(document.get("cells"), list) else []
            for cell in cells:
                if not isinstance(cell, dict):
                    continue
                state = cell.get("state")
                count_key = "not_applicable" if state == "not-applicable" else str(state) if state in {"pass", "fail", "missing"} else None
                if count_key is None:
                    continue
                cell_counts[count_key] += 1
                obligation = str(cell.get("obligation_class", "spike_local"))
                if obligation not in obligation_class_counts:
                    obligation = "spike_local"
                obligation_class_counts[obligation][count_key] += 1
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
                    if isinstance(missing_id, str) and (missing_id == expected_missing_id or missing_id in PREAUTHORIZED_MISSING):
                        preauthorized_missing.add(missing_id)
                    else:
                        case_unexpected_missing += 1
                        unexpected_missing.append(cell_ref)

        # Silence is never pass: absent required cells become explicit missing.
        for required_cell_id in spec.required_cells:
            if required_cell_id in emitted_required_cell_ids:
                continue
            cell_counts["missing"] += 1
            obligation_class_counts["contract_required" if required_cell_id in HARD_ASSERTIONS else "spike_local"]["missing"] += 1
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
                f"{case_id} has insufficient valid iterations: observed {dict(valid_counts)}"
            )
        state = "pass" if docs and not case_fail and not case_unexpected_missing and iterations_met and not schema_errors else "fail"
        case_states[case_id] = {
            "state": state,
            "title": spec.title,
            "required_valid_iterations": spec.required_valid_iterations,
            "construct_required_iterations": dict(spec.construct_required_iterations or {}),
            "valid_iterations": dict(valid_counts),
            "invalid_timing_attempts": invalid_count,
            "fail_cells": case_fail,
            "unexpected_missing_cells": case_unexpected_missing,
        }

    hard_assertions = derive_hard_assertions(documents_by_case)
    hard_failures = [name for name, row in hard_assertions.items() if row["state"] == "fail"]
    hard_missing = [name for name, row in hard_assertions.items() if row["state"] == "missing"]
    if failures:
        result_reasons.insert(0, f"{len(failures)} explicit fail cell(s)")
    if unexpected_missing:
        result_reasons.insert(0, f"{len(unexpected_missing)} unexpected missing cell(s)")
    if schema_errors:
        result_reasons.insert(0, f"{len(schema_errors)} evidence schema error(s)")
    if hard_failures:
        result_reasons.insert(0, "hard assertion fail: " + ",".join(hard_failures[:8]))
    if hard_missing:
        result_reasons.insert(0, "hard assertion missing: " + ",".join(hard_missing[:8]))

    result = "pass" if not failures and not unexpected_missing and not schema_errors and not result_reasons and not hard_failures and not hard_missing else "fail"
    summary: dict[str, Any] = {
        "schema_version": SUMMARY_SCHEMA,
        "run_id": run_id,
        "result": result,
        "case_states": case_states,
        "cell_counts": cell_counts,
        "obligation_class_counts": obligation_class_counts,
        "valid_iteration_counts": valid_iteration_counts,
        "invalid_attempt_counts": invalid_attempt_counts,
        "preauthorized_missing": sorted(preauthorized_missing),
        "preauthorized_missing_count": len(preauthorized_missing),
        "unexpected_missing": unexpected_missing,
        "unexpected_missing_count": len(unexpected_missing),
        "hard_assertions": hard_assertions,
        "evidence_sha256": dict(evidence_sha256),
        "repair_rerun_count": 0,
        "stop_condition_state": {
            "first_red_evidence_preserved": True,
            "repair_rerun_allowed_once": True,
            "stop_condition_4_triggered": bool(failures),
            "state": "red_missing_or_failed" if result == "fail" else "green_spike_only",
        },
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "generated_at": utc_now(),
        "environment": dict(environment or {}),
        "schema_errors": schema_errors,
        "result_reasons": result_reasons,
        "summary_shape_sha256": "",
    }
    summary["summary_shape_sha256"] = sha256_json({key: value for key, value in summary.items() if key != "summary_shape_sha256"})
    summary.update(dict(extra or {}))
    return summary
