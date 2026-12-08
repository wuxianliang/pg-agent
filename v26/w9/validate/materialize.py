#!/usr/bin/env python3
"""Run-scoped materialization helpers for the future authoritative W9 gate.

These helpers transform already-authored Lane B/C/D inputs into the package shape.
They do not adjudicate P1-P5 categories and do not execute upstream evidence.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from .common import (
    AUTHORIZATION_BOUNDARY,
    CONTROLLED_CONFIDENCE,
    CONTROLLED_EVIDENCE_CLASSES,
    HISTORICAL_VERDICT_MD_PATH,
    PROPOSITIONS,
    VERDICT_MD_PATH,
)


def artifact_ref_for_file(
    root: Path,
    rel: str,
    *,
    role: str,
    evidence_class: str = "F_context",
    protected_input: bool = False,
    availability: str = "present",
) -> dict[str, Any]:
    if evidence_class not in CONTROLLED_EVIDENCE_CLASSES:
        raise ValueError(f"unsupported evidence class {evidence_class}")
    path = root / rel
    if availability == "present":
        data = path.read_bytes()
        import hashlib

        sha256 = hashlib.sha256(data).hexdigest()
        size = len(data)
    else:
        sha256 = None
        size = None
    return {
        "ref_type": "artifact",
        "path": rel,
        "sha256": sha256,
        "bytes": size,
        "availability": availability,
        "protected_input": protected_input,
        "evidence_class": evidence_class,
        "role": role,
    }


def validate_lane_d_input_for_lane_e(verdict_input: dict[str, Any]) -> list[str]:
    """Lane E preflight additions to Lane C's verdict-input validator.

    Lane C intentionally defines the reusable interface. Lane E additionally requires
    the fields needed by the final plan-level machine verdict before any run-scoped
    artifact is materialized.
    """
    try:
        from v26.w9.handoff.handofflib import validate_verdict_input
    except Exception as exc:  # pragma: no cover - import failure is fail-closed data
        return [f"Lane C verdict-input validator unavailable: {exc}"]
    errors = validate_verdict_input(verdict_input)
    run_id = verdict_input.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip() or not run_id.startswith("w9-") or "/" in run_id or "\\" in run_id:
        errors.append("Lane D input run_id must be a nonempty safe w9-* run identifier")
    propositions = verdict_input.get("propositions") or {}
    for prop in PROPOSITIONS:
        body = propositions.get(prop) if isinstance(propositions, dict) else None
        if not isinstance(body, dict):
            continue
        if not isinstance(body.get("scope_statement"), str) or not body.get("scope_statement", "").strip():
            errors.append(f"{prop}: Lane D input missing required exact scope_statement")
        if "substitutions_or_missing_vectors" not in body or not isinstance(body.get("substitutions_or_missing_vectors"), list):
            errors.append(f"{prop}: Lane D input missing explicit substitutions_or_missing_vectors list")
        if body.get("confidence") not in CONTROLLED_CONFIDENCE:
            errors.append(f"{prop}: Lane D input confidence must be high, medium, or low")
    inspection = verdict_input.get("w8_commit_branch_inspection")
    if not isinstance(inspection, dict):
        errors.append("Lane D input missing w8_commit_branch_inspection object")
    else:
        if inspection.get("commit_in_flight_committed_branch_hit") not in {True, False, "indeterminate"}:
            errors.append("Lane D input W8 committed-branch value must be true, false, or indeterminate")
        if not isinstance(inspection.get("evidence_refs"), list) or not inspection.get("evidence_refs"):
            errors.append("Lane D input W8 committed-branch inspection lacks exact evidence_refs")
    return errors


def materialize_verdict(run_id: str, verdict_input: dict[str, Any], created_utc: str) -> dict[str, Any]:
    """Convert Lane D's input interface into the run-scoped machine verdict shape.

    Lane D remains responsible for the content. This function only renames the
    interface reference fields into the plan-required verdict schema and carries
    the W8 branch-inspection object forward without inference.
    """
    preflight_errors = validate_lane_d_input_for_lane_e(verdict_input)
    if preflight_errors:
        raise ValueError("Lane D verdict input failed Lane E preflight: " + "; ".join(preflight_errors))
    if verdict_input.get("run_id") != run_id:
        raise ValueError(f"Lane D verdict input run_id {verdict_input.get('run_id')!r} does not match gate run_id {run_id!r}")
    props_out: dict[str, Any] = {}
    for prop in PROPOSITIONS:
        body = copy.deepcopy(verdict_input["propositions"][prop])
        props_out[prop] = {
            "proposition": prop,
            "category": body["category"],
            "scope_statement": body["scope_statement"],
            "positive_evidence": copy.deepcopy(body["positive_evidence_refs"]),
            "adversarial_evidence": copy.deepcopy(body["adversarial_evidence_refs"]),
            "counterevidence": copy.deepcopy(body["counterevidence_refs"]),
            "substitutions_or_missing_vectors": copy.deepcopy(body.get("substitutions_or_missing_vectors", [])),
            "proves": copy.deepcopy(body["proves"]),
            "does_not_prove": copy.deepcopy(body["does_not_prove"]),
            "residual_risks": copy.deepcopy(body["residual_risks"]),
            "formal_version_conditions": copy.deepcopy(body["formal_version_conditions"]),
            "confidence": body["confidence"],
        }
        if body.get("insufficiency_or_missing_side_explanation"):
            props_out[prop]["insufficiency_or_missing_side_explanation"] = body["insufficiency_or_missing_side_explanation"]
    inspection = copy.deepcopy(verdict_input.get("w8_commit_branch_inspection") or {})
    return {
        "schema_version": "v26-w9-verdict-v1",
        "run_id": run_id,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "created_utc": created_utc,
        "verdict_semantics": "spike-only evidence adjudication; not production feasibility or implementation authority",
        "supersession": {
            "historical_verdict_path": HISTORICAL_VERDICT_MD_PATH,
            "relationship": "supersedes_as_current_adjudication_while_preserving_historical_document",
            "historical_document_preserved_not_rewritten": True,
        },
        "propositions": props_out,
        "w8_commit_branch_inspection": inspection,
    }


def _current_pin_state(root: Path, rel: str) -> tuple[str, str, str | None, int | None]:
    """Observe a path without inventing hashes for directories or absent entries."""
    path = root / rel
    if not path.exists():
        return "missing", "not_hashed_missing", None, None
    if path.is_dir():
        return "non_file", "not_hashed_excluded", None, None
    if not path.is_file():
        raise ValueError(f"protected/source pin path is not a regular file or directory: {rel}")
    data = path.read_bytes()
    import hashlib

    return "present", "hashed", hashlib.sha256(data).hexdigest(), len(data)


def _w9_catalog_paths(root: Path) -> list[str]:
    """Enumerate current W9 source/generated files, excluding run/output subtrees."""
    w9_root = root / "v26/w9"
    if not w9_root.is_dir():
        return []
    paths: list[str] = []
    for path in sorted(w9_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        w9_rel = path.relative_to(w9_root)
        if w9_rel.parts and w9_rel.parts[0] in {"evidence", "handoff", ".build"}:
            continue
        if "__pycache__" in w9_rel.parts:
            continue
        paths.append(rel)
    if (root / VERDICT_MD_PATH).is_file():
        paths.append(VERDICT_MD_PATH)
    return sorted(set(paths))


def build_run_source_pins(
    root: Path,
    run_id: str,
    created_utc: str,
    lane_a_source_pins: dict[str, Any],
    append_result: dict[str, Any],
) -> dict[str, Any]:
    """Recompute every Lane A entry and catalog current W9 source/generated files.

    Non-file and absent entries remain explicit with null hashes/byte counts. The
    catalog is recomputed from current bytes, never copied from a stale manifest.
    """
    pins: list[dict[str, Any]] = []
    protected_entries: list[dict[str, Any]] = []
    integration_rel = "v26/integration-debt.md"
    for baseline in lane_a_source_pins.get("pins", []) or []:
        if not isinstance(baseline, dict) or not isinstance(baseline.get("path"), str):
            raise ValueError("Lane A source pin entry missing a valid path")
        rel = baseline["path"]
        availability, hash_status, current_sha, current_bytes = _current_pin_state(root, rel)
        evidence_class = baseline.get("evidence_class_hint") or baseline.get("evidence_class") or "F_context"
        if evidence_class not in CONTROLLED_EVIDENCE_CLASSES:
            evidence_class = "F_context"
        pin = {
            "path": rel,
            "sha256": current_sha,
            "bytes": current_bytes,
            "availability": availability,
            "entry_type": "file" if availability == "present" else baseline.get("entry_type", "directory"),
            "hash_status": hash_status,
            "class": evidence_class,
            "protected_input": bool(baseline.get("protected_input")),
            "lane_a_baseline_sha256": baseline.get("sha256"),
            "lane_a_baseline_bytes": baseline.get("bytes"),
            "pin_semantics": "recomputed_at_w9_gate_not_copied_blindly",
        }
        if rel == integration_rel:
            pin["pin_semantics"] = "recomputed_post_authorized_append_only_addendum"
            pin["authorized_append_only_addendum"] = {
                "operation": append_result.get("operation"),
                "before_sha256": append_result.get("before_sha256"),
                "after_sha256": append_result.get("after_sha256"),
                "existing_bytes_preserved_byte_identical": append_result.get("existing_bytes_preserved_byte_identical"),
            }
        pins.append(pin)
        if baseline.get("protected_input"):
            before = baseline.get("sha256")
            after = current_sha
            if rel == integration_rel:
                status = "authorized_append_match" if availability == "present" and after == append_result.get("after_sha256") else "mismatch"
            elif availability == "missing":
                status = "missing" if before is None and baseline.get("availability") == "missing" else "mismatch"
            elif availability == "non_file":
                status = "non_file_excluded" if before is None and baseline.get("availability") == "present" else "mismatch"
            else:
                status = "match" if before == after else "mismatch"
            protected_entries.append(
                {
                    "path": rel,
                    "bytes": current_bytes,
                    "before_sha256": before,
                    "after_sha256": after,
                    "availability": availability,
                    "entry_type": pin["entry_type"],
                    "hash_status": hash_status,
                    "status": status,
                }
            )

    # W9's own current sources/generated inputs are catalog artifacts too. Run
    # evidence, handoffs, build output, and bytecode caches are deliberately absent.
    catalog_paths = {pin["path"] for pin in pins}
    for rel in _w9_catalog_paths(root):
        if rel in catalog_paths:
            continue
        availability, hash_status, current_sha, current_bytes = _current_pin_state(root, rel)
        if availability != "present":
            raise ValueError(f"W9 catalog artifact changed while being pinned: {rel}")
        pins.append(
            {
                "path": rel,
                "sha256": current_sha,
                "bytes": current_bytes,
                "availability": availability,
                "entry_type": "file",
                "hash_status": hash_status,
                "class": "F_context",
                "protected_input": False,
                "pin_semantics": "current_w9_source_or_generated_artifact_recomputed_at_gate",
            }
        )
        catalog_paths.add(rel)
    return {
        "schema_version": "v26-w9-run-source-pins-v1",
        "run_id": run_id,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "created_utc": created_utc,
        "pins": pins,
        "protected_input_hash_manifest": {
            "schema_version": "v26-w9-protected-input-before-after-manifest-v1",
            "manifest_semantics": "before hashes are Lane A protected-input baseline pins; after hashes are recomputed at gate time; hashed files must match, authorized append-only debt is explicit, and absent/non-file entries retain null hashes with truthful missing/non_file_excluded status",
            "entries": protected_entries,
        },
    }


def artifact_hash_entry(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    data = path.read_bytes()
    import hashlib

    return {"path": rel, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}


def build_summary(
    root: Path,
    run_id: str,
    created_utc: str,
    artifact_paths: dict[str, str],
    verdict_md_path: str,
    check_counts: dict[str, int] | None = None,
    authoritative: bool = False,
) -> dict[str, Any]:
    artifact_hashes: dict[str, Any] = {}
    filename_keys = {
        "evidence_map": "evidence-map.json",
        "failure_register": "failure-register.json",
        "open_gap_registry": "open-gap-registry.json",
        "contradiction_annotations": "contradiction-annotations.json",
        "integration_debt_delta": "integration-debt-delta.json",
        "source_pins": "source-pins.json",
        "verdict": "verdict.json",
        "decisions": "decisions.json",
        "next_steps": "next-steps.json",
        "index": "index.json",
    }
    for logical, key in filename_keys.items():
        artifact_hashes[key] = artifact_hash_entry(root, artifact_paths[logical])
    artifact_hashes["verdict_md"] = artifact_hash_entry(root, verdict_md_path)
    return {
        "schema_version": "v26-w9-summary-v1",
        "run_id": run_id,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "created_utc": created_utc,
        "authoritative": authoritative,
        "result": "validation_materialized_pending_check_evaluation",
        "check_counts": check_counts or {"pass": 0, "fail": 19, "missing": 0, "not_applicable": 0},
        "artifact_hashes": artifact_hashes,
        "dry_run_diagnostics_excluded": True,
    }
