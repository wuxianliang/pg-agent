#!/usr/bin/env python3
"""Narrow positive PG-native inverse and retry-identity checks for W5 Lane A."""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import (
    W5Scratch,
    consume_inverse_tx,
    inverse_identity,
    restore_piece,
    compare_snapshots,
    rows,
    seed_episode,
    system_table_snapshot,
    target_key_diff,
    write_inverse,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow


def main(t):
    with W5Scratch(prefix="v26-w5-test-positive-") as scratch:
        fx = scratch.connect("w5_fixture", "positive_fixture")
        owner = scratch.connect("w5_owner", "positive_owner")
        auditor = scratch.connect("w5_auditor", "positive_auditor")

        fiber, episode, key, seq = "F-positive", "epC-positive", "K-positive", 3
        seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, key, "eC", 3, {"generation": "C", "owned_by": "epC"}, 3)
        write_target(fx, "K-unrelated", "eU", 1, {"generation": "unrelated"}, 9)
        keys = [key]
        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, seq, "eC", 3, keys)
        write_inverse(
            fx,
            fiber,
            episode,
            seq,
            "eC",
            3,
            keys,
            {key: restore_piece("eB", 2, 2, {"generation": "B", "owned_by": "epB"})},
        )

        before_target_table = system_table_snapshot(auditor, "effect_target", order_sql="order by target_key", label="positive before target table")
        positive = consume_inverse_tx(owner, fiber, episode, seq, input_hash, descriptor_digest)
        after_target_table = system_table_snapshot(auditor, "effect_target", order_sql="order by target_key", label="positive after target table")
        target_table_diff = target_key_diff(before_target_table, after_target_table)
        result = positive["result"]
        t.check("positive_current_owner", "current-owner inverse consumed", positive["commit_ok"] and result["outcome"] == "INVERSE_CONSUMED", outcome=result["outcome"], commit_ok=positive["commit_ok"])
        t.check("positive_current_owner", "write set is exactly own target key", result["exact_write_set"] == keys and result["target_diff_whitelist"] == keys, exact_write_set=result["exact_write_set"], target_diff_whitelist=result["target_diff_whitelist"])
        row = rows(auditor, f"select xmin::text as xmin,target_key,owner_effect_id,owner_effect_version,payload_state,target_version from w5spike.effect_target where target_key='{key}'", "positive target")[0]
        payload = json.loads(row["payload_state"])
        t.check("positive_current_owner", "only own contribution reverted C to prior B", payload == {"generation": "B", "owned_by": "epB"} and row["owner_effect_id"] == "eB" and row["owner_effect_version"] == "2" and row["target_version"] == "2", target_row=row)
        unrelated_before = next(row for row in before_target_table["logical_rows"] if row["target_key"] == "K-unrelated")
        unrelated_after = next(row for row in after_target_table["logical_rows"] if row["target_key"] == "K-unrelated")
        t.check(
            "positive_current_owner",
            "full auditor target-table diff is exactly own key and unrelated newer row unchanged",
            target_table_diff["write_keys"] == [key]
            and target_table_diff["removed_keys"] == []
            and target_table_diff["added_keys"] == []
            and unrelated_before == unrelated_after
            and unrelated_after["owner_effect_id"] == "eU"
            and json.loads(unrelated_after["payload_state"]) == {"generation": "unrelated"}
            and unrelated_after["target_version"] == "9",
            target_table_diff=target_table_diff,
            unrelated_before=unrelated_before,
            unrelated_after=unrelated_after,
            before_digest=before_target_table["logical_digest"],
            after_digest=after_target_table["logical_digest"],
        )

        ledger = rows(auditor, f"select status,consumed_receipt_id,interpreter_invocations from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq={seq}", "positive ledger")
        progress = rows(auditor, f"select txid::text as txid,result,receipt_id from w5spike.lifecycle_progress where fiber_id='{fiber}' and episode_id='{episode}'", "positive progress")
        receipts = rows(auditor, f"select txid::text as txid,receipt_id from w5spike.receipt_journal where fiber_id='{fiber}' and episode_id='{episode}'", "positive receipts")
        events = rows(auditor, f"select txid::text as txid,event_kind from w5spike.inverse_probe_event where fiber_id='{fiber}' and episode_id='{episode}' and event_kind='inverse_consumed'", "consumed event")
        same_txid = bool(progress and receipts and events) and len({progress[0]["txid"], receipts[0]["txid"], events[0]["txid"]}) == 1
        t.check("positive_current_owner", "consumed marker receipt progress share txid and target effect is visible after the single RetirementTx commit", ledger[0]["status"] == "consumed" and progress[0]["result"] == "advance" and same_txid, ledger=ledger, progress=progress, receipts=receipts, inverse_consumed_event=events, target_xmin=row["xmin"], target_xmin_note="PostgreSQL xmin may be the PL/pgSQL subtransaction id even though the outer RetirementTx has one commit")
        carrier = rows(auditor, f"select last_consumed_seq,close_state from w5spike.w5_fixture_lifecycle_progress where fiber_id='{fiber}' and episode_id='{episode}'", "progress carrier")
        t.check("positive_current_owner", "fixture lifecycle progress carrier advanced in same consumption result", carrier == [{"last_consumed_seq": str(seq), "close_state": "open"}], carrier=carrier)

        retry_before = {
            "inverse_ledger": system_table_snapshot(auditor, "inverse_ledger", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by seq", label="retry ledger before"),
            "effect_target": system_table_snapshot(auditor, "effect_target", where_sql=f"where target_key='{key}'", order_sql="order by target_key", label="retry target before"),
            "lifecycle_progress": system_table_snapshot(auditor, "lifecycle_progress", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by progress_index", label="retry progress before"),
        }
        progress_count_before = retry_before["lifecycle_progress"]["row_count"]
        invocation_before = retry_before["inverse_ledger"]["rows"][0]["interpreter_invocations"]
        retry = consume_inverse_tx(owner, fiber, episode, seq, input_hash, descriptor_digest)["result"]
        retry_after = {
            "inverse_ledger": system_table_snapshot(auditor, "inverse_ledger", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by seq", label="retry ledger after"),
            "effect_target": system_table_snapshot(auditor, "effect_target", where_sql=f"where target_key='{key}'", order_sql="order by target_key", label="retry target after"),
            "lifecycle_progress": system_table_snapshot(auditor, "lifecycle_progress", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by progress_index", label="retry progress after"),
        }
        retry_comparisons = {table: compare_snapshots(retry_before[table], retry_after[table]) for table in retry_before}
        invocation_after = retry_after["inverse_ledger"]["rows"][0]["interpreter_invocations"]
        progress_count_after = retry_after["lifecycle_progress"]["row_count"]
        t.check("consumed_retry_adopt", "same consumed identity adopts prior settlement", retry["outcome"] == "ADOPT_PRIOR_SETTLEMENT" and retry["interpreter_invocation_delta"] == 0, outcome=retry["outcome"], retry=retry)
        t.check("consumed_retry_adopt", "retry performs zero new interpreter invocation/effect/progress", invocation_before == "1" and invocation_after == "1" and progress_count_before == progress_count_after, invocation_before=invocation_before, invocation_after=invocation_after, progress_count_before=progress_count_before, progress_count_after=progress_count_after)
        t.check("consumed_retry_adopt", "independent auditor ledger target and progress logical digests unchanged across retry", all(row["unchanged"] for row in retry_comparisons.values()), retry_comparisons=retry_comparisons, before_digests={k: v["logical_digest"] for k, v in retry_before.items()}, after_digests={k: v["logical_digest"] for k, v in retry_after.items()})

        wrong = consume_inverse_tx(owner, fiber, episode, seq, input_hash + "00", descriptor_digest)["result"]
        wrong_after = {
            "inverse_ledger": system_table_snapshot(auditor, "inverse_ledger", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by seq", label="wrong ledger after"),
            "effect_target": system_table_snapshot(auditor, "effect_target", where_sql=f"where target_key='{key}'", order_sql="order by target_key", label="wrong target after"),
            "lifecycle_progress": system_table_snapshot(auditor, "lifecycle_progress", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by progress_index", label="wrong progress after"),
        }
        wrong_comparisons = {table: compare_snapshots(retry_after[table], wrong_after[table]) for table in retry_after}
        event_count = rows(auditor, f"select count(*) as count from w5spike.inverse_probe_event where fiber_id='{fiber}' and episode_id='{episode}'", "event count")[0]["count"]
        ledger_after_wrong = rows(auditor, f"select status,interpreter_invocations from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq={seq}", "ledger after wrong identity")
        t.check("identity_mismatch_rejected", "same inverse key with different input hash is rejected", wrong["outcome"] == "IDENTITY_MISMATCH_REJECTED" and wrong["identity_compare"]["input_hash_match"] is False, outcome=wrong["outcome"], identity_compare=wrong["identity_compare"])
        t.check("identity_mismatch_rejected", "identity mismatch performs no execution or status rewrite", event_count == "5" and ledger_after_wrong == [{"status": "consumed", "interpreter_invocations": "1"}], event_count=event_count, ledger_after_wrong=ledger_after_wrong)
        t.check("identity_mismatch_rejected", "independent auditor ledger target and progress logical digests unchanged across rejection", all(row["unchanged"] for row in wrong_comparisons.values()), wrong_comparisons=wrong_comparisons)


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_positive_and_retry", main))
