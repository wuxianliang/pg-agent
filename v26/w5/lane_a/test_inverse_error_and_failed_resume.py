#!/usr/bin/env python3
"""Narrow ordinary-inverse-error boundary and failed-resume checks."""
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
    restore_piece,
    compare_snapshots,
    rows,
    seed_episode,
    system_table_snapshot,
    write_inverse,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow


def main(t):
    with W5Scratch(prefix="v26-w5-test-inverr-") as scratch:
        fx = scratch.connect("w5_fixture", "inverr_fixture")
        owner = scratch.connect("w5_owner", "inverr_owner")
        auditor = scratch.connect("w5_auditor", "inverr_auditor")

        fiber, episode = "F-inverr", "E-inverr"
        seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, "Kerr1", "eX1", 1, {"state": "new1"}, 11)
        write_target(fx, "Kerr2", "eX2", 1, {"state": "new2"}, 12)
        write_target(fx, "Kerr3", "eX2", 1, {"state": "new3"}, 13)

        identities = {}
        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, 1, "eX1", 1, ["Kerr1"])
        identities[1] = (input_hash, descriptor_digest)
        write_inverse(
            fx,
            fiber,
            episode,
            1,
            "eX1",
            1,
            ["Kerr1"],
            {"Kerr1": restore_piece("eBefore", 1, 0, {"state": "old1"})},
        )
        error_keys = ["Kerr2", "Kerr3"]
        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, 2, "eX2", 1, error_keys)
        identities[2] = (input_hash, descriptor_digest)
        write_inverse(
            fx,
            fiber,
            episode,
            2,
            "eX2",
            1,
            error_keys,
            {
                "Kerr2": restore_piece("eBefore", 1, 0, {"state": "old2"}),
                "Kerr3": restore_piece("eBefore", 1, 0, {"state": "old3"}),
            },
        )

        before = rows(auditor, "select target_key,owner_effect_id,payload_state,target_version from w5spike.effect_target where target_key in ('Kerr1','Kerr2','Kerr3') order by target_key", "before targets")
        input_hash, descriptor_digest = identities[2]
        failure = consume_inverse_tx(owner, fiber, episode, 2, input_hash, descriptor_digest, force_inverse_error=True)
        result = failure["result"]
        t.check("ordinary_inverse_error", "outer RetirementTx commits inverse_failed", failure["commit_ok"] and result["outcome"] == "INVERSE_FAILED_COMMITTED" and result["failure_kind"] == "ordinary_inverse_error", outcome=result["outcome"], failure_kind=result["failure_kind"], commit_ok=failure["commit_ok"])
        t.check("ordinary_inverse_error", "compensation boundary opened and rolled back", result["boundary_opened"] is True and result["boundary_rolled_back"] is True, boundary_opened=result["boundary_opened"], boundary_rolled_back=result["boundary_rolled_back"])
        after = rows(auditor, "select target_key,owner_effect_id,payload_state,target_version from w5spike.effect_target where target_key in ('Kerr1','Kerr2','Kerr3') order by target_key", "after targets")
        t.check("ordinary_inverse_error", "first partial compensation write disappeared and second key was never written", after == before, before=before, after=after)
        ledger2 = rows(auditor, f"select status,failure_code,interpreter_invocations,diagnostic from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq=2", "failed inverse")
        t.check("ordinary_inverse_error", "failure diagnostic persisted outside rolled-back boundary", ledger2[0]["status"] == "inverse_failed" and ledger2[0]["failure_code"] == "ordinary_inverse_error" and ledger2[0]["interpreter_invocations"] == "1" and "boundary_rolled_back" in ledger2[0]["diagnostic"], ledger2=ledger2)
        events = rows(auditor, f"select event_kind from w5spike.inverse_probe_event where fiber_id='{fiber}' and episode_id='{episode}' order by probe_id", "events")
        kinds = [row["event_kind"] for row in events]
        t.check("ordinary_inverse_error", "probe sequence has open rollback outer failure and no surviving target-write event", kinds == ["owner_compare_after_lock", "compensation_boundary_opened", "compensation_boundary_rolled_back", "inverse_failed_committed"], events=events)
        progress = rows(auditor, f"select result,tx_kind,receipt_id from w5spike.lifecycle_progress where fiber_id='{fiber}' and episode_id='{episode}'", "progress")
        t.check("ordinary_inverse_error", "outer no-advance progress committed", progress == [{"result": "no-advance", "tx_kind": "RetirementTx", "receipt_id": f"w5spike:retire:{fiber}:{episode}:2"}], progress=progress)

        resume_scope_before = {
            "inverse_ledger": system_table_snapshot(auditor, "inverse_ledger", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by seq", label="resume ledger before"),
            "effect_target": system_table_snapshot(auditor, "effect_target", where_sql="where target_key in ('Kerr1','Kerr2','Kerr3')", order_sql="order by target_key", label="resume targets before"),
            "lifecycle_progress": system_table_snapshot(auditor, "lifecycle_progress", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by progress_index", label="resume progress before"),
        }
        progress_count_before = resume_scope_before["lifecycle_progress"]["row_count"]
        for attempt in (1, 2):
            retry = consume_inverse_tx(owner, fiber, episode, 2, input_hash, descriptor_digest)["result"]
            t.check("failed_resume_no_auto_retry", f"failed same-identity resume {attempt} blocks/adopts without execution", retry["outcome"] == "BLOCKED_INVERSE_FAILED" and retry["interpreter_invocation_delta"] == 0, attempt=attempt, outcome=retry["outcome"], retry=retry)
        resume_scope_after = {
            "inverse_ledger": system_table_snapshot(auditor, "inverse_ledger", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by seq", label="resume ledger after"),
            "effect_target": system_table_snapshot(auditor, "effect_target", where_sql="where target_key in ('Kerr1','Kerr2','Kerr3')", order_sql="order by target_key", label="resume targets after"),
            "lifecycle_progress": system_table_snapshot(auditor, "lifecycle_progress", where_sql=f"where fiber_id='{fiber}' and episode_id='{episode}'", order_sql="order by progress_index", label="resume progress after"),
        }
        resume_comparisons = {table: compare_snapshots(resume_scope_before[table], resume_scope_after[table]) for table in resume_scope_before}
        ledger2_after = rows(auditor, f"select interpreter_invocations from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq=2", "failed inverse after retries")
        progress_count_after = resume_scope_after["lifecycle_progress"]["row_count"]
        t.check("failed_resume_no_auto_retry", "retry attempts do not increment interpreter or progress", ledger2_after[0]["interpreter_invocations"] == "1" and progress_count_before == progress_count_after, ledger2_after=ledger2_after, progress_count_before=progress_count_before, progress_count_after=progress_count_after)
        t.check("failed_resume_no_auto_retry", "independent auditor ledger target and progress logical digests unchanged across repeated resumes", all(row["unchanged"] for row in resume_comparisons.values()), resume_comparisons=resume_comparisons, before_digests={k: v["logical_digest"] for k, v in resume_scope_before.items()}, after_digests={k: v["logical_digest"] for k, v in resume_scope_after.items()})

        suffix_input, suffix_descriptor = identities[1]
        suffix_attempt = consume_inverse_tx(owner, fiber, episode, 1, suffix_input, suffix_descriptor)["result"]
        suffix_row = rows(auditor, f"select status,interpreter_invocations from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq=1", "suffix row")
        t.check("failed_resume_no_auto_retry", "failed inverse blocks suffix rather than being skipped", suffix_attempt["outcome"] == "BLOCKED_INVERSE_FAILED" and suffix_row == [{"status": "pending", "interpreter_invocations": "0"}], suffix_attempt=suffix_attempt, suffix_row=suffix_row)
        close = final_close_tx(owner, fiber, episode)["result"]
        t.check("failed_resume_no_auto_retry", "final close remains blocked", close["outcome"] == "CLOSE_BLOCKED" and "inverse_failed_present" in close["blocking_reasons"], close=close)


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_inverse_error_and_failed_resume", main))
