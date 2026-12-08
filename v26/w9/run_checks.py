#!/usr/bin/env python3
"""Authoritative W9 document/evidence consistency gate entry point.

The authoritative invocation is intentionally argument-free:

    PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w9/run_checks.py

This implementation is offline and stdlib-only. It never reruns upstream gates,
uses network/provider/database resources, or treats dry-run diagnostics as
authoritative evidence. Missing Lane D input fails closed before any handoff can
be written.
"""

from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w9.validate.bundle import load_bundle  # noqa: E402
from v26.w9.validate.checks import run_checks as validate_bundle  # noqa: E402
from v26.w9.validate.common import (  # noqa: E402
    AUTHORITATIVE_TOKEN,
    DRY_RUN_PREFIX,
    LANE_D_INPUT_PATH,
    VERDICT_MD_PATH,
    W9_README_PATH,
    dump_json,
    load_json,
)
from v26.w9.validate.materialize import (  # noqa: E402
    artifact_hash_entry,
    artifact_ref_for_file,
    build_run_source_pins,
    build_summary,
    materialize_verdict,
)

CANONICAL_INPUTS = {
    "lane_a_inventory": "v26/w9/inventory/generated/baseline-inventory.json",
    "lane_a_source_pins": "v26/w9/inventory/generated/baseline-source-pins.json",
    "evidence_map": "v26/w9/mapping/generated/evidence-map.json",
    "failure_register": "v26/w9/mapping/generated/failure-register.json",
    "open_gap_registry": "v26/w9/mapping/generated/open-gap-registry.json",
    "contradiction_annotations": "v26/w9/mapping/generated/contradiction-annotations.json",
    "decision_record_support": "v26/w9/mapping/generated/decision-record-support.json",
    "integration_debt_delta": "v26/w9/debt/generated/integration-debt-delta.json",
    "integration_debt_append_result": "v26/w9/debt/generated/integration-debt-append-result.json",
    "optional_follow_up_catalog": "v26/w9/handoff/generated/optional-follow-up-catalog.json",
}

COPY_TO_EVIDENCE = {
    "evidence_map": "evidence-map.json",
    "failure_register": "failure-register.json",
    "open_gap_registry": "open-gap-registry.json",
    "contradiction_annotations": "contradiction-annotations.json",
    "integration_debt_delta": "integration-debt-delta.json",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def new_run_id() -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"w9-{stamp}-{os.getpid()}x{uuid.uuid4().hex[:6]}"


def write_json(root: Path, rel: str, doc: Any) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_json(doc), encoding="utf-8")


def load_required_inputs(root: Path) -> tuple[dict[str, dict[str, Any]], list[str]]:
    docs: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for name, rel in CANONICAL_INPUTS.items():
        path = root / rel
        if not path.exists():
            errors.append(f"required canonical input missing: {rel}")
            continue
        try:
            docs[name] = load_json(path)
        except Exception as exc:
            errors.append(f"required canonical input unreadable/malformed: {rel}: {exc}")
    lane_d_path = root / LANE_D_INPUT_PATH
    if not lane_d_path.exists():
        errors.append(f"Lane D verdict input missing fail-closed: {LANE_D_INPUT_PATH}")
    else:
        try:
            docs["lane_d_verdict_input"] = load_json(lane_d_path)
        except Exception as exc:
            errors.append(f"Lane D verdict input unreadable/malformed fail-closed: {LANE_D_INPUT_PATH}: {exc}")
    verdict_md = root / VERDICT_MD_PATH
    if not verdict_md.exists():
        errors.append(f"final verdict MD missing fail-closed: {VERDICT_MD_PATH}")
    return docs, errors


def emit_failure(errors: list[str], *, dry_run: bool = False) -> int:
    label = "dry-run non-authoritative " if dry_run else ""
    print(f"RESULT FAIL {label}w9_feasibility_handoff_consistency_spike_only_not_production")
    for error in errors:
        print(f"ERROR {error}")
    return 1


