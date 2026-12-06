#!/usr/bin/env python3
"""Narrow unresolved-compensation-debt blocking checks for W5 Lane A."""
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
    rows,
    seed_episode,
    write_compensation_debt,
    write_inverse,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow


def main(t):
    with W5Scratch(prefix="v26-w5-test-debt-") as scratch:
        fx = scratch.connect("w5_fixture", "debt_fixture")
        owner = scratch.connect("w5_owner", "debt_owner")
        auditor = scratch.connect("w5_auditor", "debt_auditor")

        fiber, episode, key, seq = "F-debt", "E-debt", "K-debt", 1
        seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, key, "eDebt", 1, {"state": "current"}, 7)
        input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, seq, "eDebt", 1, [key])
        write_inverse(fx, fiber, episode, seq, "eDebt", 1, [key], {key: restore_piece("eBefore", 1, 1, {"state": "before"})})
        write_compensation_debt(fx, fiber, episode, seq, debt_kind="unknown", status="unresolved", detail={"evidence_origin": "fixture_injected", "note": "scan-only debt fixture"})

        first = consume_inverse_tx(owner, fiber, episode, seq, input_hash, descriptor_digest)["result"]
        second = consume_inverse_tx(owner, fiber, episode, seq, input_hash, descriptor_digest)["result"]
        t.check("compensation_debt_block", "unresolved debt blocks consumption without execution", first["outcome"] == "BLOCKED_COMPENSATION_DEBT" and second["outcome"] == "BLOCKED_COMPENSATION_DEBT", first=first, second=second)
        ledger = rows(auditor, f"select status,interpreter_invocations,consumed_receipt_id,failure_code from w5spike.inverse_ledger where fiber_id='{fiber}' and episode_id='{episode}' and seq={seq}", "debt ledger")
        target = rows(auditor, f"select owner_effect_id,payload_state,target_version from w5spike.effect_target where target_key='{key}'", "debt target")
        progress_count = rows(auditor, f"select count(*) as count from w5spike.lifecycle_progress where fiber_id='{fiber}' and episode_id='{episode}'", "debt progress count")[0]["count"]
        zero_effect = (
            ledger == [{"status": "pending", "interpreter_invocations": "0", "consumed_receipt_id": None, "failure_code": None}]
            and json.loads(target[0]["payload_state"]) == {"state": "current"}
            and target[0]["owner_effect_id"] == "eDebt"
            and target[0]["target_version"] == "7"
            and progress_count == "0"
        )
        t.check("compensation_debt_block", "blocked debt writes no consumed failure target or lifecycle progress effect", zero_effect, ledger=ledger, target=target, progress_count=progress_count)
        close = final_close_tx(owner, fiber, episode)["result"]
        t.check("compensation_debt_block", "unresolved debt also blocks final close", close["outcome"] == "CLOSE_BLOCKED" and "unresolved_compensation_debt" in close["blocking_reasons"] and "exact_inverse_prefix_incomplete" in close["blocking_reasons"], close=close)
        episode_row = rows(auditor, f"select lifecycle_state,outcome,close_receipt_id from w5spike.episode where fiber_id='{fiber}' and episode_id='{episode}'", "debt episode")[0]
        t.check("compensation_debt_block", "debt-blocked close writes no final outcome", episode_row["lifecycle_state"] == "Unloading" and episode_row["outcome"] is None and episode_row["close_receipt_id"] is None, episode_row=episode_row)


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_debt_blocks", main))
