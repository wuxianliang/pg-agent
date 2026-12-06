#!/usr/bin/env python3
"""Narrow W5 Lane A ownership-failure shapes: missing target, version drift,
and partial observed-domain mismatch.  Scratch-only/non-authoritative."""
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
    write_inverse,
    write_target,
)
from v26.w5.lane_a.narrow import run_narrow


def main(t):
    with W5Scratch(prefix="v26-w5-test-ownfail-") as scratch:
        fx = scratch.connect("w5_fixture", "ownfail_fixture")
        owner = scratch.connect("w5_owner", "ownfail_owner")
        auditor = scratch.connect("w5_auditor", "ownfail_auditor")

        def seed_case(fiber, episode, keys, inverse_effect="eX", inverse_version=1):
            seed_episode(fx, fiber, episode, state="Unloading", retire_requested=True, sealed=True)
            input_hash, descriptor_digest, _ = inverse_identity(fiber, episode, 1, inverse_effect, inverse_version, keys)
            restore = {
                key: restore_piece("e-before", 1, 0, {"key": key, "state": "before"})
                for key in keys
            }
            write_inverse(fx, fiber, episode, 1, inverse_effect, inverse_version, keys, restore)
            return input_hash, descriptor_digest

        # W5-02a: target absent from the observed domain is ownership failure,
        # never an invented absent_ok exemption.
        input_hash, descriptor_digest = seed_case("F-missing", "E-missing", ["K-missing"])
        missing_target_before = system_table_snapshot(auditor, "effect_target", where_sql="where target_key='K-missing'", order_sql="order by target_key", label="missing target before")
        missing = consume_inverse_tx(owner, "F-missing", "E-missing", 1, input_hash, descriptor_digest)
        missing_target_after = system_table_snapshot(auditor, "effect_target", where_sql="where target_key='K-missing'", order_sql="order by target_key", label="missing target after")
        missing_compare = compare_snapshots(missing_target_before, missing_target_after)
        missing_events = rows(auditor, "select event_kind from w5spike.inverse_probe_event where fiber_id='F-missing' and episode_id='E-missing' order by probe_id", "missing probe events")
        result = missing["result"]
        t.check("missing_target", "missing target commits inverse_failed", missing["commit_ok"] and result["outcome"] == "INVERSE_FAILED_COMMITTED", outcome=result["outcome"])
        t.check("missing_target", "failure kind is missing_target and no absent_ok exists", result["failure_kind"] == "missing_target" and "absent_ok" not in json.dumps(result) and "absent_ok" not in json.dumps(missing_events), failure_kind=result["failure_kind"], missing_target_key=result["missing_target_key"])
        t.check("missing_target", "independent before/after target snapshots remain absent and unchanged", missing_compare["unchanged"] and missing_target_before["row_count"] == 0 and missing_target_after["row_count"] == 0, before=missing_target_before, after=missing_target_after, comparison=missing_compare)
        t.check("missing_target", "no compensation boundary and no target write", result["boundary_opened"] is False and [row["event_kind"] for row in missing_events] == ["owner_compare_after_lock", "inverse_failed_committed"], boundary_opened=result["boundary_opened"], events=missing_events)

        # W5-02b: same owner effect id but a different effect version must fail.
        seed_episode(fx, "F-version", "E-version", state="Unloading", retire_requested=True, sealed=True)
        write_target(fx, "K-version", "eSame", 2, {"state": "newer-version"}, 7)
        input_hash, descriptor_digest, _ = inverse_identity("F-version", "E-version", 1, "eSame", 1, ["K-version"])
        write_inverse(fx, "F-version", "E-version", 1, "eSame", 1, ["K-version"], {"K-version": restore_piece("eBefore", 1, 0, {"state": "before"})})
        version_target_before = system_table_snapshot(auditor, "effect_target", where_sql="where target_key='K-version'", order_sql="order by target_key", label="version target before")
        versioned = consume_inverse_tx(owner, "F-version", "E-version", 1, input_hash, descriptor_digest)["result"]
        version_target_after = system_table_snapshot(auditor, "effect_target", where_sql="where target_key='K-version'", order_sql="order by target_key", label="version target after")
        version_target_compare = compare_snapshots(version_target_before, version_target_after)
        compare = versioned["owner_compare"]["per_key_compare"][0]
        t.check("same_id_different_version", "same id different version commits inverse_failed", versioned["outcome"] == "INVERSE_FAILED_COMMITTED" and versioned["failure_kind"] == "owner_version_mismatch", outcome=versioned["outcome"], failure_kind=versioned["failure_kind"])
        t.check("same_id_different_version", "version compare distinguishes expected 1 from actual 2", compare["expected_owner_effect_id"] == "eSame" and compare["actual_owner_effect_id"] == "eSame" and compare["expected_owner_effect_version"] == 1 and compare["actual_owner_effect_version"] == 2 and compare["owner_match"] is False, version_compare=compare)
        version_row = rows(auditor, "select payload_state,owner_effect_version from w5spike.effect_target where target_key='K-version'", "version target")
        t.check("same_id_different_version", "independent target logical row unchanged and boundary not opened", versioned["boundary_opened"] is False and version_target_compare["unchanged"] and json.loads(version_row[0]["payload_state"]) == {"state": "newer-version"} and version_row[0]["owner_effect_version"] == "2", target_row=version_row[0], boundary_opened=versioned["boundary_opened"], comparison=version_target_compare, before=version_target_before, after=version_target_after)

        # W5-02c: multi-key inverse locks all keys ascending and produces one
        # inverse-level all-or-nothing failure when one key mismatches.
        keys = ["Ka", "KB"]
        input_hash, descriptor_digest = seed_case("F-partial", "E-partial", keys, inverse_effect="eX", inverse_version=1)
        write_target(fx, "KB", "eX", 1, {"state": "match-B"}, 4)
        write_target(fx, "Ka", "eOther", 1, {"state": "mismatch-A"}, 4)
        partial_before = system_table_snapshot(auditor, "effect_target", where_sql="where target_key in ('Ka','KB')", order_sql="order by target_key collate \"C\"", label="partial before")
        partial = consume_inverse_tx(owner, "F-partial", "E-partial", 1, input_hash, descriptor_digest)["result"]
        partial_after_snapshot = system_table_snapshot(auditor, "effect_target", where_sql="where target_key in ('Ka','KB')", order_sql="order by target_key collate \"C\"", label="partial after")
        partial_comparison = compare_snapshots(partial_before, partial_after_snapshot)
        probe_order_rows = rows(auditor, "select payload from w5spike.inverse_probe_event where fiber_id='F-partial' and episode_id='E-partial' and event_kind='owner_compare_after_lock' order by probe_id", "partial order probe")
        probe_order = json.loads(probe_order_rows[-1]["payload"])["target_key_order"] if probe_order_rows else None
        per_key = partial["owner_compare"]["per_key_compare"]
        t.check("partial_domain_mismatch", "one inverse-level failure", partial["outcome"] == "INVERSE_FAILED_COMMITTED" and partial["failure_kind"] == "partial_domain_mismatch", outcome=partial["outcome"], failure_kind=partial["failure_kind"])
        t.check("partial_domain_mismatch", "all keys locked ascending before interpretation", partial["lock_order"] == ["authority:w5-spike-cordis", "episode:F-partial/E-partial", "inverse_ledger:1", "effect_target:KB", "effect_target:Ka"], target_key_order=partial["lock_order"], per_key_compare=per_key)
        t.check("partial_domain_mismatch", "canonical target_key_order is real SQL output and independently probed", partial.get("target_key_order") == ["KB", "Ka"] and probe_order == ["KB", "Ka"], sql_output=partial.get("target_key_order"), independent_probe_order=probe_order, input_order=keys)
        t.check("partial_domain_mismatch", "one key matches and one mismatches", len(per_key) == 2 and per_key[0]["owner_match"] is True and per_key[1]["owner_match"] is False, per_key_compare=per_key)
        after = rows(auditor, "select target_key,payload_state,owner_effect_id from w5spike.effect_target where target_key in ('Ka','KB') order by target_key collate \"C\"", "partial targets")
        unchanged = [json.loads(row["payload_state"])["state"] for row in after] == ["match-B", "mismatch-A"]
        t.check("partial_domain_mismatch", "zero partial compensation in independent before/after target projection", partial["boundary_opened"] is False and partial_comparison["unchanged"] and unchanged and after[0]["owner_effect_id"] == "eX" and after[1]["owner_effect_id"] == "eOther", after=after, boundary_opened=partial["boundary_opened"], comparison=partial_comparison, before=partial_before, after_snapshot=partial_after_snapshot)

        # Every ownership failure row is outer-committed with no-advance progress.
        progress = rows(auditor, "select fiber_id,episode_id,result,tx_kind from w5spike.lifecycle_progress order by fiber_id", "progress rows")
        t.check("ownership_failure_matrix", "each failure wrote no-advance RetirementTx progress", len(progress) == 3 and all(row["result"] == "no-advance" and row["tx_kind"] == "RetirementTx" for row in progress), progress=progress)


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_ownership_failures", main))
