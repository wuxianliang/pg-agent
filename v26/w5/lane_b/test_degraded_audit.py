#!/usr/bin/env python3
"""Lane B narrow test: degraded audit projection stays outside exact prefix.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch database only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch  # noqa: E402
from v26.w5.lane_b.drivers import drive_degraded_audit_separated, failed_checks  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402


def main(t) -> None:
    with W5Scratch(prefix="v26-w5b-test-degraded-") as scratch:
        evidence = drive_degraded_audit_separated(
            scratch.connect("w5_fixture", "w5b_degraded_fx"),
            scratch.connect("w5_owner", "w5b_degraded_owner"),
            scratch.connect("w5_auditor", "w5b_degraded_auditor"),
        )

    degraded = evidence["degraded_row"]
    settle = evidence["settle_tx"]["result"] or {}
    close = evidence["close_tx"]["result"] or {}
    t.check(
        "degraded_audit_separated",
        "driver contract checks are all satisfied",
        failed_checks(evidence) == [],
        failed_checks=failed_checks(evidence),
    )
    t.check(
        "degraded_audit_separated",
        "runtime unknown settle records debt before the fixture-controlled degraded projection is injected",
        settle.get("outcome") == "UNKNOWN_DEBT_RECORDED"
        and len(evidence["debt"]) == 1
        and evidence["debt"][0]["debt_kind"] == "unknown"
        and evidence["debt"][0]["status"] == "unresolved",
        settle_outcome=settle.get("outcome"),
        debt=evidence["debt"],
    )
    t.check(
        "degraded_audit_separated",
        "degraded projection is projection_only fixture_injected evidence, not a runtime lifecycle write",
        evidence["projection_only"] is True
        and evidence["evidence_origin"] == "fixture_injected"
        and degraded["degraded_kind"] == "compensated_unknown",
        projection_only=evidence["projection_only"],
        evidence_origin=evidence["evidence_origin"],
        degraded_kind=degraded["degraded_kind"],
    )
    t.check(
        "degraded_audit_separated",
        "exact prefix excludes degraded evidence: no consumed ledger row and inverse remains pending",
        evidence["exact_prefix_excluded"] is True
        and evidence["exact_consumed_count"] == 0
        and evidence["ledger"]["status"] == "pending",
        exact_prefix_excluded=evidence["exact_prefix_excluded"],
        exact_consumed_count=evidence["exact_consumed_count"],
        ledger_status=evidence["ledger"]["status"],
    )
    t.check(
        "degraded_audit_separated",
        "before/after auditor snapshots prove zero effect-core drift and unresolved unknown physically blocks positional suffix",
        evidence["zero_new_effect"]["effect_target_digest_equal"] is True
        and evidence["zero_new_effect"]["inverse_ledger_digest_equal"] is True
        and evidence["zero_new_effect"]["local_projection_digest_equal"] is True
        and evidence["positional_suffix_attempt"]["physically_constructed"] is True
        and evidence["positional_suffix_attempt"]["blocked"] is True
        and evidence["positional_suffix_attempt"]["no_consumption"] is True
        and evidence["settle_transaction_boundary_evidence"]["same_transaction_xid"] is True,
        zero_new_effect=evidence["zero_new_effect"],
        positional_suffix_attempt={
            "outcome": evidence["positional_suffix_attempt"]["outcome"],
            "construct_id": evidence["positional_suffix_attempt"]["construct_id"],
            "blocked": evidence["positional_suffix_attempt"]["blocked"],
            "honest_limitation": evidence["positional_suffix_attempt"]["honest_limitation"],
        },
        settle_txids=evidence["settle_transaction_boundary_evidence"]["txids"],
    )
    t.check(
        "degraded_audit_separated",
        "degraded audit reference is separate and final close remains blocked by unresolved unknown debt",
        evidence["degraded_audit_ref"].endswith(":compensated_unknown")
        and evidence["close_blocked"] is True
        and close.get("outcome") == "CLOSE_BLOCKED",
        degraded_audit_ref=evidence["degraded_audit_ref"],
        close_outcome=close.get("outcome"),
        close_blocked=evidence["close_blocked"],
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_degraded_audit", main))
