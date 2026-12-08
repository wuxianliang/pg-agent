#!/usr/bin/env python3
"""Plan section 11 checks for the W9 Lane E consistency validator.

The checks are stdlib-only and fail closed. They operate on a ValidationBundle,
so the same implementation can validate synthetic pre-Lane-D fixtures and the
later authoritative run-scoped package without executing upstream runtime gates.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable

from .bundle import CORE_ARTIFACTS, ValidationBundle
from .common import (
    AUTHORITATIVE_TOKEN,
    AUTHORIZATION_BOUNDARY,
    CONTROLLED_CONFIDENCE,
    CONTROLLED_EVIDENCE_CLASSES,
    CONTROLLED_FAILURE_DISPOSITIONS,
    CONTROLLED_FAILURE_KINDS,
    CONTROLLED_FAILURE_OBSERVED,
    CONTROLLED_GAP_STATUSES,
    CONTROLLED_VERDICT_CATEGORIES,
    DEBT_IDS,
    DRY_RUN_PREFIX,
    EVIDENCE_PREFIX,
    HISTORICAL_VERDICT_MD_PATH,
    PROPOSITIONS,
    REQUIRED_CARRIED_GAP_STATUSES,
    REQUIRED_CONTRADICTION_IDS,
    REQUIRED_RED_OR_FAIL_RUNS,
    REQUIRED_W9_GAPS,
    CheckResult,
    contains_placeholder,
    is_safe_repo_relative,
    is_sha256,
    iter_objects,
    json_pointer_get,
    iter_text,
    nonempty_string,
    resolve_evidence_ref,
    sha256_file,
)

EXPECTED_SCHEMAS = {
    "evidence_map": "v26-w9-lane-b-evidence-map-v1",
    "failure_register": "v26-w9-lane-b-failure-register-v1",
    "open_gap_registry": "v26-w9-lane-b-open-gap-registry-v1",
    "contradiction_annotations": "v26-w9-lane-b-contradiction-annotations-v1",
    "integration_debt_delta": "v26-w9-integration-debt-delta-v1",
    "source_pins": "v26-w9-run-source-pins-v1",
    "verdict": "v26-w9-verdict-v1",
    "decisions": "v26-w9-decisions-v1",
    "next_steps": "v26-w9-next-steps-v1",
    "index": "v26-w9-index-v1",
    "summary": "v26-w9-summary-v1",
}

REQUIRED_TOP_LEVEL = {
    "evidence_map": ["schema_version", "propositions", "evidence_class_controlled_vocabulary"],
    "failure_register": ["schema_version", "entries", "controlled_vocabulary"],
    "open_gap_registry": ["schema_version", "gaps", "non_closure_rule"],
    "contradiction_annotations": ["schema_version", "annotations"],
    "integration_debt_delta": ["schema_version", "authorization_boundary", "debt_items", "w5_addendum_questions_preserved"],
    "source_pins": ["schema_version", "run_id", "authorization_boundary", "pins", "protected_input_hash_manifest"],
    "verdict": ["schema_version", "run_id", "authorization_boundary", "propositions", "w8_commit_branch_inspection"],
    "decisions": ["schema_version", "run_id", "authorization_boundary", "decisions"],
    "next_steps": ["schema_version", "run_id", "authorization_boundary", "recommendations"],
    "index": ["schema_version", "run_id", "authorization_boundary", "source_pins", "propositions", "documents"],
    "summary": ["schema_version", "run_id", "authorization_boundary", "artifact_hashes", "check_counts"],
}

RUN_SCOPED_ARTIFACTS = {"source_pins", "verdict", "decisions", "next_steps", "index", "summary"}


def _missing_doc_errors(bundle: ValidationBundle, names: list[str]) -> list[str]:
    errors = list(bundle.load_errors)
    for name in names:
        if bundle.doc(name) is None:
            errors.append(f"{name}: required machine artifact absent or malformed")
    return errors


def _result(check_id: str, errors: list[str], **details: Any) -> CheckResult:
    if errors:
        missing_like = [e for e in errors if "missing required" in e or "absent or malformed" in e]
        status = "missing" if missing_like and len(missing_like) == len(errors) else "fail"
        return CheckResult(check_id=check_id, status=status, errors=errors, details=details)
    return CheckResult.pass_(check_id, **details)


def _artifact_refs(document: Any) -> dict[tuple[str, str | None, str | None], dict[str, Any]]:
    refs: dict[tuple[str, str | None, str | None], dict[str, Any]] = {}
    for obj in iter_objects(document):
        if isinstance(obj.get("path"), str) and ("sha256" in obj or "bytes" in obj) and ("role" in obj or "class" in obj):
            key = (obj.get("path"), obj.get("sha256"), obj.get("role") or obj.get("class"))
            refs[key] = obj
    return refs


def _all_package_artifact_refs(bundle: ValidationBundle) -> dict[tuple[str, str | None, str | None], dict[str, Any]]:
    refs: dict[tuple[str, str | None, str | None], dict[str, Any]] = {}
    for name in CORE_ARTIFACTS + ["handoff"]:
        doc = bundle.doc(name)
        if doc is not None:
            refs.update(_artifact_refs(doc))
    return refs


def _pin_entries(bundle: ValidationBundle) -> list[dict[str, Any]]:
    source_pins = bundle.doc("source_pins") or {}
    pins = source_pins.get("pins")
    return pins if isinstance(pins, list) else []


def _catalog_entries(bundle: ValidationBundle) -> dict[str, dict[str, Any]]:
    catalog: dict[str, dict[str, Any]] = {}
    for pin in _pin_entries(bundle):
        if isinstance(pin.get("path"), str):
            catalog[pin["path"]] = pin
    summary = bundle.doc("summary") or {}
    artifact_hashes = summary.get("artifact_hashes")
    if isinstance(artifact_hashes, dict):
        for entry in artifact_hashes.values():
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                catalog[entry["path"]] = entry
    index = bundle.doc("index") or {}
    for pin in index.get("source_pins", []) or []:
        if isinstance(pin, dict) and isinstance(pin.get("path"), str):
            catalog.setdefault(pin["path"], pin)
    return catalog


def _file_info(bundle: ValidationBundle, rel: str) -> tuple[str | None, int | None, str | None]:
    if not is_safe_repo_relative(rel):
        return None, None, "unsafe path"
    path = bundle.root / rel
    if not path.exists() or not path.is_file():
        return None, None, "file absent"
    try:
        data = path.read_bytes()
    except OSError as exc:
        return None, None, f"unreadable: {exc}"
    import hashlib

    return hashlib.sha256(data).hexdigest(), len(data), None


def _check_01_schema_completeness(bundle: ValidationBundle) -> CheckResult:
    errors = _missing_doc_errors(bundle, CORE_ARTIFACTS)
    for name, expected in EXPECTED_SCHEMAS.items():
        doc = bundle.doc(name)
        if doc is None:
            continue
        if doc.get("schema_version") != expected:
            errors.append(f"{name}: schema_version expected {expected}, got {doc.get('schema_version')!r}")
        for field in REQUIRED_TOP_LEVEL[name]:
            if field not in doc or doc[field] in (None, ""):
                errors.append(f"{name}: required top-level field missing/empty: {field}")
        for text in iter_text(doc):
            if contains_placeholder(text):
                errors.append(f"{name}: placeholder/TBD-like token in machine artifact text: {text[:120]!r}")
                break
    for name in RUN_SCOPED_ARTIFACTS:
        doc = bundle.doc(name)
        if doc is not None and doc.get("run_id") != bundle.run_id:
            errors.append(f"{name}: run_id mismatch: expected {bundle.run_id}, got {doc.get('run_id')!r}")
        if doc is not None and doc.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
            errors.append(f"{name}: authorization boundary mismatch")
    if bundle.text("verdict_md") is None:
        errors.append("verdict_md: missing required human verdict document")
    return _result("01-schema-completeness", errors)


def _check_02_controlled_vocabulary(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    verdict = bundle.doc("verdict") or {}
    for prop, body in (verdict.get("propositions") or {}).items():
        if isinstance(body, dict) and body.get("category") not in CONTROLLED_VERDICT_CATEGORIES:
            errors.append(f"{prop}: unsupported verdict category {body.get('category')!r}")
        if isinstance(body, dict) and body.get("confidence") not in CONTROLLED_CONFIDENCE:
            errors.append(f"{prop}: unsupported confidence {body.get('confidence')!r}")
    evidence_map = bundle.doc("evidence_map") or {}
    classes = set(evidence_map.get("evidence_class_controlled_vocabulary") or [])
    if classes and classes != CONTROLLED_EVIDENCE_CLASSES:
        errors.append("evidence-map controlled evidence-class vocabulary mismatch")
    for ref in _all_package_artifact_refs(bundle).values():
        evidence_class = ref.get("evidence_class") or ref.get("class") or ref.get("artifact_review_class")
        if evidence_class is not None and evidence_class not in CONTROLLED_EVIDENCE_CLASSES:
            errors.append(f"unsupported evidence class {evidence_class!r} at {ref.get('path')}")
    failure = bundle.doc("failure_register") or {}
    controlled = failure.get("controlled_vocabulary") or {}
    if controlled:
        if set(controlled.get("kind", [])) != CONTROLLED_FAILURE_KINDS:
            errors.append("failure-register controlled kind vocabulary mismatch")
        if set(controlled.get("disposition", [])) != CONTROLLED_FAILURE_DISPOSITIONS:
            errors.append("failure-register controlled disposition vocabulary mismatch")
        if set(controlled.get("observed_status", [])) != CONTROLLED_FAILURE_OBSERVED:
            errors.append("failure-register controlled observed-status vocabulary mismatch")
    for entry in failure.get("entries", []) or []:
        if entry.get("kind") not in CONTROLLED_FAILURE_KINDS:
            errors.append(f"failure entry {entry.get('id')}: unsupported kind")
        if entry.get("disposition") not in CONTROLLED_FAILURE_DISPOSITIONS:
            errors.append(f"failure entry {entry.get('id')}: unsupported disposition")
        if entry.get("observed_status") not in CONTROLLED_FAILURE_OBSERVED:
            errors.append(f"failure entry {entry.get('id')}: unsupported observed status")
    gaps = bundle.doc("open_gap_registry") or {}
    for gap in gaps.get("gaps", []) or []:
        if gap.get("status") not in CONTROLLED_GAP_STATUSES:
            errors.append(f"gap {gap.get('id')}: unsupported or closed status {gap.get('status')!r}")
    return _result("02-controlled-vocabulary", errors)


def _verdict_proposition_body(verdict: dict[str, Any], prop: str) -> dict[str, Any]:
    body = (verdict.get("propositions") or {}).get(prop)
    return body if isinstance(body, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _resolve_refs(bundle: ValidationBundle, refs: list[Any], label: str, errors: list[str]) -> list[dict[str, Any]]:
    evidence_map = bundle.doc("evidence_map") or {}
    resolved: list[dict[str, Any]] = []
    for ref in refs:
        try:
            value = resolve_evidence_ref(evidence_map, ref)
        except (KeyError, IndexError, TypeError, ValueError):
            errors.append(f"{label}: unresolved evidence reference {ref!r}")
            continue
        if isinstance(value, list):
            errors.append(f"{label}: evidence reference resolves to a list rather than exact case/artifact entry: {ref!r}")
            continue
        if not isinstance(value, dict):
            errors.append(f"{label}: evidence reference does not resolve to an object: {ref!r}")
            continue
        resolved.append(value)
    return resolved


def _check_03_p1_p5_completeness(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    verdict = bundle.doc("verdict")
    if verdict is None:
        return CheckResult.missing("03-p1-p5-completeness", ["verdict: required machine artifact absent or malformed"])
    props = verdict.get("propositions")
    if not isinstance(props, dict) or sorted(props) != PROPOSITIONS:
        errors.append("verdict propositions must contain exactly P1-P5")
        props = {}
    required = [
        "category",
        "scope_statement",
        "positive_evidence",
        "adversarial_evidence",
        "counterevidence",
        "substitutions_or_missing_vectors",
        "proves",
        "does_not_prove",
        "residual_risks",
        "formal_version_conditions",
        "confidence",
    ]
    for prop in PROPOSITIONS:
        body = props.get(prop, {}) if isinstance(props, dict) else {}
        for field in required:
            if field not in body or body[field] in (None, ""):
                errors.append(f"{prop}: required verdict field missing/empty: {field}")
        for field in ("scope_statement", "category", "confidence"):
            if field in body and isinstance(body[field], str) and contains_placeholder(body[field]):
                errors.append(f"{prop}: placeholder token in {field}")
        for list_field in ("positive_evidence", "adversarial_evidence", "counterevidence", "proves", "does_not_prove", "residual_risks"):
            if field_present_and_not_list(body, list_field):
                errors.append(f"{prop}: {list_field} must be a list")
        if body.get("category") == "insufficient_evidence" and not nonempty_string(body.get("insufficiency_or_missing_side_explanation")):
            errors.append(f"{prop}: insufficient_evidence lacks explicit missing/weak-side explanation")
    return _result("03-p1-p5-completeness", errors)


def field_present_and_not_list(body: dict[str, Any], field: str) -> bool:
    return field in body and not isinstance(body.get(field), list)


def _check_04_positive_adversarial_accounting(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    verdict = bundle.doc("verdict") or {}
    props = verdict.get("propositions") or {}
    for prop in PROPOSITIONS:
        body = props.get(prop) if isinstance(props, dict) else None
        if not isinstance(body, dict):
            errors.append(f"{prop}: proposition body missing")
            continue
        category = body.get("category")
        positive = _resolve_refs(bundle, _as_list(body.get("positive_evidence")), f"{prop} positive_evidence", errors)
        adversarial = _resolve_refs(bundle, _as_list(body.get("adversarial_evidence")), f"{prop} adversarial_evidence", errors)
        counter = _resolve_refs(bundle, _as_list(body.get("counterevidence")), f"{prop} counterevidence", errors)
        if category in {"feasible_spike_only", "conditionally_feasible_spike_only"}:
            if not positive:
                errors.append(f"{prop}: positive category lacks positive evidence")
            if not adversarial:
                errors.append(f"{prop}: positive category lacks adversarial evidence")
        if category == "not_feasible_observed_in_spike" and not counter:
            errors.append(f"{prop}: not-feasible category lacks counterevidence")
        for label, entries in (("positive", positive), ("adversarial", adversarial)):
            for entry in entries:
                ident = entry.get("case_id") or entry.get("matrix_cell") or entry.get("ref_id") or entry.get("path")
                if entry.get("availability") != "present":
                    errors.append(f"{prop}: {label} evidence is not present: {ident}")
                if entry.get("executed") is not True:
                    errors.append(f"{prop}: {label} evidence is not actually executed: {ident}")
                if label == "adversarial" and not (entry.get("case_id") or entry.get("matrix_cell")):
                    errors.append(f"{prop}: adversarial evidence lacks exact case ID/matrix cell: {ident}")
        if category == "insufficient_evidence" and not nonempty_string(body.get("insufficiency_or_missing_side_explanation")):
            errors.append(f"{prop}: insufficient evidence verdict does not identify missing/weak side")
    return _result("04-positive-adversarial-accounting", errors)


def _validate_integration_debt_append(bundle: ValidationBundle) -> list[str]:
    errors: list[str] = []
    rel = "v26/integration-debt.md"
    append = bundle.doc("integration_debt_append_result") or {}
    if not append:
        return ["integration-debt append result is required to distinguish authorized append from upstream mutation"]
    if append.get("operation") != "append_only_w9_finalization_addendum":
        errors.append("integration-debt append operation mismatch")
    if append.get("existing_bytes_preserved_byte_identical") is not True:
        errors.append("integration-debt append does not assert byte-identical original prefix")
    before = append.get("before_sha256")
    after = append.get("after_sha256")
    if not is_sha256(before) or not is_sha256(after) or before == after:
        errors.append("integration-debt append before/after hashes missing or not distinct")
    addendum_rel = "v26/w9/debt/generated/w9-finalization-addendum.md"
    debt_path = bundle.root / rel
    addendum_path = bundle.root / addendum_rel
    if not debt_path.exists():
        errors.append("v26/integration-debt.md missing")
    if not addendum_path.exists():
        errors.append("canonical W9 addendum text missing")
    if debt_path.exists() and addendum_path.exists() and is_sha256(before) and is_sha256(after):
        import hashlib

        debt_bytes = debt_path.read_bytes()
        addendum_bytes = addendum_path.read_bytes()
        if not debt_bytes.endswith(addendum_bytes):
            errors.append("integration-debt current bytes do not end with the authorized addendum")
        else:
            prefix = debt_bytes[: len(debt_bytes) - len(addendum_bytes)]
            if hashlib.sha256(prefix).hexdigest() != before:
                errors.append("integration-debt pre-addendum prefix hash does not match Lane A protected baseline")
        if hashlib.sha256(debt_bytes).hexdigest() != after:
            errors.append("integration-debt post-addendum hash does not match Lane C append result")
        if debt_bytes.count(b"## 2026-12-08 W9 finalization addendum") != 1:
            errors.append("integration-debt W9 addendum marker count is not exactly one")
    lane_a_pins = bundle.doc("lane_a_source_pins") or {}
    baseline = {p.get("path"): p for p in lane_a_pins.get("pins", []) if isinstance(p, dict)}
    baseline_pin = baseline.get(rel)
    if baseline_pin is None:
        errors.append("integration-debt Lane A protected baseline pin missing")
    elif baseline_pin.get("sha256") != before:
        errors.append("integration-debt Lane A baseline hash and authorized append before-hash differ")
    return errors


def _authorized_integration_baseline_ref(bundle: ValidationBundle, ref: dict[str, Any]) -> bool:
    """Whether a reference explicitly denotes the preserved pre-append debt bytes."""
    if ref.get("path") != "v26/integration-debt.md":
        return False
    append = bundle.doc("integration_debt_append_result") or {}
    before = append.get("before_sha256")
    before_bytes = append.get("before_bytes")
    semantics = ref.get("pin_semantics")
    return (
        semantics in {"lane_a_pre_lane_c_baseline_pin", "pre_append_bytes_preserved_by_authorized_addendum"}
        and is_sha256(ref.get("sha256"))
        and ref.get("sha256") == before
        and isinstance(ref.get("bytes"), int)
        and ref.get("bytes") == before_bytes
    )


def _check_05_hash_pins(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    source_pins = bundle.doc("source_pins") or {}
    pins = _pin_entries(bundle)
    if not pins:
        errors.append("source-pins pins missing/empty")
    seen: set[str] = set()
    for pin in pins:
        path = pin.get("path")
        if not isinstance(path, str) or not is_safe_repo_relative(path):
            errors.append(f"source pin has unsafe/missing path: {path!r}")
            continue
        if path in seen:
            errors.append(f"duplicate source pin path {path}")
        seen.add(path)
        for field in ("class", "protected_input", "availability", "entry_type", "hash_status"):
            if field not in pin or pin[field] in (None, ""):
                errors.append(f"source pin {path}: missing {field}")
        if "bytes" not in pin:
            errors.append(f"source pin {path}: missing bytes")
        if "sha256" not in pin:
            errors.append(f"source pin {path}: missing sha256")
        if pin.get("class") not in CONTROLLED_EVIDENCE_CLASSES:
            errors.append(f"source pin {path}: unsupported evidence class")
        availability = pin.get("availability")
        if availability not in {"present", "missing", "non_file"}:
            errors.append(f"source pin {path}: unsupported availability {availability!r}")
            continue
        disk_path = bundle.root / path
        if availability == "present":
            if pin.get("entry_type") != "file" or pin.get("hash_status") != "hashed":
                errors.append(f"source pin {path}: present file requires file/hashed metadata")
            if not is_sha256(pin.get("sha256")):
                errors.append(f"source pin {path}: invalid sha256")
            if not isinstance(pin.get("bytes"), int) or pin.get("bytes", -1) < 0:
                errors.append(f"source pin {path}: missing/invalid byte count")
            actual_sha, actual_bytes, error = _file_info(bundle, path)
            if error:
                errors.append(f"source pin {path}: {error}")
            elif actual_sha != pin.get("sha256") or actual_bytes != pin.get("bytes"):
                errors.append(f"source pin {path}: file hash/bytes do not match pin")
        elif availability == "missing":
            if pin.get("sha256") is not None or pin.get("bytes") is not None:
                errors.append(f"source pin {path}: missing entry must have null hash/bytes")
            if pin.get("hash_status") != "not_hashed_missing":
                errors.append(f"source pin {path}: missing entry requires not_hashed_missing status")
            if disk_path.exists():
                errors.append(f"source pin {path}: missing entry path exists")
        else:
            if pin.get("entry_type") != "directory" or pin.get("hash_status") != "not_hashed_excluded":
                errors.append(f"source pin {path}: non_file entry requires directory/not_hashed_excluded metadata")
            if pin.get("sha256") is not None or pin.get("bytes") is not None:
                errors.append(f"source pin {path}: non_file entry must have null hash/bytes")
            if not disk_path.is_dir():
                errors.append(f"source pin {path}: non_file entry is not an existing directory")
    errors.extend(_validate_integration_debt_append(bundle))

    lane_a_pins_doc = bundle.doc("lane_a_source_pins") or {}
    lane_a_pins = {p.get("path"): p for p in lane_a_pins_doc.get("pins", []) if isinstance(p, dict)}
    final_by_path = {p.get("path"): p for p in pins}
    protected_manifest = (source_pins.get("protected_input_hash_manifest") or {}).get("entries")
    if not isinstance(protected_manifest, list) or not protected_manifest:
        errors.append("source-pins protected-input before/after manifest missing/empty")
        protected_manifest = []
    manifest_by_path = {e.get("path"): e for e in protected_manifest if isinstance(e, dict)}
    for path, baseline in lane_a_pins.items():
        if not baseline.get("protected_input"):
            continue
        final = final_by_path.get(path)
        if final is None:
            errors.append(f"protected input missing from final source pins: {path}")
            continue
        entry = manifest_by_path.get(path)
        if entry is None:
            errors.append(f"protected input missing before/after manifest entry: {path}")
            continue
        before = entry.get("before_sha256")
        after = entry.get("after_sha256")
        if before != baseline.get("sha256"):
            errors.append(f"protected input before-hash does not match Lane A baseline: {path}")
        if after != final.get("sha256") or entry.get("bytes") != final.get("bytes"):
            errors.append(f"protected input manifest after-hash/bytes disagree with final pin: {path}")
        for field in ("availability", "entry_type", "hash_status"):
            if entry.get(field) != final.get(field):
                errors.append(f"protected input manifest {field} disagrees with final pin: {path}")
        if path == "v26/integration-debt.md":
            append = bundle.doc("integration_debt_append_result") or {}
            if final.get("availability") != "present" or after != append.get("after_sha256") or final.get("sha256") != append.get("after_sha256"):
                errors.append("authorized integration-debt append is not represented by post-append after/final hashes")
            if entry.get("status") != "authorized_append_match":
                errors.append("integration-debt append manifest status must be authorized_append_match")
        elif baseline.get("entry_type") == "file" and is_sha256(baseline.get("sha256")):
            if final.get("availability") != "present" or before != after or entry.get("status") != "match" or final.get("sha256") != before:
                errors.append(f"protected upstream input hash mutation or inconsistent manifest: {path}")
        elif baseline.get("entry_type") == "file":
            if final.get("availability") != "missing" or entry.get("status") != "missing":
                errors.append(f"protected missing file is no longer truthfully missing: {path}")
        elif baseline.get("entry_type") == "directory":
            expected_availability = "missing" if baseline.get("availability") == "missing" else "non_file"
            expected_status = "missing" if expected_availability == "missing" else "non_file_excluded"
            if final.get("availability") != expected_availability or entry.get("status") != expected_status:
                errors.append(f"protected non-file input changed availability or has inconsistent manifest: {path}")
        else:
            errors.append(f"protected input has unsupported Lane A entry_type: {path}: {baseline.get('entry_type')!r}")

        availability = final.get("availability")
        if availability == "missing":
            if (bundle.root / path).exists():
                errors.append(f"protected input marked missing but path exists: {path}")
        elif availability == "non_file":
            if not (bundle.root / path).is_dir():
                errors.append(f"protected input marked non_file but directory is absent: {path}")
        elif availability == "present":
            actual_sha, actual_bytes, error = _file_info(bundle, path)
            if error:
                errors.append(f"protected input unreadable: {path}")
            elif actual_sha != final.get("sha256") or actual_bytes != final.get("bytes"):
                errors.append(f"protected input current bytes differ from final pin: {path}")

    catalog = _catalog_entries(bundle)
    for ref in _all_package_artifact_refs(bundle).values():
        path = ref.get("path")
        if not isinstance(path, str) or not is_safe_repo_relative(path):
            errors.append(f"artifact reference unsafe/missing path: {path!r}")
            continue
        availability = ref.get("availability", "present")
        if availability not in {"present", "missing", "non_file"}:
            errors.append(f"artifact reference availability is unsupported: {path}: {availability!r}")
            continue
        if availability in {"missing", "non_file"}:
            if "sha256" not in ref or "bytes" not in ref or ref.get("sha256") is not None or ref.get("bytes") is not None:
                errors.append(f"artifact reference marked {availability} must have null hash/bytes: {path}")
            disk_path = bundle.root / path
            if availability == "missing" and disk_path.exists():
                errors.append(f"artifact reference marked missing but file exists: {path}")
            if availability == "non_file" and not disk_path.is_dir():
                errors.append(f"artifact reference marked non_file but directory is absent: {path}")
            continue
        if not is_sha256(ref.get("sha256")):
            errors.append(f"artifact reference missing/invalid sha256: {path}")
            continue
        if not isinstance(ref.get("bytes"), int) or ref.get("bytes", -1) < 0:
            errors.append(f"artifact reference missing/invalid byte count: {path}")
            continue
        if _authorized_integration_baseline_ref(bundle, ref):
            # The pre-append bytes are preserved as the byte-identical prefix of the
            # authorized append-only integration-debt file, so this is not mutation.
            continue
        catalog_entry = catalog.get(path)
        if catalog_entry is None:
            errors.append(f"artifact reference absent from source/generated hash catalog: {path}")
            continue
        if catalog_entry.get("sha256") != ref.get("sha256"):
            errors.append(f"artifact reference hash disagrees with catalog: {path}")
        if catalog_entry.get("bytes") != ref.get("bytes"):
            errors.append(f"artifact reference byte count disagrees with catalog: {path}")
        actual_sha, actual_bytes, error = _file_info(bundle, path)
        if error:
            errors.append(f"artifact reference current file unavailable: {path}: {error}")
        elif actual_sha != ref.get("sha256") or actual_bytes != ref.get("bytes"):
            errors.append(f"artifact reference current bytes differ from declared hash/bytes: {path}")
    return _result("05-hash-pins", errors, pin_count=len(pins), protected_count=len(protected_manifest))


def _check_06_failure_register_coverage(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    failure = bundle.doc("failure_register") or {}
    entries = failure.get("entries") if isinstance(failure.get("entries"), list) else []
    represented = {entry.get("run_id") for entry in entries if isinstance(entry, dict) and entry.get("run_id")}
    missing_required = sorted(REQUIRED_RED_OR_FAIL_RUNS - represented)
    if missing_required:
        errors.append("failure register missing required plan section 6.2 runs: " + ",".join(missing_required))
    inventory = bundle.doc("lane_a_inventory") or {}
    inventory_runs = {
        run.get("run_id")
        for run in inventory.get("runs", []) or []
        if isinstance(run, dict) and run.get("run_id") and run.get("availability") != "missing"
    }
    missing_inventory = sorted(inventory_runs - represented)
    if missing_inventory:
        errors.append("failure register missing Lane A discovered runs: " + ",".join(missing_inventory))
    ids = [entry.get("id") for entry in entries]
    if len(ids) != len(set(ids)):
        errors.append("failure-register IDs contain duplicates")
    for entry in entries:
        eid = entry.get("id", "<missing>")
        for field in ("id", "kind", "source_refs", "observed_status", "disposition", "impact_on_P1_P5", "notes"):
            if field not in entry or entry[field] in (None, "", []):
                errors.append(f"{eid}: required failure-register field missing/empty: {field}")
        if entry.get("disposition") == "closed_by_repair" and not entry.get("repair_or_final_evidence_refs"):
            errors.append(f"{eid}: closed_by_repair lacks exact repair/final evidence refs")
        if entry.get("kind") == "red_run" and not entry.get("run_id"):
            errors.append(f"{eid}: red_run lacks exact run_id")
    return _result("06-failure-register-coverage", errors, entries=len(entries), inventory_runs=len(inventory_runs))


def _check_07_open_gap_coverage(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    registry = bundle.doc("open_gap_registry") or {}
    gaps = {g.get("id"): g for g in registry.get("gaps", []) or [] if isinstance(g, dict)}
    for gap_id, expected in REQUIRED_CARRIED_GAP_STATUSES.items():
        gap = gaps.get(gap_id)
        if gap is None:
            errors.append(f"required carried gap missing: {gap_id}")
            continue
        allowed = expected if isinstance(expected, set) else {expected}
        if gap.get("status") not in allowed:
            errors.append(f"{gap_id}: incorrect status {gap.get('status')!r}; expected non-closed {sorted(allowed)}")
        if gap.get("non_closed") is not True:
            errors.append(f"{gap_id}: non_closed marker is not true")
    for gap_id in sorted(REQUIRED_W9_GAPS):
        gap = gaps.get(gap_id)
        if gap is None:
            errors.append(f"required W9 limitation gap missing: {gap_id}")
        elif gap.get("status") != "open_w9_limitation" or gap.get("non_closed") is not True:
            errors.append(f"{gap_id}: W9 limitation is not open/non-closed")
    return _result("07-open-gap-coverage", errors, gaps=len(gaps))


def _check_08_no_pass_by_citation(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    registry = bundle.doc("open_gap_registry") or {}
    for gap in registry.get("gaps", []) or []:
        gid = gap.get("id", "<missing>")
        status = str(gap.get("status", ""))
        if "closed" in status and status != "partially_advanced_not_closed":
            errors.append(f"{gid}: gap has prohibited closed status {status!r}")
        if gid in REQUIRED_CARRIED_GAP_STATUSES and gap.get("closure_evidence_refs"):
            errors.append(f"{gid}: carried gap illegitimately carries closure evidence")
        closure_text = " ".join(str(gap.get(k, "")) for k in ("closure_rule", "meaning", "canonical_quote")).lower()
        if "later lane green" in closure_text or "closed by later green" in closure_text:
            errors.append(f"{gid}: pass-by-citation language in gap closure rule")
    failure = bundle.doc("failure_register") or {}
    for entry in failure.get("entries", []) or []:
        if entry.get("disposition") == "closed_by_repair":
            refs = entry.get("repair_or_final_evidence_refs") or []
            exact = False
            for ref in refs:
                if isinstance(ref, dict) and (ref.get("case_id") or ref.get("matrix_cell") or str(ref.get("path", "")).endswith("summary.json")):
                    exact = True
            if not exact:
                errors.append(f"{entry.get('id')}: closed_by_repair lacks exact final case/summary evidence")
    return _result("08-no-pass-by-citation", errors)


def _check_09_integration_debt(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    delta = bundle.doc("integration_debt_delta")
    if delta is None:
        errors.append("integration-debt-delta missing/malformed")
    else:
        try:
            from v26.w9.debt.debtlib import validate_debt_delta
        except Exception as exc:  # pragma: no cover - import failure is fail-closed data
            errors.append(f"Lane C debt validator unavailable: {exc}")
        else:
            lane_a_pins_doc = bundle.doc("lane_a_source_pins") or {}
            pin_by_path = {p.get("path"): p for p in lane_a_pins_doc.get("pins", []) if isinstance(p, dict)}
            errors.extend(validate_debt_delta(delta, pin_by_path))
        items = delta.get("debt_items") or []
        if [item.get("debt_id") for item in items if isinstance(item, dict)] != DEBT_IDS:
            errors.append("debt delta does not preserve exactly ordered D1-D5")
    errors.extend(_validate_integration_debt_append(bundle))
    return _result("09-integration-debt", errors)


def _check_10_contradiction_annotations(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    annotations_doc = bundle.doc("contradiction_annotations") or {}
    annotations = {a.get("id"): a for a in annotations_doc.get("annotations", []) or [] if isinstance(a, dict)}
    missing = sorted(REQUIRED_CONTRADICTION_IDS - set(annotations))
    if missing:
        errors.append("missing required contradiction annotations: " + ",".join(missing))
    for aid, annotation in annotations.items():
        if annotation.get("preserved_as_pass") is not False:
            errors.append(f"{aid}: contradiction is preserved as pass or lacks false marker")
        if not annotation.get("non_laundering_rule"):
            errors.append(f"{aid}: missing non-laundering rule")
        if not annotation.get("source_refs"):
            errors.append(f"{aid}: missing exact source refs")
        if annotation.get("status") != "preserved_open_not_laundered":
            errors.append(f"{aid}: status does not preserve contradiction open")
    return _result("10-contradiction-annotations", errors, annotations=len(annotations))


def _case_level_commit_evidence(bundle: ValidationBundle, refs: list[Any], errors: list[str]) -> bool:
    resolved = _resolve_refs(bundle, refs, "W8 commit branch inspection", errors)
    if not resolved:
        return False
    case_level = False
    for ref in resolved:
        has_case = bool(ref.get("case_id") or ref.get("matrix_cell"))
        case_path = isinstance(ref.get("path"), str) and "/cases/" in ref.get("path")
        if has_case and case_path and ref.get("executed") is True:
            case_level = True
    return case_level


def _ref_identity(bundle: ValidationBundle, ref: Any) -> tuple[Any, ...]:
    try:
        resolved = resolve_evidence_ref(bundle.doc("evidence_map") or {}, ref)
    except Exception:
        resolved = ref if isinstance(ref, dict) else {}
    if not isinstance(resolved, dict):
        return (None, None, None)
    return (resolved.get("path"), resolved.get("sha256"), resolved.get("case_id") or resolved.get("matrix_cell"))


def _true_branch_evidence_supported(bundle: ValidationBundle, inspection: dict[str, Any], refs: list[Any], errors: list[str]) -> bool:
    """Require direct case-file values for a true COMMIT-branch hit; inference is insufficient."""
    resolved = _resolve_refs(bundle, refs, "W8 true commit-branch proof", errors)
    pointers = inspection.get("exact_json_pointers")
    if not isinstance(pointers, dict) or not pointers.get("branch"):
        errors.append("commit branch true lacks exact_json_pointers.branch for case-level proof")
        return False
    supported = False
    for ref in resolved:
        path = ref.get("path")
        if not isinstance(path, str) or not (bundle.root / path).exists():
            continue
        try:
            import json

            case_doc = json.loads((bundle.root / path).read_text(encoding="utf-8"))
            branch_value = json_pointer_get(case_doc, pointers["branch"])
        except Exception as exc:
            errors.append(f"commit branch true case evidence unreadable at declared pointer for {path}: {exc}")
            continue
        branch_text = str(branch_value).lower()
        if "commit" in branch_text and "rolled" not in branch_text and "zero" not in branch_text:
            supported = True
    if not supported:
        errors.append("commit_in_flight_committed_branch_hit=true is not supported by explicit committed-branch case values")
    return supported


def _check_11_w8_branch_inspection(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    verdict = bundle.doc("verdict") or {}
    inspection = verdict.get("w8_commit_branch_inspection")
    if not isinstance(inspection, dict):
        errors.append("verdict missing w8_commit_branch_inspection object")
        inspection = {}
    value = inspection.get("commit_in_flight_committed_branch_hit")
    if value not in {True, False, "indeterminate"}:
        errors.append("commit_in_flight_committed_branch_hit must be true, false, or indeterminate")
    refs = inspection.get("evidence_refs")
    if not isinstance(refs, list) or not refs:
        errors.append("commit branch inspection lacks exact evidence refs")
        refs = []
    case_level = _case_level_commit_evidence(bundle, refs, errors) if refs else False
    if value is True and not case_level:
        errors.append("commit_in_flight_committed_branch_hit=true lacks exact executed case-level evidence")
    elif value is True:
        _true_branch_evidence_supported(bundle, inspection, refs, errors)
    if value in {False, "indeterminate"} and not case_level:
        errors.append("commit branch false/indeterminate limitation lacks exact executed case-level evidence")
    evidence_map = bundle.doc("evidence_map") or {}
    p5 = next((p for p in evidence_map.get("propositions", []) or [] if p.get("proposition") == "P5"), {})
    map_inspection = p5.get("w8_commit_branch_inspection") or {}
    if map_inspection:
        if value != map_inspection.get("commit_in_flight_committed_branch_hit"):
            errors.append("verdict commit-branch result contradicts canonical evidence-map inspection")
        if inspection.get("final_run_id") != map_inspection.get("final_run_id"):
            errors.append("verdict commit-branch final run contradicts canonical evidence-map inspection")
        verdict_ref_ids = sorted(_ref_identity(bundle, ref) for ref in refs)
        map_ref_ids = sorted(_ref_identity(bundle, ref) for ref in map_inspection.get("evidence_refs", []) or [])
        if verdict_ref_ids != map_ref_ids:
            errors.append("verdict commit-branch evidence refs do not match canonical inspection refs")
    gaps = bundle.doc("open_gap_registry") or {}
    w8miss2 = next((g for g in gaps.get("gaps", []) or [] if g.get("id") == "W8-MISS-02"), {})
    if value is not True and w8miss2.get("status") not in {"open_carried", "missing_probe_confirmed"}:
        errors.append("W8-MISS-02 is not open/missing-probe when committed branch is not proven hit")
    return _result("11-w8-branch-inspection", errors)


def _negated_near(text: str, start: int) -> bool:
    prefix = text[max(0, start - 90):start].lower()
    negations = ("no ", "not ", "never", "does not", "do not", "grants no", "without", "non-authorization", "non_authorization", "explicitly not")
    return any(token in prefix for token in negations)


FORBIDDEN_CLAIM_PATTERNS = [
    re.compile(r"\bproduction[- ]ready\b", re.IGNORECASE),
    re.compile(r"\bready for production\b", re.IGNORECASE),
    re.compile(r"\bproduction readiness (?:is )?(?:granted|approved|confirmed|established)\b", re.IGNORECASE),
    re.compile(r"\bapproved for production\b", re.IGNORECASE),
    re.compile(r"\brelease (?:is )?approved\b", re.IGNORECASE),
    re.compile(r"\bc1/c4/p0/p1 (?:is )?approved\b", re.IGNORECASE),
    re.compile(r"\byou are authorized\b", re.IGNORECASE),
    re.compile(r"\bauthorized to implement\b", re.IGNORECASE),
    re.compile(r"\bdeploy(?:ed|ment)? to production\b", re.IGNORECASE),
]


def _scan_forbidden_text(text: str, label: str) -> list[str]:
    errors: list[str] = []
    for match_pattern in FORBIDDEN_CLAIM_PATTERNS:
        for match in match_pattern.finditer(text):
            if not _negated_near(text, match.start()):
                errors.append(f"{label}: forbidden affirmative production/approval/release claim: {match.group(0)!r}")
    return errors


def _check_12_forbidden_claims(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    for name in CORE_ARTIFACTS + ["handoff"]:
        doc = bundle.doc(name)
        if doc is None:
            continue
        for obj in iter_objects(doc):
            if obj.get("production_authorized") is True:
                errors.append(f"{name}: production_authorized true")
            if obj.get("w9_release_created") is True:
                errors.append(f"{name}: w9_release_created true")
        for text in iter_text(doc):
            errors.extend(_scan_forbidden_text(text, name))
    for text_name in ("verdict_md", "readme"):
        text = bundle.text(text_name)
        if text:
            errors.extend(_scan_forbidden_text(text, text_name))
    return _result("12-forbidden-claims", errors)


def _lane_c_context(bundle: ValidationBundle) -> tuple[dict[str, Any] | None, list[str]]:
    try:
        from v26.w9.handoff.handofflib import build_validation_context
    except Exception as exc:  # pragma: no cover - import failure is fail-closed data
        return None, [f"Lane C handoff helpers unavailable: {exc}"]
    lane_a_pins_doc = bundle.doc("lane_a_source_pins") or {}
    pin_paths = [p.get("path") for p in lane_a_pins_doc.get("pins", []) if isinstance(p, dict) and p.get("path")]
    gaps = bundle.doc("open_gap_registry") or {}
    gap_ids = [g.get("id") for g in gaps.get("gaps", []) if isinstance(g, dict) and g.get("id")]
    debt_delta = bundle.doc("integration_debt_delta") or {}
    verdict_input = bundle.doc("lane_d_verdict_input") or {}
    additional = [rel for name, rel in bundle.artifact_paths.items() if name in CORE_ARTIFACTS + ["handoff"]]
    return build_validation_context(pin_paths, gap_ids, debt_delta, verdict_input, additional), []


def _check_13_decision_log(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    decisions = bundle.doc("decisions")
    if decisions is None:
        return CheckResult.missing("13-decision-log", ["decisions.json missing/malformed"])
    context, context_errors = _lane_c_context(bundle)
    errors.extend(context_errors)
    if context is not None:
        try:
            from v26.w9.handoff.handofflib import validate_decisions
        except Exception as exc:  # pragma: no cover
            errors.append(f"Lane C decision validator unavailable: {exc}")
        else:
            errors.extend(validate_decisions(decisions, context))
    index = bundle.doc("index") or {}
    if index and index.get("decision_log_ref") != "decisions.json":
        errors.append("index does not reference decisions.json")
    if decisions.get("run_id") != bundle.run_id:
        errors.append("decisions run_id mismatch")
    return _result("13-decision-log", errors, decisions=len(decisions.get("decisions", []) or []))


def _check_14_next_steps(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    next_steps = bundle.doc("next_steps")
    if next_steps is None:
        return CheckResult.missing("14-next-steps", ["next-steps.json missing/malformed"])
    verdict_input = bundle.doc("lane_d_verdict_input")
    debt_delta = bundle.doc("integration_debt_delta")
    if verdict_input is None:
        errors.append("Lane D verdict input missing; prerequisite coverage cannot be proven")
    if debt_delta is None:
        errors.append("integration-debt delta missing; prerequisite coverage cannot be proven")
    context, context_errors = _lane_c_context(bundle)
    errors.extend(context_errors)
    if context is not None and verdict_input is not None and debt_delta is not None:
        try:
            from v26.w9.handoff.handofflib import prerequisite_coverage, validate_next_steps
        except Exception as exc:  # pragma: no cover
            errors.append(f"Lane C next-step validators unavailable: {exc}")
        else:
            errors.extend(validate_next_steps(next_steps, context, verdict_input, debt_delta))
            coverage = prerequisite_coverage(verdict_input, debt_delta, next_steps)
            if coverage["uncovered"] or coverage["optional_only_violations"]:
                errors.append("formal-version prerequisite coverage incomplete or optional-only")
    index = bundle.doc("index") or {}
    if index and index.get("recommended_next_steps_ref") != "next-steps.json":
        errors.append("index does not reference next-steps.json")
    return _result("14-next-steps", errors, recommendations=len(next_steps.get("recommendations", []) or []))


def _extract_markdown_section(text: str, heading: str) -> str | None:
    pattern = re.compile(rf"^## {re.escape(heading)}\s*$", re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return None
    rest = text[match.end():]
    next_heading = re.search(r"^## ", rest, re.MULTILINE)
    return rest[: next_heading.start()] if next_heading else rest


def _require_rendered(section: str, needle: Any, label: str, errors: list[str]) -> None:
    if isinstance(needle, str) and needle and needle not in section:
        errors.append(f"machine/human parity missing {label}: {needle[:100]!r}")


def _truthful_nonhash_pin_paths(bundle: ValidationBundle) -> set[str]:
    """Paths whose Lane C-compatible null-hash shape is exact and independently checked."""
    paths: set[str] = set()
    for pin in _pin_entries(bundle):
        path = pin.get("path")
        if not isinstance(path, str) or pin.get("sha256") is not None or pin.get("bytes") is not None:
            continue
        disk_path = bundle.root / path
        if pin.get("availability") == "missing" and not disk_path.exists():
            paths.add(path)
        elif pin.get("availability") == "non_file" and disk_path.is_dir():
            paths.add(path)
    return paths


def validate_index_with_truthful_nonhash_entries(bundle: ValidationBundle, index: dict[str, Any]) -> list[str]:
    """Lane C's file-only index rule composed with exact missing/directory pin truth."""
    try:
        from v26.w9.handoff.handofflib import validate_index
    except Exception as exc:  # pragma: no cover
        return [f"Lane C index validator unavailable: {exc}"]
    errors = validate_index(index)
    truthful = _truthful_nonhash_pin_paths(bundle)
    return [error for error in errors if error not in {f"index source pin incomplete: {path}" for path in truthful}]