def materialize_package(root: Path, run_id: str, docs: dict[str, dict[str, Any]]) -> tuple[dict[str, str], list[str], list[str]]:
    """Materialize run-scoped artifacts. Returns artifact paths, written paths, errors."""
    from v26.w9.validate.materialize import validate_lane_d_input_for_lane_e
    from v26.w9.handoff.handofflib import materialize_decisions, materialize_next_steps

    errors = validate_lane_d_input_for_lane_e(docs["lane_d_verdict_input"])
    if errors:
        return {}, [], ["Lane D verdict input invalid fail-closed: " + error for error in errors]

    created = utc_now()
    evidence_dir = f"v26/w9/evidence/{run_id}"
    artifact_paths = {
        "evidence_map": f"{evidence_dir}/evidence-map.json",
        "failure_register": f"{evidence_dir}/failure-register.json",
        "open_gap_registry": f"{evidence_dir}/open-gap-registry.json",
        "contradiction_annotations": f"{evidence_dir}/contradiction-annotations.json",
        "integration_debt_delta": f"{evidence_dir}/integration-debt-delta.json",
        "source_pins": f"{evidence_dir}/source-pins.json",
        "verdict": f"{evidence_dir}/verdict.json",
        "decisions": f"{evidence_dir}/decisions.json",
        "next_steps": f"{evidence_dir}/next-steps.json",
        "index": f"{evidence_dir}/index.json",
        "summary": f"{evidence_dir}/summary.json",
        "lane_a_inventory": CANONICAL_INPUTS["lane_a_inventory"],
        "lane_a_source_pins": CANONICAL_INPUTS["lane_a_source_pins"],
        "decision_record_support": CANONICAL_INPUTS["decision_record_support"],
        "integration_debt_append_result": CANONICAL_INPUTS["integration_debt_append_result"],
        "lane_d_verdict_input": LANE_D_INPUT_PATH,
    }
    written: list[str] = []
    for logical, filename in COPY_TO_EVIDENCE.items():
        write_json(root, artifact_paths[logical], docs[logical])
        written.append(artifact_paths[logical])

    source_pins = build_run_source_pins(root, run_id, created, docs["lane_a_source_pins"], docs["integration_debt_append_result"])
    write_json(root, artifact_paths["source_pins"], source_pins)
    written.append(artifact_paths["source_pins"])

    try:
        verdict = materialize_verdict(run_id, docs["lane_d_verdict_input"], created)
    except Exception as exc:
        return artifact_paths, written, [f"Lane D verdict materialization failed closed: {exc}"]
    write_json(root, artifact_paths["verdict"], verdict)
    written.append(artifact_paths["verdict"])

    package_debt_ref = artifact_ref_for_file(
        root,
        artifact_paths["integration_debt_delta"],
        role="run_scoped_integration_debt_delta_input",
        evidence_class="F_context",
    )
    package_refs = {"integration_debt_delta": package_debt_ref}
    try:
        decisions = materialize_decisions(run_id, docs["decision_record_support"], docs["integration_debt_delta"], docs["lane_d_verdict_input"], created_utc=created, package_artifact_refs=package_refs)
        optional_catalog = docs.get("optional_follow_up_catalog", {}).get("entries", [])
        next_steps = materialize_next_steps(run_id, docs["integration_debt_delta"], docs["lane_d_verdict_input"], optional_catalog, created_utc=created, package_artifact_refs=package_refs)
    except Exception as exc:
        return artifact_paths, written, [f"Lane C decision/next-step materialization failed closed: {exc}"]
    write_json(root, artifact_paths["decisions"], decisions)
    write_json(root, artifact_paths["next_steps"], next_steps)
    written.extend([artifact_paths["decisions"], artifact_paths["next_steps"]])

    from v26.w9.handoff.handofflib import build_index

    verdict_hash = artifact_hash_entry(root, VERDICT_MD_PATH)
    proposition_index = {
        prop: {
            "verdict_ref": f"verdict.json#/{prop}",
            "evidence_refs": [f"evidence-map.json#/propositions/{prop}/positive_evidence"],
            "gap_refs": [],
        }
        for prop in ["P1", "P2", "P3", "P4", "P5"]
    }
    index = build_index(
        run_id,
        created,
        source_pins["pins"],
        proposition_index,
        {
            "verdict_md": {"path": VERDICT_MD_PATH, "sha256": verdict_hash["sha256"]},
            "decision_log_md": {"path": VERDICT_MD_PATH, "sha256": verdict_hash["sha256"], "anchor": "#w9-decision-log"},
            "recommended_next_steps_md": {"path": VERDICT_MD_PATH, "sha256": verdict_hash["sha256"], "anchor": "#recommended-next-steps"},
        },
    )
    write_json(root, artifact_paths["index"], index)
    written.append(artifact_paths["index"])

    summary = build_summary(root, run_id, created, artifact_paths, VERDICT_MD_PATH, authoritative=True)
    write_json(root, artifact_paths["summary"], summary)
    written.append(artifact_paths["summary"])
    return artifact_paths, written, []


