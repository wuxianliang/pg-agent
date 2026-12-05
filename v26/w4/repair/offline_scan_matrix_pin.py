#!/usr/bin/env python3
"""Offline frozen-evidence pins for the authorized v26 W4 harness repair.

Covers T1, T2, and the offline half of T5.  This script never starts PostgreSQL,
never writes gate evidence, and never mutates the frozen input artifacts.
"""
from __future__ import annotations

import argparse
import copy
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
sys.path.insert(0, str(W4_DIR))
sys.dont_write_bytecode = True

from harness.checks import EXPECTED_RUNTIME_ROLE_COUNTS, W4CheckRunner  # noqa: E402

ACTIVE_STATUSES = ("planned", "claimed", "dispatched", "unknown")
BASE_MATRIX_KEYS = {"defer_exact", "scan_counts_complete", "episode_remains_unsealed"}
PROVENANCE_KEYS = {"evidence_origin", "fixture_injected"}
INTENT_RUN = "w4-20261205T141521Z-82917x493000"
INTENT_FILES = tuple(range(82, 102))
APPEND_FILES = tuple(range(2, 22))
APPEND_NESTED_FLAGS = (
    "append_release_before_scan",
    "drain_chain_exact",
    "release_roster_exact",
    "release_selection_exact",
    "postseal_append_reject_zero",
    "reverse_episode_edge_exact",
)


def utc_run_tag() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}"


def default_output_dir() -> Path:
    path = REPO_ROOT / "prompt-exports" / f"v26-w4-repair-test-output-{utc_run_tag()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def lane_b_result(number: int) -> dict[str, Any]:
    path = W4_DIR / "evidence" / INTENT_RUN / "W4-02" / f"{number:06d}.json"
    document = load_json(path)
    result = document.get("lane_b_result")
    if not isinstance(result, dict):
        raise ValueError(f"{path} does not contain an object lane_b_result")
    return result


def false_flags(semantics: Mapping[str, Any]) -> list[str]:
    observed = semantics.get("observed") if isinstance(semantics.get("observed"), Mapping) else {}
    flags = observed.get("flags") if isinstance(observed.get("flags"), Mapping) else {}
    return [str(key) for key, value in flags.items() if value is not True]


def semantics_flags(semantics: Mapping[str, Any]) -> dict[str, Any]:
    observed = semantics.get("observed") if isinstance(semantics.get("observed"), Mapping) else {}
    flags = observed.get("flags") if isinstance(observed.get("flags"), Mapping) else {}
    return dict(flags)


def copy_provenance(result: Mapping[str, Any]) -> dict[str, Any]:
    copied = copy.deepcopy(result)
    evaluation = copied["evaluation"]
    matrix = evaluation["active_status_scan_matrix"]
    raw = copied["scan_matrix"]
    for status in ACTIVE_STATUSES:
        matrix[status]["evidence_origin"] = raw[status]["evidence_origin"]
        matrix[status]["fixture_injected"] = raw[status]["fixture_injected"]
    return copied


def evaluate_intent(runner: W4CheckRunner, result: Mapping[str, Any]) -> dict[str, Any]:
    semantics = runner._schedule_semantics("intent-vs-seal", result)
    flags = semantics_flags(semantics)
    return {
        "state": semantics.get("state"),
        "false_flags": false_flags(semantics),
        "flags": flags,
        "reason": semantics.get("reason"),
    }