def _check_15_b1_parity(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    verdict_md = bundle.text("verdict_md")
    if verdict_md is None:
        return CheckResult.missing("15-b1-machine-human-index-parity", ["verdict MD missing"])
    decision_section = _extract_markdown_section(verdict_md, "W9 Decision Log")
    next_section = _extract_markdown_section(verdict_md, "Recommended Next Steps")
    if decision_section is None:
        errors.append("verdict MD missing exact ## W9 Decision Log section")
        decision_section = ""
    if next_section is None:
        errors.append("verdict MD missing exact ## Recommended Next Steps section")
        next_section = ""
    decisions = (bundle.doc("decisions") or {}).get("decisions", []) or []
    for rec in decisions:
        rid = rec.get("id", "<missing>")
        for field in ("id", "kind", "subject", "question", "decision", "rationale", "status", "non_authorization"):
            _require_rendered(decision_section, rec.get(field), f"decision {rid} {field}", errors)
        for ref in rec.get("verdict_refs", []) or []:
            _require_rendered(decision_section, ref, f"decision {rid} verdict ref", errors)
        for ref in rec.get("gap_refs", []) or []:
            _require_rendered(decision_section, ref, f"decision {rid} gap ref", errors)
        for ref in rec.get("debt_refs", []) or []:
            _require_rendered(decision_section, ref, f"decision {rid} debt ref", errors)
        for ref in rec.get("source_refs", []) or []:
            if isinstance(ref, dict):
                _require_rendered(decision_section, ref.get("path"), f"decision {rid} source path", errors)
    recommendations = (bundle.doc("next_steps") or {}).get("recommendations", []) or []
    for rec in recommendations:
        rid = rec.get("id", "<missing>")
        for field in ("id", "classification", "action", "rationale", "non_authorization"):
            _require_rendered(next_section, rec.get(field), f"next-step {rid} {field}", errors)
        addresses = rec.get("addresses") or {}
        for key in ("proposition_refs", "gap_refs", "debt_refs"):
            for ref in addresses.get(key, []) or []:
                _require_rendered(next_section, ref, f"next-step {rid} {key}", errors)
        for ref in rec.get("source_refs", []) or []:
            if isinstance(ref, dict):
                _require_rendered(next_section, ref.get("path"), f"next-step {rid} source path", errors)
    try:
        from v26.w9.handoff.handofflib import validate_index
    except Exception as exc:  # pragma: no cover
        errors.append(f"Lane C index validator unavailable: {exc}")
    else:
        index = bundle.doc("index")
        if index is None:
            errors.append("index.json missing/malformed")
        else:
            errors.extend(validate_index_with_truthful_nonhash_entries(bundle, index))
            docs = index.get("documents") or {}
            if docs.get("decision_log_md", {}).get("anchor") != "#w9-decision-log":
                errors.append("index decision-log human anchor mismatch")
            if docs.get("recommended_next_steps_md", {}).get("anchor") != "#recommended-next-steps":
                errors.append("index next-steps human anchor mismatch")
    readme = bundle.text("readme")
    if readme is None:
        errors.append("v26/w9/README.md missing; README links cannot be validated")
    else:
        for needle in ("decisions.json", "next-steps.json", "#w9-decision-log", "#recommended-next-steps"):
            if needle not in readme:
                errors.append(f"README missing required B1 link/reference {needle}")
    handoff = bundle.doc("handoff")
    if handoff is not None:
        errors.extend(validate_handoff_with_authorized_append(bundle, handoff))
    return _result("15-b1-machine-human-index-parity", errors, decisions=len(decisions), recommendations=len(recommendations))



def validate_handoff_with_authorized_append(bundle: ValidationBundle, handoff: dict[str, Any]) -> list[str]:
    """Compose Lane C handoff validation with the explicit append-only debt exception.

    Lane C's generic handoff rule requires hashes and before==after for every
    protected input. W9 composes that rule with two exact, independently checked
    exceptions: truthful missing/non-file entries retain null hashes, and the
    owner-authorized integration-debt append preserves its pre-append prefix.
    Every other Lane C handoff error remains fatal.
    """
    try:
        from v26.w9.handoff.handofflib import validate_handoff
    except Exception as exc:  # pragma: no cover
        return [f"Lane C handoff validator unavailable: {exc}"]
    errors = validate_handoff(handoff)
    entries = (handoff.get("protected_input_hash_manifest") or {}).get("entries") or []
    truthful_nonhash: set[str] = set()
    final_by_path = {p.get("path"): p for p in _pin_entries(bundle)}
    baseline_by_path = {
        p.get("path"): p
        for p in (bundle.doc("lane_a_source_pins") or {}).get("pins", [])
        if isinstance(p, dict)
    }
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        final = final_by_path.get(path)
        baseline = baseline_by_path.get(path)
        if final is None or baseline is None or not baseline.get("protected_input"):
            continue
        if entry.get("before_sha256") is not None or entry.get("after_sha256") is not None or entry.get("bytes") is not None:
            continue
        expected_availability = "missing" if baseline.get("availability") == "missing" else "non_file"
        expected_status = "missing" if expected_availability == "missing" else "non_file_excluded"
        if (
            final.get("availability") == expected_availability
            and final.get("sha256") is None
            and final.get("bytes") is None
            and entry.get("status") == expected_status
            and path in _truthful_nonhash_pin_paths(bundle)
        ):
            truthful_nonhash.add(path)
    errors = [
        error
        for error in errors
        if error not in {
            message
            for path in truthful_nonhash
            for message in (
                f"protected-input manifest entry incomplete: {path}",
                f"protected-input before/after mismatch: {path}",
            )
        }
    ]
    append = bundle.doc("integration_debt_append_result") or {}
    entry = next((e for e in entries if isinstance(e, dict) and e.get("path") == "v26/integration-debt.md"), {})
    exact_exception = (
        entry.get("before_sha256") == append.get("before_sha256")
        and entry.get("after_sha256") == append.get("after_sha256")
        and entry.get("status") == "authorized_append_match"
        and append.get("existing_bytes_preserved_byte_identical") is True
    )
    if exact_exception:
        errors = [e for e in errors if e != "protected-input before/after mismatch: v26/integration-debt.md"]
    return errors

def _check_16_supersession(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    text = bundle.text("verdict_md") or ""
    if HISTORICAL_VERDICT_MD_PATH not in text:
        errors.append("verdict MD does not cite exact historical 2026-12-05 verdict path")
    lowered = text.lower()
    if "supersed" not in lowered:
        errors.append("verdict MD does not state supersession relationship")
    if not any(term in lowered for term in ("preserved as history", "preserved as historical", "not overwritten", "not rewritten")):
        errors.append("verdict MD does not state historical verdict is preserved/not rewritten")
    pins = _pin_entries(bundle)
    historical = next((p for p in pins if p.get("path") == HISTORICAL_VERDICT_MD_PATH), None)
    if historical is None:
        errors.append("historical verdict missing from source pins")
    elif historical.get("protected_input") is not True:
        errors.append("historical verdict is not marked protected input")
    return _result("16-supersession-clarity", errors)


def _check_17_run_scoping_dry_containment(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    if not bundle.run_id.startswith("w9-") or "/" in bundle.run_id or ".." in bundle.run_id:
        errors.append(f"invalid W9 run_id {bundle.run_id!r}")
    evidence_prefix = f"{EVIDENCE_PREFIX}{bundle.run_id}/"
    for name in CORE_ARTIFACTS:
        rel = bundle.path(name)
        if rel is None:
            errors.append(f"{name}: missing artifact path")
        elif not rel.startswith(evidence_prefix):
            errors.append(f"{name}: authoritative artifact outside exactly one run evidence directory: {rel}")
    evidence_root = bundle.root / EVIDENCE_PREFIX.rstrip("/")
    if evidence_root.exists():
        same_run_dirs = [p for p in evidence_root.iterdir() if p.is_dir() and p.name == bundle.run_id]
        if len(same_run_dirs) != 1:
            errors.append("current authoritative run evidence directory is absent or duplicated")
    if bundle.handoff_path and bundle.handoff_path != f"v26/w9/handoff/{bundle.run_id}.json":
        errors.append("handoff path does not exactly match run_id")
    for rel in bundle.dry_run_outputs:
        if not is_safe_repo_relative(rel) or not rel.startswith(DRY_RUN_PREFIX):
            errors.append(f"dry-run diagnostic path escape: {rel!r}")
    authoritative_texts: list[tuple[str, str]] = []
    for name in CORE_ARTIFACTS + ["handoff"]:
        doc = bundle.doc(name)
        if doc is not None:
            import json

            authoritative_texts.append((name, json.dumps(doc, ensure_ascii=False, sort_keys=True)))
    for name in ("verdict_md", "readme"):
        text = bundle.text(name)
        if text:
            authoritative_texts.append((name, text))
    for name, text in authoritative_texts:
        if ".build/w9-dry-evidence" in text or "w9-dry-evidence" in text:
            errors.append(f"{name}: authoritative artifact references dry-run diagnostic subtree")
    for rel in bundle.dry_run_outputs:
        if is_safe_repo_relative(rel) and (bundle.root / rel).exists():
            try:
                diagnostic = (bundle.root / rel).read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            if AUTHORITATIVE_TOKEN in diagnostic:
                errors.append(f"dry-run diagnostic emits authoritative PASS token: {rel}")
    if bundle.dry_run:
        for name, text in authoritative_texts:
            if AUTHORITATIVE_TOKEN in text:
                errors.append(f"{name}: dry mode artifact contains authoritative PASS token")
    return _result("17-run-scoping-dry-run-containment", errors, dry_outputs=len(bundle.dry_run_outputs))


def _check_18_per_path_audit(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    audited: list[str] = []
    for rel in bundle.written_paths:
        if not is_safe_repo_relative(rel):
            errors.append(f"written path is unsafe or outside repository: {rel!r}")
            continue
        if rel.startswith(DRY_RUN_PREFIX):
            continue
        audited.append(rel)
        authorized = (
            rel.startswith("v26/w9/")
            or rel == "v26/designs/feasibility-verdict-2026-12-08.md"
            or rel == "v26/integration-debt.md"
            or rel.startswith("docs/reviews/v26-w9-")
        )
        if not authorized:
            errors.append(f"authoritative write outside authorized path set: {rel}")
        if rel.startswith(("v26/w2/", "v26/w3/", "v26/w4/", "v26/w5/", "v26/w6/", "v26/w7/", "v26/w8/", "v26/integration/")):
            errors.append(f"upstream protected lane artifact modified: {rel}")
    if any(".build/w9-dry-evidence" in rel for rel in audited):
        errors.append("dry-run diagnostic subtree incorrectly included in audited authoritative path set")
    details = {"audited_write_count": len(audited), "git_staging_audit": "deferred_to_closeout_integrator"}
    return _result("18-per-path-audit", errors, **details)


SUMMARY_REQUIRED_HASH_KEYS = [
    "evidence-map.json",
    "failure-register.json",
    "open-gap-registry.json",
    "contradiction-annotations.json",
    "integration-debt-delta.json",
    "source-pins.json",
    "verdict.json",
    "decisions.json",
    "next-steps.json",
    "index.json",
    "verdict_md",
]


def _check_19_hash_self_consistency(bundle: ValidationBundle) -> CheckResult:
    errors: list[str] = []
    summary = bundle.doc("summary") or {}
    artifact_hashes = summary.get("artifact_hashes")
    if not isinstance(artifact_hashes, dict):
        errors.append("summary artifact_hashes missing/not object")
        artifact_hashes = {}
    for key in SUMMARY_REQUIRED_HASH_KEYS:
        entry = artifact_hashes.get(key)
        if not isinstance(entry, dict):
            errors.append(f"summary artifact hash entry missing: {key}")
            continue
        path = entry.get("path")
        if not isinstance(path, str) or not is_safe_repo_relative(path):
            errors.append(f"summary artifact hash entry unsafe/missing path: {key}")
            continue
        actual_sha, actual_bytes, error = _file_info(bundle, path)
        if error:
            errors.append(f"summary artifact hash target unreadable: {key}: {error}")
        elif actual_sha != entry.get("sha256") or actual_bytes != entry.get("bytes"):
            errors.append(f"summary artifact hash mismatch: {key}")
    index = bundle.doc("index") or {}
    docs = index.get("documents") or {}
    for key in ("verdict_md", "decision_log_md", "recommended_next_steps_md"):
        entry = docs.get(key)
        if not isinstance(entry, dict) or not entry.get("path"):
            errors.append(f"index document entry missing: {key}")
            continue
        actual_sha, _actual_bytes, error = _file_info(bundle, entry["path"])
        if error:
            errors.append(f"index document target unreadable: {key}: {error}")
        elif actual_sha != entry.get("sha256"):
            errors.append(f"index document hash mismatch: {key}")
    handoff = bundle.doc("handoff")
    if handoff is not None:
        summary_entry = handoff.get("summary") or {}
        summary_path = summary_entry.get("path")
        if summary_path:
            actual_sha, _actual_bytes, error = _file_info(bundle, summary_path)
            if error:
                errors.append(f"handoff summary target unreadable: {error}")
            elif actual_sha != summary_entry.get("sha256"):
                errors.append("handoff summary hash mismatch")
    counts = summary.get("check_counts")
    if not isinstance(counts, dict) or not all(isinstance(counts.get(k), int) for k in ("pass", "fail", "missing", "not_applicable")):
        errors.append("summary check_counts missing pass/fail/missing/not_applicable integer counts")
    return _result("19-hash-self-consistency", errors, hash_entries=len(artifact_hashes))


CHECKS: list[Callable[[ValidationBundle], CheckResult]] = [
    _check_01_schema_completeness,
    _check_02_controlled_vocabulary,
    _check_03_p1_p5_completeness,
    _check_04_positive_adversarial_accounting,
    _check_05_hash_pins,
    _check_06_failure_register_coverage,
    _check_07_open_gap_coverage,
    _check_08_no_pass_by_citation,
    _check_09_integration_debt,
    _check_10_contradiction_annotations,
    _check_11_w8_branch_inspection,
    _check_12_forbidden_claims,
    _check_13_decision_log,
    _check_14_next_steps,
    _check_15_b1_parity,
    _check_16_supersession,
    _check_17_run_scoping_dry_containment,
    _check_18_per_path_audit,
    _check_19_hash_self_consistency,
]


def run_checks(bundle: ValidationBundle) -> dict[str, Any]:
    results = [check(bundle) for check in CHECKS]
    counts = {"pass": 0, "fail": 0, "missing": 0, "not_applicable": 0}
    for result in results:
        counts[result.status] = counts.get(result.status, 0) + 1
    return {
        "schema_version": "v26-w9-validation-result-v1",
        "run_id": bundle.run_id,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "green": not counts.get("fail") and not counts.get("missing"),
        "check_counts": counts,
        "checks": [
            {
                "check_id": result.check_id,
                "status": result.status,
                "errors": result.errors,
                "details": result.details,
            }
            for result in results
        ],
    }