def make_bundle(root: Path, run_id: str, artifact_paths: dict[str, str], written: list[str], *, dry_run: bool = False, dry_outputs: list[str] | None = None):
    return load_bundle(
        root,
        run_id,
        artifact_paths,
        verdict_md_path=VERDICT_MD_PATH,
        readme_path=W9_README_PATH,
        handoff_path=f"v26/w9/handoff/{run_id}.json",
        dry_run=dry_run,
        dry_run_outputs=dry_outputs or [],
        written_paths=written,
    )


def run_dry_rehearsal(root: Path, docs: dict[str, dict[str, Any]]) -> int:
    """Non-authoritative diagnostic rehearsal; never emits the authoritative token."""
    from v26.w9.handoff.handofflib import build_validation_context, materialize_decisions, materialize_next_steps, validate_decisions, validate_next_steps

    diagnostic_run_id = new_run_id()
    materialize_run_id = docs.get("lane_d_verdict_input", {}).get("run_id")
    diagnostic_rel = f"{DRY_RUN_PREFIX}{diagnostic_run_id}/diagnostic.json"
    errors: list[str] = []
    if not str(diagnostic_rel).startswith(DRY_RUN_PREFIX):
        errors.append("dry diagnostic path containment failure")
    from v26.w9.validate.materialize import validate_lane_d_input_for_lane_e

    errors.extend(validate_lane_d_input_for_lane_e(docs.get("lane_d_verdict_input", {})))
    materialization_errors: list[str] = []
    if not errors:
        try:
            debt_delta = docs["integration_debt_delta"]
            verdict_input = docs["lane_d_verdict_input"]
            gaps = docs["open_gap_registry"]
            decisions = materialize_decisions(materialize_run_id, docs["decision_record_support"], debt_delta, verdict_input)
            next_steps = materialize_next_steps(materialize_run_id, debt_delta, verdict_input, docs.get("optional_follow_up_catalog", {}).get("entries", []))
            pin_paths = [p.get("path") for p in docs["lane_a_source_pins"].get("pins", []) if isinstance(p, dict) and p.get("path")]
            context = build_validation_context(pin_paths, [g.get("id") for g in gaps.get("gaps", [])], debt_delta, verdict_input)
            materialization_errors.extend(validate_decisions(decisions, context))
            materialization_errors.extend(validate_next_steps(next_steps, context, verdict_input, debt_delta))
        except Exception as exc:
            materialization_errors.append(f"dry materialization failed closed: {exc}")
    errors.extend(materialization_errors)
    diagnostic = {
        "schema_version": "v26-w9-dry-run-diagnostic-v1",
        "run_id": diagnostic_run_id,
        "diagnostic_run_id": diagnostic_run_id,
        "materialization_run_id": materialize_run_id,
        "verdict_input_run_id": materialize_run_id,
        "authoritative": False,
        "non_authoritative_diagnostic_only": True,
        "authoritative_token_absent": True,
        "excluded_from_authoritative_refs_hashes_handoff_summary_index_audit_staging": True,
        "validation_errors": errors,
        "result": "dry_run_validation_red" if errors else "dry_run_validation_green_non_authoritative",
    }
    try:
        write_json(root, diagnostic_rel, diagnostic)
    except Exception as exc:
        return emit_failure([f"unable to write confined dry-run diagnostic {diagnostic_rel}: {exc}"], dry_run=True)
    if errors:
        print("RESULT FAIL dry-run non-authoritative w9_feasibility_handoff_consistency_spike_only_not_production")
        for error in errors:
            print(f"ERROR {error}")
        return 1
    print("RESULT PASS dry-run non-authoritative w9_feasibility_handoff_consistency_spike_only_not_production")
    print(f"diagnostic={diagnostic_rel}")
    return 0