def run_t1(runner: W4CheckRunner) -> tuple[bool, dict[str, Any]]:
    original_rows: list[dict[str, Any]] = []
    original_ok = True
    positive_by_number: dict[int, dict[str, Any]] = {}
    for number in INTENT_FILES:
        result = lane_b_result(number)
        evaluation = evaluate_intent(runner, result)
        flags = evaluation["flags"]
        other_flags_true = all(value is True for key, value in flags.items() if key != "active_status_matrix_exact")
        row_ok = (
            evaluation["state"] == "fail"
            and evaluation["false_flags"] == ["active_status_matrix_exact"]
            and other_flags_true
        )
        original_ok = original_ok and row_ok
        original_rows.append(
            {
                "file": f"{number:06d}.json",
                "construct": result.get("schedule"),
                "release": result.get("release"),
                "iteration": result.get("iteration"),
                "state": evaluation["state"],
                "false_flags": evaluation["false_flags"],
                "other_flags_true": other_flags_true,
                "ok": row_ok,
            }
        )
        positive_by_number[number] = copy_provenance(result)

    mutation_rows: list[dict[str, Any]] = []
    mutation_ok = True
    mutations = (
        "delete_evidence_origin",
        "delete_fixture_injected",
        "origin_runtime_transition",
        "fixture_injected_false",
    )
    for number in (82, 92):
        positive = positive_by_number[number]
        positive_eval = evaluate_intent(runner, positive)
        positive_ok = positive_eval["state"] == "pass" and positive_eval["false_flags"] == []
        mutation_ok = mutation_ok and positive_ok
        mutation_rows.append(
            {
                "file": f"{number:06d}.json",
                "mutation": "unmutated_positive_control",
                "state": positive_eval["state"],
                "false_flags": positive_eval["false_flags"],
                "ok": positive_ok,
            }
        )
        if not positive_ok:
            continue
        for status in ACTIVE_STATUSES:
            for mutation in mutations:
                mutant = copy.deepcopy(positive)
                entry = mutant["evaluation"]["active_status_scan_matrix"][status]
                if mutation == "delete_evidence_origin":
                    del entry["evidence_origin"]
                elif mutation == "delete_fixture_injected":
                    del entry["fixture_injected"]
                elif mutation == "origin_runtime_transition":
                    entry["evidence_origin"] = "runtime_transition"
                elif mutation == "fixture_injected_false":
                    entry["fixture_injected"] = False
                evaluation = evaluate_intent(runner, mutant)
                row_ok = evaluation["state"] == "fail" and evaluation["false_flags"] == ["active_status_matrix_exact"]
                mutation_ok = mutation_ok and row_ok
                mutation_rows.append(
                    {
                        "file": f"{number:06d}.json",
                        "status": status,
                        "mutation": mutation,
                        "state": evaluation["state"],
                        "false_flags": evaluation["false_flags"],
                        "ok": row_ok,
                    }
                )
    ok = original_ok and mutation_ok
    return ok, {
        "original_count": len(original_rows),
        "original_fail_as_expected_count": sum(1 for row in original_rows if row["ok"]),
        "original_rows": original_rows,
        "mutation_count": len(mutation_rows),
        "mutation_fail_closed_count": sum(1 for row in mutation_rows if row["ok"]),
        "mutation_rows": mutation_rows,
    }


def run_t2(runner: W4CheckRunner) -> tuple[bool, dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ok = True
    for number in INTENT_FILES:
        original = lane_b_result(number)
        copied = copy_provenance(original)
        evaluation = evaluate_intent(runner, copied)
        matrix = copied["evaluation"]["active_status_scan_matrix"]
        raw = copied["scan_matrix"]
        provenance_exact = all(
            matrix[status]["evidence_origin"] == raw[status]["evidence_origin"]
            and matrix[status]["fixture_injected"] == raw[status]["fixture_injected"]
            for status in ACTIVE_STATUSES
        )
        row_ok = evaluation["state"] == "pass" and evaluation["false_flags"] == [] and provenance_exact
        ok = ok and row_ok
        rows.append(
            {
                "file": f"{number:06d}.json",
                "release": copied.get("release"),
                "iteration": copied.get("iteration"),
                "state": evaluation["state"],
                "false_flags": evaluation["false_flags"],
                "provenance_exact": provenance_exact,
                "ok": row_ok,
            }
        )
    return ok, {"count": len(rows), "pass_count": sum(1 for row in rows if row["ok"]), "rows": rows}


def append_nested_facts(result: Mapping[str, Any]) -> dict[str, Any]:
    evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), Mapping) else {}
    write = evaluation.get("write_order_branch") if isinstance(evaluation.get("write_order_branch"), Mapping) else {}
    causality = write.get("append_release_causality") if isinstance(write.get("append_release_causality"), Mapping) else {}
    drain = write.get("drain_chain") if isinstance(write.get("drain_chain"), Mapping) else {}
    drain_causality = drain.get("release_causality") if isinstance(drain.get("release_causality"), Mapping) else {}
    reverse = evaluation.get("reverse_order_real_edge") if isinstance(evaluation.get("reverse_order_real_edge"), Mapping) else {}
    return {
        "append_release_before_consume_scan": causality.get("append_release_before_consume_scan") is True,
        "drain_wait_edge_exact": (drain.get("wait_edge") or {}).get("all_required_edges_seen") is True,
        "drain_edge_on_exact_episode_row": drain.get("edge_on_exact_episode_row") is True,
        "drain_no_committed_delta_while_waiting": drain.get("no_committed_delta_while_waiting") is True,
        "drain_release_causality_exact": drain_causality.get("edge_before_release") is True and drain_causality.get("waiter_finished_after_release_submitted") is True,
        "transition_finished_before_seal_scan": drain.get("transition_finished_before_seal_scan") is True,
        "transition_outcome_exact": drain.get("transition_outcome") == "lifecycle_control_success",
        "release_roster_facts": write.get("commit_roster_contains_new_inverse") is True and write.get("rollback_roster_excludes_new_inverse") is True,
        "release_selection_facts": write.get("commit_selected_new_inverse") is True and write.get("rollback_selected_baseline_inverse") is True,
        "postseal_append_reject_zero": write.get("postseal_append_outcome") == "POST_SEAL_REJECT" and write.get("postseal_append_zero_delta") is True,
        "reverse_post_release_append_rejected": reverse.get("post_release_append_rejected") is True,
    }


