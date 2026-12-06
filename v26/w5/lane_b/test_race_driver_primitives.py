#!/usr/bin/env python3
"""Lane B narrow test: reusable in-flight reader/lock race primitives.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch database only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch, seed_episode  # noqa: E402
from v26.w5.lane_b.race_drivers import (  # noqa: E402
    run_inflight_share_drain_pair,
    run_provider_state_rejection_schedule,
    run_retire_requested_root_gap,
)
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402


def main(t) -> None:
    with W5Scratch(prefix="v26-w5b-test-race-") as scratch:
        fixture_conn = scratch.connect("w5_fixture", "w5b_race_fx")
        seed_episode(
            fixture_conn,
            "F-w5b-race",
            "epX-w5b-race",
            state="Active",
            retire_requested=False,
            sealed=False,
        )
        pair = run_inflight_share_drain_pair(scratch, fiber="F-w5b-race", episode="epX-w5b-race", timeout_s=3.0)
        root_gap = run_retire_requested_root_gap(scratch, fixture_conn, stem="narrow")
        state_schedule = run_provider_state_rejection_schedule(scratch, fixture_conn, stem="narrow")

    commit = pair["variants"]["commit_holder"]
    rollback = pair["variants"]["rollback_holder"]
    checks = {row["id"]: row for row in pair["contract_checks"]}
    t.check(
        "inflight_reader_race_primitives",
        "paired COMMIT and ROLLBACK holder variants both execute and report contract checks",
        set(pair["variants"]) == {"commit_holder", "rollback_holder"} and all(row["ok"] for row in pair["contract_checks"]),
        variants=sorted(pair["variants"]),
        contract_checks=pair["contract_checks"],
    )
    t.check(
        "inflight_reader_race_primitives",
        "holder FOR SHARE causes waiter FOR UPDATE to wait on the controlled single-row schedule in both variants",
        commit["wait_edge"]["edge"]["attribution"] != "missing"
        and rollback["wait_edge"]["edge"]["attribution"] != "missing"
        and commit["wait_edge"]["edge"]["waiter_blocking_pids_include_holder"] is True
        and rollback["wait_edge"]["edge"]["waiter_blocking_pids_include_holder"] is True,
        commit_attribution=commit["wait_edge"]["edge"]["attribution"],
        rollback_attribution=rollback["wait_edge"]["edge"]["attribution"],
        commit_blocking=commit["wait_edge"]["edge"]["waiter_blocking_pids_include_holder"],
        rollback_blocking=rollback["wait_edge"]["edge"]["waiter_blocking_pids_include_holder"],
    )
    t.check(
        "inflight_reader_race_primitives",
        "backend coordinates, declared lock modes, release outcomes, and thread completion are recorded",
        commit["lock_holder_coordinates"]["holder"]["declared_lock_mode"] == "FOR SHARE"
        and commit["lock_holder_coordinates"]["waiter"]["declared_lock_mode"] == "FOR UPDATE"
        and commit["release_outcome_detail"]["holder"]["release_ok"] is True
        and rollback["release_outcome_detail"]["holder"]["release_ok"] is True
        and commit["release_outcome_detail"]["holder"]["thread_finished"] is True
        and rollback["release_outcome_detail"]["holder"]["thread_finished"] is True,
        commit_holder={key: commit["release_outcome_detail"]["holder"].get(key) for key in ("lock_ok", "release_ok", "thread_finished")},
        rollback_holder={key: rollback["release_outcome_detail"]["holder"].get(key) for key in ("lock_ok", "release_ok", "thread_finished")},
    )
    t.check(
        "inflight_reader_race_primitives",
        "post-drain seal scan rows and landed rows show COMMIT landing and ROLLBACK zero residue",
        commit["seal_scan_rows"]["active_acquire_count"] == 0
        and commit["seal_scan_rows"]["active_compensation_count"] == 0
        and [row["kind"] for row in commit["landed_rows"]] == ["inverse_ledger", "effect_target"]
        and commit["seal_scan_rows"]["inverse_ledger_count"] == 1
        and commit["seal_scan_rows"]["effect_target_count"] == 1
        and rollback["landed_rows"] == [],
        commit_seal_scan=commit["seal_scan_rows"],
        rollback_seal_scan=rollback["seal_scan_rows"],
        commit_landed_rows=commit["landed_rows"],
        rollback_landed_rows=rollback["landed_rows"],
    )
    t.check(
        "inflight_reader_race_primitives",
        "Lane A runtime forward-write adapter is the preferred physical binding and fixture writes are not used as runtime evidence",
        commit["runtime_binding_gap"]["present"] is False
        and rollback["runtime_binding_gap"]["present"] is False
        and commit["runtime_binding"]["lane_a_runtime_entrypoint_adapter_supplied"] is True
        and rollback["runtime_binding"]["lane_a_runtime_entrypoint_adapter_supplied"] is True
        and commit["runtime_binding"]["entrypoint"] == "w5spike.w5ordinary_forward_write"
        and commit["runtime_binding_gap"]["direct_fixture_writes_used_as_runtime"] is False,
        commit_gap=commit["runtime_binding_gap"],
        rollback_gap=rollback["runtime_binding_gap"],
    )

    t.check(
        "reader_race_primitives",
        "Active provider with retire_requested root gap rejects closed with zero forward rows",
        root_gap["contract_checks"][0]["ok"] is True
        and root_gap["contract_checks"][1]["ok"] is True
        and root_gap["provider_state"] == "Active"
        and root_gap["rejection_class"] == "provider_retiring"
        and root_gap["zero_write_delta"]["measured"] == {"forward_inverse_rows": 0, "effect_rows": 0}
        and root_gap["zero_write_delta"]["row_level_zero_write"]["forward_inverse_rows_digest_equal"] is True
        and root_gap["zero_write_delta"]["row_level_zero_write"]["effect_rows_digest_equal"] is True
        and root_gap["root_gap_input_evidence"]["retire_request_committed"] is True
        and root_gap["root_gap_input_evidence"]["target_flip_committed"] is True
        and root_gap["root_gap_input_evidence"]["target_flip_after_retire_request_by_xmin"] is True
        and root_gap["root_gap_input_evidence"]["lifecycle_transition_not_committed"] is True
        and root_gap["root_gap_input_evidence"]["after_target_flip"]["episode"]["lifecycle_state"] == "Active"
        and root_gap["root_gap_input_evidence"]["after_target_flip"]["episode"]["retire_requested"] == "t"
        and root_gap["root_gap_input_evidence"]["after_target_flip"]["target"]["target_version"] == "2",
        root_gap={
            "outcome": root_gap["result"].get("outcome"),
            "provider_state": root_gap["provider_state"],
            "rejection_class": root_gap["rejection_class"],
            "measured": root_gap["zero_write_delta"]["measured"],
            "input_evidence": {
                "retire_request_committed": root_gap["root_gap_input_evidence"]["retire_request_committed"],
                "target_flip_committed": root_gap["root_gap_input_evidence"]["target_flip_committed"],
                "target_flip_after_retire_request_by_xmin": root_gap["root_gap_input_evidence"]["target_flip_after_retire_request_by_xmin"],
                "lifecycle_transition_not_committed": root_gap["root_gap_input_evidence"]["lifecycle_transition_not_committed"],
            },
        },
    )
    t.check(
        "reader_race_primitives",
        "Unloading, Closed, and absent provider variants return correct rejection classes with zero forward rows",
        all(row["ok"] for row in state_schedule["contract_checks"])
        and sorted(state_schedule["variants"]) == ["absent", "closed", "unloading"],
        contract_checks=state_schedule["contract_checks"],
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_race_driver_primitives", main))
