#!/usr/bin/env python3
"""Reusable offline support for W9 Lane C handoff/index/decision/next-step models.

Stdlib only. This module defines builders and validators; it does not choose P1-P5
verdict categories, run the authoritative gate, or write run-scoped evidence.
"""

from __future__ import annotations

import copy
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

AUTHORIZATION_BOUNDARY = "spike_only_not_production"
PROPOSITIONS = ["P1", "P2", "P3", "P4", "P5"]
DEBT_IDS = ["D1", "D2", "D3", "D4", "D5"]
CONTROLLED_VERDICT_CATEGORIES = {
    "feasible_spike_only",
    "conditionally_feasible_spike_only",
    "not_feasible_observed_in_spike",
    "insufficient_evidence",
}
DECISION_KINDS = {"verdict_adjudication", "evidence_weight", "gap_disposition", "debt_finalization", "scope_boundary"}
DECISION_STATUSES = {"decided", "deferred_to_formal_version"}
NEXT_STEP_CLASSES = {"formal_version_prerequisite", "optional_follow_up"}
REQUIRED_NON_AUTHORIZATIONS = [
    "production_readiness",
    "C1_C4_P0_P1_approval",
    "w9_release",
    "dependency_installation",
]
DECISION_NON_AUTHORIZATION = (
    "This W9 decision record is evidentiary adjudication only and grants no implementation, "
    "production, owner-gate, C1/C4/P0/P1, release, dependency-installation, or upstream-rerun authority."
)
NEXT_STEP_NON_AUTHORIZATION = (
    "This is a bounded recommendation only. It grants no implementation, production, owner-gate, "
    "C1/C4/P0/P1, release, dependency-installation, or upstream-rerun authority and does not settle "
    "any deferred formal-version design question."
)
PLACEHOLDER_TOKENS = {"tbd", "todo", "placeholder", "pending_final_machine_verdict", "pending_lane_c_machine_debt_finalization"}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_hex(value: str | None) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def decision_schema() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-decisions-schema-v1",
        "artifact": "decisions.json",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "rules": [
            {"id": "W9-DECISION-SCHEMA-001", "rule": "top-level schema_version must be v26-w9-decisions-v1"},
            {"id": "W9-DECISION-SCHEMA-002", "rule": "top-level run_id must be the same run-scoped W9 identifier used by the package"},
            {"id": "W9-DECISION-SCHEMA-003", "rule": "top-level authorization_boundary must be spike_only_not_production"},
            {"id": "W9-DECISION-SCHEMA-004", "rule": "decision IDs must be stable sequential W9-DEC-001..W9-DEC-NNN with no gaps or duplicates"},
            {"id": "W9-DECISION-SCHEMA-005", "rule": "kind must be one of verdict_adjudication, evidence_weight, gap_disposition, debt_finalization, scope_boundary"},
            {"id": "W9-DECISION-SCHEMA-006", "rule": "question, decision, rationale, and non_authorization must be nonempty and contain no placeholder/pending scaffold tokens"},
            {"id": "W9-DECISION-SCHEMA-007", "rule": "source_refs must be nonempty exact artifact references with resolvable path, availability, and role; present artifacts require sha256/bytes while explicitly missing pinned artifacts may record null sha256/bytes as absence evidence"},
            {"id": "W9-DECISION-SCHEMA-008", "rule": "verdict_refs, gap_refs, and debt_refs must resolve to the corresponding machine artifacts or exact controlled identifiers"},
            {"id": "W9-DECISION-SCHEMA-009", "rule": "at least one verdict_adjudication decision must exist for each P1 through P5"},
            {"id": "W9-DECISION-SCHEMA-010", "rule": "each verdict_adjudication category must match the Lane D machine verdict category exactly"},
            {"id": "W9-DECISION-SCHEMA-011", "rule": "at least one debt_finalization decision must exist for each D1 through D5"},
            {"id": "W9-DECISION-SCHEMA-012", "rule": "debt_finalization entries must remain deferred_to_formal_version and must not represent formal questions as answered"},
            {"id": "W9-DECISION-SCHEMA-013", "rule": "deferred entries must state concretely what is deferred and why the pinned evidence does not answer it"},
            {"id": "W9-DECISION-SCHEMA-014", "rule": "final decisions must not contain Lane B scaffold statuses or finalization metadata"},
            {"id": "W9-DECISION-SCHEMA-015", "rule": "every decision must carry explicit recommendation-neutral non-authorization language denying implementation and production authority"},
        ],
    }


def next_step_schema() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-next-steps-schema-v1",
        "artifact": "next-steps.json",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "rules": [
            {"id": "W9-NEXT-SCHEMA-001", "rule": "top-level schema_version must be v26-w9-next-steps-v1"},
            {"id": "W9-NEXT-SCHEMA-002", "rule": "top-level run_id must be the same run-scoped W9 identifier used by the package"},
            {"id": "W9-NEXT-SCHEMA-003", "rule": "top-level authorization_boundary must be spike_only_not_production"},
            {"id": "W9-NEXT-SCHEMA-004", "rule": "recommendation IDs must be stable sequential W9-NEXT-001..W9-NEXT-NNN with no gaps or duplicates"},
            {"id": "W9-NEXT-SCHEMA-005", "rule": "classification must be exactly formal_version_prerequisite or optional_follow_up"},
            {"id": "W9-NEXT-SCHEMA-006", "rule": "action and rationale must be nonempty, bounded, source-backed, and contain no placeholder tokens"},
            {"id": "W9-NEXT-SCHEMA-007", "rule": "actions are recommendations only and must not be implementation instructions or authorization-bearing statements"},
            {"id": "W9-NEXT-SCHEMA-008", "rule": "source_refs must be nonempty exact artifact references with resolvable path, availability, and role; present artifacts require sha256/bytes while explicitly missing pinned artifacts may record null sha256/bytes as absence evidence"},
            {"id": "W9-NEXT-SCHEMA-009", "rule": "addresses.proposition_refs, addresses.gap_refs, and addresses.debt_refs must resolve exactly when present"},
            {"id": "W9-NEXT-SCHEMA-010", "rule": "depends_on entries must resolve to recommendation IDs in the same artifact and must not self-reference or form cycles"},
            {"id": "W9-NEXT-SCHEMA-011", "rule": "every recommendation must carry explicit recommendation-only/no-implementation-authority language"},
            {"id": "W9-NEXT-SCHEMA-012", "rule": "every verdict formal_version_conditions item must be covered by at least one formal_version_prerequisite exact proposition ref"},
            {"id": "W9-NEXT-SCHEMA-013", "rule": "every D1-D5 formal_version_decisions_required item must be covered by at least one formal_version_prerequisite exact debt ref"},
            {"id": "W9-NEXT-SCHEMA-014", "rule": "optional_follow_up recommendations are distinct and can never satisfy prerequisite coverage"},
        ],
    }


