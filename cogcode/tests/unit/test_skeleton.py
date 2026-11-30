"""U-PYI / U-STRUCT: SkeletonIR, .pyi round-trip and four-state comparison."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.errors import CogcodeError  # noqa: E402
from cogcode.domain.fourstate import FourState  # noqa: E402
from cogcode.domain.ids import symbol_key  # noqa: E402
from cogcode.skeleton.compare import (  # noqa: E402
    CheckResult, compare_symbol, roundtrip,
)
from cogcode.skeleton.ir import (  # noqa: E402
    GlobalInvariant, LocalContract, ModuleIR, SkeletonIR, SymbolIR,
)
from cogcode.skeleton.signature import (  # noqa: E402
    REQUIRED, UNSPECIFIED, Param,
)
from cogcode.skeleton.stub import parse_stub, render_module  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)

MOD = "task_system.priority"


def fn(qualname: str, params=(), returns="int", *, async_=False,
       decorators=None, type_params=(), contracts=()):
    return SymbolIR(
        symbol_key=symbol_key(MOD, qualname, "function"), kind="function",
        qualname=qualname, async_=async_, params=tuple(params),
        returns=returns, decorators=decorators,
        type_params=tuple(type_params), local_contracts=tuple(contracts),
    )


def module(symbols=None) -> ModuleIR:
    return ModuleIR(
        module=MOD, path="src/task_system/priority.py",
        stub_path="skeleton/task_system/priority.pyi",
        responsibility_concepts=("task.priority",),
        allowed_imports=("datetime", "task_system.model"),
        write_scope=("src/task_system/priority.py", "tests/test_priority.py"),
        symbols=tuple(symbols or ()),
    )


def base_ir() -> SkeletonIR:
    cls = SymbolIR(symbol_key=symbol_key(MOD, "Task", "class"), kind="class",
                   qualname="Task")
    method = fn("Task.is_blocked", params=(
        Param("self", "positional_or_keyword", UNSPECIFIED, REQUIRED),),
        returns="bool", decorators=("staticmethod",))
    prioritize = fn("prioritize", params=(
        Param("task", "positional_or_keyword", "Task", REQUIRED),
        Param("now", "keyword_only", "datetime", REQUIRED)), returns="int",
        contracts=(LocalContract("priority.aware_now", "precondition",
                                 "now.tzinfo is not None", "test"),))
    return SkeletonIR(
        skeleton_key="task-core",
        modules=(module((prioritize, cls, method)),),
        global_invariants=(GlobalInvariant(
            "priority.deterministic", "same_task_and_now_implies_same_score",
            ("task_system.priority:prioritize:function",), ("property_test",),
            "test"),),
        trace_matrix=(),
        unresolved_decisions=(),
    )


def test_render_all_params() -> None:
    symbol = fn(
        "weird",
        params=(
            Param("a", "positional_only", "int", REQUIRED),
            Param("b", "positional_only", "int", "1"),
            Param("c", "positional_or_keyword", UNSPECIFIED, "None"),
            Param("d", "positional_or_keyword", "str", "ELLIPSIS"),
            Param("args", "var_positional", "float", UNSPECIFIED),
            Param("e", "keyword_only", "bool", REQUIRED),
            Param("f", "keyword_only", "int", "2"),
            Param("kw", "var_keyword", "object", UNSPECIFIED),
        ),
        returns="None",
        decorators=("property",),
    )
    text = render_module(module((symbol,)))
    check("def weird(a: int, b: int = 1, /, c = None, d: str = ELLIPSIS, "
          "*args: float, e: bool, f: int = 2, **kw: object) -> None:"
          in text, text)
    check("@property" in text)
    parsed = parse_stub(MOD, text)
    equal(len(parsed.symbols), 1)
    actual = parsed.symbols[0]
    equal(actual.params[0].kind, "positional_only")
    equal(actual.params[3].default, "ELLIPSIS")
    equal(actual.params[5].kind, "keyword_only")
    equal(actual.params[7].kind, "var_keyword")


def test_roundtrip_pass() -> None:
    result = roundtrip(base_ir())
    equal(result.status, FourState.PASS)
    equal(len(result.checks), 3)
    check(all(item.status is FourState.PASS for item in result.checks))
    text = result.rendered[MOD]
    check("def prioritize(task: Task, *, now: datetime) -> int:" in text)
    check("@staticmethod" in text)
    check("class Task:" in text)
    check("    def is_blocked(self) -> bool:" in text)
    # Bypass data must never leak into the stub.
    check("priority.aware_now" not in text)
    check("write_scope" not in text)


def test_roundtrip_fails_on_optional_now() -> None:
    ir = base_ir()
    mutated = ir.modules[0].symbols[0]
    changed = SymbolIR(
        symbol_key=mutated.symbol_key, kind="function", qualname="prioritize",
        params=(Param("task", "positional_or_keyword", "Task", REQUIRED),
                Param("now", "keyword_only", "datetime", "None")),
        returns="int")
    original_stub = parse_stub(MOD, render_module(ir.modules[0]))
    actual = {item.symbol_key: item for item in original_stub.symbols}[
        changed.symbol_key]
    result = compare_symbol(changed, actual)
    equal(result.status, FourState.FAIL)
    equal(result.reason, "signature_mismatch")
    equal(result.differences[0]["field"], "params")


def test_compare_missing_extra_and_fields() -> None:
    ir = base_ir()
    expected = ir.modules[0].symbols[0]
    equal(compare_symbol(expected, None).reason, "missing_symbol")
    actual = parse_stub(MOD, render_module(ir.modules[0]))
    by_key = {item.symbol_key: item for item in actual.symbols}
    equal(compare_symbol(expected, by_key[expected.symbol_key]).status,
          FourState.PASS)
    # Extra public symbol is drift.
    extra_text = render_module(ir.modules[0]) + "\ndef surprise() -> None: ...\n"
    extra = parse_stub(MOD, extra_text)
    from cogcode.skeleton.compare import compare_module
    checks = compare_module(ir.modules[0], extra)
    check(any(item.reason == "unexpected_symbol" for item in checks))
    # Return mismatch.
    changed = fn("prioritize", params=expected.params, returns="str")
    diff = compare_symbol(changed, by_key[expected.symbol_key])
    equal(diff.status, FourState.FAIL)
    equal(diff.differences[0]["field"], "returns")


def test_unspecified_does_not_constrain() -> None:
    symbol = fn("loose", params=(), returns=UNSPECIFIED, decorators=None)
    text = render_module(module((symbol,)))
    check("def loose():" in text)
    parsed = parse_stub(MOD, text)
    equal(parsed.symbols[0].returns, UNSPECIFIED)
    equal(compare_symbol(symbol, parsed.symbols[0]).status, FourState.PASS)
    # Decorators declared but absent fail; unspecified accepts anything.
    declared = fn("deco", params=(), decorators=("property",))
    equal(compare_symbol(declared, parse_stub(MOD, render_module(
        module((declared,)))).symbols[0]).status, FourState.PASS)
    absent = fn("deco2", params=(), decorators=("property",))
    no_deco = "def deco2() -> int: ...\n"
    equal(compare_symbol(absent, parse_stub(MOD, no_deco).symbols[0]).reason,
          "signature_mismatch")


def test_private_and_constants() -> None:
    private = SymbolIR(symbol_key=symbol_key(MOD, "_helper", "function"),
                       kind="function", qualname="_helper", visibility="private",
                       params=(), returns="int")
    constant = SymbolIR(symbol_key=symbol_key(MOD, "DEFAULT_RANK", "constant"),
                        kind="constant", qualname="DEFAULT_RANK",
                        annotation="int", value="3")
    text = render_module(module((private, constant)))
    check("_helper" not in text)
    check("DEFAULT_RANK: int = 3" in text)
    result = roundtrip(SkeletonIR(skeleton_key="k", modules=(module((private, constant)),)))
    equal(result.status, FourState.PASS)
    equal(len(result.checks), 1)  # private is not compared


def test_validation() -> None:
    ir = base_ir()
    raw = ir.to_dict()
    raw["modules"][0]["symbols"].append(dict(raw["modules"][0]["symbols"][0]))
    raises(CogcodeError, lambda: SkeletonIR.from_dict(raw), "duplicate symbol")
    raw = base_ir().to_dict()
    raw["trace_matrix"] = [{"concept_key": "task.priority",
                            "design_section": "priority.rules",
                            "symbol_keys": ["missing:key:function"]}]
    raises(CogcodeError, lambda: SkeletonIR.from_dict(raw), "trace unknown")
    raw = base_ir().to_dict()
    raw["global_invariants"][0]["applies_to"] = ["missing:key:function"]
    raises(CogcodeError, lambda: SkeletonIR.from_dict(raw), "invariant unknown")
    raw = base_ir().to_dict()
    raw["global_invariants"][0]["invariant_key"] = "priority.aware_now"
    raises(CogcodeError, lambda: SkeletonIR.from_dict(raw), "duplicate contract")
    raises(CogcodeError, lambda: ModuleIR(
        module="m", path="../x.py", stub_path="a.pyi", symbols=()),
        "path escape")
    raises(CogcodeError, lambda: ModuleIR(
        module="m", path="src/m.py", stub_path="a.pyi",
        write_scope=("src/other.py",), symbols=()), "scope")
    orphan = SymbolIR(
        symbol_key="m:orphan.method:function", kind="function",
        qualname="orphan.method", params=())
    raises(CogcodeError, lambda: SkeletonIR(
        skeleton_key="k", modules=(ModuleIR(
            module="m", path="src/m.py", stub_path="a.pyi",
            symbols=(orphan,)),)), "method parent")


def test_content_hash() -> None:
    ir = base_ir()
    equal(ir.content_hash, SkeletonIR.from_dict(ir.to_dict()).content_hash)
    raw = ir.to_dict()
    raw["modules"][0]["symbols"][0]["returns"] = "str"
    check(SkeletonIR.from_dict(raw).content_hash != ir.content_hash)


def main_entry() -> None:
    case("render_all_params", test_render_all_params)
    case("roundtrip_pass", test_roundtrip_pass)
    case("roundtrip_optional_now", test_roundtrip_fails_on_optional_now)
    case("compare_missing_extra", test_compare_missing_extra_and_fields)
    case("unspecified", test_unspecified_does_not_constrain)
    case("private_constants", test_private_and_constants)
    case("validation", test_validation)
    case("content_hash", test_content_hash)
    main("U-PYI skeleton IR/stub")


if __name__ == "__main__":
    main_entry()
