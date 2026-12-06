#!/usr/bin/env python3
"""C2 narrow test: gate-owned fact derivation coverage and hard-assertion semantics."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.assertions import evaluate_hard_assertions  # noqa: E402
from lane_c.facts import FACT_DERIVATION_VERSION, derive_gate_facts  # noqa: E402

CS09 = "W5-CS-09-degraded-audit-separated"


def raw_cs09(**overrides):
    zero = {"effect_target_digest_equal": True, "inverse_ledger_digest_equal": True, "local_projection_digest_equal": True}
    evidence = {
        "degraded_row": {"projection_only": "t", "evidence_origin": "fixture_injected", "degraded_kind": "compensated_unknown"},
        "exact_consumed_count": 0,
        "ledger": {"status": "pending", "consumed_receipt_id": None},
        "close_tx": {"result": {"outcome": "CLOSE_BLOCKED"}},
        "zero_new_effect": zero,
    }
    evidence.update(overrides)
    return {CS09: {"observation_kind": "observed_pass", "evidence": evidence, "evidence_ref": {}, "iterations": 1, "variants": ["unknown"]}}


def main(t) -> None:
    audit = {"audit_complete": True, "unauthorized_committed_rows": [], "unapproved_write_surfaces": [], "unexplained_committed_rows": [], "limitations": []}
    positive = derive_gate_facts(raw_by_cell=raw_cs09(), write_surface_audit=audit)
    t.check(
        "positive_degraded_derivation",
        "complete affirmative degraded evidence derives exact separation facts",
        positive["facts"]["compensation"]["degraded_evidence_separate"] is True and positive["facts"]["compensation"]["degraded_in_exact_prefix"] is False,
        derivation=positive["derivations"]["compensation.degraded_evidence_separate"],
    )
    t.check(
        "derivation_version_and_source_refs",
        "fact derivation records version and source-cell refs",
        positive["derivation_version"] == FACT_DERIVATION_VERSION and positive["derivations"]["compensation.degraded_evidence_separate"]["source_cells"] == [CS09],
    )

    negative = derive_gate_facts(raw_by_cell=raw_cs09(exact_consumed_count=1), write_surface_audit=audit)
    t.check(
        "negative_contradiction_not_omitted",
        "complete contradictory evidence emits false rather than omission or pass",
        negative["facts"]["compensation"]["degraded_evidence_separate"] is False,
        value=negative["derivations"]["compensation.degraded_evidence_separate"]["value"],
    )

    incomplete = derive_gate_facts(raw_by_cell={}, write_surface_audit=audit)
    comp = incomplete["facts"].get("compensation", {})
    t.check(
        "incomplete_coverage_omits_fact",
        "missing source evidence omits exactness fact instead of inventing true/false",
        "degraded_evidence_separate" not in comp and incomplete["derivations"]["compensation.degraded_evidence_separate"]["emitted"] is False,
        derivation=incomplete["derivations"]["compensation.degraded_evidence_separate"],
    )

    incomplete_audit = dict(audit, audit_complete=False, limitations=["synthetic incomplete connection coverage"])
    omitted_ws = derive_gate_facts(raw_by_cell={}, write_surface_audit=incomplete_audit)
    t.check(
        "incomplete_write_surface_omits_empty_lists",
        "incomplete connection coverage omits write-surface list facts rather than passing vacuously",
        "write_surfaces" not in omitted_ws["facts"] and omitted_ws["derivations"]["write_surfaces.unauthorized_committed_rows"]["emitted"] is False,
    )
    complete_ws = derive_gate_facts(raw_by_cell={}, write_surface_audit=audit)
    t.check(
        "complete_write_surface_measured_empty_lists",
        "complete write-surface audit may emit measured empty lists",
        complete_ws["facts"]["write_surfaces"]["unauthorized_committed_rows"] == [] and complete_ws["facts"]["write_surfaces"]["unapproved_write_surfaces"] == [] and complete_ws["facts"]["write_surfaces"]["unexplained_committed_rows"] == [],
    )

    pin_key = "w4_input_provenance_pin_exact"
    statuses = {pin_key: "pass"}
    absent = evaluate_hard_assertions(cell_statuses=statuses, facts={})[pin_key]
    false_case = evaluate_hard_assertions(cell_statuses=statuses, facts={"input_provenance": {"all_pins_exact": False}})[pin_key]
    true_case = evaluate_hard_assertions(cell_statuses=statuses, facts={"input_provenance": {"all_pins_exact": True}})[pin_key]
    t.check(
        "hard_evaluator_missing_fail_pass",
        "hard fact evaluator distinguishes absent, affirmative false, and positive true",
        absent.state == "missing" and false_case.state == "fail" and true_case.state == "pass",
        states={"absent": absent.state, "false": false_case.state, "true": true_case.state},
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c2_facts", main))
