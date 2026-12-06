#!/usr/bin/env python3
"""Lane B narrow test: post-dispatch unknown reconciles only the original identity.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch database only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch  # noqa: E402
from v26.w5.lane_b.drivers import drive_unknown_reconcile_original, failed_checks  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402


def main(t) -> None:
    with W5Scratch(prefix="v26-w5b-test-unknown-") as scratch:
        evidence = drive_unknown_reconcile_original(
            scratch.connect("w5_fixture", "w5b_unknown_fx"),
            scratch.connect("w5_owner", "w5b_unknown_owner"),
            scratch.connect("w5_auditor", "w5b_unknown_auditor"),
        )

    spec = evidence["spec"]
    reconcile_result = evidence["reconcile_tx"]["result"] or {}
    identity = evidence["reconcile_identity"]
    debt = evidence["debt"]
    t.check(
        "post_dispatch_unknown_reconcile_original",
        "driver contract checks are all satisfied",
        failed_checks(evidence) == [],
        failed_checks=failed_checks(evidence),
    )
    t.check(
        "post_dispatch_unknown_reconcile_original",
        "drop_receipt crash window leaves no terminal receipt after exactly one fake send",
        evidence["invocation"]["receipt"] is None
        and evidence["invocation"]["executor_after"]["send_counter"] == 1
        and evidence["invocation"]["executor_delta"]["send_counter_delta"] == 1,
        executor_after={
            "send_counter": evidence["invocation"]["executor_after"]["send_counter"],
            "invocation_index": evidence["invocation"]["executor_after"]["invocation_index"],
            "effect_log_position": evidence["invocation"]["executor_after"]["effect_log_position"],
        },
        crash_window=evidence["invocation"]["receipt"] is None and evidence["chain"]["dispatch_tx"]["commit_ok"],
    )
    t.check(
        "post_dispatch_unknown_reconcile_original",
        "reconcile records unresolved unknown debt while inverse remains pending",
        reconcile_result.get("outcome") == "UNKNOWN_DEBT_MAINTAINED"
        and len(debt) == 1
        and debt[0]["debt_kind"] == "unknown"
        and debt[0]["status"] == "unresolved"
        and evidence["ledger"]["status"] == "pending",
        outcome=reconcile_result.get("outcome"),
        debt=debt,
        ledger_status=evidence["ledger"]["status"],
    )
    t.check(
        "post_dispatch_unknown_reconcile_original",
        "reconcile binds the original inverse/execution identity only",
        identity["inverse_identity"]["fiber_id"] == spec["fiber_id"]
        and identity["inverse_identity"]["episode_id"] == spec["episode_id"]
        and identity["inverse_identity"]["seq"] == spec["seq"]
        and identity["execution_id"] == spec["execution_id"]
        and identity["attempt"] == spec["attempt"],
        reconcile_identity=identity,
        expected={
            "fiber_id": spec["fiber_id"],
            "episode_id": spec["episode_id"],
            "seq": spec["seq"],
            "execution_id": spec["execution_id"],
            "attempt": spec["attempt"],
        },
    )
    t.check(
        "post_dispatch_unknown_reconcile_original",
        "before/after auditor snapshots prove zero effect-core drift and the lower-seq PG-native suffix is physically blocked",
        evidence["zero_new_effect"]["auditor_measurement"]["effect_target_digest_equal"] is True
        and evidence["zero_new_effect"]["auditor_measurement"]["inverse_ledger_digest_equal"] is True
        and evidence["zero_new_effect"]["auditor_measurement"]["local_projection_digest_equal"] is True
        and evidence["positional_suffix_attempt"]["physically_constructed"] is True
        and evidence["positional_suffix_attempt"]["blocked"] is True
        and evidence["positional_suffix_attempt"]["no_consumption"] is True
        and evidence["positional_suffix_attempt"]["after_inverse_row"]["status"] == "pending",
        auditor_measurement=evidence["zero_new_effect"]["auditor_measurement"],
        positional_suffix_attempt={
            "outcome": evidence["positional_suffix_attempt"]["outcome"],
            "construct_id": evidence["positional_suffix_attempt"]["construct_id"],
            "blocked": evidence["positional_suffix_attempt"]["blocked"],
            "debt_specific_block_measured": evidence["positional_suffix_attempt"]["debt_specific_block_measured"],
            "honest_limitation": evidence["positional_suffix_attempt"]["honest_limitation"],
        },
    )
    t.check(
        "post_dispatch_unknown_reconcile_original",
        "reconcile audit control/receipt rows are independently xid-correlated",
        evidence["reconcile_transaction_boundary_evidence"]["measurement_status"] == "measured"
        and evidence["reconcile_transaction_boundary_evidence"]["same_transaction_xid"] is True,
        reconcile_txids=evidence["reconcile_transaction_boundary_evidence"]["txids"],
    )
    t.check(
        "post_dispatch_unknown_reconcile_original",
        "no redispatch, no new attempt, no next consumption, and zero new fake effect occur",
        evidence["dispatch_count_delta"]["reconcile_window"] == 0
        and evidence["dispatch_count_delta"]["redispatch_probe_window"] == 0
        and evidence["attempt_count"] == 1
        and evidence["zero_new_effect"]["next_seq_consumed"] is False
        and evidence["zero_new_effect"]["fake_executor_reconcile_window"]["effect_log_delta"] == 0
        and evidence["compensation_checks"][0]["zero_new_dispatch"] is True,
        dispatch_count_delta=evidence["dispatch_count_delta"],
        attempt_count=evidence["attempt_count"],
        zero_new_effect={
            "next_seq_consumed": evidence["zero_new_effect"]["next_seq_consumed"],
            "fake_executor_reconcile_window": evidence["zero_new_effect"]["fake_executor_reconcile_window"],
        },
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_post_dispatch_unknown", main))
