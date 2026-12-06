#!/usr/bin/env python3
"""C1 narrow test: W5-03c teardown-safe pin and no-forward-append probe."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.control import W5Scratch  # noqa: E402
from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.comparator import compare_cell  # noqa: E402
from lane_c.inventory import CELLS_BY_ID  # noqa: E402
from lane_c.observation_probes import run_w5_03c  # noqa: E402

CELL = "W5-03c-teardown-safe-along-pin"
ROOT_KEYS = {"observation_kind", "evidence", "evidence_ref", "iterations", "variants", "mechanical_checks"}


def main(t) -> None:
    with W5Scratch(prefix="v26-w5c-test-c1-pin-") as scratch:
        registered = []
        context = {"run_id": "w5-c1-narrow-pin", "lane_c_shared_scratch": scratch, "register_connection": registered.append}
        out = run_w5_03c(context)
    t.check("runner_contract", "teardown pin runner returns strict observed_pass shape", set(out) == ROOT_KEYS and out["observation_kind"] == "observed_pass", root_keys=sorted(out), kind=out.get("observation_kind"))
    comparison = compare_cell(CELLS_BY_ID[CELL], out)
    t.check("comparator_shape", "pin evidence is independently complete", comparison.status == "pass", status=comparison.status, reason=comparison.reason)
    ev = out["evidence"]
    positive = ev["positive_read"]
    measured = ev["no_forward_append"]["independently_measured"]
    retire_seal = ev["retire_seal_runtime_evidence"]
    t.check(
        "real_retire_seal_before_pin_read",
        "real final-close scan seals the provider while the active relied pin blocks final close",
        retire_seal["final_close_result"]["seal_write"] is True
        and retire_seal["retired_episode_row"]["inverse_intake_sealed"] == "t"
        and retire_seal["retired_episode_row"]["lifecycle_state"] == "Unloading"
        and retire_seal["final_close_result"]["outcome"] == "CLOSE_BLOCKED"
        and "active_relied_consumer" in retire_seal["final_close_result"]["blocking_reasons"],
        retire_seal=retire_seal,
    )
    t.check(
        "pin_scope",
        "valid teardown_safe read follows pinned pre-retirement payload/digest after target flip and seal",
        positive["outcome"] == "ok"
        and positive["result_scope"] == "pinned_pre_retirement_committed_view"
        and positive["pinned_payload"] == {"state": "pre-retirement", "generation": "B"}
        and positive["pinned_committed_view_digest"] == "pin-digest-w5c-teardown"
        and positive["pinned_payload"] != {"state": "post-flip", "generation": "C"},
        positive=positive,
    )
    t.check(
        "no_forward_append_independent_measurement",
        "inverse/effect rows are independently unchanged rather than trusting SQL no_forward_append",
        measured["measured_zero"] is True and measured["forward_inverse_rows_delta"] == 0 and measured["effect_rows_delta"] == 0,
        measured=measured,
        reported=ev["no_forward_append"]["reported_by_sql"],
    )
    negative = ev["negative_probes"]
    t.check(
        "invalid_absent_pin_negative",
        "invalid/absent pin negative probes reject and write nothing",
        negative["absent"]["rejection_class"] == "invalid_or_absent_pin" and negative["invalid_status"]["rejection_class"] == "invalid_or_absent_pin" and negative["measured_zero_write_delta"]["measured_zero"] is True,
        negative=negative,
    )
    t.check("connection_closure", "all pin probe connections registered and closed", bool(registered) and all(conn.closed for conn in registered), registered=len(registered))


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c1_teardown_pin", main))
