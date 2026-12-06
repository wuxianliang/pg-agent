#!/usr/bin/env python3
"""Lane B narrow test: pre-dispatch crash resumes the same control attempt.

NON_AUTHORITATIVE_NARROW_TEST — disposable scratch database only; no gate run,
no authoritative evidence/handoff, no network, and no real provider.
"""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch  # noqa: E402
from v26.w5.lane_b.drivers import drive_pre_dispatch_crash_same_attempt, failed_checks  # noqa: E402
from v26.w5.lane_b.narrow import run_narrow  # noqa: E402


def main(t) -> None:
    with W5Scratch(prefix="v26-w5b-test-predispatch-") as scratch:
        evidence = drive_pre_dispatch_crash_same_attempt(
            scratch.connect("w5_fixture", "w5b_predispatch_fx"),
            scratch.connect("w5_owner", "w5b_predispatch_owner"),
            scratch.connect("w5_auditor", "w5b_predispatch_auditor"),
        )

    spec = evidence["spec"]
    proof = evidence["invocation"]["dispatch_proof"]
    positive_events = [row["event_kind"] for row in evidence["events"]]
    failed = evidence["revalidation_failure"]
    t.check(
        "pre_dispatch_crash_same_attempt",
        "driver contract checks are all satisfied",
        failed_checks(evidence) == [],
        failed_checks=failed_checks(evidence),
    )
    t.check(
        "pre_dispatch_crash_same_attempt",
        "post-claim/pre-dispatch crash window performs zero fake executor send",
        evidence["no_send_counter_delta"]["positive_crash_window"] == 0
        and evidence["compensation_checks"][0]["send_counter_delta"] == 0
        and evidence["zero_new_dispatch"]["positive_crash_window"]["new_dispatched_event_count"] == 0
        and evidence["zero_new_dispatch"]["positive_crash_window"]["new_intent_row_count"] == 0
        and evidence["zero_new_dispatch"]["positive_crash_window"]["compensation_intent_digest_equal"] is True
        and evidence["zero_new_dispatch"]["positive_crash_window"]["control_event_digest_equal"] is True,
        no_send_counter_delta=evidence["no_send_counter_delta"],
        compensation_check=evidence["compensation_checks"][0],
    )
    t.check(
        "pre_dispatch_crash_same_attempt",
        "resume dispatches the same execution identity and attempt rather than creating a replacement",
        proof["execution_id"] == spec["execution_id"]
        and proof["attempt"] == spec["attempt"]
        and evidence["attempt_count"]["positive"] == 1
        and positive_events[:3] == ["intent_planned", "control_claimed", "control_dispatched"]
        and evidence["zero_new_dispatch"]["resume_window"]["legitimate_resume_dispatch_event_delta"] == 1
        and evidence["zero_new_dispatch"]["resume_window"]["total_dispatched_event_count_after_resume"] == 1
        and evidence["zero_new_dispatch"]["resume_window"]["duplicate_dispatched_event_count_after_resume"] == 0
        and evidence["zero_new_dispatch"]["resume_window"]["new_intent_row_count_in_resume"] == 0,
        execution_id=proof["execution_id"],
        attempt=proof["attempt"],
        attempt_count=evidence["attempt_count"]["positive"],
        events=positive_events,
    )
    t.check(
        "pre_dispatch_crash_same_attempt",
        "fake executor is invoked only after committed DISPATCHED row and outbound digest exist",
        proof["compensation_status"] == "dispatched" and len(proof["outbound_digest"]) == 64,
        compensation_status=proof["compensation_status"],
        outbound_digest_len=len(proof["outbound_digest"]),
    )
    t.check(
        "pre_dispatch_crash_same_attempt",
        "stale revalidation failure blocks without deleting history or creating a new attempt/send",
        (failed["failed_resume_tx"]["result"] or {}).get("outcome") == "CONTROL_REVALIDATION_BLOCKED"
        and failed["executor_delta"]["send_counter_delta"] == 0
        and failed["zero_new_dispatch"]["new_dispatched_event_count"] == 0
        and failed["zero_new_dispatch"]["new_intent_row_count"] == 0
        and failed["zero_new_dispatch"]["compensation_intent_digest_equal"] is True
        and failed["zero_new_dispatch"]["control_event_digest_equal"] is True
        and failed["attempt_count"] == 1,
        outcome=(failed["failed_resume_tx"]["result"] or {}).get("outcome"),
        executor_delta=failed["executor_delta"],
        attempt_count=failed["attempt_count"],
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_pre_dispatch_crash", main))
