#!/usr/bin/env python3
"""Live narrow E2E for the authorized v26 W4 harness repair.

Covers T3, T4, and the live half of T5 against a copied scratch PostgreSQL
cluster.  The script never writes authoritative gate evidence and never uses a
network/provider path.  An explicit --expect mode is required.
"""
from __future__ import annotations

import argparse
import importlib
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
from harness.evidence import EvidenceLog  # noqa: E402

ACTIVE_STATUSES = ("planned", "claimed", "dispatched", "unknown")
BASE_MATRIX_KEYS = {"defer_exact", "scan_counts_complete", "episode_remains_unsealed"}
PROVENANCE_KEYS = {"evidence_origin", "fixture_injected"}
FULL_MATRIX_KEYS = BASE_MATRIX_KEYS | PROVENANCE_KEYS
SCHEDULE_ORDER = (
    ("intent-vs-seal", "commit"),
    ("intent-vs-seal", "rollback"),
    ("append-vs-seal", "commit"),
    ("append-vs-seal", "rollback"),
)


def utc_run_tag() -> str:
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}"


def default_output_dir() -> Path:
    path = REPO_ROOT / "prompt-exports" / f"v26-w4-repair-test-output-{utc_run_tag()}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def false_flags(semantics: Mapping[str, Any]) -> list[str]:
    observed = semantics.get("observed") if isinstance(semantics.get("observed"), Mapping) else {}
    flags = observed.get("flags") if isinstance(observed.get("flags"), Mapping) else {}
    return [str(key) for key, value in flags.items() if value is not True]


def json_copy_for_artifact(value: Any) -> Any:
    """Serialize runtime evidence for scratch output; str fallback is artifact-only."""
    return json.loads(json.dumps(value, ensure_ascii=False, default=str))


def is_infrastructure_result(result: Mapping[str, Any]) -> bool:
    failure = result.get("failure") if isinstance(result.get("failure"), Mapping) else {}
    return (
        result.get("attempt_kind") == "infrastructure_error"
        or result.get("status") == "infrastructure_error"
        or failure.get("kind") == "infrastructure"
    )


def shape_facts(result: Mapping[str, Any]) -> dict[str, Any]:
    evaluation = result.get("evaluation")
    integration = result.get("lane_c_integration") if isinstance(result.get("lane_c_integration"), Mapping) else {}
    projection = integration.get("independent_post_commit_projection") if isinstance(integration.get("independent_post_commit_projection"), Mapping) else {}
    post = result.get("post_commit_observer")
    return {
        "attempt_kind_valid": result.get("attempt_kind") == "valid",
        "status_observed": result.get("status") == "observed",
        "failure_none": result.get("failure") is None,
        "evaluation_object": isinstance(evaluation, dict),
        "post_commit_observer_present": isinstance(post, dict) and bool(post),
        "independent_projection_object": isinstance(projection, dict) and bool(projection),
        "independent_projection_row_delta_object": isinstance(projection.get("row_level_delta"), dict),
    }


def analyze_append_nested(result: Mapping[str, Any]) -> dict[str, Any]:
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


