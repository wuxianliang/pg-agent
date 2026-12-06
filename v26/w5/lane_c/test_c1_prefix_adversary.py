#!/usr/bin/env python3
"""C1 narrow test: W5-03f ordinary partial-prefix adversary and auditor control."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.control import W5Scratch  # noqa: E402
from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.comparator import compare_cell  # noqa: E402
from lane_c.inventory import CELLS_BY_ID  # noqa: E402
from lane_c.observation_probes import run_w5_03f  # noqa: E402

CELL = "W5-03f-ordinary-prefix-adversary"
ROOT_KEYS = {"observation_kind", "evidence", "evidence_ref", "iterations", "variants", "mechanical_checks"}


def main(t) -> None:
    with W5Scratch(prefix="v26-w5c-test-c1-prefix-") as scratch:
        registered = []
        context = {"run_id": "w5-c1-narrow-prefix", "lane_c_shared_scratch": scratch, "register_connection": registered.append}
        out = run_w5_03f(context)
    t.check("runner_contract", "prefix adversary runner returns strict observed_pass shape", set(out) == ROOT_KEYS and out["observation_kind"] == "observed_pass", root_keys=sorted(out), kind=out.get("observation_kind"))
    comparison = compare_cell(CELLS_BY_ID[CELL], out)
    t.check("comparator_shape", "ordinary/auditor evidence is independently complete", comparison.status == "pass", status=comparison.status, reason=comparison.reason)
    ev = out["evidence"]
    denied = [probe for point in ev["denied_sqlstates"] for probe in point["probes"]]
    t.check(
        "base_table_permission_denials",
        "ordinary SELECT/INSERT/UPDATE/DELETE base-table probes are all denied with SQLSTATE 42501",
        len(denied) == 16 and all(row["sqlstate"] == "42501" and row["ok"] is False for row in denied),
        count=len(denied),
        sqlstates=sorted(set(row["sqlstate"] for row in denied)),
    )
    reliance = ev["reliance_adversary"]
    t.check(
        "ordinary_cannot_infer_or_rely",
        "explicit downstream reliance adversary mechanically determines cannot_rely",
        ev["can_infer"] is False
        and ev["can_rely"] is False
        and reliance["mechanical_decision"] == "cannot_rely"
        and reliance["downstream_input_constructed_from_ordinary_visible_output"] is None
        and reliance["exposures"] == []
        and reliance["ordinary_visible_digest_stable_across_inverse_commits"] is True,
        reliance=reliance,
    )
    auditor = ev["auditor_positive_control"]
    first, second = auditor
    t.check(
        "auditor_positive_control_exact",
        "auditor control exactly shows consumed prefix/pending suffix/progress/failure/debt at both points",
        [row["status"] for row in first["positional_ledger_seq_desc"]] == ["consumed", "pending"]
        and [row["status"] for row in second["positional_ledger_seq_desc"]] == ["consumed", "consumed"]
        and first["progress_row_count"] == 1
        and second["progress_row_count"] == 2
        and all(point["failure_count"] == 0 and point["debt_count"] == 0 for point in auditor)
        and len(ev["auditor_digest"]) == 2,
        first=first,
        second=second,
        digests=ev["auditor_digest"],
    )
    t.check("two_inverse_commits", "at least two positional inverse rows are consumed one at a time", len(ev["consumption_results"]) == 2 and all(row["result"]["outcome"] == "INVERSE_CONSUMED" for row in ev["consumption_results"]), outcomes=[row["result"]["outcome"] for row in ev["consumption_results"]])
    t.check("connection_closure", "all prefix probe connections registered and closed", bool(registered) and all(conn.closed for conn in registered), registered=len(registered))


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c1_prefix_adversary", main))
