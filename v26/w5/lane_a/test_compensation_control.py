#!/usr/bin/env python3
"""Lane A narrow CompensationSpan control-chain checks.

These are local control-plane probes with synthetic receipts only.  They do not
implement or replace Lane B fake executor scripts/crash-input drivers and do
not write authoritative W5 evidence.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import (
    W5Scratch,
    compensation_control_tx,
    consume_inverse_tx,
    create_compensation_intent_tx,
    final_close_tx,
    inverse_identity,
    reconcile_compensation_tx,
    restore_piece,
    rows,
    seed_episode,
    set_episode_fence,
    settle_compensation_tx,
    synthetic_fake_receipt,
    write_acquire_intent,
    write_degraded_projection,
    write_inverse,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow


def q(value):
    return "'" + str(value).replace("'", "''") + "'"


def seed_external_inverse(fx, fiber, episode, key, seq, *, sealed=False, state="Unloading", retire=True):
    seed_episode(fx, fiber, episode, state=state, retire_requested=retire, sealed=sealed)
    write_target(fx, key, "e" + episode, 1, {"state": "current"}, 1)
    input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, seq, "e" + episode, 1, [key])
    write_inverse(
        fx,
        fiber,
        episode,
        seq,
        "e" + episode,
        1,
        [key],
        {key: restore_piece("e" + episode, 1, 1, {"state": "before"})},
        inverse_kind="external_fake",
    )
    return input_hash, descriptor_digest


def create_ok(owner, fiber, episode, seq, input_hash, descriptor_digest, execution="exec", condition="cond"):
    return create_compensation_intent_tx(
        owner,
        fiber,
        episode,
        seq,
        input_hash,
        descriptor_digest,
        execution_id=execution,
        idempotency_key="idem-" + execution,
        external_condition_id=condition,
    )["result"]


def control(owner, fiber, episode, seq, input_hash, execution, transition, *, fence=1):
    return compensation_control_tx(
        owner,
        fiber,
        episode,
        seq,
        input_hash,
        execution_id=execution,
        idempotency_key="idem-" + execution,
        fencing_token=fence,
        transition=transition,
    )["result"]


def receipt_for(fiber, episode, seq, input_hash, execution, condition_digest, condition, outcome, invocation):
    return synthetic_fake_receipt(
        fiber,
        episode,
        seq,
        execution_id=execution,
        attempt=1,
        idempotency_key="idem-" + execution,
        input_hash=input_hash,
        fencing_token=1,
        condition_digest=condition_digest,
        external_condition_id=condition,
        scripted_outcome=outcome,
        invocation_index=invocation,
    )


def settle(owner, fiber, episode, seq, input_hash, execution, receipt):
    return settle_compensation_tx(
        owner,
        fiber,
        episode,
        seq,
        input_hash,
        execution_id=execution,
        idempotency_key="idem-" + execution,
        receipt=receipt,
    )["result"]


def one_row(auditor, sql, label):
    result = rows(auditor, sql, label)
    if len(result) != 1:
        raise AssertionError(f"{label}: expected one row, got {result!r}")
    return result[0]


def main(t):
    with W5Scratch(prefix="v26-w5-test-cs-control-") as scratch:
        fx = scratch.connect("w5_fixture", "cs_fixture")
        owner = scratch.connect("w5_owner", "cs_owner")
        auditor = scratch.connect("w5_auditor", "cs_auditor")

        # Lifecycle guard: Active+retire-requested is still the ordinary gap and
        # cannot create a CompensationSpan.
        fiber, episode, key, seq = "F-cs-life", "E-cs-life", "K-cs-life", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, state="Active", retire=True)
        active_result = create_ok(owner, fiber, episode, seq, ih, dd, "exec-life")
        life_count = rows(auditor, f"select count(*) as count from w5spike.compensation_intent where fiber_id={q(fiber)} and episode_id={q(episode)}", "life intent count")[0]["count"]
        t.check(
            "compensation_intent_lifecycle_seal",
            "Active/retire-requested episode cannot create a compensation span",
            active_result["outcome"] == "LIFECYCLE_GUARD_BLOCKED" and active_result.get("zero_write_delta") is True and life_count == "0",
            result=active_result,
            intent_count=life_count,
        )

        # First intent runs the same seal-or-defer scan.  A fixture active
        # acquisition intent causes defer and no PLANNED row.
        fiber, episode, key, seq = "F-cs-defer", "E-cs-defer", "K-cs-defer", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, sealed=False)
        write_acquire_intent(fx, fiber, episode, execution_id="fx-active-acquire", status="dispatched")
        defer_result = create_ok(owner, fiber, episode, seq, ih, dd, "exec-defer")
        defer_rows = rows(auditor, f"select * from w5spike.compensation_intent where fiber_id={q(fiber)} and episode_id={q(episode)}", "defer comp rows")
        defer_episode = one_row(auditor, f"select inverse_intake_sealed from w5spike.episode where fiber_id={q(fiber)} and episode_id={q(episode)}", "defer episode")
        t.check(
            "compensation_intent_lifecycle_seal",
            "first CompensationIntentTx defers on active intent and writes no span/seal",
            defer_result["outcome"] == "DEFER_UNTIL_SEALED" and defer_rows == [] and defer_episode["inverse_intake_sealed"] == "f",
            result=defer_result,
            rows=defer_rows,
            episode=defer_episode,
        )

        # Clean scan writes/confirms seal and commits PLANNED.  Same full identity
        # retries adopt; a different attempt/identity cannot create a concurrent span.
        fiber, episode, key, seq = "F-cs-positive", "E-cs-positive", "K-cs-positive", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, sealed=False)
        planned = create_ok(owner, fiber, episode, seq, ih, dd, "exec-pos", "cond-pos")
        adopted = create_ok(owner, fiber, episode, seq, ih, dd, "exec-pos", "cond-pos")
        conflict = create_compensation_intent_tx(
            owner,
            fiber,
            episode,
            seq,
            ih,
            dd,
            execution_id="exec-pos-other",
            idempotency_key="idem-exec-pos-other",
            external_condition_id="cond-pos",
        )["result"]
        intent_rows = rows(auditor, f"select compensation_status,evidence_ref,condition_digest from w5spike.compensation_intent where fiber_id={q(fiber)} and episode_id={q(episode)} order by execution_id", "positive intents")
        positive_episode = one_row(auditor, f"select inverse_intake_sealed from w5spike.episode where fiber_id={q(fiber)} and episode_id={q(episode)}", "positive episode")
        t.check(
            "compensation_intent_lifecycle_seal",
            "clean scan seals and commits exactly one PLANNED span",
            planned["outcome"] == "INTENT_PLANNED"
            and planned["seal_write"] is True
            and positive_episode["inverse_intake_sealed"] == "t"
            and len(intent_rows) == 1
            and intent_rows[0]["compensation_status"] == "planned"
            and bool(intent_rows[0]["evidence_ref"]),
            planned=planned,
            rows=intent_rows,
        )
        t.check(
            "compensation_duplicate_conflict",
            "same full identity duplicate adopts and a second attempt is blocked without auto-new-attempt",
            adopted["outcome"] == "ADOPT_EXISTING_INTENT"
            and adopted.get("new_intent_count") == 0
            and conflict["outcome"] == "INTENT_CONFLICT_BLOCKED"
            and len(intent_rows) == 1,
            adopted=adopted,
            conflict=conflict,
        )
        mismatched_input = create_compensation_intent_tx(
            owner,
            fiber,
            episode,
            seq,
            "0" * 64,
            dd,
            execution_id="exec-pos-third",
            idempotency_key="idem-exec-pos-third",
            external_condition_id="cond-pos",
        )["result"]
        t.check(
            "compensation_duplicate_conflict",
            "same inverse key with mismatched input hash is rejected before any new span",
            mismatched_input["outcome"] == "IDENTITY_MISMATCH_REJECTED" and len(intent_rows) == 1,
            result=mismatched_input,
        )

        # PLANNED→CLAIMED and CLAIMED→DISPATCHED are separate committed control
        # transactions.  The test constructs the synthetic receipt only after the
        # dispatch transaction returned and committed.
        claim = control(owner, fiber, episode, seq, ih, "exec-pos", "claim")
        status_after_claim = one_row(auditor, f"select compensation_status,outbound_digest from w5spike.compensation_intent where execution_id='exec-pos' and attempt=1", "claim status")
        dispatch = control(owner, fiber, episode, seq, ih, "exec-pos", "dispatch")
        status_after_dispatch = one_row(auditor, f"select compensation_status,outbound_digest,evidence_ref from w5spike.compensation_intent where execution_id='exec-pos' and attempt=1", "dispatch status")
        dispatch_events = rows(auditor, "select event_kind from w5spike.compensation_control_event where execution_id='exec-pos' and attempt=1 order by control_event_id", "dispatch events")
        t.check(
            "compensation_control_independent_tx",
            "claim and dispatch are independent committed control transitions with no external IO",
            claim["outcome"] == "INTENT_CLAIMED"
            and dispatch["outcome"] == "INTENT_DISPATCHED"
            and status_after_claim["compensation_status"] == "claimed"
            and status_after_claim["outbound_digest"] == ""
            and status_after_dispatch["compensation_status"] == "dispatched"
            and len(status_after_dispatch["outbound_digest"]) == 64
            and [row["event_kind"] for row in dispatch_events] == ["intent_planned", "control_claimed", "control_dispatched"]
            and dispatch["control_tx_boundaries"]["external_io_inside_tx"] is False,
            claim=claim,
            dispatch=dispatch,
            events=dispatch_events,
        )

        receipt = receipt_for(fiber, episode, seq, ih, "exec-pos", planned["condition_digest"], "cond-pos", "conditional_success", 1)
        settled = settle(owner, fiber, episode, seq, ih, "exec-pos", receipt)
        ledger = one_row(auditor, f"select status,consumed_receipt_id,settlement from w5spike.inverse_ledger where fiber_id={q(fiber)} and episode_id={q(episode)} and seq={seq}", "settled ledger")
        peer_count = rows(auditor, "select count(*) as count from w5spike.compensation_peer_evidence where execution_id='exec-pos'", "peer count")[0]["count"]
        projection_count = rows(auditor, "select count(*) as count from w5spike.compensation_local_projection where execution_id='exec-pos' and adopted_original_settlement=false", "projection count")[0]["count"]
        progress = one_row(auditor, f"select tx_kind,result,observed_fact from w5spike.lifecycle_progress where fiber_id={q(fiber)} and episode_id={q(episode)}", "settle progress")
        settlement = json.loads(ledger["settlement"])
        t.check(
            "compensation_success_settle_atomic",
            "schema-valid conditional_success atomically writes peer evidence/projection/consumed/progress",
            settled["outcome"] == "SUCCESS_SETTLED"
            and settled["atomic_triple"]["peer_evidence"] is True
            and settled["atomic_triple"]["local_projection"] is True
            and settled["atomic_triple"]["consumed_marker"] is True
            and settled["atomic_triple"]["same_top_level_transaction"] is True
            and ledger["status"] == "consumed"
            and peer_count == "1"
            and projection_count == "1"
            and progress["tx_kind"] == "CompensationSettleTx"
            and progress["result"] == "advance"
            and settlement["adopted_original_settlement"] is False,
            settled=settled,
            ledger=ledger,
            progress=progress,
        )

        # Direct settle retry after a lost response must be byte-equivalent and
        # fully identity-bound; wrong runtime identity or mutated receipt cannot
        # adopt the committed settlement.
        settle_retry = settle(owner, fiber, episode, seq, ih, "exec-pos", receipt)
        wrong_identity_retry = settle_compensation_tx(
            owner,
            fiber,
            episode,
            seq,
            "0" * 64,
            execution_id="exec-pos",
            idempotency_key="idem-exec-pos",
            receipt=receipt,
        )["result"]
        mutated_receipt = dict(receipt)
        mutated_receipt["scripted_outcome"] = "explicit_failure"
        mutated_retry = settle(owner, fiber, episode, seq, ih, "exec-pos", mutated_receipt)
        retry_peer_count = rows(auditor, "select count(*) as count from w5spike.compensation_peer_evidence where execution_id='exec-pos'", "retry peer count")[0]["count"]
        retry_projection_count = rows(auditor, "select count(*) as count from w5spike.compensation_local_projection where execution_id='exec-pos'", "retry projection count")[0]["count"]
        t.check(
            "compensation_settle_response_lost_adopt",
            "settle-response-lost retry adopts only byte-equivalent original evidence with zero duplicate effect",
            settle_retry["outcome"] == "ADOPT_PRIOR_SETTLEMENT"
            and settle_retry["adopted_original_settlement"] is True
            and settle_retry["new_effect_count"] == 0
            and wrong_identity_retry["outcome"] == "SETTLE_REVALIDATION_BLOCKED"
            and mutated_retry["outcome"] == "RECEIPT_IDENTITY_REJECTED"
            and retry_peer_count == "1"
            and retry_projection_count == "1",
            retry=settle_retry,
            wrong_identity=wrong_identity_retry,
            mutated=mutated_retry,
        )

        # PG-native interpreter must not consume an external inverse key, even
        # though exact positional settlement is now visible in the shared ledger.
        pg_native = consume_inverse_tx(owner, fiber, episode, seq, ih, dd)["result"]
        t.check(
            "compensation_success_settle_atomic",
            "already consumed same-identity retry is adopted, not reinterpreted as a PG-native inverse effect",
            pg_native["outcome"] == "ADOPT_PRIOR_SETTLEMENT" and pg_native["interpreter_invocation_delta"] == 0,
            result=pg_native,
        )

        # Settle-response-lost shape: reconcile same original identity adopts the
        # committed settlement and performs no redispatch/no duplicate projection.
        before_counts = {
            "peer": peer_count,
            "projection": projection_count,
            "dispatch_events": rows(auditor, "select count(*) as count from w5spike.compensation_control_event where execution_id='exec-pos' and event_kind='control_dispatched'", "dispatch count before reconcile")[0]["count"],
        }
        adopted_reconcile = reconcile_compensation_tx(
            owner,
            fiber,
            episode,
            seq,
            ih,
            execution_id="exec-pos",
            idempotency_key="idem-exec-pos",
        )["result"]
        after_counts = {
            "peer": rows(auditor, "select count(*) as count from w5spike.compensation_peer_evidence where execution_id='exec-pos'", "peer count after reconcile")[0]["count"],
            "projection": rows(auditor, "select count(*) as count from w5spike.compensation_local_projection where execution_id='exec-pos'", "projection count after reconcile")[0]["count"],
            "dispatch_events": rows(auditor, "select count(*) as count from w5spike.compensation_control_event where execution_id='exec-pos' and event_kind='control_dispatched'", "dispatch count after reconcile")[0]["count"],
        }
        t.check(
            "compensation_reconcile_adopt",
            "reconcile adopts original settlement with zero new dispatch/effect/projection",
            adopted_reconcile["outcome"] == "ADOPT_PRIOR_SETTLEMENT"
            and adopted_reconcile["adopted_original_settlement"] is True
            and adopted_reconcile["new_dispatch_count"] == 0
            and adopted_reconcile["new_effect_count"] == 0
            and after_counts["peer"] == before_counts["peer"]
            and after_counts["projection"] == before_counts["projection"]
            and after_counts["dispatch_events"] == before_counts["dispatch_events"],
            reconcile=adopted_reconcile,
            before=before_counts,
            after=after_counts,
        )

        close = final_close_tx(owner, fiber, episode)["result"]
        t.check(
            "compensation_success_settle_atomic",
            "successful external inverse settlement participates in exact prefix and permits final close",
            close["outcome"] == "CLOSE_COMMITTED",
            close=close,
        )

        # Fence revalidation: once the fence advances, the old CLAIMED control
        # attempt cannot dispatch; W5 also does not auto-create a replacement attempt.
        fiber, episode, key, seq = "F-cs-fence", "E-cs-fence", "K-cs-fence", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, sealed=True)
        planned_fence = create_ok(owner, fiber, episode, seq, ih, dd, "exec-fence", "cond-fence")
        claim_fence = control(owner, fiber, episode, seq, ih, "exec-fence", "claim")
        set_episode_fence(fx, fiber, episode, 2)
        stale_dispatch = control(owner, fiber, episode, seq, ih, "exec-fence", "dispatch", fence=1)
        replacement = create_compensation_intent_tx(
            owner,
            fiber,
            episode,
            seq,
            ih,
            dd,
            execution_id="exec-fence-new",
            idempotency_key="idem-exec-fence-new",
            fencing_token=2,
            external_condition_id="cond-fence",
        )["result"]
        fence_rows = rows(auditor, "select execution_id,compensation_status from w5spike.compensation_intent where fiber_id='F-cs-fence' order by execution_id", "fence rows")
        dispatch_count = rows(auditor, "select count(*) as count from w5spike.compensation_control_event where fiber_id='F-cs-fence' and event_kind='control_dispatched'", "fence dispatch count")[0]["count"]
        t.check(
            "compensation_fence_revalidation",
            "stale fence blocks dispatch with zero transition and no automatic replacement attempt",
            planned_fence["outcome"] == "INTENT_PLANNED"
            and claim_fence["outcome"] == "INTENT_CLAIMED"
            and stale_dispatch["outcome"] == "CONTROL_REVALIDATION_BLOCKED"
            and stale_dispatch.get("transition_count_delta") == 0
            and stale_dispatch.get("new_dispatch_count") == 0
            and replacement["outcome"] in {"STALE_FENCE_BLOCKED", "INTENT_CONFLICT_BLOCKED", "INVERSE_NOT_PENDING_BLOCKED"}
            and len(fence_rows) == 1
            and fence_rows[0]["compensation_status"] == "claimed"
            and dispatch_count == "0",
            stale=stale_dispatch,
            replacement=replacement,
            rows=fence_rows,
        )

        # Pre-DISPATCHED crash shape: no dispatch means no authorization/send;
        # resume repeats the same control attempt rather than creating a new one.
        fiber, episode, key, seq = "F-cs-predispatch", "E-cs-predispatch", "K-cs-predispatch", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, sealed=True)
        create_ok(owner, fiber, episode, seq, ih, dd, "exec-pre", "cond-pre")
        control(owner, fiber, episode, seq, ih, "exec-pre", "claim")
        pre_state = one_row(auditor, "select compensation_status,outbound_digest from w5spike.compensation_intent where execution_id='exec-pre'", "pre-dispatch state")
        resumed = control(owner, fiber, episode, seq, ih, "exec-pre", "dispatch")
        post_state = one_row(auditor, "select compensation_status,outbound_digest from w5spike.compensation_intent where execution_id='exec-pre'", "post-dispatch state")
        attempts = rows(auditor, "select count(*) as count from w5spike.compensation_intent where fiber_id='F-cs-predispatch'", "pre attempts")[0]["count"]
        t.check(
            "compensation_predispatch_resume",
            "pre-DISPATCHED crash/resume continues the same committed control attempt",
            pre_state["compensation_status"] == "claimed"
            and pre_state["outbound_digest"] == ""
            and resumed["outcome"] == "INTENT_DISPATCHED"
            and post_state["compensation_status"] == "dispatched"
            and len(post_state["outbound_digest"]) == 64
            and attempts == "1",
            pre=pre_state,
            resumed=resumed,
            post=post_state,
        )

        # Post-dispatch reconcile before any reliable receipt records/maintains
        # unknown debt; it never redispatches or consumes the next inverse.
        reconcile_unknown = reconcile_compensation_tx(
            owner,
            fiber,
            episode,
            seq,
            ih,
            execution_id="exec-pre",
            idempotency_key="idem-exec-pre",
        )["result"]
        unknown_debt = rows(auditor, "select debt_kind,status from w5spike.compensation_debt where fiber_id='F-cs-predispatch' and inverse_seq=1", "post-dispatch debt")
        pre_ledger = one_row(auditor, "select status,consumed_receipt_id from w5spike.inverse_ledger where fiber_id='F-cs-predispatch' and seq=1", "post-dispatch ledger")
        t.check(
            "compensation_unknown_debt",
            "post-dispatch reconcile without receipt maintains unresolved unknown debt and zero new effect",
            reconcile_unknown["outcome"] == "UNKNOWN_DEBT_MAINTAINED"
            and reconcile_unknown["new_dispatch_count"] == 0
            and reconcile_unknown["new_effect_count"] == 0
            and reconcile_unknown["next_seq_consumed"] is False
            and unknown_debt == [{"debt_kind": "unknown", "status": "unresolved"}]
            and pre_ledger["status"] == "pending"
            and pre_ledger["consumed_receipt_id"] is None,
            reconcile=reconcile_unknown,
            debt=unknown_debt,
            ledger=pre_ledger,
        )

        # Explicit failure writes peer evidence + compensation_failed debt but no
        # consumed marker/target effect; suffix/close remain blocked.
        fiber, episode, key, seq = "F-cs-failure", "E-cs-failure", "K-cs-failure", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, sealed=True)
        planned_failure = create_ok(owner, fiber, episode, seq, ih, dd, "exec-fail", "cond-fail")
        control(owner, fiber, episode, seq, ih, "exec-fail", "claim")
        control(owner, fiber, episode, seq, ih, "exec-fail", "dispatch")
        failure_receipt = receipt_for(fiber, episode, seq, ih, "exec-fail", planned_failure["condition_digest"], "cond-fail", "explicit_failure", 7)
        failure_settle = settle(owner, fiber, episode, seq, ih, "exec-fail", failure_receipt)
        failure_debt = rows(auditor, "select debt_kind,status,detail from w5spike.compensation_debt where fiber_id='F-cs-failure'", "failure debt")
        failure_ledger = one_row(auditor, "select status,consumed_receipt_id,settlement from w5spike.inverse_ledger where fiber_id='F-cs-failure'", "failure ledger")
        failure_target = one_row(auditor, "select payload_state,target_version from w5spike.effect_target where target_key='K-cs-failure'", "failure target")
        failure_close = final_close_tx(owner, fiber, episode)["result"]
        t.check(
            "compensation_explicit_failure",
            "explicit failure records compensation_failed fact, keeps inverse pending, and blocks close",
            failure_settle["outcome"] == "FAILURE_RECORDED_ZERO_NEW_EFFECT"
            and failure_settle["new_effect_count"] == 0
            and failure_settle["new_dispatch_count"] == 0
            and failure_debt[0]["debt_kind"] == "compensation_failed"
            and failure_debt[0]["status"] == "unresolved"
            and failure_ledger["status"] == "pending"
            and failure_ledger["consumed_receipt_id"] is None
            and json.loads(failure_target["payload_state"]) == {"state": "current"}
            and failure_close["outcome"] == "CLOSE_BLOCKED",
            settle=failure_settle,
            debt=failure_debt,
            ledger=failure_ledger,
            close=failure_close,
        )

        # Unknown settlement and fixture-injected degraded projection remain audit
        # separation only: projection_only/fixture_injected, no consumed marker,
        # and no suffix/close unblock.
        fiber, episode, key, seq = "F-cs-unknown", "E-cs-unknown", "K-cs-unknown", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, sealed=True)
        planned_unknown = create_ok(owner, fiber, episode, seq, ih, dd, "exec-unknown", "cond-unknown")
        control(owner, fiber, episode, seq, ih, "exec-unknown", "claim")
        control(owner, fiber, episode, seq, ih, "exec-unknown", "dispatch")
        unknown_receipt = receipt_for(fiber, episode, seq, ih, "exec-unknown", planned_unknown["condition_digest"], "cond-unknown", "unknown", 3)
        unknown_settle = settle(owner, fiber, episode, seq, ih, "exec-unknown", unknown_receipt)
        write_degraded_projection(fx, fiber, episode, seq, execution_id="exec-unknown", detail={"note": "auditor-only degraded unknown projection"})
        degraded = one_row(auditor, "select projection_only,evidence_origin,degraded_kind from w5spike.compensation_degraded_projection where fiber_id='F-cs-unknown'", "degraded row")
        unknown_debt_rows = rows(auditor, "select debt_kind,status from w5spike.compensation_debt where fiber_id='F-cs-unknown'", "unknown debt rows")
        unknown_ledger = one_row(auditor, "select status,consumed_receipt_id from w5spike.inverse_ledger where fiber_id='F-cs-unknown'", "unknown ledger")
        unknown_close = final_close_tx(owner, fiber, episode)["result"]
        t.check(
            "compensation_degraded_audit_separation",
            "degraded unknown projection is projection_only fixture evidence and cannot satisfy exact prefix/close",
            unknown_settle["outcome"] == "UNKNOWN_DEBT_RECORDED"
            and degraded["projection_only"] == "t"
            and degraded["evidence_origin"] == "fixture_injected"
            and degraded["degraded_kind"] == "compensated_unknown"
            and unknown_debt_rows == [{"debt_kind": "unknown", "status": "unresolved"}]
            and unknown_ledger["status"] == "pending"
            and unknown_ledger["consumed_receipt_id"] is None
            and unknown_close["outcome"] == "CLOSE_BLOCKED",
            settle=unknown_settle,
            degraded=degraded,
            close=unknown_close,
        )

        # A receipt whose condition digest does not bind the locked intent is
        # rejected before any peer-evidence write.  Use a fresh still-dispatched
        # span so the assertion cannot pass accidentally because the earlier
        # unknown span is already non-settleable.
        fiber, episode, key, seq = "F-cs-badreceipt", "E-cs-badreceipt", "K-cs-badreceipt", 1
        ih, dd = seed_external_inverse(fx, fiber, episode, key, seq, sealed=True)
        planned_bad = create_ok(owner, fiber, episode, seq, ih, dd, "exec-bad", "cond-bad")
        control(owner, fiber, episode, seq, ih, "exec-bad", "claim")
        control(owner, fiber, episode, seq, ih, "exec-bad", "dispatch")
        bad_receipt = receipt_for(fiber, episode, seq, ih, "exec-bad", planned_bad["condition_digest"], "cond-bad", "conditional_success", 11)
        bad_receipt["receipt_id"] = "bad-receipt-cs"
        bad_receipt["condition_digest"] = "0" * 64
        bad_settle = settle(owner, fiber, episode, seq, ih, "exec-bad", bad_receipt)
        bad_peer_count = rows(auditor, "select count(*) as count from w5spike.compensation_peer_evidence where receipt_id='bad-receipt-cs'", "bad peer count")[0]["count"]
        bad_state = one_row(auditor, "select compensation_status,evidence_ref from w5spike.compensation_intent where execution_id='exec-bad'", "bad state")
        t.check(
            "compensation_receipt_identity_binding",
            "receipt with mismatched condition/identity is rejected with zero peer-evidence write",
            bad_settle["outcome"] == "RECEIPT_IDENTITY_REJECTED"
            and bad_peer_count == "0"
            and bad_state["compensation_status"] == "dispatched"
            and bad_state["evidence_ref"].endswith(":dispatched"),
            result=bad_settle,
            peer_count=bad_peer_count,
            state=bad_state,
        )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_compensation_control", main))
