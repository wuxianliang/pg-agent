#!/usr/bin/env python3
"""C1 narrow test: W5-03b admission/root-gap rejection observation probes."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.control import W5Scratch  # noqa: E402
from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.comparator import compare_cell  # noqa: E402
from lane_c.inventory import CELLS_BY_ID  # noqa: E402
from lane_c.observation_probes import run_w5_03b1, run_w5_03b2, run_w5_03b3  # noqa: E402

B1 = "W5-03b1-retire-requested-root-gap-rejected"
B2 = "W5-03b2-unloading-closed-absent-rejected"
B3 = "W5-03b3-nested-lazy-inertia-boundary"
ROOT_KEYS = {"observation_kind", "evidence", "evidence_ref", "iterations", "variants", "mechanical_checks"}


def main(t) -> None:
    with W5Scratch(prefix="v26-w5c-test-c1-admission-") as scratch:
        registered = []
        context = {"run_id": "w5-c1-narrow-admission", "lane_c_shared_scratch": scratch, "register_connection": registered.append}
        b1 = run_w5_03b1(context)
        b2 = run_w5_03b2(context)
    b3 = run_w5_03b3({"run_id": "w5-c1-narrow-admission"})

    t.check("b1_runner_contract", "root-gap runner returns observed_pass with strict output shape", set(b1) == ROOT_KEYS and b1["observation_kind"] == "observed_pass", root_keys=sorted(b1), kind=b1.get("observation_kind"))
    c1 = compare_cell(CELLS_BY_ID[B1], b1)
    t.check("b1_comparator", "root-gap evidence is independently complete", c1.status == "pass", status=c1.status, reason=c1.reason)
    snap = b1["evidence"]["snapshot_fields"]
    measured = b1["evidence"]["zero_write_delta"]
    flip = b1["evidence"]["target_flip_input_evidence"]
    t.check(
        "b1_physical_gap",
        "committed retire request and target generation flip with Active lifecycle reject fail-closed with zero writes",
        snap["provider_lifecycle"] == "Active"
        and snap["retire_requested"] is True
        and snap["single_statement_snapshot"] is True
        and b1["evidence"]["reject_receipt"]["rejection_class"] == "provider_retiring"
        and flip["before_generation"]["owner_effect_id"] != flip["after_generation"]["owner_effect_id"]
        and flip["target_snapshot_before_flip"]["rows"][0]["target_version"] == "4"
        and flip["target_snapshot_after_flip"]["rows"][0]["target_version"] == "5"
        and flip["target_snapshot_after_flip"]["rows"][0]["owner_effect_id"] == "eGenC-w5c"
        and flip["evidence_origin"] == "fixture_injected"
        and measured["measured_zero"] is True,
        snapshot_fields=snap,
        zero=measured,
    )

    t.check("b2_runner_contract", "state rejection runner returns observed_pass", set(b2) == ROOT_KEYS and b2["observation_kind"] == "observed_pass", kind=b2.get("observation_kind"))
    c2 = compare_cell(CELLS_BY_ID[B2], b2)
    expected = {"unloading": "provider_retiring", "closed": "provider_unavailable", "absent": "provider_unavailable"}
    t.check(
        "b2_variants",
        "Unloading/Closed/absent variants reject with exact classes and measured zero write deltas",
        c2.status == "pass" and b2["variants"] == ["unloading", "closed", "absent"] and b2["evidence"]["rejection_class"] == expected and all(row["measured_zero"] is True for row in b2["evidence"]["zero_write_delta"].values()),
        comparator_status=c2.status,
        rejection_class=b2["evidence"]["rejection_class"],
    )

    t.check(
        "b3_reference_not_applicable",
        "nested lazy surrogate is explicitly not_applicable without weakening root rejection",
        b3["observation_kind"] == "not_applicable"
        and "outside the minimal W5 spike" in b3["not_applicable_reason"]
        and set(b3["evidence"]) >= {"captured_pin_digest", "provider_state", "admission_decision"}
        and compare_cell(CELLS_BY_ID[B3], b3).status == "not_applicable",
        reason=b3.get("not_applicable_reason"),
        comparator_status=compare_cell(CELLS_BY_ID[B3], b3).status,
    )
    forbidden = {"status", "pass", "fail", "facts"}
    t.check("runner_forbidden_fields", "no runner emits authoritative status/pass/fail/facts", not any(forbidden & set(row) for row in (b1, b2, b3)), b1_keys=sorted(b1), b2_keys=sorted(b2), b3_keys=sorted(b3))
    t.check("connection_closure", "all admission probe connections registered and closed", bool(registered) and all(conn.closed for conn in registered), registered=len(registered))


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c1_admission_rejections", main))
