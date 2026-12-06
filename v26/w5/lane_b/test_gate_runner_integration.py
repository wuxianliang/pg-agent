#!/usr/bin/env python3
"""Lane B narrow test: gate runner registration and observation contract.

NON_AUTHORITATIVE_NARROW_TEST — executes Lane B runners only in disposable
scratch clusters and compares their in-memory observations.  It does not run or
claim the authoritative W5 gate and writes no evidence/handoff artifact.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_b.gate_runners import LANE_B_CELL_IDS, register_w5_runners  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402
from v26.w5.lane_c.comparator import compare_cell  # noqa: E402
from v26.w5.lane_c.inventory import CELLS_BY_ID  # noqa: E402
from v26.w5.lane_c.registry import CellRunnerRegistry  # noqa: E402

EXPECTED_CELLS = (
    "W5-CS-01-intent-seal-defer",
    "W5-CS-02-planned-duplicate-adopt-conflict",
    "W5-CS-03-control-fence-revalidation",
    "W5-CS-04-success-settle-atomic",
    "W5-CS-05-conditional-rejected-no-consume",
    "W5-CS-06-explicit-failure-zero-new",
    "W5-CS-07-unknown-reconcile-original",
    "W5-CS-08-settle-response-lost-adopt",
    "W5-CS-09-degraded-audit-separated",
    "W5-CS-10-pre-dispatch-crash-same-attempt",
)

COMPENSATION_ROW_KEYS = {"identity", "send_counter_delta", "new_effect_count", "zero_new_dispatch"}


def present(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (dict, list, tuple, set)):
        return bool(value)
    return True


def main(t) -> None:
    registry = CellRunnerRegistry()
    register_w5_runners(registry, {})
    t.check(
        "gate_runner_registration",
        "Lane B registers exactly the ten inventory cells owned by lane B in inventory order",
        registry.registered_cell_ids() == EXPECTED_CELLS == LANE_B_CELL_IDS
        and all(CELLS_BY_ID[cell_id].lane == "B" for cell_id in registry.registered_cell_ids()),
        registered=list(registry.registered_cell_ids()),
        expected=list(EXPECTED_CELLS),
    )

    evidence_root = Path("v26/w5/evidence")
    handoff_root = Path("v26/w5/handoff")
    before_artifacts = {
        "evidence": sorted(item.name for item in evidence_root.iterdir()) if evidence_root.exists() else [],
        "handoff": sorted(item.name for item in handoff_root.iterdir()) if handoff_root.exists() else [],
    }
    connections = []
    context = {"run_id": "w5-lane-b-narrow-runner-contract", "register_connection": connections.append}
    results = {}
    contract_failures = {}
    for cell_id in EXPECTED_CELLS:
        registration = registry.get(cell_id)
        raw = registration.runner(context) if registration else None
        results[cell_id] = raw
        failures = []
        if not isinstance(raw, dict):
            failures.append("runner did not return an object")
            continue
        for forbidden in ("status", "pass", "fail", "facts"):
            if forbidden in raw:
                failures.append(f"forbidden field {forbidden}")
        spec = CELLS_BY_ID[cell_id]
        evidence = raw.get("evidence") if isinstance(raw.get("evidence"), dict) else {}
        missing_keys = [key for key in spec.required_evidence_keys if key not in evidence or not present(evidence[key])]
        if missing_keys:
            failures.append("missing evidence keys " + ",".join(missing_keys))
        missing_variants = [variant for variant in spec.required_variants if variant not in set(raw.get("variants") or [])]
        if missing_variants:
            failures.append("missing variants " + ",".join(missing_variants))
        if not raw.get("evidence_ref"):
            failures.append("empty evidence_ref")
        if raw.get("iterations") != spec.minimum_iterations:
            failures.append(f"iterations {raw.get('iterations')!r} != {spec.minimum_iterations!r}")
        for row in raw.get("compensation_checks") or []:
            if not isinstance(row, dict) or not COMPENSATION_ROW_KEYS.issubset(row):
                failures.append("compensation check row missing required keys")
                break
        try:
            json.dumps(raw, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError) as exc:
            failures.append(f"not JSON serializable: {type(exc).__name__}")
        comparison = compare_cell(spec, raw, runner_origin="lane_b_narrow")
        if raw.get("observation_kind") != "observed_pass":
            failures.append(f"observation_kind {raw.get('observation_kind')!r}")
        if comparison.status != "pass":
            failures.append(f"in-memory comparator did not accept complete observation: {comparison.status}: {comparison.reason}")
        if failures:
            contract_failures[cell_id] = failures

    t.check(
        "gate_runner_observations",
        "all ten Lane B runners return complete non-authoritative observations satisfying Lane C comparator shape",
        contract_failures == {},
        contract_failures=contract_failures,
        observed_kinds={cell_id: raw.get("observation_kind") for cell_id, raw in results.items() if isinstance(raw, dict)},
    )
    t.check(
        "gate_runner_observations",
        "runner evidence refs carry Lane B origin, catalog reference, digest, and scratch/fake provenance boundary",
        all(
            isinstance(raw, dict)
            and raw.get("evidence_ref", {}).get("runner") == "lane_b:v26/w5/lane_b/gate_runners.py"
            and raw.get("evidence_ref", {}).get("fixture_catalog") == "v26/w5/fixtures/catalog.json"
            and len(raw.get("evidence_ref", {}).get("evidence_sha256", "")) == 64
            and "fake_executor_spike" in raw.get("evidence_ref", {}).get("evidence_origin_boundary", "")
            for raw in results.values()
        ),
        evidence_ref_summary={
            cell_id: {key: raw.get("evidence_ref", {}).get(key) for key in ("runner", "fixture_catalog", "evidence_sha256")}
            for cell_id, raw in results.items()
            if isinstance(raw, dict)
        },
    )
    expected_variant_cells = {
        "W5-CS-01-intent-seal-defer": ["active_intent", "clean", "non_unloading_guard"],
        "W5-CS-02-planned-duplicate-adopt-conflict": ["same_full_identity", "mismatched_input_hash_or_stale_fence"],
        "W5-CS-03-control-fence-revalidation": ["valid_current_fence", "invalid_stale_fence_or_input_hash"],
        "W5-CS-05-conditional-rejected-no-consume": ["conditional_rejected", "stale_fence_rejected"],
    }
    variant_reporting_ok = all(
        results[cell_id]["variants"] == expected
        and results[cell_id]["evidence"]["variant_reporting"]["measurement_status"] == "complete"
        and results[cell_id]["evidence"]["variant_reporting"]["static_labels_used"] is False
        and results[cell_id]["evidence"]["variant_reporting"]["reported_from_executed_driver_evidence"] is True
        for cell_id, expected in expected_variant_cells.items()
    ) and all(
        results[cell_id]["variants"] == []
        and results[cell_id]["evidence"]["variant_reporting"]["measurement_status"] == "not_applicable_no_inventory_variants"
        for cell_id in EXPECTED_CELLS
        if cell_id not in expected_variant_cells
    )
    cs01_guard = results["W5-CS-01-intent-seal-defer"]["evidence"]["episode_state_guard"]
    t.check(
        "gate_runner_observations",
        "variants are derived from executed driver evidence and CS-01 guard facts are measured or structurally absent, never synthesized",
        variant_reporting_ok
        and all(
            row["no_synthesized_expected_values"] is True
            and row["measurement_status"] in {"sql_result_field_measured", "sql_result_field_absent_auditor_episode_rows_measured"}
            and isinstance(row["auditor_episode_before"], dict)
            and isinstance(row["auditor_episode_after"], dict)
            for row in cs01_guard.values()
        ),
        variant_reporting={cell_id: results[cell_id]["evidence"]["variant_reporting"] for cell_id in expected_variant_cells},
        cs01_guard=cs01_guard,
    )

    cs03 = results["W5-CS-03-control-fence-revalidation"]["evidence"]
    cs04 = results["W5-CS-04-success-settle-atomic"]["evidence"]
    cs05 = results["W5-CS-05-conditional-rejected-no-consume"]["evidence"]
    cs06 = results["W5-CS-06-explicit-failure-zero-new"]["evidence"]
    cs07 = results["W5-CS-07-unknown-reconcile-original"]["evidence"]
    cs08 = results["W5-CS-08-settle-response-lost-adopt"]["evidence"]
    cs09 = results["W5-CS-09-degraded-audit-separated"]["evidence"]
    zero_and_suffix_ok = (
        cs03["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"]["measurement_status"] == "measured"
        and cs03["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"]["txid_ordering"]["claimed_before_dispatched"] is True
        and cs04["settle_transaction_boundary_evidence"]["same_transaction_xid"] is True
        and all(
            row["zero_new_effect"]["effect_target_digest_equal"] is True
            and row["zero_new_effect"]["inverse_ledger_digest_equal"] is True
            and row["zero_new_effect"]["local_projection_digest_equal"] is True
            and row["positional_suffix_attempt"]["physically_constructed"] is True
            and row["positional_suffix_attempt"]["blocked"] is True
            for row in cs05["variants_detail"].values()
        )
        and cs06["zero_new_effect"]["effect_target_digest_equal"] is True
        and cs06["positional_suffix_attempt"]["physically_constructed"] is True
        and cs06["positional_suffix_attempt"]["blocked"] is True
        and cs07["zero_new_effect"]["auditor_measurement"]["effect_target_digest_equal"] is True
        and cs07["positional_suffix_attempt"]["physically_constructed"] is True
        and cs07["positional_suffix_attempt"]["blocked"] is True
        and cs08["zero_new_effect"]["inverse_ledger_digest_equal"] is True
        and cs09["zero_new_effect"]["inverse_ledger_digest_equal"] is True
        and cs09["positional_suffix_attempt"]["physically_constructed"] is True
        and cs09["positional_suffix_attempt"]["blocked"] is True
    )
    t.check(
        "gate_runner_observations",
        "independent auditor txids, before/after zero-new-effect digests, and physical positional suffix probes are present",
        zero_and_suffix_ok,
        cs03_commit_evidence=cs03["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"],
        cs04_settle_txids=cs04["settle_transaction_boundary_evidence"]["txids"],
        cs05_suffix={name: {"blocked": row["positional_suffix_attempt"]["blocked"], "outcome": row["positional_suffix_attempt"]["outcome"], "construct_id": row["positional_suffix_attempt"]["construct_id"]} for name, row in cs05["variants_detail"].items()},
        cs06_suffix={"blocked": cs06["positional_suffix_attempt"]["blocked"], "outcome": cs06["positional_suffix_attempt"]["outcome"], "construct_id": cs06["positional_suffix_attempt"]["construct_id"]},
        cs07_suffix={"blocked": cs07["positional_suffix_attempt"]["blocked"], "outcome": cs07["positional_suffix_attempt"]["outcome"], "construct_id": cs07["positional_suffix_attempt"]["construct_id"]},
        cs09_suffix={"blocked": cs09["positional_suffix_attempt"]["blocked"], "outcome": cs09["positional_suffix_attempt"]["outcome"], "construct_id": cs09["positional_suffix_attempt"]["construct_id"]},
    )

    cs10 = results["W5-CS-10-pre-dispatch-crash-same-attempt"]["evidence"]
    t.check(
        "gate_runner_observations",
        "CS-10 zero-new-dispatch is externally checkable from auditor intent/control rows, not inferred only from send_counter",
        cs10["zero_new_dispatch"]["positive_crash_window"]["new_dispatched_event_count"] == 0
        and cs10["zero_new_dispatch"]["positive_crash_window"]["new_intent_row_count"] == 0
        and cs10["zero_new_dispatch"]["positive_crash_window"]["compensation_intent_digest_equal"] is True
        and cs10["zero_new_dispatch"]["positive_crash_window"]["control_event_digest_equal"] is True
        and cs10["zero_new_dispatch"]["resume_window"]["legitimate_resume_dispatch_event_delta"] == 1
        and cs10["zero_new_dispatch"]["resume_window"]["duplicate_dispatched_event_count_after_resume"] == 0
        and cs10["revalidation_failure"]["zero_new_dispatch"]["new_dispatched_event_count"] == 0,
        zero_new_dispatch=cs10["zero_new_dispatch"],
    )

    t.check(
        "gate_runner_registration",
        "runner execution does not write authoritative evidence or handoff artifacts directly",
        {
            "evidence": sorted(item.name for item in evidence_root.iterdir()) if evidence_root.exists() else [],
            "handoff": sorted(item.name for item in handoff_root.iterdir()) if handoff_root.exists() else [],
        }
        == before_artifacts,
        before_artifacts=before_artifacts,
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_gate_runner_integration", main))
