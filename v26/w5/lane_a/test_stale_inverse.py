#!/usr/bin/env python3
"""Narrow W5 Lane A checks for W5-01 stale inverse interception.

Non-authoritative scratch-only script; not pytest and not a gate.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import (
    W5Scratch,
    compare_snapshots,
    consume_inverse_tx,
    final_close_tx,
    inverse_identity,
    restore_piece,
    rows,
    seed_episode,
    system_table_snapshot,
    write_inverse,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow


def seed_positional_stale(fx, *, fiber: str, episode: str, key: str, suffix_key: str, old_effect: str, old_version: int, restore_payload: str):
    """Seed seq-DESC position 1 as stale failure and position 2 as pending suffix."""
    seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
    write_target(fx, key, "eC", 3, {"generation": "C"}, 3)
    write_target(fx, suffix_key, "eSuffix", 1, {"state": "suffix-current"}, 4)
    input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, 2, old_effect, old_version, [key])
    write_inverse(fx, fiber, episode, 2, old_effect, old_version, [key], {key: restore_piece("eA0", 1, 0, {"generation": restore_payload})})
    suffix_input, suffix_descriptor, _ = inverse_identity(fiber, episode, 1, "eSuffix", 1, [suffix_key])
    write_inverse(fx, fiber, episode, 1, "eSuffix", 1, [suffix_key], {suffix_key: restore_piece("eBeforeSuffix", 1, 0, {"state": "suffix-before"})})
    return (input_hash, descriptor_digest), (suffix_input, suffix_descriptor)


def main(t):
    with W5Scratch(prefix="v26-w5-test-stale-") as scratch:
        fx = scratch.connect("w5_fixture", "stale_fixture")
        owner = scratch.connect("w5_owner", "stale_owner")
        auditor = scratch.connect("w5_auditor", "stale_auditor")

        cases = [
            ("two_generation_stale", "F-two", "epA-two", "K-stale-two", "K-stale-two-suffix", "eA", 1, "pre-A"),
            ("one_generation_stale", "F-one", "epB-one", "K-stale-one", "K-stale-one-suffix", "eB", 2, "A"),
        ]

        for case, fiber, episode, key, suffix_key, old_effect, old_version, restore_payload in cases:
            stale_identity, suffix_identity = seed_positional_stale(
                fx,
                fiber=fiber,
                episode=episode,
                key=key,
                suffix_key=suffix_key,
                old_effect=old_effect,
                old_version=old_version,
                restore_payload=restore_payload,
            )
            input_hash, descriptor_digest = stale_identity
            c_before = system_table_snapshot(auditor, "effect_target", where_sql=f"where target_key='{key}'", order_sql="order by target_key", label="stale c before")
            outcome = consume_inverse_tx(owner, fiber, episode, 2, input_hash, descriptor_digest)
            result = outcome["result"]
            c_after = system_table_snapshot(auditor, "effect_target", where_sql=f"where target_key='{key}'", order_sql="order by target_key", label="stale c after")
            c_compare = compare_snapshots(c_before, c_after)
            t.check(case, "retirement transaction commits inverse_failed", outcome["commit_ok"] and result["outcome"] == "INVERSE_FAILED_COMMITTED", outcome=result["outcome"], commit_ok=outcome["commit_ok"])
            t.check(case, "owner/version mismatch classified after locks", result["failure_kind"] == "owner_version_mismatch", failure_kind=result["failure_kind"], owner_compare=result["owner_compare"])
            t.check(case, "compensation boundary not opened", result["boundary_opened"] is False, boundary_opened=result["boundary_opened"])
            t.check(
                case,
                "lock order authority episode inverse target ascending",
                result["lock_order"] == ["authority:w5-spike-cordis", f"episode:{fiber}/{episode}", "inverse_ledger:2", f"effect_target:{key}"],
                lock_order=result["lock_order"],
            )
            row = c_after["rows"][0]
            payload = json.loads(row["payload_state"])
            t.check(
                case,
                "independent pre/post auditor snapshots prove current C row logically unchanged",
                c_compare["unchanged"] and payload == {"generation": "C"} and row["owner_effect_id"] == "eC" and row["owner_effect_version"] == "3",
                comparison=c_compare,
                before=c_before,
                after=c_after,
            )
            t.check(
                case,
                "target system-column delta is row-lock evidence not a write",
                c_compare["lock_only_system_column_delta"] is True,
                comparison=c_compare,
            )
            ledger = rows(auditor, f"select status,failure_code,interpreter_invocations from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq=2", "ledger")
            t.check(case, "ledger row is inverse_failed with zero interpreter invocation", ledger == [{"status": "inverse_failed", "failure_code": "owner_version_mismatch", "interpreter_invocations": "0"}], ledger=ledger)
            events = rows(auditor, f"select event_kind from w5spike.inverse_probe_event where fiber_id='{fiber}' and episode_id='{episode}' order by probe_id", "probe events")
            t.check(case, "owner compare probe exists and no boundary-open probe", [e["event_kind"] for e in events] == ["owner_compare_after_lock", "inverse_failed_committed"], events=events)

            suffix_before_target = system_table_snapshot(auditor, "effect_target", where_sql=f"where target_key='{suffix_key}'", order_sql="order by target_key", label="suffix before")
            suffix_input, suffix_descriptor = suffix_identity
            suffix = consume_inverse_tx(owner, fiber, episode, 1, suffix_input, suffix_descriptor)["result"]
            suffix_after_target = system_table_snapshot(auditor, "effect_target", where_sql=f"where target_key='{suffix_key}'", order_sql="order by target_key", label="suffix after")
            suffix_row = rows(auditor, f"select status,interpreter_invocations from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq=1", "suffix row")
            suffix_compare = compare_snapshots(suffix_before_target, suffix_after_target)
            t.check(
                case,
                "lower-seq positional suffix attempt is measured blocked with zero retry/write",
                suffix["outcome"] == "BLOCKED_INVERSE_FAILED"
                and suffix["interpreter_invocation_delta"] == 0
                and suffix_row == [{"status": "pending", "interpreter_invocations": "0"}]
                and suffix_compare["unchanged"],
                suffix_attempt=suffix,
                suffix_row=suffix_row,
                positional_construction="seq2 failure at position 1; seq1 pending suffix at position 2 in seq-DESC order",
                target_comparison=suffix_compare,
            )

            close = final_close_tx(owner, fiber, episode)["result"]
            t.check(case, "final close blocked by inverse_failed", close["outcome"] == "CLOSE_BLOCKED" and "inverse_failed_present" in close["blocking_reasons"], close=close)


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_stale_inverse", main))