def main() -> int:
    if len(sys.argv) != 1:
        print("ERROR no CLI arguments are accepted; the authoritative command is argument-free", file=sys.stderr)
        return 2
    root = REPO_ROOT
    dry = os.environ.get("W9_DRY_RUN") == "1"
    docs, input_errors = load_required_inputs(root)
    if input_errors:
        return emit_failure(input_errors, dry_run=dry)
    if dry:
        return run_dry_rehearsal(root, docs)

    raw_run_id = docs.get("lane_d_verdict_input", {}).get("run_id")
    if not isinstance(raw_run_id, str) or not raw_run_id.strip():
        return emit_failure(["Lane D verdict input run_id missing fail-closed"])
    run_id = raw_run_id
    if (root / f"v26/w9/evidence/{run_id}").exists() or (root / f"v26/w9/handoff/{run_id}.json").exists():
        return emit_failure([f"run_id collision fail-closed: {run_id}"])
    artifact_paths, written, materialization_errors = materialize_package(root, run_id, docs)
    if materialization_errors:
        return emit_failure(materialization_errors)

    # Validate, fold the resulting counts into summary, then validate the final bytes again.
    bundle = make_bundle(root, run_id, artifact_paths, written)
    first = validate_bundle(bundle)
    summary_path = root / artifact_paths["summary"]
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    summary["check_counts"] = first["check_counts"]
    summary["result"] = "validation_green_pending_handoff_write" if first["green"] else "validation_red"
    summary_path.write_text(dump_json(summary), encoding="utf-8")

    bundle = make_bundle(root, run_id, artifact_paths, written)
    final = validate_bundle(bundle)
    if not final["green"]:
        return emit_failure([f"{check['check_id']}: {error}" for check in final["checks"] for error in check["errors"]])

    from v26.w9.handoff.handofflib import build_handoff
    from v26.w9.validate.checks import validate_handoff_with_authorized_append

    summary_entry = artifact_hash_entry(root, artifact_paths["summary"])
    decisions_entry = artifact_hash_entry(root, artifact_paths["decisions"])
    next_entry = artifact_hash_entry(root, artifact_paths["next_steps"])
    verdict_entry = artifact_hash_entry(root, VERDICT_MD_PATH)
    source_pins = json.loads((root / artifact_paths["source_pins"]).read_text(encoding="utf-8"))
    try:
        handoff = build_handoff(
            run_id,
            True,
            {"path": artifact_paths["summary"], "sha256": summary_entry["sha256"]},
            {"path": artifact_paths["decisions"], "sha256": decisions_entry["sha256"]},
            {"path": artifact_paths["next_steps"], "sha256": next_entry["sha256"]},
            {"path": VERDICT_MD_PATH, "sha256": verdict_entry["sha256"]},
            source_pins["protected_input_hash_manifest"]["entries"],
        )
    except Exception as exc:
        return emit_failure([f"handoff construction failed closed: {exc}"])
    handoff_errors = validate_handoff_with_authorized_append(bundle, handoff)
    if handoff_errors:
        return emit_failure(["handoff validation failed closed: " + error for error in handoff_errors])
    handoff_rel = f"v26/w9/handoff/{run_id}.json"

    # Validate the complete package including the handoff in memory before the
    # green-only handoff file is materialized.
    post_bundle = make_bundle(root, run_id, artifact_paths, written + [handoff_rel])
    post_bundle.documents["handoff"] = handoff
    post_bundle.artifact_paths["handoff"] = handoff_rel
    post_final = validate_bundle(post_bundle)
    if not post_final["green"]:
        return emit_failure([f"{check['check_id']}: {error}" for check in post_final["checks"] for error in check["errors"]])
    write_json(root, handoff_rel, handoff)
    print("RESULT PASS w9_feasibility_handoff_consistency_spike_only_not_production")
    print(AUTHORITATIVE_TOKEN)
    print(f"run_id={run_id}")
    print(f"handoff={handoff_rel}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
