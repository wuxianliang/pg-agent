#!/usr/bin/env python3
"""Narrow offline validation for W9 Lane C debt and handoff models.

Stdlib-only script; no pytest, network, database, upstream gate execution, or
upstream evidence tree rescanning. Exit 0 means canonical artifacts, positive
round-trip materialization, prerequisite coverage, and negative fixtures pass.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "debt"))

from debtlib import (  # noqa: E402
    ADDENDUM_HEADING,
    append_addendum_once,
    build_addendum_text,
    find_repo_root,
    load_json,
    load_lane_a,
    sha256_bytes,
    validate_debt_delta,
)
from handofflib import (  # noqa: E402
    build_handoff,
    build_index,
    build_validation_context,
    decision_schema,
    handoff_schema,
    index_schema,
    materialize_decisions,
    materialize_next_steps,
    next_step_schema,
    prerequisite_coverage,
    validate_decisions,
    validate_handoff,
    validate_index,
    validate_next_steps,
    validate_verdict_input,
)

ZERO_SHA = "0" * 64


def pin_ref(pin_by_path: dict[str, dict[str, Any]], path: str, role: str) -> dict[str, Any]:
    pin = pin_by_path[path]
    return {
        "ref_type": "artifact",
        "path": path,
        "sha256": pin["sha256"],
        "bytes": pin["bytes"],
        "availability": pin["availability"],
        "protected_input": pin["protected_input"],
        "lane_a_evidence_class_hint": pin["evidence_class_hint"],
        "evidence_class": pin["evidence_class_hint"],
        "role": role,
    }


def file_artifact_ref(repo: Path, rel: str, role: str) -> dict[str, Any]:
    data = (repo / rel).read_bytes()
    return {
        "ref_type": "artifact",
        "path": rel,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "availability": "present",
        "protected_input": False,
        "lane_a_evidence_class_hint": None,
        "evidence_class": "F_context",
        "role": role,
    }


def synthetic_lane_d_input(pin_by_path: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Synthetic interface fixture only: categories are not W9 adjudications."""
    plan = "docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md"
    w7 = "v26/w7/README.md"
    w8 = "v26/w8/README.md"
    w4ledger = "docs/reviews/v26-w4-deviation-ledger-2026-12-05.md"
    w6ledger = "docs/reviews/v26-w6-deviation-ledger-2026-12-06.md"
    base_refs = {
        "P1": [pin_ref(pin_by_path, w7, "synthetic_verdict_input_source")],
        "P2": [pin_ref(pin_by_path, w7, "synthetic_verdict_input_source")],
        "P3": [pin_ref(pin_by_path, w4ledger, "synthetic_verdict_input_source")],
        "P4": [pin_ref(pin_by_path, w6ledger, "synthetic_verdict_input_source")],
        "P5": [pin_ref(pin_by_path, w8, "synthetic_verdict_input_source")],
    }
    extra_conditions = {
        "P1": {
            "FVC-P1-HOST-IMPORTS": {
                "statement": "host-import/callback/capability semantics remain unresolved outside zero-import host-mediated spike evidence",
                "source_refs": [pin_ref(pin_by_path, w7, "synthetic_condition_source")],
                "debt_refs": ["integration-debt-delta.json#/debt_items/D3/formal_version_decisions_required/D3-FVD-01"],
                "gap_refs": ["open-gap-registry.json#/gaps/W9-MISS-05"],
            }
        },
        "P3": {
            "FVC-P3-LITERAL-OVERLAP": {
                "statement": "literal successful-holder by seal-scanner overlap remains unproven and requires explicit formal-version disposition",
                "source_refs": [pin_ref(pin_by_path, w4ledger, "synthetic_condition_source")],
                "debt_refs": ["integration-debt-delta.json#/debt_items/D1/formal_version_decisions_required/D1-FVD-03"],
                "gap_refs": [],
            }
        },
    }
    props = {}
    for prop in ["P1", "P2", "P3", "P4", "P5"]:
        props[prop] = {
            "category": "insufficient_evidence",
            "decision_statement": f"SYNTHETIC FIXTURE ONLY: {prop} is assigned insufficient_evidence solely to exercise Lane C materialization interfaces.",
            "rationale": f"Synthetic fixture rationale for {prop}; this is not a W9 verdict.",
            "positive_evidence_refs": [f"evidence-map.json#/propositions/{prop}/positive_evidence"],
            "adversarial_evidence_refs": [f"evidence-map.json#/propositions/{prop}/adversarial_evidence"],
            "counterevidence_refs": [f"evidence-map.json#/propositions/{prop}/counterevidence"],
            "proves": ["synthetic fixture boundary only"],
            "does_not_prove": ["actual W9 verdict category"],
            "residual_risks": ["synthetic input is not evidence adjudication"],
            "formal_version_conditions": extra_conditions.get(prop, {}),
            "confidence": "fixture_only",
            "source_refs": base_refs[prop] + [pin_ref(pin_by_path, plan, "governing_plan_source")],
        }
    return {
        "schema_version": "v26-w9-lane-d-verdict-input-v1",
        "run_id": "w9-lane-c-fixture",
        "authorization_boundary": "spike_only_not_production",
        "fixture_only_not_a_w9_verdict": True,
        "propositions": props,
    }


