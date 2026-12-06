#!/usr/bin/env python3
"""Narrow first-seal-scan, final-close, and scratch ordinary read-face checks."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import (
    W5Scratch,
    consume_inverse_tx,
    final_close_tx,
    inverse_identity,
    ordinary_admission,
    read_episode_status,
    read_ordinary_target,
    read_teardown_safe_pin,
    restore_piece,
    rows,
    seed_episode,
    set_pinc_relied,
    update_inverse_status,
    write_acquire_intent,
    write_compensation_intent,
    write_inverse,
    write_pinc_rely,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow
from v26.w5.lane_a.pq_ctypes import sql_literal


def seed_positive_inverse(fx, fiber, episode, seq, effect, key, before_payload, after_owner="eBefore", current_payload=None):
    write_target(fx, key, effect, 1, current_payload or {"state": "current"}, 5)
    input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, seq, effect, 1, [key])
    write_inverse(fx, fiber, episode, seq, effect, 1, [key], {key: restore_piece(after_owner, 1, 1, before_payload)})
    return input_hash, descriptor_digest


def main(t):
    with W5Scratch(prefix="v26-w5-test-sealclose-") as scratch:
        fx = scratch.connect("w5_fixture", "sealclose_fixture")
        owner = scratch.connect("w5_owner", "sealclose_owner")
        ordinary = scratch.connect("w5_ordinary", "sealclose_ordinary")
        auditor = scratch.connect("w5_auditor", "sealclose_auditor")

        # First RetirementTx with an active fixture-injected acquisition intent:
        # write defer evidence and consume nothing.
        seed_episode(fx, "F-seal", "E-defer", state="Unloading", retire_requested=True, sealed=False)
        defer_input, defer_descriptor = seed_positive_inverse(fx, "F-seal", "E-defer", 1, "eD", "Kdefer", {"state": "before"})
        write_acquire_intent(fx, "F-seal", "E-defer", execution_id="fx-active-acquire", status="planned")
        defer = consume_inverse_tx(owner, "F-seal", "E-defer", 1, defer_input, defer_descriptor)["result"]
        t.check("first_seal_scan_defer", "active intent defers first RetirementTx", defer["outcome"] == "DEFER_UNTIL_SEALED" and defer["seal_write"] is False and defer["consumed"] is False, outcome=defer["outcome"], scan_rows=defer["scan_rows"], defer_receipt=defer["defer_receipt"])
        defer_state = rows(auditor, "select inverse_intake_sealed from w5spike.episode where fiber_id='F-seal' and episode_id='E-defer'", "defer episode")[0]
        defer_inverse = rows(auditor, "select status,interpreter_invocations from w5spike.inverse_ledger where fiber_id='F-seal' and episode_id='E-defer'", "defer inverse")
        t.check("first_seal_scan_defer", "defer consumes nothing and writes no seal", defer_state["inverse_intake_sealed"] == "f" and defer_inverse == [{"status": "pending", "interpreter_invocations": "0"}], episode=defer_state, inverse=defer_inverse)

        seed_episode(fx, "F-seal", "E-defer-comp", state="Unloading", retire_requested=True, sealed=False)
        comp_defer_input, comp_defer_descriptor = seed_positive_inverse(fx, "F-seal", "E-defer-comp", 1, "eDC", "Kdefercomp", {"state": "before-comp"})
        write_compensation_intent(fx, "F-seal", "E-defer-comp", 1, execution_id="fx-active-comp", status="planned")
        comp_defer = consume_inverse_tx(owner, "F-seal", "E-defer-comp", 1, comp_defer_input, comp_defer_descriptor)["result"]
        t.check("first_seal_scan_defer", "active compensation intent also defers first RetirementTx", comp_defer["outcome"] == "DEFER_UNTIL_SEALED" and comp_defer["scan_rows"]["active_compensation_count"] == 1 and comp_defer["consumed"] is False, outcome=comp_defer["outcome"], scan_rows=comp_defer["scan_rows"])

        # Clean first RetirementTx: seal-or-defer scan writes the seal and the
        # same transaction may consume the first inverse.
        seed_episode(fx, "F-seal", "E-clean", state="Unloading", retire_requested=True, sealed=False)
        clean_input, clean_descriptor = seed_positive_inverse(fx, "F-seal", "E-clean", 1, "eCclean", "Kclean", {"state": "before-clean"})
        clean = consume_inverse_tx(owner, "F-seal", "E-clean", 1, clean_input, clean_descriptor)["result"]
        clean_episode = rows(auditor, "select inverse_intake_sealed from w5spike.episode where fiber_id='F-seal' and episode_id='E-clean'", "clean episode")[0]
        t.check("first_seal_scan_seal", "clean first RetirementTx seals then consumes first inverse", clean["outcome"] == "INVERSE_CONSUMED" and clean["seal_write"] is True and clean_episode["inverse_intake_sealed"] == "t", outcome=clean["outcome"], seal_write=clean["seal_write"], scan_rows=clean["scan_rows"], episode=clean_episode)

        # Lifecycle guard: retire-requested alone is not enough.  Until the
        # independent transition to Unloading commits, neither consumption nor
        # final close may seal/consume/close.
        seed_episode(fx, "F-guard", "E-active-guard", state="Active", retire_requested=True, sealed=False)
        guard_input, guard_descriptor = seed_positive_inverse(fx, "F-guard", "E-active-guard", 1, "eGuard", "Kguard", {"state": "before-guard"})
        guard_consume = consume_inverse_tx(owner, "F-guard", "E-active-guard", 1, guard_input, guard_descriptor)["result"]
        guard_close = final_close_tx(owner, "F-guard", "E-active-guard")["result"]
        guard_episode = rows(auditor, "select lifecycle_state,inverse_intake_sealed,outcome from w5spike.episode where fiber_id='F-guard' and episode_id='E-active-guard'", "guard episode")[0]
        guard_inverse = rows(auditor, "select status,interpreter_invocations from w5spike.inverse_ledger where fiber_id='F-guard' and episode_id='E-active-guard'", "guard inverse")
        t.check("lifecycle_state_guard", "Active retire-requested gap blocks consumption before seal", guard_consume["outcome"] == "LIFECYCLE_GUARD_BLOCKED" and guard_episode["lifecycle_state"] == "Active" and guard_episode["inverse_intake_sealed"] == "f" and guard_inverse == [{"status": "pending", "interpreter_invocations": "0"}], guard_consume=guard_consume, guard_episode=guard_episode, guard_inverse=guard_inverse)
        t.check("lifecycle_state_guard", "Active retire-requested gap blocks final close", guard_close["outcome"] == "CLOSE_BLOCKED" and "episode_not_unloading" in guard_close["blocking_reasons"] and guard_episode["outcome"] is None, guard_close=guard_close)

        # Final close is independent and rereads relied/ledger/debt/target under
        # locks.  Active reliance blocks; clearing reliance permits exact close.
        seed_episode(fx, "F-close", "E-close", state="Unloading", retire_requested=True, sealed=True)
        close_input, close_descriptor = seed_positive_inverse(fx, "F-close", "E-close", 1, "eClose", "Kclose", {"state": "before-close"})
        consume = consume_inverse_tx(owner, "F-close", "E-close", 1, close_input, close_descriptor)["result"]
        write_pinc_rely(fx, pin_id="pin-close", provider_fiber="F-close", provider_episode="E-close", key="Kclose", relied=True, status="valid", pinned_payload={"state": "pinned-before-close"})
        blocked = final_close_tx(owner, "F-close", "E-close")["result"]
        t.check("final_close_blocked", "active relied consumer blocks final close", blocked["outcome"] == "CLOSE_BLOCKED" and "active_relied_consumer" in blocked["blocking_reasons"], outcome=blocked["outcome"], blocking_reasons=blocked["blocking_reasons"], relied_projection=blocked["relied_projection"])
        set_pinc_relied(fx, "pin-close", False, "released")
        closed = final_close_tx(owner, "F-close", "E-close")["result"]
        t.check("final_close_success", "clear relied plus exact consumed ledger closes", closed["outcome"] == "CLOSE_COMMITTED" and closed["final_outcome"]["exact_inverse_prefix_complete"] is True, outcome=closed["outcome"], reread_digest=closed["reread_digest"])
        progress_tx = rows(auditor, "select tx_kind,txid::text as txid,result from w5spike.lifecycle_progress where fiber_id='F-close' and episode_id='E-close' order by progress_index", "close progress txids")
        retire_txids = {row["txid"] for row in progress_tx if row["tx_kind"] == "RetirementTx"}
        close_txids = {row["txid"] for row in progress_tx if row["tx_kind"] == "LifecycleTx"}
        t.check("final_close_success", "final close uses independent LifecycleTx transaction", consume["outcome"] == "INVERSE_CONSUMED" and retire_txids and close_txids and retire_txids.isdisjoint(close_txids), progress_tx=progress_tx)
        close_progress_count_before = rows(auditor, "select count(*) as count from w5spike.lifecycle_progress where fiber_id='F-close' and episode_id='E-close'", "close progress count before adopt")[0]["count"]
        adopt_close = final_close_tx(owner, "F-close", "E-close")["result"]
        close_progress_count_after = rows(auditor, "select count(*) as count from w5spike.lifecycle_progress where fiber_id='F-close' and episode_id='E-close'", "close progress count after adopt")[0]["count"]
        t.check("final_close_success", "repeated final close adopts stored close exactly once", adopt_close["outcome"] == "ADOPT_FINAL_CLOSE" and adopt_close["close_receipt_id"] == closed["close_receipt_id"] and close_progress_count_before == close_progress_count_after, adopt_close=adopt_close, expected_receipt=closed["close_receipt_id"], close_progress_count_before=close_progress_count_before, close_progress_count_after=close_progress_count_after)
        closed_public = rows(ordinary, "select * from w5public.episode_status where fiber_id='F-close' and episode_id='E-close'", "closed public episode")[0]
        closed_final = json.loads(closed_public["final_outcome"])
        t.check("final_close_success", "closed public outcome carries no inverse count position debt target or receipt chain", sorted(closed_final.keys()) == ["exact_inverse_prefix_complete", "result", "scratch_boundary"], closed_public=closed_public, closed_final=closed_final)
        closed_retry = consume_inverse_tx(owner, "F-close", "E-close", 1, close_input, close_descriptor)["result"]
        close_progress_count_after_consume_adopt = rows(auditor, "select count(*) as count from w5spike.lifecycle_progress where fiber_id='F-close' and episode_id='E-close'", "close progress count after consume adopt")[0]["count"]
        t.check("final_close_success", "same consumed identity still adopts after close without new progress", closed_retry["outcome"] == "ADOPT_PRIOR_SETTLEMENT" and close_progress_count_after_consume_adopt == close_progress_count_after, closed_retry=closed_retry, close_progress_count_after_consume_adopt=close_progress_count_after_consume_adopt)

        # Empty ledger final close: active intent defers; clean variant seals,
        # rereads guards, and closes.
        seed_episode(fx, "F-empty", "E-empty-defer", state="Unloading", retire_requested=True, sealed=False)
        write_acquire_intent(fx, "F-empty", "E-empty-defer", execution_id="fx-empty-active", status="planned")
        empty_defer = final_close_tx(owner, "F-empty", "E-empty-defer")["result"]
        t.check("empty_ledger_close_defer", "empty ledger final close defers behind active intent", empty_defer["outcome"] == "DEFER_UNTIL_SEALED" and empty_defer["seal_write"] is False, outcome=empty_defer["outcome"], scan_rows=empty_defer["scan_rows"])
        seed_episode(fx, "F-empty", "E-empty-clean", state="Unloading", retire_requested=True, sealed=False)
        empty_clean = final_close_tx(owner, "F-empty", "E-empty-clean")["result"]
        t.check("empty_ledger_close_seal", "clean empty ledger seals and closes in independent final tx", empty_clean["outcome"] == "CLOSE_COMMITTED" and empty_clean["seal_write"] is True and empty_clean["reread_digest"]["roster_length"] == 0, outcome=empty_clean["outcome"], seal_write=empty_clean["seal_write"], reread_digest=empty_clean["reread_digest"])

        # Ordinary/admission read face in an Active provider gap.
        seed_episode(fx, "F-read", "E-active", state="Active", retire_requested=False, sealed=False)
        write_target(fx, "Kread", "eRead", 1, {"state": "active"}, 1)
        active_read = read_ordinary_target(ordinary, "F-read", "E-active", "Kread")
        active_admit = ordinary_admission(ordinary, snapshot_id="snap-active", consumer_fiber="CF", consumer_episode="CE", key="Kread", provider_fiber="F-read", provider_episode="E-active")
        t.check("ordinary_admission_active", "active coherent provider admits ordinary root read", active_read["outcome"] == "ok" and active_admit["outcome"] == "admit", active_read=active_read, active_admit=active_admit)
        # Retire-requested but lifecycle transition not yet committed: fail closed.
        from v26.w5.lane_a.control import fixture_call
        fixture_call(fx, "retire gap update", "w5spike.w5fx_update_episode('F-read','E-active','Active',true,false)")
        gap_read = read_ordinary_target(ordinary, "F-read", "E-active", "Kread")
        gap_admit = ordinary_admission(ordinary, snapshot_id="snap-gap", consumer_fiber="CF", consumer_episode="CE", key="Kread", provider_fiber="F-read", provider_episode="E-active")
        t.check("ordinary_admission_retire_gap", "retire-requested Active gap fails closed", gap_read["outcome"] == "rejected" and gap_read["rejection_class"] == "provider_retiring" and gap_admit["outcome"] == "reject" and gap_admit["rejection_class"] == "provider_retiring", gap_read=gap_read, gap_admit=gap_admit)

        # Partial inverse prefix episode: ordinary face rejects target/admission
        # and exposes only episode-level public state; auditor sees exact facts.
        seed_episode(fx, "F-read", "E-partial", state="Unloading", retire_requested=True, sealed=True)
        p2_input, p2_descriptor = seed_positive_inverse(fx, "F-read", "E-partial", 2, "eR2", "Kr2", {"state": "before2"})
        p1_input, p1_descriptor = seed_positive_inverse(fx, "F-read", "E-partial", 1, "eR1", "Kr1", {"state": "before1"})
        partial_consume = consume_inverse_tx(owner, "F-read", "E-partial", 2, p2_input, p2_descriptor)["result"]
        ordinary_read = read_ordinary_target(ordinary, "F-read", "E-partial", "Kr2")
        partial_admit = ordinary_admission(ordinary, snapshot_id="snap-partial", consumer_fiber="CF", consumer_episode="CE", key="Kr2", provider_fiber="F-read", provider_episode="E-partial")
        t.check("ordinary_prefix_read", "ordinary target read/admission reject during Unloading partial prefix", partial_consume["outcome"] == "INVERSE_CONSUMED" and ordinary_read["outcome"] == "rejected" and partial_admit["outcome"] == "reject" and partial_admit["rejection_class"] == "provider_retiring", ordinary_read=ordinary_read, partial_admit=partial_admit)
        public_rows = rows(ordinary, "select * from w5public.episode_status where fiber_id='F-read' and episode_id='E-partial'", "public episode")
        public_row = public_rows[0] if public_rows else {}
        public_keys = sorted(public_row.keys())
        t.check("ordinary_prefix_read", "approved projection exposes no inverse position progress debt or partial target", public_keys == ["episode_id", "fiber_id", "final_outcome", "visible_state"] and public_row["visible_state"] == "Unloading" and public_row["final_outcome"] is None, public_row=public_row, public_keys=public_keys)
        auditor_rows = rows(auditor, "select seq,status from w5spike.inverse_ledger where fiber_id='F-read' and episode_id='E-partial' order by seq desc", "auditor partial ledger")
        t.check("ordinary_prefix_read", "auditor positive control sees exact consumed prefix and pending suffix", auditor_rows == [{"seq": "2", "status": "consumed"}, {"seq": "1", "status": "pending"}], auditor_rows=auditor_rows)

        direct_target = ordinary.execute("select * from w5spike.effect_target")
        direct_ledger = ordinary.execute("select * from w5spike.inverse_ledger")
        direct_progress = ordinary.execute("select * from w5spike.lifecycle_progress")
        t.check("ordinary_base_denied", "ordinary cannot direct-read target ledger or progress base rows", direct_target.sqlstate == "42501" and direct_ledger.sqlstate == "42501" and direct_progress.sqlstate == "42501", denied_sqlstates={"effect_target": direct_target.sqlstate, "inverse_ledger": direct_ledger.sqlstate, "lifecycle_progress": direct_progress.sqlstate})
        close_attempt = ordinary.execute("select w5spike.w5ep_final_close('F-read','E-partial')")
        t.check("ordinary_close_denied", "ordinary cannot execute final-close write entrypoint", not close_attempt.ok and close_attempt.sqlstate == "42501", sqlstate=close_attempt.sqlstate, error=close_attempt.error_message.strip())

        owner_direct_write = owner.execute("update w5spike.effect_target set payload_state='{}'::jsonb where target_key='Kread'")
        fixture_direct_write = fx.execute("insert into w5spike.effect_target(target_key,owner_effect_id,owner_effect_version,payload_state,target_version) values('Kdirect-deny','eD',1,'{}'::jsonb,1)")
        owner_fixture_call = owner.execute("select w5spike.w5fx_delete_target('Kread')")
        t.check("positive_grant_closure", "runtime/fixture roles cannot bypass closed SECURITY DEFINER write surface", owner_direct_write.sqlstate == "42501" and fixture_direct_write.sqlstate == "42501" and owner_fixture_call.sqlstate == "42501", denied_sqlstates={"owner_direct_target_update": owner_direct_write.sqlstate, "fixture_direct_target_insert": fixture_direct_write.sqlstate, "owner_fixture_function": owner_fixture_call.sqlstate})

        write_pinc_rely(fx, pin_id="pin-partial", provider_fiber="F-read", provider_episode="E-partial", key="Kr2", relied=True, status="valid", pinned_payload={"state": "pinned-before-retirement"}, pinned_digest="pin-digest-partial")
        inverse_count_before = rows(auditor, "select count(*) as count from w5spike.inverse_ledger where fiber_id='F-read' and episode_id='E-partial'", "inverse count before pin read")[0]["count"]
        pin_read = read_teardown_safe_pin(ordinary, "pin-partial")
        inverse_count_after = rows(auditor, "select count(*) as count from w5spike.inverse_ledger where fiber_id='F-read' and episode_id='E-partial'", "inverse count after pin read")[0]["count"]
        t.check("teardown_safe_pin", "valid teardown-safe read follows pinned pre-retirement view without forward append", pin_read["outcome"] == "ok" and pin_read["pinned_payload"] == {"state": "pinned-before-retirement"} and pin_read["result_scope"] == "pinned_pre_retirement_committed_view" and inverse_count_before == inverse_count_after, pin_read=pin_read, inverse_count_before=inverse_count_before, inverse_count_after=inverse_count_after)
        invalid_pin = read_teardown_safe_pin(ordinary, "pin-absent")
        t.check("teardown_safe_pin", "absent pin rejects rather than falling back to current target", invalid_pin["outcome"] == "rejected" and invalid_pin["rejection_class"] == "invalid_or_absent_pin", invalid_pin=invalid_pin)

        consume_seq1 = consume_inverse_tx(owner, "F-read", "E-partial", 1, p1_input, p1_descriptor)["result"]
        carrier_after_seq1 = rows(auditor, "select last_consumed_seq,close_state from w5spike.w5_fixture_lifecycle_progress where fiber_id='F-read' and episode_id='E-partial'", "partial carrier after seq1")[0]
        t.check("fixture_lifecycle_progress", "seq-DESC progress carrier records current frontier rather than first maximum", consume_seq1["outcome"] == "INVERSE_CONSUMED" and carrier_after_seq1 == {"last_consumed_seq": "1", "close_state": "open"}, outcome=consume_seq1["outcome"], carrier_after_seq1=carrier_after_seq1)


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_seal_close_readface", main))
