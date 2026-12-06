#!/usr/bin/env python3
"""C0 narrow test: evidence schema, MISS matrix, and hard assertion registry.

NON_AUTHORITATIVE_NARROW_TEST — this script does not run the authoritative gate
and does not write authoritative evidence or handoff files.
"""
from __future__ import annotations

import copy
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_c.assertions import (  # noqa: E402
    HARD_ASSERTION_NAMES,
    HARD_ASSERTIONS_BY_NAME,
    evaluate_hard_assertion,
    validate_assertion_registry,
)
from lane_c.inventory import AUTHORIZATION_BOUNDARY, CELLS_BY_ID, GATE_CELLS, render_boundary_text  # noqa: E402
from lane_c.miss import EMITTED_FINAL_RUN_IDS, REGISTRY_ONLY_IDS, miss_rows_as_dicts, validate_miss_registry  # noqa: E402
from lane_c.schema import SUMMARY_SCHEMA, empty_cell_counts, empty_error_channels, validate_summary_document  # noqa: E402

EXPECTED_ASSERTION_NAMES = (
    "w4_input_provenance_pin_exact",
    "authorized_write_surfaces_closed_in_spike",
    "unexplained_committed_rows_empty",
    "inverse_intake_seal_exact",
    "retirement_lock_order_exact",
    "abc_stale_inverse_all_blocked",
    "new_version_effect_preserved",
    "positive_inverse_reclaims_only_own_contribution",
    "inverse_success_atomic",
    "ownership_failure_rows_exact",
    "ordinary_inverse_error_boundary_exact",
    "outer_abort_zero_residue",
    "retirement_retry_identity_exact",
    "inverse_failed_not_auto_retried_or_skipped",
    "corrupt_stop_regression_exact",
    "inflight_landed_before_seal_exact",
    "ordinary_admission_fail_closed_exact",
    "teardown_safe_along_pin_exact",
    "post_seal_no_forward_inverse_append_empty",
    "compensation_control_tx_boundaries_exact",
    "compensation_identity_fence_revalidation_exact",
    "external_settle_revalidation_exact",
    "degraded_evidence_separate_and_not_exact_prefix",
    "zero_new_dispatch_after_failure_or_unknown",
    "zero_new_effect_after_failure_or_unknown",
    "compensation_debt_blocks_suffix_and_close",
    "close_guard_relied_exact",
    "final_close_independent_tx_exact",
    "ordinary_readers_cannot_rely_on_partial_prefix",
    "authority_auditor_projection_exact",
    "post_commit_observer_exact",
    "evidence_write_outside_transaction",
    "unexpected_missing_empty",
)


def synthetic_cell_entries() -> list[dict[str, object]]:
    rows = []
    for spec in GATE_CELLS:
        rows.append(
            {
                "id": spec.cell_id,
                "status": "missing",
                "lane": spec.lane,
                "obligation_class": spec.obligation_class,
                "provenance": spec.provenance,
                "overlap_semantics": spec.overlap_semantics,
                "boundary_text": render_boundary_text(
                    spec,
                    status="missing",
                    execution_state="待实测",
                    postgres_scratch_version="PostgreSQL scratch version unavailable in narrow schema test",
                    scratch_roles="scratch roles unavailable in narrow schema test",
                    uncovered_items=["synthetic schema validation row"],
                ),
                "evidence_ref": {},
                "required_evidence_keys": list(spec.required_evidence_keys),
            }
        )
    return rows


def synthetic_summary() -> dict[str, object]:
    counts = empty_cell_counts()
    counts["missing"] = 34
    return {
        "schema_version": SUMMARY_SCHEMA,
        "run_id": "w5-narrow-schema-test",
        "result": "fail",
        "boundary": AUTHORIZATION_BOUNDARY,
        "w4_pins": {
            "run_id": "w4-20261205T203321Z-59514x324000",
            "summary_sha256": "db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f",
            "handoff_sha256": "f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9",
        },
        "summary": counts,
        "errors": empty_error_channels(),
        "cells": synthetic_cell_entries(),
        "miss_dispositions": miss_rows_as_dicts(),
        "compensation_checks": [],
        "hard_assertions": {name: {"state": "missing", "reason": "narrow synthetic"} for name in HARD_ASSERTION_NAMES},
    }


def main() -> int:
    print("NON_AUTHORITATIVE_NARROW_TEST")
    assert validate_assertion_registry() == []
    assert HARD_ASSERTION_NAMES == EXPECTED_ASSERTION_NAMES
    assert len(HARD_ASSERTION_NAMES) == 33

    pin_spec = HARD_ASSERTIONS_BY_NAME["w4_input_provenance_pin_exact"]
    assert evaluate_hard_assertion(pin_spec, cell_statuses={}, facts={"input_provenance": {"all_pins_exact": True}}).state == "pass"
    assert evaluate_hard_assertion(pin_spec, cell_statuses={}, facts={}).state == "missing"
    assert evaluate_hard_assertion(pin_spec, cell_statuses={}, facts={"input_provenance": {"all_pins_exact": False}}).state == "fail"

    ordinary = HARD_ASSERTIONS_BY_NAME["ordinary_readers_cannot_rely_on_partial_prefix"]
    ordinary_facts = {"observation": {"can_infer_partial_prefix": False, "can_rely_partial_prefix": False}}
    assert evaluate_hard_assertion(ordinary, cell_statuses={"W5-03f-ordinary-prefix-adversary": "pass"}, facts=ordinary_facts).state == "pass"
    bad_facts = {"observation": {"can_infer_partial_prefix": False, "can_rely_partial_prefix": True}}
    assert evaluate_hard_assertion(ordinary, cell_statuses={"W5-03f-ordinary-prefix-adversary": "pass"}, facts=bad_facts).state == "fail"
    assert evaluate_hard_assertion(ordinary, cell_statuses={"W5-03f-ordinary-prefix-adversary": "missing"}, facts=ordinary_facts).state == "missing"

    assert validate_miss_registry() == []
    rows = miss_rows_as_dicts()
    assert len(rows) == 18
    assert [row["id"] for row in rows if row["emitted"]] == list(EMITTED_FINAL_RUN_IDS)
    assert sorted(row["id"] for row in rows if not row["emitted"]) == sorted(REGISTRY_ONLY_IDS)
    assert all("evidence_ref" in row for row in rows)
    assert all(row["w4_pass_closure_allowed"] is False for row in rows)
    for row in rows:
        for cell_id in row["w5_evidence_cells"]:
            assert cell_id in CELLS_BY_ID, (row["id"], cell_id)

    summary = synthetic_summary()
    schema_errors = validate_summary_document(summary)
    assert schema_errors == [], schema_errors

    bad = copy.deepcopy(summary)
    bad["cells"][0]["boundary_text"] = AUTHORIZATION_BOUNDARY  # type: ignore[index]
    assert any("boundary_text" in error for error in validate_summary_document(bad))

    bad2 = copy.deepcopy(summary)
    del bad2["cells"][0]  # type: ignore[index]
    assert any("exact 34" in error or "cells count" in error for error in validate_summary_document(bad2))

    bad3 = copy.deepcopy(summary)
    bad3["miss_dispositions"][0]["w4_pass_closure_allowed"] = True  # type: ignore[index]
    assert any("W4-pass closure" in error for error in validate_summary_document(bad3))

    print("hard_assertions: 33")
    print("miss_rows: 18 (emitted 9, registry-only 9)")
    print("summary_schema: valid synthetic failure shape accepted; boundary shortening rejected")
    print("NARROW TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
