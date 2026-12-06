#!/usr/bin/env python3
"""Narrow real-PQcancel outer-abort and positional-prefix corruption checks."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import time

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
    update_inverse_status,
    write_inverse,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow
from v26.w5.lane_a.pq_ctypes import sql_literal


ABORT_TABLE_ORDERS = {
    "episode": "order by fiber_id,episode_id",
    "inverse_ledger": "order by fiber_id,episode_id,seq",
    "effect_target": "order by target_key",
    "lifecycle_progress": "order by fiber_id,episode_id,progress_index",
    "receipt_journal": "order by receipt_id",
    "inverse_probe_event": "order by probe_id",
    "acquire_intent": "order by execution_id,attempt",
    "compensation_intent": "order by execution_id,attempt",
    "compensation_debt": "order by fiber_id,episode_id,inverse_seq,debt_kind",
    "compensation_control_event": "order by control_event_id",
    "compensation_peer_evidence": "order by receipt_id",
    "compensation_local_projection": "order by fiber_id,episode_id,inverse_seq,execution_id,attempt,adopted_original_settlement",
    "compensation_degraded_projection": "order by fiber_id,episode_id,inverse_seq,execution_id,attempt,degraded_kind",
    "w5_fixture_lifecycle_progress": "order by fiber_id,episode_id",
}


def abort_scope(auditor):
    return {
        table: system_table_snapshot(auditor, table, order_sql=order, label="abort " + table)
        for table, order in ABORT_TABLE_ORDERS.items()
    }


def consume_cancelled(owner, fiber, episode, seq, input_hash, descriptor_digest):
    begin = owner.execute("BEGIN")
    call = (
        "SELECT w5spike.w5ep_consume_inverse("
        + ",".join(
            [
                sql_literal(fiber),
                sql_literal(episode),
                str(seq),
                sql_literal(input_hash),
                sql_literal(descriptor_digest),
                "false",
                "2000",
            ]
        )
        + ")"
    )
    owner.send_query(call)
    time.sleep(0.25)
    cancel = owner.cancel()
    result = owner.wait_result(time.monotonic() + 5.0)
    rollback = owner.execute("ROLLBACK")
    return {"begin_ok": begin.ok, "cancel": cancel, "query_result": result, "rollback_ok": rollback.ok, "transaction_status": owner.transaction_status_name()}


def main(t):
    with W5Scratch(prefix="v26-w5-test-abort-") as scratch:
        fx = scratch.connect("w5_fixture", "abort_fixture")
        owner = scratch.connect("w5_owner", "abort_owner")
        auditor = scratch.connect("w5_auditor", "abort_auditor")

        # W5-02f: a real PQcancel after the compensation boundary but before
        # outer commit aborts the entire RetirementTx and leaves zero residue.
        fiber, episode, key, seq = "F-abort", "E-abort", "K-abort", 1
        seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, key, "eX", 1, {"state": "new"}, 5)
        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, seq, "eX", 1, [key])
        write_inverse(fx, fiber, episode, seq, "eX", 1, [key], {key: restore_piece("eBefore", 1, 0, {"state": "old"})})
        abort_baseline = abort_scope(auditor)
        cancelled = consume_cancelled(owner, fiber, episode, seq, input_hash, descriptor_digest)
        abort_after = abort_scope(auditor)
        abort_comparisons = {table: compare_snapshots(abort_baseline[table], abort_after[table]) for table in abort_baseline}
        qr = cancelled["query_result"]
        t.check("outer_abort_control", "controlled cancel reaches in-flight RetirementTx", cancelled["begin_ok"] and cancelled["cancel"].get("cancel_requested") is True and qr.sqlstate == "57014", sqlstate=qr.sqlstate, error=qr.error_message.strip(), cancel=cancelled["cancel"])
        t.check("outer_abort_control", "caller rolls back aborted outer transaction", cancelled["rollback_ok"] and cancelled["transaction_status"] == "PQTRANS_IDLE", rollback_ok=cancelled["rollback_ok"], transaction_status=cancelled["transaction_status"])
        target = rows(auditor, f"select owner_effect_id,payload_state,target_version from w5spike.effect_target where target_key='{key}'", "abort target")
        ledger = rows(auditor, f"select status,failure_code,interpreter_invocations,consumed_receipt_id from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq={seq}", "abort ledger")
        residue_counts = {
            "progress": rows(auditor, f"select count(*) as count from w5spike.lifecycle_progress where fiber_id='{fiber}' and episode_id='{episode}'", "progress count")[0]["count"],
            "receipts": rows(auditor, f"select count(*) as count from w5spike.receipt_journal where fiber_id='{fiber}' and episode_id='{episode}'", "receipt count")[0]["count"],
            "events": rows(auditor, f"select count(*) as count from w5spike.inverse_probe_event where fiber_id='{fiber}' and episode_id='{episode}'", "event count")[0]["count"],
        }
        fixture_input_tables = {"episode", "inverse_ledger", "effect_target", "w5_fixture_lifecycle_progress"}
        runtime_count_deltas = {
            table: abort_after[table]["row_count"] - abort_baseline[table]["row_count"]
            for table in abort_baseline
            if table not in fixture_input_tables
        }
        zero_residue = (
            json.loads(target[0]["payload_state"]) == {"state": "new"}
            and target[0]["owner_effect_id"] == "eX"
            and target[0]["target_version"] == "5"
            and ledger == [{"status": "pending", "failure_code": None, "interpreter_invocations": "0", "consumed_receipt_id": None}]
            and residue_counts == {"progress": "0", "receipts": "0", "events": "0"}
            and all(row["unchanged"] for row in abort_comparisons.values())
            and all(delta == 0 for delta in runtime_count_deltas.values())
        )
        t.check(
            "outer_abort_control",
            "whole transaction abort leaves zero new authoritative logical residue across inverse target progress receipt and compensation projections",
            zero_residue,
            target=target,
            ledger=ledger,
            residue_counts=residue_counts,
            abort_comparisons=abort_comparisons,
            runtime_count_deltas=runtime_count_deltas,
            fixture_input_labels={table: "pre-existing fixture_injected input, not runtime residue" for table in sorted(fixture_input_tables)},
            baseline_digests={table: abort_baseline[table]["logical_digest"] for table in abort_baseline},
            post_abort_digests={table: abort_after[table]["logical_digest"] for table in abort_after},
        )
        recovered = consume_inverse_tx(owner, fiber, episode, seq, input_hash, descriptor_digest)["result"]
        t.check("outer_abort_control", "same identity can be reread in a new transaction without invented failure", recovered["outcome"] == "INVERSE_CONSUMED", outcome=recovered["outcome"])

        # Corruption constructs.  Each uses a separate episode so fixture
        # status manipulation in one construct cannot contaminate another.
        def seed_inverse(episode_name, seq, effect, key):
            input_hash2, descriptor_digest2, _ = inverse_identity("F-corrupt", episode_name, seq, effect, 1, [key])
            write_inverse(fx, "F-corrupt", episode_name, seq, effect, 1, [key], {key: restore_piece("eBefore", 1, 0, {"state": "old"})})
            return input_hash2, descriptor_digest2

        def corrupt_ledger_snapshot(episode_name):
            return system_table_snapshot(
                auditor,
                "inverse_ledger",
                where_sql=f"where fiber_id='F-corrupt' and episode_id='{episode_name}'",
                order_sql="order by seq desc",
                label="corrupt ledger " + episode_name,
            )

        # Gap: positional seq-DESC roster [seq2 pending, seq1 consumed]; the
        # consumed position is 2 rather than exact prefix position 1.
        seed_episode(fx, "F-corrupt", "E-gap", state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, "Kgap", "eGap", 1, {"state": "new"}, 1)
        gap_input, gap_descriptor = seed_inverse("E-gap", 2, "eGap2", "Kgap")
        seed_inverse("E-gap", 1, "eGap1", "Kgap")
        update_inverse_status(fx, "F-corrupt", "E-gap", 1, "consumed", consumed_receipt_id="fx-gap-consumed")
        gap_before = corrupt_ledger_snapshot("E-gap")
        gap = consume_inverse_tx(owner, "F-corrupt", "E-gap", 2, gap_input, gap_descriptor)["result"]
        gap_after = corrupt_ledger_snapshot("E-gap")
        gap_comparison = compare_snapshots(gap_before, gap_after)
        t.check("corrupt_stop_gap", "positional gap returns CORRUPT_STOP", gap["outcome"] == "CORRUPT_STOP" and gap["construct_id"] == "positional_gap_or_out_of_order_consumption", outcome=gap["outcome"], construct_id=gap["construct_id"], ledger_snapshot=gap["ledger_snapshot"])
        gap_rows = rows(auditor, "select seq,status from w5spike.inverse_ledger where fiber_id='F-corrupt' and episode_id='E-gap' order by seq desc", "gap rows")
        t.check("corrupt_stop_gap", "independent before/after ledger proves gap is not auto-filled skipped or reordered", gap_rows[0]["status"] == "pending" and gap_rows[1]["status"] == "consumed" and gap_comparison["unchanged"], ledger_snapshot=gap_rows, comparison=gap_comparison, before=gap_before, after=gap_after)

        # Out-of-order request: all rows pending, so seq2 is not the positional
        # successor while seq3 heads the seq-DESC prefix.
        seed_episode(fx, "F-corrupt", "E-order", state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, "Korder", "eOrder", 1, {"state": "new"}, 1)
        for seq in (3, 2, 1):
            seed_inverse("E-order", seq, f"eOrder{seq}", "Korder")
        order_input, order_descriptor, _ = inverse_identity("F-corrupt", "E-order", 2, "eOrder2", 1, ["Korder"])
        order_before = corrupt_ledger_snapshot("E-order")
        out_of_order = consume_inverse_tx(owner, "F-corrupt", "E-order", 2, order_input, order_descriptor)["result"]
        order_after = corrupt_ledger_snapshot("E-order")
        order_comparison = compare_snapshots(order_before, order_after)
        t.check("corrupt_stop_out_of_order", "pending non-successor request returns CORRUPT_STOP", out_of_order["outcome"] == "CORRUPT_STOP" and out_of_order["construct_id"] == "out_of_order_request", outcome=out_of_order["outcome"], construct_id=out_of_order["construct_id"], ledger_snapshot=out_of_order["ledger_snapshot"])
        order_target = rows(auditor, "select payload_state from w5spike.effect_target where target_key='Korder'", "order target")
        t.check("corrupt_stop_out_of_order", "out-of-order request performs no target interpretation and independent ledger is unchanged", json.loads(order_target[0]["payload_state"]) == {"state": "new"} and order_comparison["unchanged"], target=order_target, comparison=order_comparison, before=order_before, after=order_after)

        # Duplicate effect identity in the already-consumed prefix.  Positions
        # are otherwise prefix-valid, isolating duplicate detection.
        seed_episode(fx, "F-corrupt", "E-dup", state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, "Kdup", "eDupNext", 1, {"state": "new"}, 1)
        seed_inverse("E-dup", 3, "eDup", "Kdup")
        seed_inverse("E-dup", 2, "eDup", "Kdup")
        dup_next_input, dup_next_descriptor = seed_inverse("E-dup", 1, "eDupNext", "Kdup")
        update_inverse_status(fx, "F-corrupt", "E-dup", 3, "consumed", consumed_receipt_id="fx-dup-3")
        update_inverse_status(fx, "F-corrupt", "E-dup", 2, "consumed", consumed_receipt_id="fx-dup-2")
        dup_before = corrupt_ledger_snapshot("E-dup")
        dup = consume_inverse_tx(owner, "F-corrupt", "E-dup", 1, dup_next_input, dup_next_descriptor)["result"]
        dup_after = corrupt_ledger_snapshot("E-dup")
        dup_comparison = compare_snapshots(dup_before, dup_after)
        t.check("corrupt_stop_duplicate", "duplicate effect identity returns CORRUPT_STOP", dup["outcome"] == "CORRUPT_STOP" and dup["construct_id"] == "duplicate_effect_identity", outcome=dup["outcome"], construct_id=dup["construct_id"], ledger_snapshot=dup["ledger_snapshot"])
        dup_next = rows(auditor, "select status,interpreter_invocations from w5spike.inverse_ledger where fiber_id='F-corrupt' and episode_id='E-dup' and seq=1", "dup next")
        t.check("corrupt_stop_duplicate", "duplicate construct does not consume next inverse and independent ledger is unchanged", dup_next == [{"status": "pending", "interpreter_invocations": "0"}] and dup_comparison["unchanged"], dup_next=dup_next, comparison=dup_comparison, before=dup_before, after=dup_after)


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_outer_abort_and_corrupt", main))