def index_schema() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-index-schema-v1",
        "artifact": "index.json",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "rules": [
            {"id": "W9-INDEX-SCHEMA-001", "rule": "schema_version must be v26-w9-index-v1"},
            {"id": "W9-INDEX-SCHEMA-002", "rule": "run_id and created_utc must be nonempty and authorization_boundary must be spike_only_not_production"},
            {"id": "W9-INDEX-SCHEMA-003", "rule": "source_pins entries must include path, sha256, bytes, and controlled evidence class"},
            {"id": "W9-INDEX-SCHEMA-004", "rule": "propositions must contain exactly P1 through P5 with verdict_ref, evidence_refs, and gap_refs arrays"},
            {"id": "W9-INDEX-SCHEMA-005", "rule": "decision_log_ref must reference decisions.json"},
            {"id": "W9-INDEX-SCHEMA-006", "rule": "recommended_next_steps_ref must reference next-steps.json"},
            {"id": "W9-INDEX-SCHEMA-007", "rule": "documents.verdict_md must include exact path and sha256"},
            {"id": "W9-INDEX-SCHEMA-008", "rule": "documents.decision_log_md must include exact path, sha256, and #w9-decision-log anchor"},
            {"id": "W9-INDEX-SCHEMA-009", "rule": "documents.recommended_next_steps_md must include exact path, sha256, and #recommended-next-steps anchor"},
            {"id": "W9-INDEX-SCHEMA-010", "rule": "non_authorizations must include production_readiness, C1_C4_P0_P1_approval, w9_release, and dependency_installation"},
            {"id": "W9-INDEX-SCHEMA-011", "rule": "review.status must be pending, pass, or fail and review.artifacts must be an array"},
        ],
    }


def handoff_schema() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-handoff-schema-v1",
        "artifact": "handoff/<run-id>.json",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "rules": [
            {"id": "W9-HANDOFF-SCHEMA-001", "rule": "schema_version must be v26-w9-handoff-v1"},
            {"id": "W9-HANDOFF-SCHEMA-002", "rule": "handoff may be written only after the authoritative gate is green"},
            {"id": "W9-HANDOFF-SCHEMA-003", "rule": "status must be gate_green_pending_independent_review"},
            {"id": "W9-HANDOFF-SCHEMA-004", "rule": "production_authorized must be false and w9_release_created must be false"},
            {"id": "W9-HANDOFF-SCHEMA-005", "rule": "summary path and sha256 must be present and exact"},
            {"id": "W9-HANDOFF-SCHEMA-006", "rule": "decisions.json and next-steps.json paths and hashes must be present and exact"},
            {"id": "W9-HANDOFF-SCHEMA-007", "rule": "verdict MD anchors #w9-decision-log and #recommended-next-steps must be present"},
            {"id": "W9-HANDOFF-SCHEMA-008", "rule": "protected-input before/after hash manifest entries must include path, bytes, before_sha256, after_sha256, and match status"},
            {"id": "W9-HANDOFF-SCHEMA-009", "rule": "all protected-input before/after hashes must match for a green handoff"},
            {"id": "W9-HANDOFF-SCHEMA-010", "rule": "non-authorizations must explicitly include that neither recommendations nor decision-log entries authorize implementation"},
            {"id": "W9-HANDOFF-SCHEMA-011", "rule": "consumer workflow must instruct use of machine verdict, decision log, gap registry, next steps, source pins, and debt delta as questions rather than answers"},
            {"id": "W9-HANDOFF-SCHEMA-012", "rule": "run_id must match the package run ID and must not be empty"},
        ],
    }


def verdict_materialization_input_schema() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-lane-d-verdict-input-schema-v1",
        "artifact": "Lane D machine verdict input to Lane C materializers",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "fixture_or_interface_only_not_a_verdict": True,
        "required_top_level": ["schema_version", "run_id", "authorization_boundary", "propositions"],
        "required_proposition_fields": [
            "category",
            "decision_statement",
            "rationale",
            "positive_evidence_refs",
            "adversarial_evidence_refs",
            "counterevidence_refs",
            "proves",
            "does_not_prove",
            "residual_risks",
            "formal_version_conditions",
            "confidence",
            "source_refs",
        ],
        "controlled_categories": sorted(CONTROLLED_VERDICT_CATEGORIES),
        "formal_version_condition_shape": {
            "id": "stable proposition-scoped identifier",
            "statement": "exact unresolved formal-version condition",
            "source_refs": "exact artifact references; inherited proposition source_refs may be used only when explicitly copied by Lane D",
            "debt_refs": "optional exact debt refs for dependency mapping",
            "gap_refs": "optional exact gap refs",
        },
        "rules": [
            {"id": "W9-VERDICT-INPUT-001", "rule": "Lane D supplies exactly one controlled category for each P1-P5; Lane C never chooses or infers it"},
            {"id": "W9-VERDICT-INPUT-002", "rule": "decision_statement and rationale must be final machine-verdict text, not Lane B scaffold text"},
            {"id": "W9-VERDICT-INPUT-003", "rule": "formal_version_conditions must be machine-enumerable with stable IDs and exact source references"},
            {"id": "W9-VERDICT-INPUT-004", "rule": "positive/adversarial/counterevidence references must already be resolved by Lane D; Lane C validates presence but does not adjudicate weight"},
            {"id": "W9-VERDICT-INPUT-005", "rule": "the input is an interface artifact only and does not itself authorize implementation or production readiness"},
        ],
    }


