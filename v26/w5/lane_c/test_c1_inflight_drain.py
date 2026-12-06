#!/usr/bin/env python3
"""C1 narrow test: W5-03a stronger in-flight share/drain observation probe."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.control import W5Scratch  # noqa: E402
from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.comparator import compare_cell  # noqa: E402
from lane_c.inventory import CELLS_BY_ID  # noqa: E402
from lane_c.observation_probes import run_w5_03a  # noqa: E402

CELL = "W5-03a-inflight-share-drain"
ROOT_KEYS = {"observation_kind", "evidence", "evidence_ref", "iterations", "variants", "mechanical_checks"}


def main(t) -> None:
    with W5Scratch(prefix="v26-w5c-test-c1-inflight-") as scratch:
        registered = []
        context = {"run_id": "w5-c1-narrow-inflight", "lane_c_shared_scratch": scratch, "register_connection": registered.append}
        out = run_w5_03a(context)

    t.check("runner_contract", "runner returns only observation/mechanical fields and observed_pass", set(out) == ROOT_KEYS and out["observation_kind"] == "observed_pass", root_keys=sorted(out), observation_kind=out.get("observation_kind"))
    comparison = compare_cell(CELLS_BY_ID[CELL], out)
    t.check("comparator_shape", "independent comparator can accept complete machine evidence without trusting runner facts", comparison.status == "pass", comparison_status=comparison.status, reason=comparison.reason, missing=list(comparison.missing_evidence_keys))
    t.check("mechanical_checks", "all mechanical checks pass", bool(out["mechanical_checks"]) and all(row["ok"] for row in out["mechanical_checks"]), failed=[row for row in out["mechanical_checks"] if not row["ok"]])

    ev = out["evidence"]
    variants = ev["variant_details"]
    commit = variants["commit_holder"]
    rollback = variants["rollback_holder"]
    t.check(
        "fresh_episode_pair",
        "commit and rollback holders use separate fresh episodes",
        commit["episode_id"] != rollback["episode_id"] and out["variants"] == ["commit_holder", "rollback_holder"] and out["iterations"] == 2,
        commit_episode=commit["episode_id"],
        rollback_episode=rollback["episode_id"],
    )
    for name, row in variants.items():
        edge = row["wait_edge"]["edge"]
        waiter = row["release_outcome"]["waiter"]
        holder = row["release_outcome"]["holder"]
        t.check(
            "wait_edge_" + name,
            "controlled write-path waiter waits behind ordinary forward-write FOR SHARE holder without overlap overclaim",
            edge["attribution"] in {"exact_single_row_tuple_wait_edge", "controlled_single_row_wait_edge_without_tuple_coordinate_visibility"}
            and edge["waiter_blocking_pids_include_holder"] is True
            and edge["direct_overlap_claimed"] is False
            and "does not expose" in edge["postgresql_tuple_lock_visibility_limitation"]
            and "w5fx_update_episode" in waiter["query_shape"]
            and holder["declared_lock_mode"] == "FOR SHARE",
            attribution=edge["attribution"],
            waiter_query=waiter["query_shape"],
        )
    t.check(
        "commit_landing",
        "commit holder pending inverse/effect appear in post-drain close reread and auditor scan",
        commit["post_drain_final_close"]["result"]["outcome"] == "CLOSE_BLOCKED"
        and commit["post_drain_final_close"]["result"]["reread_digest"]["roster_length"] == 1
        and commit["post_drain_final_close"]["target_projection_for_probe_key"]["found"] is True
        and [row["kind"] for row in commit["landed_rows"]] == ["inverse_ledger", "effect_target"],
        close=commit["post_drain_final_close"]["result"],
        landed=commit["landed_rows"],
    )
    t.check(
        "rollback_zero_landing",
        "rollback holder leaves inverse/effect absent in post-drain close reread and auditor scan",
        rollback["post_drain_final_close"]["result"]["outcome"] == "CLOSE_COMMITTED"
        and rollback["post_drain_final_close"]["result"]["reread_digest"]["roster_length"] == 0
        and rollback["landed_rows"] == []
        and rollback["seal_scan_rows"]["independent_auditor_scan"]["inverse_snapshot"]["row_count"] == 0
        and rollback["seal_scan_rows"]["independent_auditor_scan"]["effect_snapshot"]["row_count"] == 0,
        close=rollback["post_drain_final_close"]["result"],
        scan=rollback["seal_scan_rows"]["independent_auditor_scan"],
    )
    t.check("connection_registration_closure", "every registered probe connection closed idle before runner return", bool(registered) and all(conn.closed for conn in registered) and all(row.get("transaction_was_open_at_close") is False for row in ev["connection_close_reports"]), registered=len(registered), close_reports=len(ev["connection_close_reports"]))


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c1_inflight_drain", main))
