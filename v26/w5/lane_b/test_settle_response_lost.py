#!/usr/bin/env python3
"""Lane B narrow test: settle-response-lost adopts without duplicate effects.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch database only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch  # noqa: E402
from v26.w5.lane_b.drivers import drive_settle_response_lost_adopt, failed_checks  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402


def main(t) -> None:
    with W5Scratch(prefix="v26-w5b-test-lostsettle-") as scratch:
        evidence = drive_settle_response_lost_adopt(
            scratch.connect("w5_fixture", "w5b_lostsettle_fx"),
            scratch.connect("w5_owner", "w5b_lostsettle_owner"),
            scratch.connect("w5_auditor", "w5b_lostsettle_auditor"),
        )

    first = evidence["first_settle_tx"]["result"] or {}
    retry = evidence["retry_settle_tx"]["result"] or {}
    reconcile = evidence["reconcile_tx"]["result"] or {}
    settlement = json.loads(evidence["ledger"]["settlement"])
    t.check(
        "settle_response_lost_adopt",
        "driver contract checks are all satisfied",
        failed_checks(evidence) == [],
        failed_checks=failed_checks(evidence),
    )
    t.check(
        "settle_response_lost_adopt",
        "the first commit really settled successfully before the response is treated as lost",
        first.get("outcome") == "SUCCESS_SETTLED"
        and evidence["ledger"]["status"] == "consumed"
        and settlement.get("adopted_original_settlement") is False,
        first_outcome=first.get("outcome"),
        ledger_status=evidence["ledger"]["status"],
        settlement_adopted_original=settlement.get("adopted_original_settlement"),
    )
    t.check(
        "settle_response_lost_adopt",
        "same byte-equivalent identity retry and reconcile adopt the prior settlement",
        retry.get("outcome") == "ADOPT_PRIOR_SETTLEMENT"
        and reconcile.get("outcome") == "ADOPT_PRIOR_SETTLEMENT"
        and reconcile.get("adopted_original_settlement") is True,
        retry_outcome=retry.get("outcome"),
        reconcile_outcome=reconcile.get("outcome"),
        adopted_original_settlement=reconcile.get("adopted_original_settlement"),
    )
    t.check(
        "settle_response_lost_adopt",
        "adoption causes no fake invocation, redispatch, duplicate peer evidence, or duplicate projection",
        evidence["invocation_delta"] == 0
        and evidence["before_counts"] == evidence["after_counts"]
        and evidence["before_counts"]["peer"] == 1
        and evidence["before_counts"]["projection"] == 1
        and evidence["before_counts"]["dispatch_events"] == 1,
        invocation_delta=evidence["invocation_delta"],
        before_counts=evidence["before_counts"],
        after_counts=evidence["after_counts"],
        compensation_check=evidence["compensation_checks"][0],
    )
    t.check(
        "settle_response_lost_adopt",
        "first settle and reconcile audit writes have independent auditor xid correlation",
        evidence["prior_settlement_evidence"]["first_settle_transaction_boundary_evidence"]["measurement_status"] == "measured"
        and evidence["prior_settlement_evidence"]["first_settle_transaction_boundary_evidence"]["same_transaction_xid"] is True
        and evidence["reconcile_transaction_boundary_evidence"]["measurement_status"] == "measured"
        and evidence["reconcile_transaction_boundary_evidence"]["same_transaction_xid"] is True,
        settle_txids=evidence["prior_settlement_evidence"]["first_settle_transaction_boundary_evidence"]["txids"],
        reconcile_txids=evidence["reconcile_transaction_boundary_evidence"]["txids"],
    )
    t.check(
        "settle_response_lost_adopt",
        "retry/reconcile zero-new-effect is measured by before/after auditor effect, inverse, and projection digests",
        evidence["zero_new_effect"]["effect_target_digest_equal"] is True
        and evidence["zero_new_effect"]["inverse_ledger_digest_equal"] is True
        and evidence["zero_new_effect"]["local_projection_digest_equal"] is True
        and evidence["zero_new_effect"]["inverse_consumed_count_delta"] == 0
        and evidence["zero_new_effect"]["local_projection_row_count_delta"] == 0,
        zero_new_effect=evidence["zero_new_effect"],
    )
    t.check(
        "settle_response_lost_adopt",
        "retry/reconcile zero-new counters are harness-side fake executor evidence, not SQL-only counters",
        evidence["compensation_checks"][0]["send_counter_delta"] == 0
        and evidence["compensation_checks"][0]["new_effect_count"] == 0
        and evidence["compensation_checks"][0]["zero_new_dispatch"] is True,
        compensation_check=evidence["compensation_checks"][0],
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_settle_response_lost", main))