def _artifact_ref_valid(ref: Any, artifact_paths: set[str]) -> list[str]:
    errors: list[str] = []
    if not isinstance(ref, dict):
        errors.append("artifact source ref is not an object")
        return errors
    path = ref.get("path")
    if not isinstance(path, str) or not path:
        errors.append("artifact source ref missing path")
    elif artifact_paths and path not in artifact_paths:
        errors.append(f"artifact source ref unresolved: {path}")
    availability = ref.get("availability")
    if availability not in {"present", "missing"}:
        errors.append(f"artifact source ref missing availability: {path}")
    elif availability == "present":
        if not sha256_hex(ref.get("sha256")):
            errors.append(f"artifact source ref missing exact sha256: {path}")
        if not isinstance(ref.get("bytes"), int) or ref.get("bytes", -1) < 0:
            errors.append(f"artifact source ref missing byte count: {path}")
    else:
        if ref.get("sha256") is not None or ref.get("bytes") is not None:
            errors.append(f"explicitly missing artifact source ref must record null sha256/bytes: {path}")
    if not ref.get("role"):
        errors.append(f"artifact source ref missing role: {path}")
    return errors


def _normalize_gap_ref(ref: Any) -> str | None:
    if not isinstance(ref, str):
        return None
    if ref.startswith("open-gap-registry.json#/gaps/"):
        return ref.rsplit("/", 1)[-1]
    return ref


def _normalize_debt_ref(ref: Any) -> str | None:
    if not isinstance(ref, str):
        return None
    prefix = "integration-debt-delta.json#/debt_items/"
    if ref.startswith(prefix):
        rest = ref[len(prefix):]
        return rest.split("/", 1)[0]
    return ref


def _debt_decision_id(ref: Any) -> str | None:
    if not isinstance(ref, str):
        return None
    marker = "/formal_version_decisions_required/"
    if marker in ref:
        return ref.rsplit("/", 1)[-1]
    if re.fullmatch(r"D[1-5]-FVD-[0-9]{2}", ref):
        return ref
    return None


def _verdict_condition_parts(ref: Any) -> tuple[str, str] | None:
    if not isinstance(ref, str):
        return None
    match = re.fullmatch(r"verdict\.json#/(P[1-5])/formal_version_conditions/([A-Za-z0-9_.:-]+)", ref)
    if match:
        return match.group(1), match.group(2)
    return None


def _scan_placeholder(text: str) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in PLACEHOLDER_TOKENS)


def build_validation_context(
    lane_a_pin_paths: list[str],
    gap_ids: list[str],
    debt_delta: dict[str, Any],
    verdict_input: dict[str, Any] | None = None,
    additional_artifact_paths: list[str] | None = None,
) -> dict[str, Any]:
    debt_decision_ids = {
        decision["id"]
        for item in debt_delta.get("debt_items", [])
        for decision in item.get("formal_version_decisions_required", [])
    }
    verdict_conditions: dict[str, set[str]] = {p: set() for p in PROPOSITIONS}
    verdict_categories: dict[str, str] = {}
    if verdict_input:
        for prop, body in verdict_input.get("propositions", {}).items():
            if prop in PROPOSITIONS:
                verdict_categories[prop] = body.get("category")
                conditions = body.get("formal_version_conditions", {})
                if isinstance(conditions, dict):
                    verdict_conditions[prop] = set(conditions)
                elif isinstance(conditions, list):
                    verdict_conditions[prop] = {c.get("id") for c in conditions if isinstance(c, dict) and c.get("id")}
    return {
        "artifact_paths": set(lane_a_pin_paths) | set(additional_artifact_paths or []),
        "gap_ids": set(gap_ids),
        "debt_ids": set(DEBT_IDS),
        "debt_decision_ids": debt_decision_ids,
        "verdict_categories": verdict_categories,
        "verdict_conditions": verdict_conditions,
    }


