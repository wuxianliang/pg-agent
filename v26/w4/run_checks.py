#!/usr/bin/env python3
"""v26 W4 Lane C authoritative gate entrypoint.

The gate starts a copied scratch PostgreSQL 18.4 cluster, integrates whatever
Lane A/B inputs are actually present, writes transaction-idle O_EXCL evidence,
and never converts missing lane inputs or unimplemented schedules into pass.
stdout ends in `RESULT PASS` only when every hard assertion and artifact is green.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Callable, Mapping

W4_DIR = Path(__file__).resolve().parent
REPO_ROOT = W4_DIR.parents[1]
sys.path.insert(0, str(W4_DIR))
sys.dont_write_bytecode = True

from harness.checks import W4CheckRunner, evidence_sha256_json, summarize_concurrency_facts  # noqa: E402
from harness.evidence import (  # noqa: E402
    AUTHORIZATION_BOUNDARY,
    EvidenceLog,
    EvidenceWriteError,
    EvidenceWriter,
    INDEX_SCHEMA,
    sha256_file,
    utc_now,
)
from harness.inverse_matrix import expected_write_set  # noqa: E402
from harness.matrix import CASE_ORDER, PREAUTHORIZED_MISSING, summarize_case_documents, validate_iteration_document  # noqa: E402

EVIDENCE_ROOT = W4_DIR / "evidence"
HANDOFF_DIR = W4_DIR / "handoff"


def new_run_id() -> str:
    return time.strftime("w4-%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}x{time.time_ns() % 1_000_000:06d}"


def write_w5_handoff_atomic(handoff: dict[str, Any]) -> Path:
    HANDOFF_DIR.mkdir(parents=True, exist_ok=True)
    path = HANDOFF_DIR / "w4-to-w5.json"
    tmp = HANDOFF_DIR / ".w4-to-w5.json.tmp"
    tmp.write_text(json.dumps(handoff, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return path


def outcome_write_set_handoff() -> dict[str, Any]:
    keys = (
        "lifecycle_control_success",
        "forward_success",
        "acquisition_planned_success",
        "compensation_planned_success",
        "exact_duplicate_compensation_planned",
        "COMP_INTENT_REJECT",
        "INVALID_STATE_TRANSITION",
        "CONSUMED",
        "DEFER_UNTIL_SEALED",
        "inverse_failed",
        "EXACT_RETRY_ADOPTED",
        "BLOCKED_INVERSE_FAILED",
        "CORRUPT_STOP",
        "IDENTITY_CONFLICT",
        "OUT_OF_ORDER_REJECT",
        "BLOCKED_COMPENSATION_DEBT",
        "EMPTY_LEDGER_CLOSE_ELIGIBLE",
        "LEDGER_EXHAUSTED_CLOSE_ELIGIBLE",
        "INVALID_ROOT",
        "POST_SEAL_REJECT",
    )
    return {key: expected_write_set(key, first_seal_in_transaction=True) for key in keys}


def evidence_derived_sealed_rosters(run_data: Any) -> list[dict[str, Any]]:
    """Extract actual sealed seq-desc rosters observed by the append drain chain."""
    facts = getattr(run_data.runtime_facts, "concurrency", None)
    if not isinstance(facts, dict):
        return []
    rosters: list[dict[str, Any]] = []
    schedules = facts.get("schedules") if isinstance(facts.get("schedules"), dict) else {}
    for key in ("append-vs-seal:COMMIT", "append-vs-seal:ROLLBACK"):
        series = schedules.get(key)
        if not isinstance(series, dict):
            continue
        for result in series.get("results", [])[:1]:
            if not isinstance(result, dict):
                continue
            post = result.get("post_commit_observer") if isinstance(result.get("post_commit_observer"), dict) else {}
            scope = post.get("write_order_episode") if isinstance(post.get("write_order_episode"), dict) else {}
            episode = scope.get("episode") if isinstance(scope.get("episode"), dict) else {}
            roster = scope.get("seq_desc_roster") if isinstance(scope.get("seq_desc_roster"), list) else []
            if episode.get("inverse_intake_sealed") is True and roster:
                rosters.append(
                    {
                        "evidence_origin": "actual_inverse_consumption_post_commit_observer",
                        "schedule": "append-vs-seal",
                        "release": result.get("release"),
                        "iteration": result.get("iteration"),
                        "fiber_id": result.get("fiber_id"),
                        "episode_id": result.get("episode_id"),
                        "observer": scope.get("observer"),
                        "seq_desc_roster": roster,
                    }
                )
    return rosters


def build_w5_handoff(*, summary: dict[str, Any], summary_sha256: str, run_data: Any) -> dict[str, Any]:
    lane_inputs = run_data.lane_inputs
    catalog = run_data.catalog_document if isinstance(run_data.catalog_document, dict) else {}
    entrypoint_digests = {
        row.get("qualified_name"): row.get("source_sha256")
        for row in catalog.get("function_inventory", [])
        if str(row.get("qualified_name", "")).startswith("w4spike.w4ep_")
    }
    coverage_by_pair = {}
    facts = getattr(run_data.runtime_facts, "concurrency", None)
    if isinstance(facts, dict):
        schedules = facts.get("schedules") if isinstance(facts.get("schedules"), dict) else {}
        for key in ("lower-tier-lock-probes:COMMIT", "lower-tier-lock-probes:ROLLBACK"):
            series = schedules.get(key)
            if not isinstance(series, dict):
                continue
            for result in series.get("results", []):
                if not isinstance(result, dict):
                    continue
                for row in result.get("coverage", []) or []:
                    if isinstance(row, dict) and row.get("entrypoint") and row.get("lock_tier"):
                        pair = (row.get("entrypoint"), row.get("lock_tier"))
                        coverage_by_pair.setdefault(pair, {"observed_releases": set(), "evidence_refs": []})
                        coverage_by_pair[pair]["observed_releases"].add(key.rsplit(":", 1)[-1].lower())
                        if row.get("status") == "observed":
                            coverage_by_pair[pair]["evidence_refs"].append(row.get("evidence_ref"))
    lock_rows = []
    for tier in (lane_inputs.coordinator_manifest or {}).get("required_lock_tiers", []):
        pair = (tier.get("entrypoint"), tier.get("lock_tier"))
        observed = coverage_by_pair.get(pair, {})
        releases = observed.get("observed_releases", set())
        refs = [ref for ref in observed.get("evidence_refs", []) if ref]
        lock_rows.append(
            {
                "entrypoint": tier.get("entrypoint"),
                "lock_tier": tier.get("lock_tier"),
                "status": "observed" if releases == {"commit", "rollback"} and refs else "missing",
                "observed_releases": sorted(releases),
                "evidence_ref": refs[0] if refs else "W4-02 schedules unavailable or incomplete in this run",
            }
        )
    green = summary.get("result") == "pass"
    sealed_rosters = evidence_derived_sealed_rosters(run_data) if green else []
    return {
        "schema_version": "w4-to-w5-v1",
        "run_id": summary.get("run_id"),
        "summary_sha256": summary_sha256,
        "gate_result": "pass_green_spike_only" if green else "fail",
        "authority_model": {"scope": "w4-spike-cordis", "lock_order": ["authority", "episode_or_ledger", "target_key_ascending"]},
        "write_surface_manifest_sha256": lane_inputs.lane_manifest_sha256,
        "coordinator_authorized_manifest_sha256": lane_inputs.coordinator_manifest_sha256,
        "entrypoint_source_digests": entrypoint_digests,
        "outcome_write_sets": outcome_write_set_handoff(),
        "lock_tier_evidence": lock_rows,
        "obligation_classes": {
            "contract_required": sorted(name for name, row in summary.get("hard_assertions", {}).items() if row.get("state") == "pass"),
            "spike_local": [],
        },
        "surrogate_coverage": {
            "authority_free_invoke_inverse_write": "w4_spike_only_not_lifecycle_progress_coverage",
            "transition_unloading": "minimal_active_to_unloading_only",
        },
        "supported_spike_invariants": [] if not green else [
            "write_surface_closed_in_spike",
            "authority_row_lock_controlled_wait_edges",
            "seq_desc_positional_inverse_prefix",
            "exact_consumed_retry_and_corrupt_stop",
        ],
        "sealed_rosters": sealed_rosters,
        "adjudication_notes": {
            "oracle_adjudication": "docs/reviews/v26-w4-oracle-adjudication-2026-12-05.md decision D/hybrid",
            "missing_overlap_rationale": {
                "W4-MISS-17": "literal successful append holder × seal scan direct overlap is impossible under Active-only append admission and locked-Unloading seal admission; evidence uses the real append → transition_unloading drain → seal causal chain",
                "W4-MISS-18": "literal successful acquisition-intent holder × seal scan direct overlap is impossible for the same admission boundary; evidence uses the real intent → transition_unloading drain → seal causal chain",
                "W4-MISS-08": "claimed/dispatched/unknown acquisition states are fixture-injected scan-matrix facts because the spike exposes no runtime lifecycle transition writer for those states",
            },
            "transaction_root_marker": {
                "shape": "backend_scoped_two_integer_advisory_xact_lock",
                "classid_namespace": 1463025665,
                "objid": "pg_backend_pid()",
                "same_backend_second_root": "INVALID_ROOT zero-delta",
                "valid_concurrent_roots_assertion": "valid_concurrent_roots_rejected = empty set",
            },
            "fixture_evidence_boundary": "fixture-injected intent scan rows carry evidence_origin=fixture_injected and are not represented as runtime lifecycle writes",
        },
        "identity_fields": ["owner_effect_id", "owner_effect_version", "observed_domain", "input_hash", "descriptor_digest", "descriptor_version"],
        "forbidden_dependencies": [
            "production_schema",
            "external_compensation_settlement",
            "compensation_retry_reconcile",
            "owner_repair",
            "retention_gc",
            "complete_observation_isolation",
            "pinc_relied_guard",
        ],
        "preauthorized_missing": sorted(PREAUTHORIZED_MISSING),
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "handoff_generation": "generated_by_authoritative_gate_run_checks",
    }


def _document_lane_b_digest(document: Mapping[str, Any]) -> tuple[str | None, str | None]:
    containers: list[Mapping[str, Any]] = []
    extra = document.get("extra")
    if isinstance(extra, Mapping):
        containers.append(extra)
    containers.append(document)
    for container in containers:
        digest = container.get("lane_b_result_sha256")
        if isinstance(digest, str) and digest:
            return digest, "document_lane_b_result_sha256"
    for container in containers:
        lane_result = container.get("lane_b_result")
        if isinstance(lane_result, Mapping):
            return evidence_sha256_json(lane_result), "recomputed_lane_b_result"
    return None, None


def _iteration_result_location(writer: EvidenceWriter, path: Path) -> tuple[str | None, str | None]:
    run_dir = getattr(writer, "run_dir", None)
    if run_dir is None:
        return None, "writer does not expose run_dir; no truthful run-relative full-result location can be derived"
    try:
        return str(path.relative_to(run_dir)), None
    except (TypeError, ValueError):
        return None, "writer returned a path outside run_dir; no truthful run-relative full-result location can be derived"


def write_iteration_documents(
    writer: EvidenceWriter,
    documents_by_case: Mapping[str, list[dict[str, Any]]],
    record_write: Callable[[Path], None],
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Write iteration documents once and return digest-keyed truthful locations."""
    evidence_write_errors: list[str] = []
    result_locations: dict[str, dict[str, Any]] = {}
    for case_id in CASE_ORDER:
        for index, document in enumerate(documents_by_case.get(case_id, [])):
            label = f"{index + 1:06d}"
            try:
                path = writer.write_iteration(case_id, label, document)
            except (EvidenceWriteError, OSError) as exc:
                evidence_write_errors.append(f"{case_id}/{label}: {type(exc).__name__}: {exc}")
                continue

            digest, digest_source = _document_lane_b_digest(document)
            if digest:
                location, location_missing_reason = _iteration_result_location(writer, path)
                shared = isinstance(document.get("shared_physical_execution_with"), Mapping)
                entry = {
                    "full_result_location": location,
                    "full_result_missing_reason": location_missing_reason,
                    "case_id": case_id,
                    "label": label,
                    "digest_source": digest_source,
                    "shared_physical_execution": shared,
                }
                existing = result_locations.get(digest)
                if existing is None or (not shared and existing.get("shared_physical_execution") is True):
                    result_locations[digest] = entry

            try:
                record_write(path)
            except (EvidenceWriteError, OSError) as exc:
                evidence_write_errors.append(f"{case_id}/{label}: {type(exc).__name__}: {exc}")
    return evidence_write_errors, result_locations