def apply_negative_fixture(fixture: dict[str, Any], next_doc: dict[str, Any], debt_delta: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    mutated_next = copy.deepcopy(next_doc)
    mutated_debt = copy.deepcopy(debt_delta)
    op = fixture["operation"]
    if op == "unsupported_recommendation":
        mutated_next["recommendations"][0]["source_refs"] = []
    elif op == "optional_follow_up_satisfies_prerequisite":
        mutated_next["recommendations"][0]["classification"] = "optional_follow_up"
    elif op == "unresolved_reference":
        mutated_next["recommendations"][0]["addresses"]["debt_refs"] = [
            "integration-debt-delta.json#/debt_items/D1/formal_version_decisions_required/D1-FVD-99"
        ]
    elif op == "missing_non_authorization":
        mutated_next["recommendations"][0]["non_authorization"] = ""
    elif op == "debt_question_answered":
        decision = mutated_debt["debt_items"][0]["formal_version_decisions_required"][0]
        decision["status"] = "decided"
        decision["answered_in_v26"] = True
        decision["design_answer"] = "illegitimate fixture mutation"
    else:
        raise AssertionError(f"unknown fixture operation {op}")
    return mutated_next, mutated_debt


def main() -> int:
    repo = find_repo_root()
    _inventory, _pins_doc, pin_by_path = load_lane_a(repo)
    debt_delta = load_json(repo / "v26/w9/debt/generated/integration-debt-delta.json")
    support = load_json(repo / "v26/w9/mapping/generated/decision-record-support.json")
    gaps = load_json(repo / "v26/w9/mapping/generated/open-gap-registry.json")
    optional_catalog = load_json(repo / "v26/w9/handoff/generated/optional-follow-up-catalog.json")["entries"]

    errors = validate_debt_delta(debt_delta, pin_by_path)
    if errors:
        print("canonical debt delta validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("canonical debt delta schema/semantic validation: PASS")

    debt_file = repo / "v26/integration-debt.md"
    addendum_path = repo / "v26/w9/debt/generated/w9-finalization-addendum.md"
    append_result = load_json(repo / "v26/w9/debt/generated/integration-debt-append-result.json")
    debt_bytes = debt_file.read_bytes()
    addendum_bytes = addendum_path.read_bytes()
    prefix_ok = debt_bytes.endswith(addendum_bytes)
    prefix_hash = sha256_bytes(debt_bytes[: len(debt_bytes) - len(addendum_bytes)]) if prefix_ok else "not-a-prefix"
    if not prefix_ok or prefix_hash != append_result["before_sha256"]:
        print("integration-debt append validation failed: original prefix is not byte-identical")
        return 1
    if sha256_bytes(debt_bytes) != append_result["after_sha256"] or debt_bytes.count(ADDENDUM_HEADING.encode()) != 1:
        print("integration-debt append validation failed: final hash/marker count mismatch")
        return 1
    repeat = append_addendum_once(repo, addendum_path.read_text(encoding="utf-8"))
    if repeat["status"] != "already_present" or repeat["after_sha256"] != append_result["after_sha256"]:
        print("integration-debt append idempotence validation failed")
        return 1
    print("integration-debt append-only/idempotence validation: PASS")

    verdict_input = synthetic_lane_d_input(pin_by_path)
    input_errors = validate_verdict_input(verdict_input)
    if input_errors:
        print("synthetic Lane D input validation failed:")
        for error in input_errors:
            print(f"- {error}")
        return 1

    package_artifact_refs = {
        "integration_debt_delta": file_artifact_ref(repo, "v26/w9/debt/generated/integration-debt-delta.json", "run_scoped_integration_debt_delta_input")
    }
    decisions = materialize_decisions("w9-lane-c-fixture", support, debt_delta, verdict_input, created_utc="2026-12-08T00:00:00Z", package_artifact_refs=package_artifact_refs)
    next_steps = materialize_next_steps("w9-lane-c-fixture", debt_delta, verdict_input, optional_catalog, created_utc="2026-12-08T00:00:00Z", package_artifact_refs=package_artifact_refs)
    decisions = json.loads(json.dumps(decisions, ensure_ascii=False, sort_keys=True))
    next_steps = json.loads(json.dumps(next_steps, ensure_ascii=False, sort_keys=True))

    context = build_validation_context(
        list(pin_by_path),
        [g["id"] for g in gaps["gaps"]],
        debt_delta,
        verdict_input,
        additional_artifact_paths=["v26/w9/debt/generated/integration-debt-delta.json"],
    )
    decision_errors = validate_decisions(decisions, context)
    next_errors = validate_next_steps(next_steps, context, verdict_input, debt_delta)
    if decision_errors or next_errors:
        print("positive round-trip materialization validation failed:")
        for error in decision_errors + next_errors:
            print(f"- {error}")
        return 1
    coverage = prerequisite_coverage(verdict_input, debt_delta, next_steps)
    print(f"decision/next-step positive round-trip validation: PASS prerequisite_coverage={coverage['covered_count']}/{coverage['required_count']}")

    index = build_index(
        "w9-lane-c-fixture",
        "2026-12-08T00:00:00Z",
        [{"path": "v26/w9/debt/generated/integration-debt-delta.json", "sha256": hashlib.sha256((repo / "v26/w9/debt/generated/integration-debt-delta.json").read_bytes()).hexdigest(), "bytes": (repo / "v26/w9/debt/generated/integration-debt-delta.json").stat().st_size, "class": "F_context"}],
        {p: {"verdict_ref": f"verdict.json#/{p}", "evidence_refs": [], "gap_refs": []} for p in ["P1", "P2", "P3", "P4", "P5"]},
        {
            "verdict_md": {"path": "v26/designs/feasibility-verdict-2026-12-08.md", "sha256": ZERO_SHA},
            "decision_log_md": {"path": "v26/designs/feasibility-verdict-2026-12-08.md", "sha256": ZERO_SHA, "anchor": "#w9-decision-log"},
            "recommended_next_steps_md": {"path": "v26/designs/feasibility-verdict-2026-12-08.md", "sha256": ZERO_SHA, "anchor": "#recommended-next-steps"},
        },
    )
    index_errors = validate_index(index)
    handoff = build_handoff(
        "w9-lane-c-fixture",
        True,
        {"path": "summary.json", "sha256": ZERO_SHA},
        {"path": "decisions.json", "sha256": ZERO_SHA},
        {"path": "next-steps.json", "sha256": ZERO_SHA},
        {"path": "v26/designs/feasibility-verdict-2026-12-08.md", "sha256": ZERO_SHA},
        [{"path": "v26/integration-debt.md", "bytes": len(debt_bytes), "before_sha256": ZERO_SHA, "after_sha256": ZERO_SHA, "status": "match"}],
    )
    handoff_errors = validate_handoff(handoff)
    if index_errors or handoff_errors:
        print("index/handoff shape validation failed:")
        for error in index_errors + handoff_errors:
            print(f"- {error}")
        return 1
    try:
        build_handoff("w9-lane-c-fixture", False, {"path": "summary.json", "sha256": ZERO_SHA}, {"path": "decisions.json", "sha256": ZERO_SHA}, {"path": "next-steps.json", "sha256": ZERO_SHA}, {"path": "verdict.md", "sha256": ZERO_SHA}, [])
    except PermissionError:
        pass
    else:
        print("handoff green-only precondition validation failed")
        return 1
    print("index/handoff schema and green-only precondition validation: PASS")

    fixture_doc = load_json(repo / "v26/w9/handoff/fixtures/negative-fixtures.json")
    fixture_errors = []
    for fixture in fixture_doc["fixtures"]:
        mutated_next, mutated_debt = apply_negative_fixture(fixture, next_steps, debt_delta)
        if fixture["operation"] == "debt_question_answered":
            errors = validate_debt_delta(mutated_debt, pin_by_path)
        else:
            errors = validate_next_steps(mutated_next, context, verdict_input, debt_delta)
        if not any(fixture["expect_error_fragment"] in error for error in errors):
            fixture_errors.append(f"{fixture['id']}: expected fragment {fixture['expect_error_fragment']!r}, got {errors!r}")
    if fixture_errors:
        print("negative fixture validation failed:")
        for error in fixture_errors:
            print(f"- {error}")
        return 1
    print(f"negative fixture validation: PASS ({len(fixture_doc['fixtures'])} fixtures)")

    counts = {
        "debt_items": len(debt_delta["debt_items"]),
        "decision_schema_rules": len(decision_schema()["rules"]),
        "next_step_schema_rules": len(next_step_schema()["rules"]),
        "index_schema_rules": len(index_schema()["rules"]),
        "handoff_schema_rules": len(handoff_schema()["rules"]),
        "materialized_fixture_decisions": len(decisions["decisions"]),
        "materialized_fixture_recommendations": len(next_steps["recommendations"]),
    }
    print("counts: " + json.dumps(counts, sort_keys=True))
    print("RESULT PASS lane_c_offline_validation")
    return 0


if __name__ == "__main__":
    sys.exit(main())
