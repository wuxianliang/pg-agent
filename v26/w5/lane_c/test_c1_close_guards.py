#!/usr/bin/env python3
"""C1 narrow test: W5-03d/e/g/h close guard, debt, and empty-ledger probes."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.control import W5Scratch  # noqa: E402
from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.comparator import compare_cell  # noqa: E402
from lane_c.inventory import CELLS_BY_ID  # noqa: E402
from lane_c.observation_probes import run_w5_03d, run_w5_03e, run_w5_03g, run_w5_03h  # noqa: E402

D = "W5-03d-close-blocked-by-relied"
E = "W5-03e-close-after-relied-clear"
G = "W5-03g-close-blocked-by-failure-or-debt"
H = "W5-03h-empty-ledger-close-seal-scan"
ROOT_KEYS = {"observation_kind", "evidence", "evidence_ref", "iterations", "variants", "mechanical_checks"}


def main(t) -> None:
    with W5Scratch(prefix="v26-w5c-test-c1-close-") as scratch:
        registered = []
        context = {"run_id": "w5-c1-narrow-close", "lane_c_shared_scratch": scratch, "register_connection": registered.append}
        d = run_w5_03d(context)
        e = run_w5_03e(context)
        g = run_w5_03g(context)
        h = run_w5_03h(context)

    for label, out in (("d", d), ("e", e), ("g", g), ("h", h)):
        t.check(label + "_runner_contract", label + " runner returns strict observed_pass shape", set(out) == ROOT_KEYS and out["observation_kind"] == "observed_pass", root_keys=sorted(out), kind=out.get("observation_kind"))

    cd = compare_cell(CELLS_BY_ID[D], d)
    t.check("d_comparator", "relied close evidence is independently complete", cd.status == "pass", status=cd.status, reason=cd.reason)
    dev = d["evidence"]
    t.check(
        "relied_blocks_close",
        "active relied consumer is reread and blocks close without final outcome",
        dev["close_blocked_receipt"]["outcome"] == "CLOSE_BLOCKED"
        and "active_relied_consumer" in dev["close_blocked_receipt"]["blocking_reasons"]
        and len(dev["relied_projection"]) == 1
        and dev["episode_after"]["lifecycle_state"] == "Unloading"
        and dev["episode_after"]["outcome"] is None,
        receipt=dev["close_blocked_receipt"],
        relied=dev["relied_projection"],
    )

    ce = compare_cell(CELLS_BY_ID[E], e)
    eev = e["evidence"]
    t.check(
        "relied_clear_exact_close_once",
        "clearing relied with exact consumed ledger permits independent final close exactly once",
        ce.status == "pass"
        and eev["first_close_result"]["outcome"] == "CLOSE_COMMITTED"
        and eev["second_close_result"]["outcome"] == "ADOPT_FINAL_CLOSE"
        and eev["reread_digest"]["roster_length"] == 1
        and eev["reread_digest"]["consumed_positions"] == [1]
        and eev["reread_digest"]["debt_count"] == 0
        and eev["reread_digest"]["relied_count"] == 0
        and eev["final_outcome"]["result"] == "closed",
        comparator=ce.status,
        reread=eev["reread_digest"],
        second=eev["second_close_result"],
    )

    cg = compare_cell(CELLS_BY_ID[G], g)
    gev = g["evidence"]
    expected_reason = {
        "pending_inverse": "exact_inverse_prefix_incomplete",
        "inverse_failed": "inverse_failed_present",
        "compensation_failed": "unresolved_compensation_debt",
        "unknown_debt": "unresolved_compensation_debt",
    }
    reasons = {name: row["blocking_reasons"] for name, row in gev["close_blocked"].items()}
    t.check(
        "failure_debt_variants_block",
        "pending inverse, inverse_failed, compensation_failed, and unknown debt variants each block close without final outcome",
        cg.status == "pass"
        and g["variants"] == ["pending_inverse", "inverse_failed", "compensation_failed", "unknown_debt"]
        and all(expected_reason[name] in reasons[name] for name in expected_reason)
        and "exact_inverse_prefix_incomplete" not in reasons["compensation_failed"]
        and "exact_inverse_prefix_incomplete" not in reasons["unknown_debt"]
        and all(row["blocked"] is True and row["no_final_outcome"] is True for row in gev["close_blocked"].values())
        and gev["debt_kind"]["compensation_failed"] == "compensation_failed"
        and gev["debt_kind"]["unknown_debt"] == "unknown",
        comparator=cg.status,
        reasons=reasons,
    )

    ch = compare_cell(CELLS_BY_ID[H], h)
    hev = h["evidence"]
    active_scan = hev["seal_scan"]["active_intent"]
    clean_scan = hev["seal_scan"]["clean"]
    t.check(
        "empty_ledger_seal_scan_close",
        "active intent defers unsealed while clean empty ledger seals/rereads/closes",
        ch.status == "pass"
        and hev["close_decision"]["active_intent"]["outcome"] == "DEFER_UNTIL_SEALED"
        and hev["close_decision"]["active_intent"]["seal_write"] is False
        and hev["guard_reread"]["active_intent"]["inverse_intake_sealed_after"] == "f"
        and hev["close_decision"]["clean"]["outcome"] == "CLOSE_COMMITTED"
        and hev["close_decision"]["clean"]["seal_write"] is True
        and active_scan["active_acquire_count"] == 1
        and clean_scan["active_acquire_count"] == 0
        and all(row["inverse_row_count"] == 0 for row in hev["empty_roster"].values()),
        comparator=ch.status,
        active_scan=active_scan,
        clean_scan=clean_scan,
    )
    t.check("connection_closure", "all close-probe connections registered and closed", bool(registered) and all(conn.closed for conn in registered), registered=len(registered))


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c1_close_guards", main))