def main() -> int:
    run_id = new_run_id()
    run_dir = EVIDENCE_ROOT / run_id
    try:
        run_dir.mkdir(parents=True, exist_ok=False, mode=0o700)
    except FileExistsError:
        print(f"evidence run directory already exists: {run_dir}")
        print("RESULT FAIL")
        return 2
    except Exception as exc:  # noqa: BLE001
        print(f"cannot create evidence run directory {run_dir}: {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        return 2

    evidence = EvidenceLog("v26-w4-gate", repo_root=REPO_ROOT, metadata={"run_id": run_id, "lane": "C"})
    runner = W4CheckRunner(w4_dir=W4_DIR, repo_root=REPO_ROOT, run_id=run_id, evidence=evidence)
    run_data = None
    try:
        runner.run()
    except Exception as exc:  # noqa: BLE001 - authoritative gate must still write honest red evidence
        runner.runtime.errors.append(f"integration runner top-level error: {type(exc).__name__}: {exc}")
        evidence.event("w4-integration-top-level-error", error=runner.runtime.errors[-1])
    finally:
        try:
            runner.close()
        except Exception as exc:  # noqa: BLE001
            runner.runtime.errors.append(f"runner close error: {type(exc).__name__}: {exc}")

    try:
        run_data = runner.result()
    except Exception as exc:  # noqa: BLE001
        print(f"cannot construct run data: {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        return 2

    writer = EvidenceWriter(run_dir, connections=run_data.connections, iteration_validator=validate_iteration_document)
    evidence_sha256: dict[str, str] = {}
    evidence_write_errors: list[str] = []
    written_paths: dict[str, str] = {}

    def record_write(path: Path) -> None:
        rel = str(path.relative_to(run_dir))
        evidence_sha256[rel] = sha256_file(path)
        written_paths[rel] = evidence_sha256[rel]

    for label, document, method in (
        ("catalog", run_data.catalog_document, writer.write_catalog),
        ("schedules", run_data.schedules_document, writer.write_schedules),
        ("inverse", run_data.inverse_document, writer.write_inverse),
    ):
        try:
            record_write(method(document))
        except (EvidenceWriteError, OSError) as exc:
            evidence_write_errors.append(f"{label}: {type(exc).__name__}: {exc}")

    iteration_write_errors, result_locations = write_iteration_documents(writer, run_data.documents_by_case, record_write)
    evidence_write_errors.extend(iteration_write_errors)

    environment = dict(run_data.runtime_facts.environment)
    environment.update({"python": sys.version.split()[0], "os": os.uname().sysname if hasattr(os, "uname") else "unknown", "arch": os.uname().machine if hasattr(os, "uname") else "unknown"})
    summary_extra = {
        "lane_inputs": run_data.lane_inputs.as_facts(),
        "scratch_postgres": run_data.runtime_facts.scratch,
        "libpq": run_data.runtime_facts.libpq,
        "sql_install": run_data.runtime_facts.sql_install,
        "connections": run_data.runtime_facts.connections,
        "positive_controls": run_data.runtime_facts.positive_controls,
        "runtime_positive_smoke": run_data.runtime_facts.lifecycle_smoke,
        "comparator_selftest": run_data.runtime_facts.comparator_selftest,
        "concurrency_lane": summarize_concurrency_facts(run_data.runtime_facts.concurrency, result_locations=result_locations),
        "infrastructure_errors": run_data.runtime_facts.errors,
        "evidence_write_errors": evidence_write_errors,
        "evidence_write_discipline": run_data.evidence_write_discipline_facts,
    }
    summary = summarize_case_documents(
        run_id=run_id,
        documents_by_case=run_data.documents_by_case,
        evidence_sha256=evidence_sha256,
        environment=environment,
        extra=summary_extra,
    )
    if evidence_write_errors:
        summary["result"] = "fail"
        summary["result_reasons"].insert(0, f"{len(evidence_write_errors)} evidence write error(s)")

    summary_written = False
    harness_log_written = False
    handoff_written = False
    index_written = False
    handoff_path: Path | None = None
    handoff: dict[str, Any] = {}
    try:
        summary_path = writer.write_summary(summary)
        summary_written = True
        written_paths["summary.json"] = sha256_file(summary_path)
        handoff = build_w5_handoff(summary=summary, summary_sha256=sha256_file(summary_path), run_data=run_data)
        handoff_path = write_w5_handoff_atomic(handoff)
        handoff_written = True
        evidence.event("w4-handoff-written", path=str(handoff_path), gate_result=handoff.get("gate_result"))
    except (EvidenceWriteError, OSError) as exc:
        evidence_write_errors.append(f"summary/handoff: {type(exc).__name__}: {exc}")
        evidence.event("w4-summary-or-handoff-write-error", error=f"{type(exc).__name__}: {exc}")

    try:
        harness_path = writer.write_harness_log(evidence)
        harness_log_written = True
        written_paths["harness-log.json"] = sha256_file(harness_path)
    except (EvidenceWriteError, OSError) as exc:
        evidence_write_errors.append(f"harness-log: {type(exc).__name__}: {exc}")

    index = {
        "schema_version": INDEX_SCHEMA,
        "run_id": run_id,
        "generated_at": utc_now(),
        "result": summary.get("result"),
        "files": {**evidence_sha256, **written_paths},
        "handoff_path": str(handoff_path) if handoff_path else None,
        "handoff_sha256": sha256_file(handoff_path) if handoff_path and handoff_path.is_file() else None,
        "summary_written": summary_written,
        "harness_log_written": harness_log_written,
        "handoff_written": handoff_written,
        "evidence_write_errors": evidence_write_errors,
        "index_written_last": True,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
    }
    try:
        index_path = writer.write_index(index)
        index_written = True
        written_paths["index.json"] = sha256_file(index_path)
    except (EvidenceWriteError, OSError) as exc:
        evidence_write_errors.append(f"index: {type(exc).__name__}: {exc}")

    handoff_green_shape_ok = (
        summary.get("result") != "pass"
        or (
            handoff.get("gate_result") == "pass_green_spike_only"
            and bool(handoff.get("sealed_rosters"))
            and isinstance(handoff.get("adjudication_notes"), dict)
        )
    )
    result_pass = (
        summary.get("result") == "pass"
        and summary_written
        and handoff_written
        and harness_log_written
        and index_written
        and handoff_green_shape_ok
        and not evidence_write_errors
    )
    print(f"run_id: {run_id}")
    print(f"evidence_dir: {run_dir}")
    print("cell_counts: " + json.dumps(summary.get("cell_counts", {}), sort_keys=True))
    print(f"unexpected_missing_cells: {len(summary.get('unexpected_missing', []))}")
    print("preauthorized_missing: " + json.dumps(summary.get("preauthorized_missing", []), sort_keys=True))
    print(f"handoff_written: {handoff_written}")
    print(f"index_written: {index_written}")
    print(f"evidence_write_errors: {len(evidence_write_errors)}")
    if summary.get("result_reasons"):
        print("first_result_reason: " + str(summary["result_reasons"][0])[:500])
    print("RESULT PASS" if result_pass else "RESULT FAIL")
    return 0 if result_pass else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - the authoritative gate must always end stdout with an honest result line
        print(f"unexpected gate error: {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        raise SystemExit(1)
