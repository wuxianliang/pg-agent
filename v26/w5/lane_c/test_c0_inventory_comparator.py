#!/usr/bin/env python3
"""C0 narrow test: inventory completeness and independent comparator semantics.

NON_AUTHORITATIVE_NARROW_TEST — this script does not run the authoritative gate
and does not write authoritative evidence or handoff files.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_c.comparator import compare_cell  # noqa: E402
from lane_c.inventory import (  # noqa: E402
    AUTHORIZATION_BOUNDARY,
    CELL_ORDER,
    CELLS_BY_ID,
    GATE_CELLS,
    REFERENCE_CELL_IDS,
    boundary_text_is_complete,
    inventory_prefix_counts,
    render_boundary_text,
    validate_inventory,
)


def evidence_for(cell_id: str) -> dict[str, object]:
    return {key: 0 for key in CELLS_BY_ID[cell_id].required_evidence_keys}


def main() -> int:
    print("NON_AUTHORITATIVE_NARROW_TEST")
    assert validate_inventory() == []
    assert len(GATE_CELLS) == 34
    assert len(set(CELL_ORDER)) == 34
    assert inventory_prefix_counts() == {"W5-01": 3, "W5-02": 11, "W5-CS": 10, "W5-03": 10}
    assert {lane: sum(1 for spec in GATE_CELLS if spec.lane == lane) for lane in ("A", "B", "C")} == {"A": 14, "B": 10, "C": 10}
    assert REFERENCE_CELL_IDS == ("W5-03b3-nested-lazy-inertia-boundary",)
    assert sum(1 for spec in GATE_CELLS if spec.obligation_class == "required") == 33
    assert all(spec.required_evidence_keys for spec in GATE_CELLS)
    assert all(spec.minimum_iterations == 1 for spec in GATE_CELLS)

    spec = CELLS_BY_ID["W5-01a-two-generation-stale"]
    assert spec.required_evidence_keys == (
        "case_depth",
        "lock_order",
        "owner_compare",
        "boundary_opened",
        "failure_row",
        "c_digest",
        "suffix_blocked",
        "close_blocked",
    )
    boundary = render_boundary_text(
        spec,
        status="missing",
        execution_state="待实测",
        postgres_scratch_version="PostgreSQL 18.4 scratch copy",
        scratch_roles="w5_owner,w5_fixture,w5_ordinary,w5_auditor",
        uncovered_items=["narrow test synthetic coverage"],
    )
    assert boundary != AUTHORIZATION_BOUNDARY
    assert boundary_text_is_complete(boundary)
    assert "【" not in boundary and "】" not in boundary
    assert "W5-01a-two-generation-stale" in boundary

    evidence = evidence_for(spec.cell_id)
    passed = compare_cell(spec, {"observation_kind": "observed_pass", "evidence": evidence, "evidence_ref": {"runner_ref": "narrow-pass"}, "iterations": 1, "variants": []})
    assert passed.status == "pass", passed

    lowered = compare_cell(spec, {"observation_kind": "observed_pass", "evidence": evidence, "evidence_ref": {}, "iterations": 0, "variants": []})
    assert lowered.status == "missing"
    assert "insufficient iterations" in lowered.reason

    incomplete = compare_cell(spec, {"observation_kind": "observed_pass", "evidence": {}, "evidence_ref": {}, "iterations": 1, "variants": []})
    assert incomplete.status == "missing"
    assert incomplete.missing_evidence_keys == spec.required_evidence_keys

    empty_value_evidence = dict(evidence)
    empty_value_evidence["c_digest"] = ""
    empty_value = compare_cell(spec, {"observation_kind": "observed_pass", "evidence": empty_value_evidence, "evidence_ref": {"runner_ref": "narrow"}, "iterations": 1, "variants": []})
    assert empty_value.status == "missing"
    assert "c_digest" in empty_value.missing_evidence_keys

    empty_ref = compare_cell(spec, {"observation_kind": "observed_pass", "evidence": evidence, "evidence_ref": {}, "iterations": 1, "variants": []})
    assert empty_ref.status == "missing"
    assert "empty runner evidence_ref" in empty_ref.reason

    null_iteration = compare_cell(spec, {"observation_kind": "observed_pass", "evidence": evidence, "evidence_ref": {"runner_ref": "narrow"}, "iterations": [None], "variants": []})
    assert null_iteration.status == "missing"
    assert any("null placeholder" in error for error in null_iteration.schema_errors)

    violation = compare_cell(spec, {"observation_kind": "observed_violation", "violation": "target C changed", "evidence": {}, "iterations": 0})
    assert violation.status == "fail"

    unbuildable = compare_cell(spec, {"observation_kind": "probe_unbuildable", "reason": "physical binding absent", "evidence": {}, "iterations": 0})
    assert unbuildable.status == "missing"

    infra = compare_cell(spec, {"observation_kind": "observed_pass", "evidence": evidence, "iterations": 1, "infrastructure_error": "scratch cluster exited"})
    assert infra.status == "missing"
    assert infra.infrastructure_errors

    forbidden_status = compare_cell(spec, {"status": "pass", "observation_kind": "observed_pass", "evidence": evidence, "iterations": 1})
    assert forbidden_status.status == "missing"
    assert forbidden_status.schema_errors

    variants_spec = CELLS_BY_ID["W5-02k-first-seal-scan-defer-and-seal"]
    variant_evidence = evidence_for(variants_spec.cell_id)
    missing_variant = compare_cell(variants_spec, {"observation_kind": "observed_pass", "evidence": variant_evidence, "iterations": 1, "variants": ["active_intent"]})
    assert missing_variant.status == "missing"
    assert missing_variant.missing_variants == ("clean",)
    complete_variant = compare_cell(variants_spec, {"observation_kind": "observed_pass", "evidence": variant_evidence, "evidence_ref": {"runner_ref": "narrow-variants"}, "iterations": 1, "variants": ["active_intent", "clean"]})
    assert complete_variant.status == "pass"

    required_na = compare_cell(spec, {"observation_kind": "not_applicable", "not_applicable_reason": "not allowed", "evidence": evidence, "iterations": 1})
    assert required_na.status == "missing"

    reference = CELLS_BY_ID["W5-03b3-nested-lazy-inertia-boundary"]
    reference_na = compare_cell(reference, {"observation_kind": "not_applicable", "not_applicable_reason": "nested surrogate not bound", "evidence": {}, "iterations": 0})
    assert reference_na.status == "not_applicable"
    assert reference_na.status != "pass"

    no_runner = compare_cell(spec, None)
    assert no_runner.status == "missing"
    assert no_runner.execution_state == "待实测"

    print("inventory_cells: 34")
    print("comparator_cases: pass/fail/missing/not_applicable/infrastructure/iterations/variants")
    print("NARROW TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
