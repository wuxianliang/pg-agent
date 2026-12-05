#!/usr/bin/env python3
"""Read-only green-path preflight for the authorized v26 W4 repair (T7).

T7 is not one of the six semantic repair tests.  It uses frozen evidence in a
runtime-shaped reconstruction to detect confirmed green-path defects before the
single authoritative gate is consumed.  Inability to fully prove the live green
path is reported as inconclusive risk, never as a confirmed defect.
"""
from __future__ import annotations

import argparse
import inspect
import json
import os
from pathlib import Path
import sys
import time
import traceback
import types
from typing import Any, Mapping

REPAIR_DIR = Path(__file__).resolve().parent
W4_DIR = REPAIR_DIR.parent
REPO_ROOT = W4_DIR.parents[1]
sys.path.insert(0, str(W4_DIR))
sys.dont_write_bytecode = True

import run_checks  # noqa: E402
from harness.checks import load_lane_inputs  # noqa: E402
from harness.matrix import PREAUTHORIZED_MISSING, summarize_case_documents  # noqa: E402

RUN141 = "w4-20261205T141521Z-82917x493000"
EXPECTED_EMITTED_MISSING = ["W4-MISS-04", "W4-MISS-06", "W4-MISS-08", "W4-MISS-09", "W4-MISS-10", "W4-MISS-15", "W4-MISS-16", "W4-MISS-17", "W4-MISS-18"]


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


def lane_b_results(base: Path, first: int, last: int) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for number in range(first, last + 1):
        document = load_json(base / f"{number:06d}.json")
        result = document.get("lane_b_result")
        if not isinstance(result, dict):
            raise ValueError(f"{number:06d}.json lacks object lane_b_result")
        rows.append(result)
    return rows


def reconstruct_run_data() -> types.SimpleNamespace:
    run_dir = W4_DIR / "evidence" / RUN141
    base = run_dir / "W4-02"
    schedules = {
        "append-vs-seal:COMMIT": {"results": lane_b_results(base, 2, 11)},
        "append-vs-seal:ROLLBACK": {"results": lane_b_results(base, 12, 21)},
        "lower-tier-lock-probes:COMMIT": {"results": lane_b_results(base, 143, 152)},
        "lower-tier-lock-probes:ROLLBACK": {"results": lane_b_results(base, 153, 162)},
    }
    return types.SimpleNamespace(
        runtime_facts=types.SimpleNamespace(concurrency={"schedules": schedules}),
        lane_inputs=load_lane_inputs(W4_DIR),
        catalog_document=load_json(run_dir / "catalog.json"),
    )


def static_green_rule_check() -> dict[str, Any]:
    source = inspect.getsource(summarize_case_documents)
    required_snippets = {
        "preauthorized_missing_accepted": "missing_id in PREAUTHORIZED_MISSING" in source,
        "preauthorized_not_unexpected": "preauthorized_missing.add(missing_id)" in source,
        "unexpected_missing_separate": "unexpected_missing.append" in source,
        "green_requires_no_failures": "not failures" in source,
        "green_requires_no_unexpected": "not unexpected_missing" in source,
        "green_requires_no_schema_errors": "not schema_errors" in source,
        "green_requires_no_result_reasons": "not result_reasons" in source,
        "green_requires_no_hard_fail": "not hard_failures" in source,
        "green_requires_no_hard_missing": "not hard_missing" in source,
        "pass_assignment_present": 'result = "pass" if' in source,
    }
    return {"ok": all(required_snippets.values()), "snippets": required_snippets, "preauthorized_constant_count": len(PREAUTHORIZED_MISSING)}


def static_handoff_path_check() -> dict[str, Any]:
    source = inspect.getsource(run_checks)
    required_snippets = {
        "evidence_derived_sealed_rosters_exists": "def evidence_derived_sealed_rosters" in source,
        "build_w5_handoff_exists": "def build_w5_handoff" in source,
        "write_w5_handoff_atomic_exists": "def write_w5_handoff_atomic" in source,
        "summary_written_before_handoff": source.find("writer.write_summary(summary)") < source.find("build_w5_handoff(") if "writer.write_summary(summary)" in source and "build_w5_handoff(" in source else False,
        "green_shape_checked": "handoff_green_shape_ok" in source,
        "green_label_checked": "pass_green_spike_only" in source,
        "sealed_rosters_checked": "bool(handoff.get(\"sealed_rosters\"))" in source,
        "result_pass_requires_handoff": "and handoff_written" in source and "and handoff_green_shape_ok" in source,
    }
    return {"ok": all(required_snippets.values()), "snippets": required_snippets}