def analyze_intent_matrix(result: Mapping[str, Any], mode: str) -> dict[str, Any]:
    evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), Mapping) else {}
    matrix = evaluation.get("active_status_scan_matrix")
    raw_matrix = result.get("scan_matrix") if isinstance(result.get("scan_matrix"), Mapping) else {}
    if not isinstance(matrix, Mapping):
        return {"ok": False, "error": "evaluation.active_status_scan_matrix absent or not an object", "statuses": []}
    roundtrip = json.loads(json.dumps(matrix))
    expected_keys = FULL_MATRIX_KEYS if mode == "green" else BASE_MATRIX_KEYS
    rows: list[dict[str, Any]] = []
    all_ok = set(roundtrip) == set(ACTIVE_STATUSES)
    for status in ACTIVE_STATUSES:
        entry = roundtrip.get(status) if isinstance(roundtrip.get(status), dict) else {}
        raw = raw_matrix.get(status) if isinstance(raw_matrix.get(status), Mapping) else {}
        keyset = set(entry)
        semantic_values_match = all(entry.get(key) == raw.get(key) for key in BASE_MATRIX_KEYS)
        booleans_exact = all(type(entry.get(key)) is bool for key in BASE_MATRIX_KEYS)
        raw_provenance_present = raw.get("evidence_origin") == "fixture_injected" and raw.get("fixture_injected") is True
        provenance_matches = entry.get("evidence_origin") == raw.get("evidence_origin") and entry.get("fixture_injected") == raw.get("fixture_injected")
        provenance_values_exact = entry.get("evidence_origin") == "fixture_injected" and entry.get("fixture_injected") is True
        if mode == "green":
            row_ok = keyset == expected_keys and semantic_values_match and booleans_exact and raw_provenance_present and provenance_matches and provenance_values_exact
        else:
            row_ok = keyset == expected_keys and semantic_values_match and booleans_exact and raw_provenance_present and not (keyset & PROVENANCE_KEYS)
        all_ok = all_ok and row_ok
        rows.append(
            {
                "status": status,
                "keyset": sorted(keyset),
                "expected_keyset": sorted(expected_keys),
                "keyset_exact": keyset == expected_keys,
                "semantic_values_match_raw": semantic_values_match,
                "semantic_values_are_bool": booleans_exact,
                "raw_provenance_present": raw_provenance_present,
                "provenance_matches_raw": provenance_matches,
                "provenance_values_exact": provenance_values_exact,
                "ok": row_ok,
            }
        )
    return {"ok": all_ok, "matrix_status_keyset_exact": set(roundtrip) == set(ACTIVE_STATUSES), "statuses": rows}


def analyze_schedule(runner: W4CheckRunner, schedule: str, result: Mapping[str, Any], mode: str) -> dict[str, Any]:
    analysis: dict[str, Any] = {
        "schedule": schedule,
        "release": result.get("release"),
        "iteration": result.get("iteration"),
        "attempt_kind": result.get("attempt_kind"),
        "status": result.get("status"),
        "failure": result.get("failure"),
        "infrastructure": is_infrastructure_result(result),
        "shape": shape_facts(result),
    }
    try:
        semantics = runner._schedule_semantics(schedule, result)
        roles = runner._runtime_role_evaluation(schedule, result)
        analysis["semantics"] = {
            "state": semantics.get("state"),
            "false_flags": false_flags(semantics),
            "reason": semantics.get("reason"),
        }
        analysis["roles"] = {
            "exact": roles.get("exact"),
            "observed_counts": roles.get("observed_counts"),
            "expected_counts": roles.get("expected_counts"),
        }
        if schedule == "intent-vs-seal":
            analysis["intent_matrix"] = analyze_intent_matrix(result, mode)
        else:
            analysis["append_nested"] = analyze_append_nested(result)
    except Exception as exc:  # noqa: BLE001 - recorded as assertion/shape failure, not hidden
        analysis["analysis_error"] = f"{type(exc).__name__}: {exc}"
    return analysis


def valid_envelope_shape(shape: Mapping[str, Any]) -> bool:
    return all(bool(shape.get(key)) for key in (
        "attempt_kind_valid",
        "status_observed",
        "failure_none",
        "evaluation_object",
        "post_commit_observer_present",
        "independent_projection_object",
        "independent_projection_row_delta_object",
    ))