def run_t5_offline(runner: W4CheckRunner) -> tuple[bool, dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    ok = True
    expected_roles = EXPECTED_RUNTIME_ROLE_COUNTS["append-vs-seal"]
    for number in APPEND_FILES:
        result = lane_b_result(number)
        semantics = runner._schedule_semantics("append-vs-seal", result)
        flags = semantics_flags(semantics)
        ff = false_flags(semantics)
        roles = runner._runtime_role_evaluation("append-vs-seal", result)
        nested = append_nested_facts(result)
        nested_ok = all(nested.values())
        semantic_flags_ok = all(flags.get(key) is True for key in APPEND_NESTED_FLAGS)
        row_ok = (
            semantics.get("state") == "pass"
            and ff == []
            and roles.get("exact") is True
            and roles.get("observed_counts") == expected_roles
            and semantic_flags_ok
            and nested_ok
        )
        ok = ok and row_ok
        rows.append(
            {
                "file": f"{number:06d}.json",
                "release": result.get("release"),
                "iteration": result.get("iteration"),
                "state": semantics.get("state"),
                "false_flags": ff,
                "semantic_flags": flags,
                "roles_exact": roles.get("exact"),
                "observed_counts": roles.get("observed_counts"),
                "expected_counts": roles.get("expected_counts"),
                "nested_facts": nested,
                "ok": row_ok,
            }
        )
    return ok, {
        "count": len(rows),
        "pass_count": sum(1 for row in rows if row["ok"]),
        "expected_role_counts": expected_roles,
        "rows": rows,
    }


def write_artifact(path: Path, artifact: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--artifact-name", default="offline-scan-matrix-pin.json")
    args = parser.parse_args()
    output_dir = args.output_dir or default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = output_dir / args.artifact_name

    test_results: dict[str, Any] = {}
    try:
        runner = W4CheckRunner.__new__(W4CheckRunner)
        t1_ok, test_results["T1"] = run_t1(runner)
        t2_ok, test_results["T2"] = run_t2(runner)
        t5_ok, test_results["T5-offline"] = run_t5_offline(runner)
    except Exception as exc:  # noqa: BLE001 - bootstrap/input failure is not a semantic outcome
        artifact = {
            "schema_version": "v26-w4-offline-scan-matrix-pin-v1",
            "outcome": "infrastructure_error",
            "error": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(),
        }
        write_artifact(artifact_path, artifact)
        print("RESULT T1 FAIL")
        print("RESULT T2 FAIL")
        print("RESULT T5-offline FAIL")
        print("RESULT FAIL")
        print(f"artifact: {artifact_path}")
        return 2

    statuses = {"T1": t1_ok, "T2": t2_ok, "T5-offline": t5_ok}
    artifact = {
        "schema_version": "v26-w4-offline-scan-matrix-pin-v1",
        "outcome": "pass" if all(statuses.values()) else "fail",
        "frozen_evidence_run": INTENT_RUN,
        "test_results": test_results,
        "notes": {
            "T1": "original frozen envelopes must remain fail-closed with exactly active_status_matrix_exact; mutations start only from provenance-completed positive copies",
            "T2": "same-envelope provenance copy must make all twenty frozen intent envelopes pass",
            "T5-offline": "append-vs-seal frozen semantics, runtime roles, and drain-chain nested facts must remain exact",
        },
    }
    write_artifact(artifact_path, artifact)
    for test_id, ok in statuses.items():
        print(f"RESULT {test_id} {'PASS' if ok else 'FAIL'}")
    print(f"RESULT {'PASS' if all(statuses.values()) else 'FAIL'}")
    print(f"artifact: {artifact_path}")
    return 0 if all(statuses.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