def run_preflight() -> dict[str, Any]:
    confirmed_failures: list[dict[str, Any]] = []
    inconclusive: list[dict[str, Any]] = []
    checks: dict[str, Any] = {}

    run_data = reconstruct_run_data()
    rosters = run_checks.evidence_derived_sealed_rosters(run_data)
    roster_rows = [
        {
            "release": row.get("release"),
            "iteration": row.get("iteration"),
            "episode_id": row.get("episode_id"),
            "roster_length": len(row.get("seq_desc_roster") or []),
            "observer": row.get("observer"),
        }
        for row in rosters
    ]
    roster_ok = len(rosters) == 2 and all(row["roster_length"] > 0 for row in roster_rows) and {row["release"] for row in roster_rows} == {"commit", "rollback"}
    checks["runtime_shaped_roster_reconstruction"] = {"ok": roster_ok, "roster_count": len(rosters), "rows": roster_rows, "used_compact_schedules_json": False}
    if not roster_ok:
        confirmed_failures.append({"check": "runtime_shaped_roster_reconstruction", "reason": "frozen full lane_b_result inputs do not yield non-empty first rosters for both append branches"})

    green_rule = static_green_rule_check()
    checks["matrix_green_rule_static"] = green_rule
    if not green_rule["ok"]:
        confirmed_failures.append({"check": "matrix_green_rule_static", "reason": "green rule source no longer shows no-fail/no-unexpected/no-schema/no-hard failure logic or preauthorized missing separation"})

    handoff_static = static_handoff_path_check()
    checks["handoff_write_path_static"] = handoff_static
    if not handoff_static["ok"]:
        confirmed_failures.append({"check": "handoff_write_path_static", "reason": "run_checks.py green handoff/write-shape inputs expected by the plan are absent"})

    handoff_simulation: dict[str, Any] = {}
    try:
        handoff = run_checks.build_w5_handoff(summary={"result": "pass", "run_id": "t7-preflight-synthetic", "hard_assertions": {}}, summary_sha256="0" * 64, run_data=run_data)
        lock_rows = handoff.get("lock_tier_evidence") if isinstance(handoff.get("lock_tier_evidence"), list) else []
        observed_lock_rows = sum(1 for row in lock_rows if isinstance(row, Mapping) and row.get("status") == "observed")
        handoff_simulation = {
            "ok": handoff.get("gate_result") == "pass_green_spike_only" and bool(handoff.get("sealed_rosters")),
            "gate_result": handoff.get("gate_result"),
            "sealed_roster_count": len(handoff.get("sealed_rosters") or []),
            "sealed_roster_lengths": [len(row.get("seq_desc_roster") or []) for row in handoff.get("sealed_rosters") or []],
            "lock_tier_row_count": len(lock_rows),
            "observed_lock_tier_rows": observed_lock_rows,
            "entrypoint_digest_count": len(handoff.get("entrypoint_source_digests") or {}),
            "schema_version": handoff.get("schema_version"),
        }
    except Exception as exc:  # noqa: BLE001
        handoff_simulation = {"ok": False, "exception": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}
    checks["build_w5_handoff_green_branch_simulation"] = handoff_simulation
    if not handoff_simulation.get("ok"):
        confirmed_failures.append({"check": "build_w5_handoff_green_branch_simulation", "reason": "actual green-branch function raises or returns no pass_green_spike_only/non-empty rosters under runtime-shaped frozen inputs"})
    elif handoff_simulation.get("lock_tier_row_count") != handoff_simulation.get("observed_lock_tier_rows"):
        inconclusive.append({"item": "lock_tier_evidence_reconstruction", "reason": "offline reconstruction did not make every lock-tier row observed; this does not alter gate_result but is a handoff-content risk"})

    inconclusive.extend(
        [
            {"item": "live_green_path_end_to_end", "reason": "offline reconstruction cannot prove that the real authoritative run data, manifest, coverage, summary write, and atomic handoff write will compose successfully; only the single gate can test that path"},
            {"item": "summary_pass_input_is_synthetic", "reason": "T7 supplies a synthetic result=pass summary to exercise the green branch; it does not claim the post-repair matrix will pass"},
            {"item": "handoff_write_not_executed", "reason": "T7 is read-only and does not overwrite the singleton handoff before the authoritative gate"},
        ]
    )
    return {
        "confirmed_failures": confirmed_failures,
        "inconclusive": inconclusive,
        "checks": checks,
        "expected_emitted_preauthorized_missing": EXPECTED_EMITTED_MISSING,
        "ok": not confirmed_failures,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--artifact-name", default="green-path-preflight.json")
    args = parser.parse_args()
    output_dir = args.output_dir or default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = output_dir / args.artifact_name
    try:
        result = run_preflight()
    except Exception as exc:  # noqa: BLE001
        artifact = {
            "schema_version": "v26-w4-green-path-preflight-v1",
            "outcome": "infrastructure_error",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
        }
        write_artifact(artifact_path, artifact)
        print("RESULT T7 FAIL")
        print("RESULT FAIL")
        print(f"artifact: {artifact_path}")
        return 2

    ok = bool(result["ok"])
    artifact = {
        "schema_version": "v26-w4-green-path-preflight-v1",
        "outcome": "pass_no_confirmed_failure" if ok else "confirmed_failure",
        **result,
    }
    write_artifact(artifact_path, artifact)
    print(f"RESULT T7 {'PASS' if ok else 'FAIL'}")
    print(f"RESULT {'PASS' if ok else 'FAIL'}")
    print(f"artifact: {artifact_path}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