def evaluate_round(round_record: Mapping[str, Any], mode: str) -> dict[str, Any]:
    analyses = round_record.get("schedule_analyses", {})
    infra_items = []
    semantic_errors = []
    if not round_record.get("bootstrap", {}).get("ok"):
        infra_items.append({"stage": "bootstrap", "facts": round_record.get("bootstrap", {})})

    intent_matrix_rows: list[dict[str, Any]] = []
    t3_ok = True
    t4_ok = True
    t5_ok = True
    for schedule, release in SCHEDULE_ORDER:
        key = f"{schedule}:{release}"
        analysis = analyses.get(key)
        if analysis is None:
            if round_record.get("stopped_after_infrastructure"):
                continue
            semantic_errors.append(f"{key}: missing schedule result")
            continue
        if analysis.get("infrastructure"):
            infra_items.append({"stage": key, "failure": analysis.get("failure"), "attempt_kind": analysis.get("attempt_kind"), "status": analysis.get("status")})
            continue
        if analysis.get("analysis_error"):
            semantic_errors.append(f"{key}: {analysis['analysis_error']}")
            continue
        shape_ok = valid_envelope_shape(analysis.get("shape", {}))
        roles_exact = (analysis.get("roles") or {}).get("exact") is True and (analysis.get("roles") or {}).get("observed_counts") == EXPECTED_RUNTIME_ROLE_COUNTS[schedule]
        if not roles_exact:
            t5_ok = False
        if not shape_ok:
            semantic_errors.append(f"{key}: valid envelope/post-commit observer shape incomplete")
        if schedule == "intent-vs-seal":
            matrix = analysis.get("intent_matrix") or {}
            matrix_ok = matrix.get("ok") is True
            t3_ok = t3_ok and matrix_ok
            intent_matrix_rows.append({"key": key, "ok": matrix_ok, "statuses": matrix.get("statuses", [])})
            ff = (analysis.get("semantics") or {}).get("false_flags")
            expected_ff = [] if mode == "green" else ["active_status_matrix_exact"]
            semantics_ok = ff == expected_ff and ((mode == "green") or ((analysis.get("semantics") or {}).get("state") == "fail")) and ((mode != "green") or ((analysis.get("semantics") or {}).get("state") == "pass"))
            if mode == "green":
                semantics_ok = semantics_ok and "active_status_matrix_exact" not in ff
            t4_ok = t4_ok and shape_ok and semantics_ok and roles_exact
            if not semantics_ok:
                semantic_errors.append(f"{key}: intent false flags {ff!r}, expected {expected_ff!r}")
        else:
            ff = (analysis.get("semantics") or {}).get("false_flags")
            nested = analysis.get("append_nested") or {}
            nested_ok = bool(nested) and all(nested.values())
            append_ok = (analysis.get("semantics") or {}).get("state") == "pass" and ff == [] and nested_ok
            t5_ok = t5_ok and shape_ok and append_ok and roles_exact
            if not append_ok:
                semantic_errors.append(f"{key}: append semantics/nested regression false_flags={ff!r}")
        if not roles_exact:
            semantic_errors.append(f"{key}: runtime roles not exact")
    present_intents = [key for key in ("intent-vs-seal:commit", "intent-vs-seal:rollback") if key in analyses and not analyses[key].get("infrastructure")]
    present_appends = [key for key in ("append-vs-seal:commit", "append-vs-seal:rollback") if key in analyses and not analyses[key].get("infrastructure")]
    if len(present_intents) != 2:
        t3_ok = False
        t4_ok = False
    if len(present_appends) != 2:
        t5_ok = False
    return {
        "T3": t3_ok,
        "T4": t4_ok,
        "T5-live": t5_ok,
        "infrastructure": infra_items,
        "semantic_errors": semantic_errors,
        "intent_matrix_rows": intent_matrix_rows,
    }


def bootstrap_facts(runner: W4CheckRunner) -> dict[str, Any]:
    scratch = runner.runtime.scratch
    libpq = runner.runtime.libpq
    sql_install = runner.runtime.sql_install
    facts = {
        "scratch_started": scratch.get("started") is True,
        "copied_libpq_available": libpq.get("available") is True,
        "copied_libpq_version": libpq.get("version"),
        "copied_libpq_version_exact": libpq.get("version") == 180004,
        "lane_a_sql_status": sql_install.get("status"),
        "lane_a_sql_installed": sql_install.get("status") == "installed",
        "runtime_errors": list(runner.runtime.errors),
        "runtime_errors_empty": not runner.runtime.errors,
    }
    facts["ok"] = all(
        facts[key]
        for key in ("scratch_started", "copied_libpq_available", "copied_libpq_version_exact", "lane_a_sql_installed", "runtime_errors_empty")
    )
    return facts