def _dedupe_refs(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    seen = set()
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        key = (ref.get("path"), ref.get("sha256"), ref.get("role"))
        if key not in seen:
            seen.add(key)
            out.append(copy.deepcopy(ref))
    return out


def _proposition_from_subject(subject: str) -> str | None:
    match = re.search(r"\bP[1-5]\b", subject or "")
    return match.group(0) if match else None


def materialize_decisions(
    run_id: str,
    lane_b_support: dict[str, Any],
    debt_delta: dict[str, Any],
    verdict_input: dict[str, Any],
    created_utc: str | None = None,
    package_artifact_refs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Materialize final run-scoped decisions from Lane B scaffolds plus Lane D verdict input.

    Lane C does not choose verdict categories. The input must already contain final
    controlled categories supplied by Lane D.
    """
    input_errors = validate_verdict_input(verdict_input)
    if input_errors:
        raise ValueError("Lane D verdict input invalid: " + "; ".join(input_errors))
    support_records = lane_b_support.get("records", [])
    if len(support_records) != 40:
        raise ValueError(f"Lane B decision support must contain 40 stable records/scaffolds, got {len(support_records)}")
    debt_by_id = {item["debt_id"]: item for item in debt_delta.get("debt_items", [])}
    package_artifact_refs = package_artifact_refs or {}
    integration_debt_delta_ref = copy.deepcopy(package_artifact_refs.get("integration_debt_delta"))
    materialized: list[dict[str, Any]] = []
    for source_record in sorted(support_records, key=lambda r: r["id"]):
        rec = copy.deepcopy(source_record)
        rec.pop("finalization", None)
        rec["non_authorization"] = DECISION_NON_AUTHORIZATION
        kind = rec.get("kind")
        if kind == "verdict_adjudication":
            prop = _proposition_from_subject(rec.get("subject", ""))
            if prop not in PROPOSITIONS:
                raise ValueError(f"verdict adjudication subject lacks P1-P5: {rec.get('id')}")
            verdict = verdict_input["propositions"][prop]
            rec["decision"] = verdict["decision_statement"]
            rec["category"] = verdict["category"]
            rec["rationale"] = (
                rec["rationale"].rstrip(".")
                + ". Lane D machine verdict supplies the actual controlled category and final rationale: "
                + verdict["rationale"]
            )
            rec["status"] = "decided"
            rec["verdict_refs"] = [f"verdict.json#/{prop}"]
            rec["source_refs"] = _dedupe_refs(rec.get("source_refs", []) + copy.deepcopy(verdict.get("source_refs", [])))
        elif kind == "debt_finalization":
            raw_refs = rec.get("debt_refs", [])
            debt_id = _normalize_debt_ref(raw_refs[0]) if raw_refs else None
            if debt_id not in DEBT_IDS or debt_id not in debt_by_id:
                raise ValueError(f"debt finalization record has unresolved debt id: {rec.get('id')}")
            item = debt_by_id[debt_id]
            rec["decision"] = (
                f"W9 finalizes only the debt boundary for {debt_id}: the formal-version decision remains "
                "deferred_to_formal_version and is not answered in v26."
            )
            rec["rationale"] = (
                f"Lane C machine debt delta records W7/W8 implications and {len(item['formal_version_decisions_required'])} "
                f"formal-version decisions required for {debt_id}, while explicitly listing what remains not decided in v26. "
                "The deferral is therefore deliberate and source-backed, not an unstated omission."
            )
            rec["status"] = "deferred_to_formal_version"
            rec["debt_refs"] = [f"integration-debt-delta.json#/debt_items/{debt_id}"]
            item_refs = [r for r in item.get("evidence_refs", []) if r.get("role") in {"question_or_boundary_source", "w7_implication_evidence", "w8_implication_evidence"}]
            package_refs = [integration_debt_delta_ref] if integration_debt_delta_ref else []
            rec["source_refs"] = _dedupe_refs(rec.get("source_refs", []) + package_refs + item_refs[:8])
        elif kind == "gap_disposition":
            rec["gap_refs"] = [
                f"open-gap-registry.json#/gaps/{_normalize_gap_ref(ref)}" if _normalize_gap_ref(ref) else ref
                for ref in rec.get("gap_refs", [])
            ]
        materialized.append(rec)
    return {
        "schema_version": "v26-w9-decisions-v1",
        "run_id": run_id,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "created_utc": created_utc or utc_now(),
        "materialization_semantics": "Lane B stable records/scaffolds materialized after Lane D supplied actual verdict categories; Lane C did not choose categories",
        "decisions": materialized,
    }


def validate_verdict_input(verdict_input: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if verdict_input.get("schema_version") != "v26-w9-lane-d-verdict-input-v1":
        errors.append("Lane D verdict input schema_version mismatch")
    if verdict_input.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        errors.append("Lane D verdict input authorization boundary mismatch")
    propositions = verdict_input.get("propositions")
    if not isinstance(propositions, dict) or sorted(propositions) != PROPOSITIONS:
        errors.append("Lane D verdict input must contain exactly P1-P5 propositions")
        return errors
    required = [
        "category", "decision_statement", "rationale", "positive_evidence_refs", "adversarial_evidence_refs",
        "counterevidence_refs", "proves", "does_not_prove", "residual_risks", "formal_version_conditions", "confidence", "source_refs",
    ]
    for prop in PROPOSITIONS:
        body = propositions[prop]
        for field in required:
            if field not in body or body[field] in (None, "", []):
                errors.append(f"{prop}: required verdict input field missing/empty: {field}")
        if body.get("category") not in CONTROLLED_VERDICT_CATEGORIES:
            errors.append(f"{prop}: category is not controlled or was not supplied by Lane D")
        if not isinstance(body.get("source_refs"), list) or not body.get("source_refs"):
            errors.append(f"{prop}: exact source_refs are required")
        conditions = body.get("formal_version_conditions")
        if not isinstance(conditions, (dict, list)):
            errors.append(f"{prop}: formal_version_conditions must be object keyed by ID or list of objects")
    return errors


def validate_decisions(doc: dict[str, Any], context: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if doc.get("schema_version") != "v26-w9-decisions-v1":
        errors.append("decisions schema_version mismatch")
    if not doc.get("run_id"):
        errors.append("decisions run_id missing")
    if doc.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        errors.append("decisions authorization boundary mismatch")
    decisions = doc.get("decisions")
    if not isinstance(decisions, list) or not decisions:
        return errors + ["decisions list missing/empty"]
    expected_ids = [f"W9-DEC-{i:03d}" for i in range(1, len(decisions) + 1)]
    actual_ids = [d.get("id") for d in decisions]
    if actual_ids != expected_ids:
        errors.append("decision IDs are not stable contiguous sequential W9-DEC IDs")
    verdict_subjects: set[str] = set()
    debt_subjects: set[str] = set()
    for rec in decisions:
        rid = rec.get("id", "<missing>")
        if rec.get("kind") not in DECISION_KINDS:
            errors.append(f"{rid}: unsupported decision kind")
        if rec.get("status") not in DECISION_STATUSES:
            errors.append(f"{rid}: unsupported or scaffold decision status")
        for field in ("subject", "question", "decision", "rationale", "non_authorization"):
            value = rec.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{rid}: required text field missing/empty: {field}")
            elif _scan_placeholder(value):
                errors.append(f"{rid}: placeholder/scaffold token in {field}")
        if rec.get("non_authorization") != DECISION_NON_AUTHORIZATION:
            errors.append(f"{rid}: missing exact non-authorization")
        source_refs = rec.get("source_refs")
        if not isinstance(source_refs, list) or not source_refs:
            errors.append(f"{rid}: source_refs missing/empty")
        else:
            for ref in source_refs:
                for error in _artifact_ref_valid(ref, context["artifact_paths"]):
                    errors.append(f"{rid}: {error}")
        for ref in rec.get("gap_refs", []) or []:
            gid = _normalize_gap_ref(ref)
            if gid not in context["gap_ids"]:
                errors.append(f"{rid}: unresolved gap ref {ref}")
        for ref in rec.get("debt_refs", []) or []:
            did = _normalize_debt_ref(ref)
            decision_id = _debt_decision_id(ref)
            if decision_id is not None:
                if decision_id not in context["debt_decision_ids"]:
                    errors.append(f"{rid}: unresolved debt decision ref {ref}")
            elif did not in context["debt_ids"]:
                errors.append(f"{rid}: unresolved debt ref {ref}")
        for ref in rec.get("verdict_refs", []) or []:
            if not isinstance(ref, str) or not ref.startswith("verdict.json#/P"):
                errors.append(f"{rid}: unresolved verdict ref {ref}")
        if rec.get("kind") == "verdict_adjudication":
            prop = _proposition_from_subject(rec.get("subject", ""))
            if prop in PROPOSITIONS:
                verdict_subjects.add(prop)
                expected_category = context.get("verdict_categories", {}).get(prop)
                if expected_category and rec.get("category") != expected_category:
                    errors.append(f"{rid}: verdict category mismatch for {prop}")
                if rec.get("category") not in CONTROLLED_VERDICT_CATEGORIES:
                    errors.append(f"{rid}: verdict category missing/unsupported for {prop}")
            else:
                errors.append(f"{rid}: verdict adjudication subject does not name P1-P5")
        if rec.get("kind") == "debt_finalization":
            debt_refs = rec.get("debt_refs", [])
            did = _normalize_debt_ref(debt_refs[0]) if debt_refs else None
            if did in DEBT_IDS:
                debt_subjects.add(did)
            if rec.get("status") != "deferred_to_formal_version":
                errors.append(f"{rid}: debt question represented as answered rather than deferred")
            combined = (rec.get("decision", "") + " " + rec.get("rationale", "")).lower()
            if "not answered" not in combined and "remains deferred" not in combined:
                errors.append(f"{rid}: deferral semantics do not honestly state what remains unanswered")
    missing_props = sorted(set(PROPOSITIONS) - verdict_subjects)
    if missing_props:
        errors.append("missing verdict_adjudication coverage for " + ",".join(missing_props))
    missing_debt = sorted(set(DEBT_IDS) - debt_subjects)
    if missing_debt:
        errors.append("missing debt_finalization coverage for " + ",".join(missing_debt))
    return errors


def debt_prerequisite_action(debt_id: str, decision: dict[str, Any]) -> str:
    return (
        "Recommended bounded formal-version prerequisite: ensure an explicit formal-version design decision is recorded "
        f"for {debt_id} / {decision['id']} — {decision['decision_question']} — using the pinned W7/W8 implications as input evidence."
    )


def verdict_condition_action(prop: str, condition_id: str, statement: str) -> str:
    return (
        f"Recommended bounded formal-version prerequisite: ensure {prop} formal-version condition {condition_id} "
        f"is resolved or explicitly dispositioned before reliance on the bounded spike adjudication: {statement}"
    )


def _condition_items(body: dict[str, Any]) -> list[dict[str, Any]]:
    conditions = body.get("formal_version_conditions", {})
    if isinstance(conditions, dict):
        return [dict({"id": key}, **value) if isinstance(value, dict) else {"id": key, "statement": value} for key, value in conditions.items()]
    return conditions if isinstance(conditions, list) else []


def materialize_next_steps(
    run_id: str,
    debt_delta: dict[str, Any],
    verdict_input: dict[str, Any],
    optional_catalog: list[dict[str, Any]] | None = None,
    created_utc: str | None = None,
    package_artifact_refs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    input_errors = validate_verdict_input(verdict_input)
    if input_errors:
        raise ValueError("Lane D verdict input invalid: " + "; ".join(input_errors))
    recommendations: list[dict[str, Any]] = []
    package_artifact_refs = package_artifact_refs or {}
    integration_debt_delta_ref = copy.deepcopy(package_artifact_refs.get("integration_debt_delta"))

    def next_id() -> str:
        return f"W9-NEXT-{len(recommendations) + 1:03d}"

    debt_prereq_by_decision: dict[str, str] = {}
    for item in debt_delta.get("debt_items", []):
        debt_id = item["debt_id"]
        for decision in item.get("formal_version_decisions_required", []):
            rid = next_id()
            debt_prereq_by_decision[decision["id"]] = rid
            recommendations.append({
                "id": rid,
                "classification": "formal_version_prerequisite",
                "action": debt_prerequisite_action(debt_id, decision),
                "rationale": (
                    f"{debt_id} remains a source-backed formal-version question. W7/W8 evidence informs the boundary, "
                    "but Lane C explicitly records the question as not answered in v26; a future project must decide it before relying on a design."
                ),
                "source_refs": _dedupe_refs(([integration_debt_delta_ref] if integration_debt_delta_ref else []) + copy.deepcopy(item.get("evidence_refs", [])[:10])),
                "addresses": {
                    "proposition_refs": [],
                    "gap_refs": [],
                    "debt_refs": [f"integration-debt-delta.json#/debt_items/{debt_id}/formal_version_decisions_required/{decision['id']}"],
                },
                "depends_on": [],
                "non_authorization": NEXT_STEP_NON_AUTHORIZATION,
            })

    for prop in PROPOSITIONS:
        body = verdict_input["propositions"][prop]
        for condition in _condition_items(body):
            cid = condition.get("id")
            statement = condition.get("statement")
            if not cid or not statement:
                raise ValueError(f"{prop}: verdict condition lacks id/statement")
            depends = []
            for ref in condition.get("debt_refs", []) or []:
                decision_id = _debt_decision_id(ref)
                if decision_id in debt_prereq_by_decision:
                    depends.append(debt_prereq_by_decision[decision_id])
            refs = copy.deepcopy(condition.get("source_refs") or body.get("source_refs") or [])
            recommendations.append({
                "id": next_id(),
                "classification": "formal_version_prerequisite",
                "action": verdict_condition_action(prop, cid, statement),
                "rationale": (
                    f"Lane D's machine verdict leaves this {prop} condition unresolved. It is therefore a prerequisite boundary "
                    "for formal-version consumption, not an optional enhancement."
                ),
                "source_refs": refs,
                "addresses": {
                    "proposition_refs": [f"verdict.json#/{prop}/formal_version_conditions/{cid}"],
                    "gap_refs": copy.deepcopy(condition.get("gap_refs", []) or []),
                    "debt_refs": copy.deepcopy(condition.get("debt_refs", []) or []),
                },
                "depends_on": sorted(set(depends)),
                "non_authorization": NEXT_STEP_NON_AUTHORIZATION,
            })

    for optional in optional_catalog or []:
        rec = copy.deepcopy(optional)
        rec["id"] = next_id()
        rec["classification"] = "optional_follow_up"
        rec["depends_on"] = []
        rec["non_authorization"] = NEXT_STEP_NON_AUTHORIZATION
        recommendations.append(rec)

    return {
        "schema_version": "v26-w9-next-steps-v1",
        "run_id": run_id,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "created_utc": created_utc or utc_now(),
        "coverage_semantics": "formal_version_prerequisite entries exactly address verdict conditions and debt formal decisions; optional_follow_up entries never satisfy prerequisite coverage",
        "recommendations": recommendations,
    }


def _validate_depends_on(recommendations: list[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    ids = {r.get("id") for r in recommendations}
    graph: dict[str, list[str]] = {}
    for rec in recommendations:
        rid = rec.get("id", "<missing>")
        deps = rec.get("depends_on", [])
        if not isinstance(deps, list):
            errors.append(f"{rid}: depends_on is not a list")
            deps = []
        if rid in deps:
            errors.append(f"{rid}: depends_on self-reference")
        for dep in deps:
            if dep not in ids:
                errors.append(f"{rid}: unresolved depends_on reference {dep}")
        graph[rid] = deps
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visited or node not in graph:
            return
        if node in visiting:
            errors.append(f"depends_on cycle involving {node}")
            return
        visiting.add(node)
        for dep in graph[node]:
            visit(dep)
        visiting.remove(node)
        visited.add(node)

    for rid in graph:
        visit(rid)
    return errors


def prerequisite_coverage(verdict_input: dict[str, Any], debt_delta: dict[str, Any], next_doc: dict[str, Any]) -> dict[str, Any]:
    prerequisite_refs: set[str] = set()
    optional_refs: set[str] = set()
    for rec in next_doc.get("recommendations", []) or []:
        addresses = rec.get("addresses", {}) or {}
        refs = []
        refs.extend(addresses.get("proposition_refs", []) or [])
        refs.extend(addresses.get("debt_refs", []) or [])
        if rec.get("classification") == "formal_version_prerequisite":
            prerequisite_refs.update(refs)
        elif rec.get("classification") == "optional_follow_up":
            optional_refs.update(refs)
    required: list[tuple[str, str]] = []
    for item in debt_delta.get("debt_items", []):
        debt_id = item["debt_id"]
        for decision in item.get("formal_version_decisions_required", []):
            ref = f"integration-debt-delta.json#/debt_items/{debt_id}/formal_version_decisions_required/{decision['id']}"
            required.append(("debt_formal_version_decision", ref))
    for prop, body in verdict_input.get("propositions", {}).items():
        for condition in _condition_items(body):
            cid = condition.get("id")
            if cid:
                required.append(("verdict_formal_version_condition", f"verdict.json#/{prop}/formal_version_conditions/{cid}"))
    uncovered = []
    optional_only = []
    for kind, ref in required:
        if ref not in prerequisite_refs:
            if ref in optional_refs:
                optional_only.append({"kind": kind, "ref": ref})
            else:
                uncovered.append({"kind": kind, "ref": ref})
    return {
        "required_count": len(required),
        "covered_count": len(required) - len(uncovered) - len(optional_only),
        "uncovered": uncovered,
        "optional_only_violations": optional_only,
    }


def validate_next_steps(doc: dict[str, Any], context: dict[str, Any], verdict_input: dict[str, Any], debt_delta: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if doc.get("schema_version") != "v26-w9-next-steps-v1":
        errors.append("next-steps schema_version mismatch")
    if not doc.get("run_id"):
        errors.append("next-steps run_id missing")
    if doc.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        errors.append("next-steps authorization boundary mismatch")
    recommendations = doc.get("recommendations")
    if not isinstance(recommendations, list) or not recommendations:
        return errors + ["recommendations list missing/empty"]
    expected_ids = [f"W9-NEXT-{i:03d}" for i in range(1, len(recommendations) + 1)]
    if [r.get("id") for r in recommendations] != expected_ids:
        errors.append("recommendation IDs are not stable contiguous sequential W9-NEXT IDs")
    forbidden_action_phrases = [
        "implement now", "deploy", "enable production", "production readiness is granted", "you are authorized",
        "migrate production", "install dependencies", "run the authoritative gate",
    ]
    for rec in recommendations:
        rid = rec.get("id", "<missing>")
        if rec.get("classification") not in NEXT_STEP_CLASSES:
            errors.append(f"{rid}: unsupported recommendation classification")
        for field in ("action", "rationale", "non_authorization"):
            value = rec.get(field)
            if not isinstance(value, str) or not value.strip():
                errors.append(f"{rid}: required text field missing/empty: {field}")
            elif _scan_placeholder(value):
                errors.append(f"{rid}: placeholder token in {field}")
        action_lower = rec.get("action", "").lower()
        if any(phrase in action_lower for phrase in forbidden_action_phrases):
            errors.append(f"{rid}: action is implementation/authorization bearing")
        if rec.get("non_authorization") != NEXT_STEP_NON_AUTHORIZATION:
            errors.append(f"{rid}: missing exact recommendation-only non-authorization")
        source_refs = rec.get("source_refs")
        if not isinstance(source_refs, list) or not source_refs:
            errors.append(f"{rid}: source_refs missing/empty")
        else:
            for ref in source_refs:
                for error in _artifact_ref_valid(ref, context["artifact_paths"]):
                    errors.append(f"{rid}: {error}")
        addresses = rec.get("addresses")
        if not isinstance(addresses, dict):
            errors.append(f"{rid}: addresses missing/not object")
            addresses = {}
        for key in ("proposition_refs", "gap_refs", "debt_refs"):
            if not isinstance(addresses.get(key, []), list):
                errors.append(f"{rid}: addresses.{key} is not a list")
        for ref in addresses.get("gap_refs", []) or []:
            gid = _normalize_gap_ref(ref)
            if gid not in context["gap_ids"]:
                errors.append(f"{rid}: unresolved gap ref {ref}")
        for ref in addresses.get("debt_refs", []) or []:
            did = _normalize_debt_ref(ref)
            decision_id = _debt_decision_id(ref)
            if decision_id is not None:
                if decision_id not in context["debt_decision_ids"]:
                    errors.append(f"{rid}: unresolved debt decision ref {ref}")
            elif did not in context["debt_ids"]:
                errors.append(f"{rid}: unresolved debt ref {ref}")
        for ref in addresses.get("proposition_refs", []) or []:
            if isinstance(ref, str) and ref in PROPOSITIONS:
                continue
            parts = _verdict_condition_parts(ref)
            if not parts:
                errors.append(f"{rid}: unresolved proposition/verdict ref {ref}")
            else:
                prop, cid = parts
                if cid not in context.get("verdict_conditions", {}).get(prop, set()):
                    errors.append(f"{rid}: unresolved verdict condition ref {ref}")
    errors.extend(_validate_depends_on(recommendations))
    coverage = prerequisite_coverage(verdict_input, debt_delta, doc)
    for item in coverage["uncovered"]:
        errors.append(f"uncovered prerequisite: {item['kind']} {item['ref']}")
    for item in coverage["optional_only_violations"]:
        errors.append(f"optional follow-up incorrectly satisfying prerequisite: {item['kind']} {item['ref']}")
    return errors


def build_index(
    run_id: str,
    created_utc: str,
    source_pins: list[dict[str, Any]],
    propositions: dict[str, Any],
    documents: dict[str, Any],
    review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-index-v1",
        "run_id": run_id,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "created_utc": created_utc,
        "source_pins": source_pins,
        "propositions": propositions,
        "decision_log_ref": "decisions.json",
        "recommended_next_steps_ref": "next-steps.json",
        "documents": documents,
        "non_authorizations": list(REQUIRED_NON_AUTHORIZATIONS),
        "review": review or {"status": "pending", "artifacts": []},
    }


def validate_index(index: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if index.get("schema_version") != "v26-w9-index-v1":
        errors.append("index schema_version mismatch")
    for field in ("run_id", "created_utc"):
        if not index.get(field):
            errors.append(f"index {field} missing")
    if index.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        errors.append("index authorization boundary mismatch")
    pins = index.get("source_pins")
    if not isinstance(pins, list) or not pins:
        errors.append("index source_pins missing/empty")
    else:
        for pin in pins:
            if not pin.get("path") or not sha256_hex(pin.get("sha256")) or not isinstance(pin.get("bytes"), int) or not pin.get("class"):
                errors.append(f"index source pin incomplete: {pin.get('path')}")
    props = index.get("propositions")
    if not isinstance(props, dict) or sorted(props) != PROPOSITIONS:
        errors.append("index propositions must contain exactly P1-P5")
    else:
        for prop in PROPOSITIONS:
            body = props[prop]
            if not body.get("verdict_ref") or not isinstance(body.get("evidence_refs"), list) or not isinstance(body.get("gap_refs"), list):
                errors.append(f"index proposition incomplete: {prop}")
    if index.get("decision_log_ref") != "decisions.json":
        errors.append("index decision_log_ref must be decisions.json")
    if index.get("recommended_next_steps_ref") != "next-steps.json":
        errors.append("index recommended_next_steps_ref must be next-steps.json")
    docs = index.get("documents")
    if not isinstance(docs, dict):
        errors.append("index documents missing")
        docs = {}
    if not docs.get("verdict_md", {}).get("path") or not sha256_hex(docs.get("verdict_md", {}).get("sha256")):
        errors.append("index verdict_md path/sha256 missing")
    for key, anchor in [("decision_log_md", "#w9-decision-log"), ("recommended_next_steps_md", "#recommended-next-steps")]:
        doc = docs.get(key, {})
        if not doc.get("path") or not sha256_hex(doc.get("sha256")) or doc.get("anchor") != anchor:
            errors.append(f"index {key} path/sha256/anchor missing or incorrect")
    missing_nonauth = sorted(set(REQUIRED_NON_AUTHORIZATIONS) - set(index.get("non_authorizations", [])))
    if missing_nonauth:
        errors.append("index missing non-authorizations: " + ",".join(missing_nonauth))
    review = index.get("review")
    if not isinstance(review, dict) or review.get("status") not in {"pending", "pass", "fail"} or not isinstance(review.get("artifacts"), list):
        errors.append("index review status/artifacts invalid")
    return errors


def build_handoff(
    run_id: str,
    gate_green: bool,
    summary: dict[str, str],
    decisions: dict[str, str],
    next_steps: dict[str, str],
    verdict_md: dict[str, str],
    protected_input_entries: list[dict[str, Any]],
) -> dict[str, Any]:
    if not gate_green:
        raise PermissionError("W9 handoff may be written only after authoritative gate green")
    return {
        "schema_version": "v26-w9-handoff-v1",
        "run_id": run_id,
        "status": "gate_green_pending_independent_review",
        "production_authorized": False,
        "w9_release_created": False,
        "summary": summary,
        "decision_log": {
            "path": decisions["path"],
            "sha256": decisions["sha256"],
            "verdict_md_anchor": "#w9-decision-log",
        },
        "recommended_next_steps": {
            "path": next_steps["path"],
            "sha256": next_steps["sha256"],
            "verdict_md_anchor": "#recommended-next-steps",
        },
        "verdict_md": verdict_md,
        "protected_input_hash_manifest": {
            "schema_version": "v26-w9-protected-input-before-after-manifest-v1",
            "manifest_semantics": "before hashes are pre-implementation protected-input pins; after hashes are recomputed at authoritative gate time; mismatch is red",
            "entries": protected_input_entries,
        },
        "non_authorizations": list(REQUIRED_NON_AUTHORIZATIONS) + [
            "recommendations_do_not_authorize_implementation",
            "decision_log_entries_do_not_authorize_implementation",
            "debt_delta_is_questions_not_design_answers",
        ],
        "consumer_workflow": [
            "start with verdict.json and the human verdict MD",
            "read decisions.json and the rendered W9 Decision Log before reusing any claim",
            "inspect open-gap-registry.json before treating evidence as sufficient",
            "treat every verdict formal_version_conditions item as unresolved work and use next-steps.json classifications",
            "use source-pins.json exact hashes instead of summaries",
            "use integration-debt-delta.json as design-question input, never as design answers",
            "do not import spike code as production code without fresh design, review, and gates",
        ],
    }


def validate_handoff(handoff: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if handoff.get("schema_version") != "v26-w9-handoff-v1":
        errors.append("handoff schema_version mismatch")
    if not handoff.get("run_id"):
        errors.append("handoff run_id missing")
    if handoff.get("status") != "gate_green_pending_independent_review":
        errors.append("handoff status mismatch")
    if handoff.get("production_authorized") is not False:
        errors.append("handoff production_authorized is not false")
    if handoff.get("w9_release_created") is not False:
        errors.append("handoff w9_release_created is not false")
    for key in ("summary",):
        body = handoff.get(key, {})
        if not body.get("path") or not sha256_hex(body.get("sha256")):
            errors.append(f"handoff {key} path/sha256 missing")
    for key in ("decision_log", "recommended_next_steps"):
        body = handoff.get(key, {})
        if not body.get("path") or not sha256_hex(body.get("sha256")) or not body.get("verdict_md_anchor"):
            errors.append(f"handoff {key} path/sha256/anchor missing")
    if handoff.get("decision_log", {}).get("verdict_md_anchor") != "#w9-decision-log":
        errors.append("handoff decision-log verdict anchor mismatch")
    if handoff.get("recommended_next_steps", {}).get("verdict_md_anchor") != "#recommended-next-steps":
        errors.append("handoff next-steps verdict anchor mismatch")
    manifest = handoff.get("protected_input_hash_manifest", {})
    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        errors.append("handoff protected-input entries missing/empty")
    else:
        for entry in entries:
            if not entry.get("path") or not sha256_hex(entry.get("before_sha256")) or not sha256_hex(entry.get("after_sha256")) or not isinstance(entry.get("bytes"), int):
                errors.append(f"protected-input manifest entry incomplete: {entry.get('path')}")
            elif entry.get("before_sha256") != entry.get("after_sha256") or entry.get("status") != "match":
                errors.append(f"protected-input before/after mismatch: {entry.get('path')}")
    nonauth = set(handoff.get("non_authorizations", []))
    for required in REQUIRED_NON_AUTHORIZATIONS + ["recommendations_do_not_authorize_implementation", "decision_log_entries_do_not_authorize_implementation"]:
        if required not in nonauth:
            errors.append(f"handoff missing non-authorization {required}")
    workflow = handoff.get("consumer_workflow")
    if not isinstance(workflow, list) or len(workflow) < 7:
        errors.append("handoff consumer workflow incomplete")
    return errors


def decision_materialization_model() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-decision-materialization-model-v1",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "lane_b_input": "v26/w9/mapping/generated/decision-record-support.json",
        "lane_b_record_count": 40,
        "stable_id_policy": "Lane B W9-DEC-001..W9-DEC-040 order is preserved exactly; materialization fills scaffolds in place and never reorders stable records",
        "lane_d_required_input_schema": "v26/w9/handoff/schema/lane-d-verdict-input.schema.json",
        "materialization_rules": [
            "W9-DEC-001..005 verdict_adjudication scaffolds become decided only after Lane D supplies actual controlled categories and final decision statements; Lane C never chooses categories",
            "W9-DEC-006..012 evidence_weight records are copied as decided source-backed evidence-weight decisions after scaffold metadata removal",
            "W9-DEC-013 scope_boundary is copied as a decided no-production-conversion boundary decision",
            "W9-DEC-014..035 gap_disposition records are copied as decided dispositions and gap refs are normalized to exact open-gap-registry pointers",
            "W9-DEC-036..040 debt_finalization scaffolds become deferred_to_formal_version decisions after Lane C debt delta validation; they explicitly do not answer D1-D5",
            "Lane D/E must pass package_artifact_refs.integration_debt_delta as the exact final run-scoped debt-delta artifact reference so debt decisions and prerequisite recommendations are source-backed by the package artifact itself",
            "all entries must retain/source exact artifact references and receive final non-authorization language",
        ],
        "required_package_artifact_refs": {
            "integration_debt_delta": "exact artifact reference object for the run-scoped integration-debt-delta.json copy or generated canonical input, including path/sha256/bytes/availability/role"
        },
        "honest_deferral_semantics": "deferred_to_formal_version means W9 deliberately records what is deferred and why; it is invalid if the entry reads as an answered production design question",
        "non_authorization": DECISION_NON_AUTHORIZATION,
    }


def next_steps_source_model() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-next-steps-source-model-v1",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "classification_semantics": {
            "formal_version_prerequisite": "required to consume W9 verdicts/debt boundaries responsibly in a future formal-version project; generated for every verdict condition and every D1-D5 required decision",
            "optional_follow_up": "discretionary additional evidence/probe/design work; useful but never sufficient to satisfy formal_version_prerequisite coverage",
        },
        "prerequisite_generation": [
            "for every debt_items[].formal_version_decisions_required[] item, emit one formal_version_prerequisite with exact integration-debt-delta.json pointer",
            "for every verdict propositions[Pn].formal_version_conditions item, emit one formal_version_prerequisite with exact verdict.json pointer",
            "if a verdict condition names a debt decision ref, depends_on links the verdict prerequisite to the corresponding debt prerequisite",
        ],
        "optional_follow_up_seed_ids": [
            "optional-independent-toolchain-probe",
            "optional-commit-branch-probe",
            "optional-in-backend-executor-crash-probe",
            "optional-production-compensation-design-probe",
            "optional-multi-connection-crash-matrix-probe",
        ],
        "boundedness_rule": "actions may recommend future design, probes, toolchain diversity, architecture, or migration planning only as bounded non-authorizing follow-up; they may not instruct implementation",
        "non_authorization": NEXT_STEP_NON_AUTHORIZATION,
    }


def index_handoff_model() -> dict[str, Any]:
    return {
        "schema_version": "v26-w9-index-handoff-model-v1",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "index_contract": {
            "decision_log_ref": "decisions.json",
            "recommended_next_steps_ref": "next-steps.json",
            "required_document_anchors": {
                "decision_log_md": "#w9-decision-log",
                "recommended_next_steps_md": "#recommended-next-steps",
            },
            "hash_rule": "verdict MD and generated JSON hashes must be exact final-run hashes; Lane C templates do not invent them",
        },
        "handoff_contract": {
            "write_precondition": "authoritative gate green only",
            "status": "gate_green_pending_independent_review",
            "production_authorized": False,
            "w9_release_created": False,
            "protected_input_before_after_manifest_shape": {
                "entries": [
                    {"path": "repo-relative protected input path", "bytes": 0, "before_sha256": "64 lowercase hex", "after_sha256": "64 lowercase hex", "status": "match|mismatch"}
                ],
                "green_rule": "all entries must be status=match",
            },
        },
        "consumer_workflow": build_handoff(
            "w9-model-shape-only",
            True,
            {"path": "summary.json", "sha256": "0" * 64},
            {"path": "decisions.json", "sha256": "0" * 64},
            {"path": "next-steps.json", "sha256": "0" * 64},
            {"path": "v26/designs/feasibility-verdict-2026-12-08.md", "sha256": "0" * 64},
            [{"path": "shape-only", "bytes": 0, "before_sha256": "0" * 64, "after_sha256": "0" * 64, "status": "match"}],
        )["consumer_workflow"],
        "non_authorizations": REQUIRED_NON_AUTHORIZATIONS + ["recommendations_do_not_authorize_implementation", "decision_log_entries_do_not_authorize_implementation"],
    }
