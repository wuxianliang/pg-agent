#!/usr/bin/env python3
"""Narrow scratch-only ordinary forward-write admission binding checks."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import (
    W5Scratch,
    consume_inverse_tx,
    fixture_call,
    ordinary_forward_write,
    rows,
    seed_episode,
    write_pinc_rely,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow
from v26.w5.lane_a.pq_ctypes import sql_jsonb, sql_literal


def q(v):
    return "'" + str(v).replace("'", "''") + "'"


def fw(ordinary, snapshot, fiber, episode, key, **overrides):
    args = dict(
        snapshot_id=snapshot,
        consumer_fiber="CF",
        consumer_episode="CE",
        key=key,
        provider_fiber=fiber,
        provider_episode=episode,
        forward_effect_id="eFwd-" + snapshot,
        forward_effect_version=1,
        forward_payload={"state": "after", "snapshot": snapshot},
    )
    args.update(overrides)
    return ordinary_forward_write(ordinary, **args)


def inverse_count(auditor, fiber, episode):
    return rows(
        auditor,
        f"select count(*) as count from w5spike.inverse_ledger where fiber_id={q(fiber)} and episode_id={q(episode)}",
        "inverse count",
    )[0]["count"]


def main(t):
    with W5Scratch(prefix="v26-w5-test-forward-") as scratch:
        fx = scratch.connect("w5_fixture", "forward_fixture")
        ordinary = scratch.connect("w5_ordinary", "forward_ordinary")
        auditor = scratch.connect("w5_auditor", "forward_auditor")
        owner = scratch.connect("w5_owner", "forward_owner")

        # Admitted holder COMMIT: the inverse/effect pair is invisible before
        # commit and lands together in the same caller-controlled transaction.
        seed_episode(fx, "F-fw", "E-commit", state="Active", retire_requested=False, sealed=False)
        write_target(fx, "K-fw-commit", "eBefore", 1, {"state": "before"}, 4)
        begin = ordinary.execute("BEGIN")
        admitted = fw(ordinary, "snap-fw-commit", "F-fw", "E-commit", "K-fw-commit")
        pre_inverse = inverse_count(auditor, "F-fw", "E-commit")
        pre_target = rows(auditor, "select payload_state,target_version from w5spike.effect_target where target_key='K-fw-commit'", "precommit target")[0]
        commit = ordinary.execute("COMMIT")
        post_inverse = rows(auditor, "select seq,effect_id,status,restore_state from w5spike.inverse_ledger where fiber_id='F-fw' and episode_id='E-commit'", "post inverse")
        post_target = rows(auditor, "select owner_effect_id,payload_state,target_version from w5spike.effect_target where target_key='K-fw-commit'", "post target")[0]
        post_snapshot = rows(auditor, "select admission_decision from w5spike.w5_fixture_admission_snapshot where snapshot_id='snap-fw-commit'", "post snapshot")
        restore = json.loads(post_inverse[0]["restore_state"])["K-fw-commit"]
        t.check(
            "forward_commit_atomicity",
            "admitted holder COMMIT lands exactly one forward inverse and effect together",
            begin.ok
            and commit.ok
            and admitted["outcome"] == "admit"
            and admitted["forward_inverse_rows"] == 1
            and admitted["effect_rows"] == 1
            and admitted["seq"] == 1
            and admitted["lock_facts"]["episode_lock_mode"] == "FOR SHARE"
            and admitted["lock_facts"]["statement_level_snapshot"] is True
            and pre_inverse == "0"
            and json.loads(pre_target["payload_state"]) == {"state": "before"}
            and len(post_inverse) == 1
            and post_inverse[0]["status"] == "pending"
            and post_target["owner_effect_id"] == "eFwd-snap-fw-commit"
            and json.loads(post_target["payload_state"])["state"] == "after"
            and post_target["target_version"] == "5"
            and restore["prior_present"] is True
            and restore["payload"] == {"state": "before"}
            and post_snapshot == [{"admission_decision": "admit"}],
            result=admitted,
            inverse=post_inverse,
            target=post_target,
        )

        # The forward-generated inverse is not merely a row shape: for the
        # update branch it is executable by the existing PG-native retirement
        # interpreter after the provider enters the sealed unloading path.
        forward_identity = rows(auditor, "select input_hash,descriptor_digest from w5spike.inverse_ledger where fiber_id='F-fw' and episode_id='E-commit' and seq=1", "forward identity")[0]
        fixture_call(fx, "forward episode unloading", "w5spike.w5fx_update_episode('F-fw','E-commit','Unloading',true,true)")
        consumed = consume_inverse_tx(owner, "F-fw", "E-commit", 1, forward_identity["input_hash"], forward_identity["descriptor_digest"])["result"]
        restored = rows(auditor, "select owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target where target_key='K-fw-commit'", "restored target")[0]
        t.check(
            "forward_inverse_executable",
            "committed forward inverse is consumable and restores prior owner payload and target version",
            consumed["outcome"] == "INVERSE_CONSUMED"
            and consumed["atomic_triple"]["same_top_level_transaction"] is True
            and restored["owner_effect_id"] == "eBefore"
            and restored["owner_effect_version"] == "1"
            and json.loads(restored["payload_state"]) == {"state": "before"}
            and restored["target_version"] == "4",
            consume=consumed,
            restored=restored,
        )

        # Admitted holder ROLLBACK: function did not commit internally, so the
        # inverse/effect/audit rows leave no residue.
        seed_episode(fx, "F-fw", "E-rollback", state="Active", retire_requested=False, sealed=False)
        write_target(fx, "K-fw-rollback", "eBefore", 1, {"state": "keep"}, 2)
        ordinary.execute("BEGIN")
        rollback_admit = fw(ordinary, "snap-fw-rollback", "F-fw", "E-rollback", "K-fw-rollback")
        rollback = ordinary.execute("ROLLBACK")
        rb_inverse = inverse_count(auditor, "F-fw", "E-rollback")
        rb_target = rows(auditor, "select payload_state,target_version from w5spike.effect_target where target_key='K-fw-rollback'", "rollback target")[0]
        rb_snapshot = rows(auditor, "select count(*) as count from w5spike.w5_fixture_admission_snapshot where snapshot_id='snap-fw-rollback'", "rollback snapshot")[0]["count"]
        t.check(
            "forward_rollback_zero_residue",
            "admitted holder ROLLBACK leaves no inverse effect or audit residue",
            rollback_admit["outcome"] == "admit"
            and rollback.ok
            and rb_inverse == "0"
            and json.loads(rb_target["payload_state"]) == {"state": "keep"}
            and rb_target["target_version"] == "2"
            and rb_snapshot == "0",
            result=rollback_admit,
            target=rb_target,
        )

        # Fail-closed rejection variants.  Audit snapshot rows may commit, but
        # forward inverse/effect writes must be exactly zero.
        variants = []
        def reject_case(name, episode_state=None, retire=True, sealed=True, key_exists=True, **call_overrides):
            fiber, episode, key = "F-fw-rej", "E-" + name, "K-" + name
            if episode_state is not None:
                seed_episode(fx, fiber, episode, state=episode_state, retire_requested=retire, sealed=sealed)
            if key_exists:
                write_target(fx, key, "eBefore", 1, {"state": "before"}, 1)
            result = fw(ordinary, "snap-" + name, fiber, episode, key, **call_overrides)
            inv = inverse_count(auditor, fiber, episode)
            variants.append({"variant": name, "result": result, "inverse_count": inv})
            return result, inv, key

        r, inv, key = reject_case("retiregap", "Active", retire=True, sealed=False)
        t.check("forward_reject_zero_write", "retire-requested Active gap rejects with zero forward rows", r["outcome"] == "reject" and r["rejection_class"] == "provider_retiring" and r["forward_inverse_rows"] == 0 and r["effect_rows"] == 0 and inv == "0", result=r)
        r, inv, key = reject_case("unloading", "Unloading", retire=True, sealed=True)
        t.check("forward_reject_zero_write", "Unloading provider rejects with zero forward rows", r["outcome"] == "reject" and r["rejection_class"] == "provider_retiring" and inv == "0", result=r)
        r, inv, key = reject_case("closed", "Closed", retire=True, sealed=True)
        t.check("forward_reject_zero_write", "Closed provider rejects with zero forward rows", r["outcome"] == "reject" and r["rejection_class"] == "provider_unavailable" and inv == "0", result=r)
        r, inv, key = reject_case("absent", None, key_exists=False)
        t.check("forward_reject_zero_write", "absent provider rejects with zero forward rows", r["outcome"] == "reject" and r["rejection_class"] == "provider_unavailable" and inv == "0", result=r)
        r, inv, key = reject_case("drift", "Active", retire=False, sealed=False, caller_target_equals_committed_view=False)
        t.check("forward_reject_zero_write", "caller target/omega drift rejects with zero forward rows", r["outcome"] == "reject" and r["rejection_class"] == "resolution_drift_pending" and inv == "0", result=r)
        r, inv, key = reject_case("postseal", "Active", retire=False, sealed=True)
        t.check("forward_post_seal_no_append", "post-seal provider cannot append forward inverse or effect", r["outcome"] == "reject" and r["rejection_class"] == "provider_retiring" and r["post_seal_no_append"] is True and r["forward_inverse_rows"] == 0 and r["effect_rows"] == 0 and inv == "0", result=r)

        # Invalid captured pin must fail closed even when provider state is otherwise coherent.
        fiber, episode, key = "F-fw-rej", "E-invalidpin", "K-invalidpin"
        seed_episode(fx, fiber, episode, state="Active", retire_requested=False, sealed=False)
        write_target(fx, key, "eBefore", 1, {"state": "before"}, 1)
        write_pinc_rely(
            fx,
            pin_id="pin-invalid-fw",
            provider_fiber=fiber,
            provider_episode=episode,
            key=key,
            relied=True,
            status="invalid",
            pinned_payload={"state": "before"},
            pinned_digest="wrong-digest",
            consumer_fiber="CF",
            consumer_episode="CE",
        )
        invalid_pin = fw(ordinary, "snap-invalidpin", fiber, episode, key, captured_pin_id="pin-invalid-fw", captured_pin_digest="wrong-digest")
        t.check(
            "forward_reject_zero_write",
            "invalid captured pin rejects with zero forward rows",
            invalid_pin["outcome"] == "reject" and invalid_pin["rejection_class"] == "invalid_captured_pin" and invalid_pin["forward_inverse_rows"] == 0 and invalid_pin["effect_rows"] == 0 and inverse_count(auditor, fiber, episode) == "0",
            result=invalid_pin,
        )


        # Valid captured pin remains admissible, and an absent target uses the
        # insert branch of the single-key scratch surrogate.
        fiber, episode, key = "F-fw", "E-validpin", "K-validpin"
        seed_episode(fx, fiber, episode, state="Active", retire_requested=False, sealed=False)
        write_pinc_rely(
            fx,
            pin_id="pin-valid-fw",
            provider_fiber=fiber,
            provider_episode=episode,
            key=key,
            relied=True,
            status="valid",
            pinned_payload={"state": "pinned"},
            pinned_digest="pin-digest-fw",
            consumer_fiber="CF",
            consumer_episode="CE",
        )
        ordinary.execute("BEGIN")
        valid_pin = fw(
            ordinary,
            "snap-validpin",
            fiber,
            episode,
            key,
            captured_pin_id="pin-valid-fw",
            captured_pin_digest="pin-digest-fw",
        )
        ordinary.execute("COMMIT")
        vp_inverse = rows(auditor, "select seq,status,restore_state from w5spike.inverse_ledger where fiber_id='F-fw' and episode_id='E-validpin'", "valid pin inverse")
        vp_target = rows(auditor, "select owner_effect_id,payload_state,target_version from w5spike.effect_target where target_key='K-validpin'", "valid pin target")[0]
        vp_restore = json.loads(vp_inverse[0]["restore_state"])["K-validpin"] if vp_inverse else {}
        t.check(
            "forward_valid_pin_insert",
            "valid captured pin admits and absent target uses insert branch with prior absence bound",
            valid_pin["outcome"] == "admit"
            and valid_pin["snapshot_fields"]["captured_pin_valid"] is True
            and valid_pin["forward_inverse_rows"] == 1
            and len(vp_inverse) == 1
            and vp_restore.get("prior_present") is False
            and vp_restore.get("payload") is None
            and vp_target["owner_effect_id"] == "eFwd-snap-validpin"
            and vp_target["target_version"] == "1",
            result=valid_pin,
            inverse=vp_inverse,
            target=vp_target,
        )

        # The inverse of the insert branch is executable too: after ownership
        # is confirmed, prior_present=false deletes exactly that target row.
        insert_identity = rows(auditor, "select input_hash,descriptor_digest from w5spike.inverse_ledger where fiber_id='F-fw' and episode_id='E-validpin' and seq=1", "insert inverse identity")[0]
        fixture_call(fx, "validpin episode unloading", "w5spike.w5fx_update_episode('F-fw','E-validpin','Unloading',true,true)")
        insert_consumed = consume_inverse_tx(owner, "F-fw", "E-validpin", 1, insert_identity["input_hash"], insert_identity["descriptor_digest"])["result"]
        insert_target_after = rows(auditor, "select count(*) as count from w5spike.effect_target where target_key='K-validpin'", "insert inverse target after")[0]["count"]
        t.check(
            "forward_insert_inverse_deletes",
            "inverse of absent-target insert consumes and deletes exactly the inserted target",
            insert_consumed["outcome"] == "INVERSE_CONSUMED"
            and insert_consumed["atomic_triple"]["same_top_level_transaction"] is True
            and insert_target_after == "0",
            consume=insert_consumed,
            target_count=insert_target_after,
        )

        # Ordinary still has no base-table bypass, even though the SECURITY
        # DEFINER entrypoint can write through the narrow approved path.
        direct_select = ordinary.execute("select * from w5spike.effect_target")
        direct_insert = ordinary.execute("insert into w5spike.effect_target(target_key,owner_effect_id,owner_effect_version,payload_state,target_version) values('K-bypass','e',1,'{}'::jsonb,1)")
        direct_update = ordinary.execute("update w5spike.effect_target set payload_state='{}'::jsonb where target_key='K-bypass'")
        direct_delete = ordinary.execute("delete from w5spike.effect_target where target_key='K-bypass'")
        forward_args = [
            sql_literal("snap-permission"), sql_literal("CF"), sql_literal("CE"), sql_literal("K-permission"),
            sql_literal("F-fw"), sql_literal("E-commit"), sql_literal("contract-fixture"), sql_literal(True),
            sql_literal("omega-fixture"), sql_literal(None), sql_literal(None), sql_literal("ordinary_forward_write"),
            sql_literal("eFwd-permission"), "1", sql_jsonb({}),
            sql_literal("0" * 64), sql_literal("0" * 64), sql_literal("0" * 64),
        ]
        forward_call = "select w5spike.w5ordinary_forward_write(" + ",".join(forward_args) + ")"
        owner_execute = owner.execute(forward_call)
        fixture_execute = fx.execute(forward_call)
        auditor_execute = auditor.execute(forward_call)
        t.check(
            "forward_permission_closure",
            "ordinary has no base-table bypass and non-ordinary roles cannot execute forward entrypoint",
            direct_select.sqlstate == "42501"
            and direct_insert.sqlstate == "42501"
            and direct_update.sqlstate == "42501"
            and direct_delete.sqlstate == "42501"
            and owner_execute.sqlstate == "42501"
            and fixture_execute.sqlstate == "42501"
            and auditor_execute.sqlstate == "42501",
            select_sqlstate=direct_select.sqlstate,
            insert_sqlstate=direct_insert.sqlstate,
            update_sqlstate=direct_update.sqlstate,
            delete_sqlstate=direct_delete.sqlstate,
            owner_execute_sqlstate=owner_execute.sqlstate,
            fixture_execute_sqlstate=fixture_execute.sqlstate,
            auditor_execute_sqlstate=auditor_execute.sqlstate,
        )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_forward_write_admission", main))