def execute_round(mode: str, round_index: int, run_tag: str) -> dict[str, Any]:
    evidence = EvidenceLog("v26-w4-repair-narrow-e2e", repo_root=REPO_ROOT, metadata={"kind": "repair_test", "mode": mode, "round": round_index})
    runner = W4CheckRunner(w4_dir=W4_DIR, repo_root=REPO_ROOT, run_id=f"repair-narrow-{run_tag}-r{round_index}", evidence=evidence)
    record: dict[str, Any] = {"round": round_index, "schedule_results": {}, "schedule_analyses": {}}
    try:
        runner.start()
        record["bootstrap"] = bootstrap_facts(runner)
        if not record["bootstrap"]["ok"]:
            record["stopped_after_infrastructure"] = True
            return record
        module = importlib.import_module("harness.concurrency")
        for index, (schedule, release) in enumerate(SCHEDULE_ORDER):
            key = f"{schedule}:{release}"
            fiber_id = f"f-repair-{run_tag}-r{round_index}-{schedule.replace('-', '_')}-{release}"
            episode_id = f"e-repair-{run_tag}-r{round_index}-{schedule.replace('-', '_')}-{release}"
            result = runner._call_laneb_schedule(
                module,
                name=schedule,
                iteration=index,
                release=release,
                schedule_kwargs={"fiber_id": fiber_id, "episode_id": episode_id},
                pass_release_argument=True,
                reset=True,
            )
            record["schedule_results"][key] = json_copy_for_artifact(result)
            record["schedule_analyses"][key] = analyze_schedule(runner, schedule, result, mode)
            if is_infrastructure_result(result):
                record["stopped_after_infrastructure"] = True
                break
        return record
    finally:
        try:
            runner.close()
        except Exception as exc:  # noqa: BLE001
            record.setdefault("close_errors", []).append(f"{type(exc).__name__}: {exc}")


def write_artifact(path: Path, artifact: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(artifact, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--expect", choices=("red-baseline", "green"), required=True)
    parser.add_argument("--output-dir", type=Path, default=None)
    args = parser.parse_args()
    mode = args.expect
    output_dir = args.output_dir or default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    artifact_path = output_dir / ("red-baseline.json" if mode == "red-baseline" else "green.json")
    run_tag = utc_run_tag().replace(":", "")

    rounds: list[dict[str, Any]] = []
    final_eval: dict[str, Any] | None = None
    outcome = "infrastructure_error"
    exit_code = 2
    try:
        for round_index in (1, 2):
            round_record = execute_round(mode, round_index, run_tag)
            evaluation = evaluate_round(round_record, mode)
            round_record["evaluation"] = evaluation
            rounds.append(round_record)
            final_eval = evaluation
            if evaluation["infrastructure"] and not evaluation["semantic_errors"] and round_index == 1:
                continue
            break
        if final_eval is None:
            final_eval = {"T3": False, "T4": False, "T5-live": False, "infrastructure": [{"stage": "no-round"}], "semantic_errors": ["no round executed"]}
        if final_eval["infrastructure"]:
            outcome = "infrastructure_error"
            exit_code = 2
        elif all(final_eval[key] for key in ("T3", "T4", "T5-live")):
            outcome = "pass"
            exit_code = 0
        else:
            outcome = "semantic_or_shape_fail"
            exit_code = 1
    except Exception as exc:  # noqa: BLE001
        outcome = "infrastructure_error"
        exit_code = 2
        rounds.append({"round": "unhandled", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()})
        final_eval = {"T3": False, "T4": False, "T5-live": False, "infrastructure": [{"stage": "unhandled", "error": str(exc)}], "semantic_errors": []}

    statuses = {"T3": bool(final_eval.get("T3")), "T4": bool(final_eval.get("T4")), "T5-live": bool(final_eval.get("T5-live"))} if final_eval else {"T3": False, "T4": False, "T5-live": False}
    artifact = {
        "schema_version": "v26-w4-repair-narrow-e2e-v1",
        "mode": mode,
        "mode_meaning": "red baseline confirmed; repair not yet observed" if mode == "red-baseline" else "post-repair producer and Lane C semantics must pass",
        "outcome": outcome,
        "run_tag": run_tag,
        "rounds": rounds,
        "test_statuses": statuses,
        "infrastructure_note": "infrastructure outcomes are not semantic pass/fail evidence; exit code 2 preserves that distinction",
    }
    write_artifact(artifact_path, artifact)
    for test_id in ("T3", "T4", "T5-live"):
        print(f"RESULT {test_id} {'PASS' if statuses[test_id] else 'FAIL'}")
    print(f"RESULT {'PASS' if exit_code == 0 else 'FAIL'}")
    print(f"artifact: {artifact_path}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
