#!/usr/bin/env python3
"""Frozen-evidence infrastructure accounting pin for authorized W4 repair (T6)."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
import traceback
from typing import Any, Mapping

REPAIR_DIR = Path(__file__).resolve().parent
W4_DIR = REPAIR_DIR.parent
REPO_ROOT = W4_DIR.parents[1]
RUN140 = "w4-20261205T140531Z-72855x495000"
RUN141 = "w4-20261205T141521Z-82917x493000"
TIMEOUT_KEY = "inverse-error-lock-retention:ROLLBACK"


def utc_run_tag() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}"


def default_output_dir() -> Path:
    path = REPO_ROOT / "prompt-exports" / f"v26-w4-repair-test-output-{utc_run_tag()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_artifact(path: Path, artifact: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def reexport_oracle() -> dict[str, Any]:
    evidence = W4_DIR / "evidence"
    run140 = evidence / RUN140
    run141 = evidence / RUN141
    summary140 = load_json(run140 / "summary.json")
    summary141 = load_json(run141 / "summary.json")
    schedules140 = load_json(run140 / "schedules.json")
    series = schedules140["schedules"][TIMEOUT_KEY]
    cell_doc = load_json(run140 / "W4-02" / "000001.json")
    authority_cell = next((cell for cell in cell_doc.get("cells", []) if cell.get("cell_id") == "authority_lock_retained_through_failure_commit"), None)
    if authority_cell is None:
        raise ValueError("authority_lock_retained_through_failure_commit absent from 140531/W4-02/000001.json")
    rollback = authority_cell.get("observed", {}).get("rollback", {})

    fail_rows: list[dict[str, Any]] = []
    for path in sorted((run140 / "W4-02").glob("*.json")):
        document = load_json(path)
        for cell in document.get("cells", []):
            if cell.get("state") == "fail":
                fail_rows.append(
                    {
                        "file": path.name,
                        "construct": document.get("construct"),
                        "iteration": document.get("iteration"),
                        "cell_id": cell.get("cell_id"),
                        "reason": cell.get("reason"),
                    }
                )
    result_summaries = series.get("result_summaries") if isinstance(series.get("result_summaries"), list) else []
    valid_iterations = sorted(int(row.get("iteration")) for row in result_summaries if isinstance(row, Mapping) and row.get("attempt_kind") == "valid" and row.get("iteration") is not None)
    return {
        "run140531_summary_infrastructure_error_count": summary140["concurrency_lane"]["infrastructure_error_count"],
        "run140531_timeout_series_valid_count": series.get("valid_count"),
        "run140531_timeout_series_complete": series.get("complete"),
        "run140531_timeout_series_infrastructure_error_count": series.get("infrastructure_error_count"),
        "run140531_timeout_series_stopped_on_iteration": (series.get("stopped_on") or {}).get("iteration"),
        "run140531_timeout_series_stopped_on_kind": (series.get("stopped_on") or {}).get("kind"),
        "run140531_timeout_series_stopped_on_reason": (series.get("stopped_on") or {}).get("reason"),
        "run140531_timeout_series_valid_iterations": valid_iterations,
        "run140531_000001_authority_rollback_valid_count": rollback.get("valid_count"),
        "run140531_000001_authority_rollback_series_complete": rollback.get("series_complete"),
        "run140531_explicit_fail_count": len(fail_rows),
        "run140531_explicit_fail_constructs": sorted({str(row["construct"]) for row in fail_rows}),
        "run140531_explicit_fail_cell_ids": sorted({str(row["cell_id"]) for row in fail_rows}),
        "run140531_explicit_fail_rows": fail_rows,
        "run141521_summary_infrastructure_error_count": summary141["concurrency_lane"]["infrastructure_error_count"],
        "run141521_unexpected_missing_count": summary141.get("unexpected_missing_count"),
    }


def expectations() -> dict[str, Any]:
    return {
        "run140531_summary_infrastructure_error_count": 1,
        "run140531_timeout_series_valid_count": 7,
        "run140531_timeout_series_complete": False,
        "run140531_timeout_series_infrastructure_error_count": 1,
        "run140531_timeout_series_stopped_on_iteration": 7,
        "run140531_timeout_series_stopped_on_kind": "infrastructure",
        "run140531_timeout_series_stopped_on_reason": "timed out waiting for B.B-consume",
        "run140531_timeout_series_valid_iterations": [0, 1, 2, 3, 4, 5, 6],
        "run140531_000001_authority_rollback_valid_count": 7,
        "run140531_000001_authority_rollback_series_complete": False,
        "run140531_explicit_fail_count": 40,
        "run140531_explicit_fail_constructs": ["intent-vs-seal:COMMIT", "intent-vs-seal:ROLLBACK"],
        "run140531_explicit_fail_cell_ids": ["construct_independent_post_commit_projection", "construct_schedule_semantics_exact"],
        "run141521_summary_infrastructure_error_count": 0,
        "run141521_unexpected_missing_count": 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--artifact-name", default="infrastructure-accounting-pin.json")
    args = parser.parse_args()
    output_dir = args.output_dir or default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = output_dir / args.artifact_name
    try:
        observed = reexport_oracle()
    except Exception as exc:  # noqa: BLE001
        artifact = {
            "schema_version": "v26-w4-infrastructure-accounting-pin-v1",
            "outcome": "infrastructure_error",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
        }
        write_artifact(artifact_path, artifact)
        print("RESULT T6 FAIL")
        print("RESULT FAIL")
        print(f"artifact: {artifact_path}")
        return 2

    expected = expectations()
    comparable = {key: observed.get(key) for key in expected}
    mismatches = {key: {"expected": expected[key], "observed": comparable[key]} for key in expected if comparable[key] != expected[key]}
    ok = not mismatches
    artifact = {
        "schema_version": "v26-w4-infrastructure-accounting-pin-v1",
        "outcome": "pass" if ok else "fail",
        "oracle_observed": observed,
        "oracle_expected": expected,
        "mismatches": mismatches,
        "interpretation": "the inverse-error timeout remains infrastructure accounting: seven valid iterations, incomplete series, one infrastructure error, and no explicit semantic fail attribution",
    }
    write_artifact(artifact_path, artifact)
    print(f"RESULT T6 {'PASS' if ok else 'FAIL'}")
    print(f"RESULT {'PASS' if ok else 'FAIL'}")
    print(f"artifact: {artifact_path}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
