#!/usr/bin/env python3
"""Lane B narrow test: compensation control fence/input revalidation.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch database only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch  # noqa: E402
from v26.w5.lane_b.drivers import drive_control_fence_revalidation, failed_checks  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402


def main(t) -> None:
    with W5Scratch(prefix="v26-w5b-test-controlrev-") as scratch:
        evidence = drive_control_fence_revalidation(
            scratch.connect("w5_fixture", "w5b_controlrev_fx"),
            scratch.connect("w5_owner", "w5b_controlrev_owner"),
            scratch.connect("w5_auditor", "w5b_controlrev_auditor"),
        )

    valid = evidence["fence_validation"]
    transitions = evidence["transition_count"]
    mutated = evidence["transactions"]["mutated_dispatch"]["result"] or {}
    stale = evidence["transactions"]["stale_dispatch"]["result"] or {}
    t.check(
        "stale_fence_control_revalidation",
        "driver contract checks are all satisfied",
        failed_checks(evidence) == [],
        failed_checks=failed_checks(evidence),
    )
    t.check(
        "stale_fence_control_revalidation",
        "valid current fence supports independent committed claim and dispatch control transactions",
        valid["valid_claim"] == "INTENT_CLAIMED"
        and valid["valid_dispatch"] == "INTENT_DISPATCHED"
        and transitions["valid_control_events"] == ["intent_planned", "control_claimed", "control_dispatched"]
        and evidence["control_tx_boundaries"]["valid_current_fence"]["external_io_inside_tx"] is False
        and evidence["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"]["measurement_status"] == "measured"
        and evidence["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"]["control_event_id_ordering"]["planned_before_claimed"] is True
        and evidence["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"]["control_event_id_ordering"]["claimed_before_dispatched"] is True
        and evidence["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"]["txid_ordering"]["planned_before_claimed"] is True
        and evidence["control_tx_boundaries"]["valid_current_fence"]["independent_control_event_commit_evidence"]["txid_ordering"]["claimed_before_dispatched"] is True,
        valid_claim=valid["valid_claim"],
        valid_dispatch=valid["valid_dispatch"],
        events=transitions["valid_control_events"],
        boundaries=evidence["control_tx_boundaries"]["valid_current_fence"],
    )
    t.check(
        "stale_fence_control_revalidation",
        "mutated input hash blocks the control transition with zero writes",
        valid["mutated_input_hash"] == "CONTROL_REVALIDATION_BLOCKED"
        and mutated.get("zero_write_delta") is True,
        outcome=valid["mutated_input_hash"],
        zero_write_delta=mutated.get("zero_write_delta"),
        reason=mutated.get("reason"),
    )
    t.check(
        "stale_fence_control_revalidation",
        "advanced current fence makes the old fencing token stale and blocks dispatch",
        valid["stale_fence"] == "CONTROL_REVALIDATION_BLOCKED"
        and stale.get("current_fencing_token") == 2
        and stale.get("presented_fencing_token") == 1
        and stale.get("new_dispatch_count") == 0
        and stale.get("transition_count_delta") == 0,
        outcome=valid["stale_fence"],
        current_fencing_token=stale.get("current_fencing_token"),
        presented_fencing_token=stale.get("presented_fencing_token"),
        new_dispatch_count=stale.get("new_dispatch_count"),
        transition_count_delta=stale.get("transition_count_delta"),
    )
    t.check(
        "stale_fence_control_revalidation",
        "blocked invalid control input leaves the row claimed with no outbound digest and no dispatch event",
        transitions["invalid_control_events"] == ["intent_planned", "control_claimed"]
        and transitions["invalid_final_status"] == "claimed",
        invalid_control_events=transitions["invalid_control_events"],
        invalid_final_status=transitions["invalid_final_status"],
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_control_revalidation", main))
