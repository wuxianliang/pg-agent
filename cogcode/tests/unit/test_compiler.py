"""U-COMP: two-stage compilation and coverage matrix."""
from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.compiler.design import DesignCandidate, compile_design  # noqa: E402
from cogcode.compiler.skeleton import compile_skeleton  # noqa: E402
from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.skeleton.compare import roundtrip  # noqa: E402
from cogcode.skeleton.ir import SkeletonIR  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)


def design_rev() -> dict:
    return {"status": "approved", "content": builders.design_candidate().to_dict()}


def cog_rev() -> dict:
    return {"status": "approved", "content": builders.cognition_candidate().content()}


def test_design_compile() -> None:
    design = builders.design_candidate()
    compiled = compile_design(cog_rev(), design)
    equal(compiled.content_hash, design.content_hash)
    equal(compiled.design_key, "priority-design")


def test_design_missing_trace() -> None:
    raw = builders.design_candidate().to_dict()
    raw["trace_matrix"] = [row for row in raw["trace_matrix"]
                           if row["concept_key"] != "task.priority"]
    raises(CogcodeError, lambda: compile_design(
        cog_rev(), DesignCandidate.from_dict(raw)), "uncovered")
    # Explicit deferral is accepted.
    raw["deferred"] = [{"concept_key": "task.priority",
                        "reason": "deferred to the next design revision"}]
    compiled = compile_design(cog_rev(), DesignCandidate.from_dict(raw))
    equal(compiled.design_key, "priority-design")


def test_design_unresolved_and_cycle() -> None:
    raw = builders.design_candidate().to_dict()
    raw["unresolved_decisions"] = [{"decision": "which datastore"}]
    raises(CogcodeError, lambda: compile_design(
        cog_rev(), DesignCandidate.from_dict(raw)), "unresolved")
    raw = builders.design_candidate().to_dict()
    raw["modules"][0]["allowed_dependencies"] = ["task_system.priority"]
    raises(CogcodeError, lambda: DesignCandidate.from_dict(raw), "cycle")


def test_design_constraint_coverage() -> None:
    raw = builders.design_candidate().to_dict()
    for row in raw["trace_matrix"]:
        if row["concept_key"] == "task.priority":
            row["constraints"] = []
    raises(CogcodeError, lambda: compile_design(
        cog_rev(), DesignCandidate.from_dict(raw)), "constraint")


def test_skeleton_compile() -> None:
    compiled = compile_skeleton(design_rev(), cog_rev(),
                                builders.skeleton_ir().to_dict())
    equal(compiled.content_hash, builders.skeleton_ir().content_hash)
    result = roundtrip(compiled)
    equal(result.status.value, "pass")
    check(result.checks)


def test_skeleton_missing_contract() -> None:
    raw = builders.skeleton_ir().to_dict()
    symbol = raw["modules"][1]["symbols"][0]
    symbol["local_contracts"] = [item for item in symbol["local_contracts"]
                                 if item["contract_key"] != "priority.blocked"]
    raises(CogcodeError, lambda: compile_skeleton(
        design_rev(), cog_rev(), raw), "contract")


def test_skeleton_missing_symbol() -> None:
    raw = builders.design_candidate().to_dict()
    for row in raw["trace_matrix"]:
        if row["concept_key"] == "task.priority":
            row["symbol_keys"] = ["task_system.priority:missing:function"]
    raises(CogcodeError, lambda: compile_skeleton(
        {"status": "approved", "content": raw}, cog_rev(),
        builders.skeleton_ir().to_dict()), "symbol")


def test_skeleton_path_and_import() -> None:
    raw = builders.skeleton_ir().to_dict()
    raw["modules"][0]["path"] = "src/other/model.py"
    raw["modules"][0]["write_scope"] = ["src/other/model.py"]
    raises(CogcodeError, lambda: compile_skeleton(
        design_rev(), cog_rev(), raw), "path")
    raw = builders.skeleton_ir().to_dict()
    raw["modules"][1]["allowed_imports"] = ["requests"]
    raises(CogcodeError, lambda: compile_skeleton(
        design_rev(), cog_rev(), raw), "import")


def test_skeleton_missing_trace() -> None:
    raw = builders.skeleton_ir().to_dict()
    raw["trace_matrix"] = [row for row in raw["trace_matrix"]
                           if row["concept_key"] != "task.priority"]
    raises(CogcodeError, lambda: compile_skeleton(
        design_rev(), cog_rev(), raw), "trace")


def main_entry() -> None:
    case("design_compile", test_design_compile)
    case("design_missing_trace", test_design_missing_trace)
    case("design_unresolved_cycle", test_design_unresolved_and_cycle)
    case("design_constraint", test_design_constraint_coverage)
    case("skeleton_compile", test_skeleton_compile)
    case("skeleton_contract", test_skeleton_missing_contract)
    case("skeleton_symbol", test_skeleton_missing_symbol)
    case("skeleton_path_import", test_skeleton_path_and_import)
    case("skeleton_trace", test_skeleton_missing_trace)
    main("U-COMP compiler")


if __name__ == "__main__":
    main_entry()
