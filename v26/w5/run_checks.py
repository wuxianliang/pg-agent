#!/usr/bin/env python3
"""v26 W5 authoritative gate candidate.

Validate frozen pins, canonically discover/register Lane A/B/C runners,
independently compare observations, derive gate-owned facts/write-surface
closure, and write run-scoped evidence plus (only when semantically green) the
immutable W5→W7 handoff.  Missing or contradictory evidence remains red.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

W5_DIR = Path(__file__).resolve().parent
REPO_ROOT = W5_DIR.parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.dont_write_bytecode = True

from v26.w5.lane_c.gate import run_gate_skeleton  # noqa: E402


def main() -> int:
    try:
        result = run_gate_skeleton(w5_dir=W5_DIR, repo_root=REPO_ROOT)
    except Exception as exc:  # noqa: BLE001 - the gate candidate must end with an honest result line
        print(f"unexpected gate integration error: {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        return 1

    summary = result.summary
    print(f"run_id: {result.run_id}")
    print(f"evidence_dir: {result.run_dir}")
    print("cell_counts: " + json.dumps(summary.get("summary", {}), sort_keys=True))
    print(f"registered_runners: {len(summary.get('runner_registry', {}).get('registered_cell_ids', []))}")
    print(f"missing_integration_inputs: {sum(1 for row in summary.get('integration_inputs', []) if row.get('status') in {'missing', 'incomplete', 'interface_error', 'infrastructure_error'})}")
    print(f"unexpected_missing_cells: {len(summary.get('unexpected_missing', []))}")
    print(f"reference_missing_cells: {len(summary.get('reference_missing', []))}")
    print("hard_assertion_states: " + json.dumps({name: row.get("state") for name, row in summary.get("hard_assertions", {}).items()}, sort_keys=True))
    print(f"summary_written: {result.summary_written}")
    print(f"handoff_written: {result.summary.get('handoff', {}).get('written') is True}")
    print(f"index_written: {result.index_written}")
    print(f"evidence_write_errors: {len(result.evidence_write_errors)}")
    if summary.get("result_reasons"):
        print("first_result_reason: " + str(summary["result_reasons"][0])[:500])
    print("RESULT PASS" if result.result_pass else "RESULT FAIL")
    return 0 if result.result_pass else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001
        print(f"unexpected gate error: {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        raise SystemExit(1)
