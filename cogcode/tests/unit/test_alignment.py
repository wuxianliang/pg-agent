"""U-DRIFT / U-ALIGN: drift, bounded impact, plan and CAS guards."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.alignment.drift import (  # noqa: E402
    compare_drift, compare_entities, compare_files,
)
from cogcode.alignment.impact import (  # noqa: E402
    ImpactBudget, compute_impact,
)
from cogcode.alignment.plan import (  # noqa: E402
    AlignmentPlan, PublishGuard, require_publishable,
)
from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.domain.fourstate import FourState  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

OTHER = "99999999-9999-4999-8999-999999999999"


def old_entities():
    return {
        "m:f:function": {"path": "m.py", "signature_hash": "1" * 64,
                         "body_hash": "2" * 64, "extractor_status": "agreed"},
        "m:g:function": {"path": "m.py", "signature_hash": "3" * 64,
                         "body_hash": "4" * 64, "extractor_status": "agreed"},
        "m:gone:function": {"path": "m.py", "signature_hash": "5" * 64,
                            "body_hash": "6" * 64, "extractor_status": "agreed"},
    }


def new_entities():
    return {
        "m:f:function": {"path": "m.py", "signature_hash": "1" * 64,
                         "body_hash": "2" * 64, "extractor_status": "agreed"},
        "m:g:function": {"path": "m.py", "signature_hash": "3" * 64,
                         "body_hash": "7" * 64, "extractor_status": "agreed"},
        "m:new:function": {"path": "m.py", "signature_hash": "8" * 64,
                           "body_hash": "9" * 64, "extractor_status": "agreed"},
    }


def test_files() -> None:
    drift = compare_files({"a.py": "1", "b.py": "2", "c.py": "3"},
                          {"a.py": "1", "b.py": "9", "d.py": "4"})
    by_path = {change.path: change.kind for change in drift.changes}
    equal(by_path["a.py"], "unchanged")
    equal(by_path["b.py"], "content_changed")
    equal(by_path["c.py"], "deleted")
    equal(by_path["d.py"], "added")
    moved = compare_files({"x.py": "1"}, {"y.py": "1"})
    equal(moved.moved, (("x.py", "y.py"),))
    equal(moved.changes[0].kind, "moved")


def test_entities() -> None:
    changes = {item.semantic_key: item.kind for item in compare_entities(
        old_entities(), new_entities())}
    equal(changes["m:f:function"], "unchanged")
    equal(changes["m:g:function"], "body_changed")
    equal(changes["m:gone:function"], "removed_or_renamed")
    equal(changes["m:new:function"], "added")
    bound = {item.semantic_key: item.kind for item in compare_entities(
        old_entities(), new_entities(),
        bound_keys=frozenset({"m:new:function"}))}
    equal(bound["m:new:function"], "added_bound")
    # Signature changes dominate body changes.
    mutated = dict(new_entities())
    mutated["m:g:function"] = dict(mutated["m:g:function"],
                                   signature_hash="a" * 64)
    changes = {item.semantic_key: item.kind for item in compare_entities(
        old_entities(), mutated)}
    equal(changes["m:g:function"], "signature_changed")
    # Extractor disagreement becomes unknown (no other failure in the set).
    old2 = {"m:f:function": old_entities()["m:f:function"]}
    broken = {"m:f:function": dict(old_entities()["m:f:function"],
                                   extractor_status="disagreed")}
    report = compare_drift({"m.py": "1"}, {"m.py": "1"}, old2, broken)
    equal(report.structural_status, FourState.UNKNOWN)
    # An unbound added entity is unknown; a skeleton-bound one is not drift.
    old3 = {key: old_entities()[key] for key in ("m:f:function", "m:g:function")}
    new3 = {key: new_entities()[key] for key in ("m:f:function", "m:g:function",
                                                 "m:new:function")}
    report = compare_drift({"m.py": "1"}, {"m.py": "1"}, old3, new3)
    equal(report.structural_status, FourState.UNKNOWN)
    report = compare_drift({"m.py": "1"}, {"m.py": "1"}, old3, new3,
                           bound_keys=frozenset({"m:new:function"}))
    equal(report.structural_status, FourState.PASS)


def test_impact() -> None:
    edges = [
        {"edge_id": "ab", "from": "a", "to": "b", "kind": "read_with",
         "strength": "strong"},
        {"edge_id": "bc", "from": "b", "to": "c", "kind": "read_with",
         "strength": "strong"},
        {"edge_id": "bd", "from": "b", "to": "d", "kind": "read_with",
         "strength": "weak"},
        {"edge_id": "ae", "from": "a", "to": "e", "kind": "modifies",
         "strength": "strong"},
    ]
    impact = compute_impact({"a"}, edges, ImpactBudget(max_depth=3))
    equal(impact.concepts, ("a", "b", "c"))

    check("bc" in impact.reason_paths["c"])
    equal(impact.truncated, False)
    shallow = compute_impact({"a"}, edges, ImpactBudget(max_depth=1))
    equal(shallow.concepts, ("a", "b"))
    # Cycle terminates and reason paths stay bounded.
    cycle = edges + [{"edge_id": "ca", "from": "c", "to": "a",
                      "kind": "read_with", "strength": "strong"}]
    impact = compute_impact({"a"}, cycle, ImpactBudget(max_depth=8))
    equal(impact.concepts, ("a", "b", "c"))
    # Budget truncation.
    wide = [{"edge_id": f"a{i}", "from": "a", "to": f"n{i}",
             "kind": "read_with", "strength": "strong"} for i in range(5)]
    impact = compute_impact({"a"}, wide, ImpactBudget(max_nodes=3))
    equal(impact.truncated, True)
    check(impact.diagnostics)


def plan(status="ready", approval="b" * 64, truncated=False) -> AlignmentPlan:
    return AlignmentPlan(
        plan_id=OTHER, old_snapshot_id=builders.SNAPSHOT,
        old_snapshot_hash=builders.BLOB, new_snapshot_id=OTHER,
        new_snapshot_hash="d" * 64, base_revision_id=OTHER,
        candidate_revision_id=OTHER,
        impact={"concepts": ["task.priority"], "truncated": truncated},
        changes={"files": []}, analysis_run_ids=(builders.ANALYSIS,),
        verification_run_ids=(builders.VERIFICATION,),
        required_contracts=("priority.deterministic",),
        approval_hash=approval, status=status,
    )


def test_plan() -> None:
    candidate = plan()
    equal(candidate.plan_hash, candidate.compute_hash())
    equal(AlignmentPlan(**{**{key: getattr(candidate, key) for key in (
        "plan_id", "old_snapshot_id", "old_snapshot_hash", "new_snapshot_id",
        "new_snapshot_hash", "base_revision_id", "candidate_revision_id",
        "impact", "changes", "analysis_run_ids", "verification_run_ids",
        "required_contracts", "approval_hash", "status")}}).plan_hash,
        candidate.plan_hash)
    guard = PublishGuard(expected_base_revision_id=OTHER,
                         current_revision_id=OTHER,
                         expected_plan_hash=candidate.plan_hash,
                         approval_hash="b" * 64,
                         current_snapshot_id=builders.SNAPSHOT)
    require_publishable(candidate, guard)
    # CAS mismatch.
    raises(CogcodeError, lambda: require_publishable(candidate, PublishGuard(
        expected_base_revision_id=OTHER, current_revision_id=OTHER,
        expected_plan_hash="e" * 64, approval_hash="b" * 64)), "plan hash")
    raises(CogcodeError, lambda: require_publishable(candidate, PublishGuard(
        expected_base_revision_id=OTHER, current_revision_id=builders.PROJECT,
        expected_plan_hash=candidate.plan_hash, approval_hash="b" * 64)),
        "current revision")
    # Truncated impact.
    raises(CogcodeError, lambda: require_publishable(
        plan(truncated=True), guard), "truncated")
    # Non-ready plan.
    raises(CogcodeError, lambda: require_publishable(plan(status="published"),
                                                     guard), "status")
    # Wrong approval.
    raises(CogcodeError, lambda: require_publishable(candidate, PublishGuard(
        expected_base_revision_id=OTHER, current_revision_id=OTHER,
        expected_plan_hash=candidate.plan_hash, approval_hash="c" * 64)),
        "approval")


def main_entry() -> None:
    case("files", test_files)
    case("entities", test_entities)
    case("impact", test_impact)
    case("plan", test_plan)
    main("U-ALIGN drift/impact/plan")


if __name__ == "__main__":
    main_entry()
