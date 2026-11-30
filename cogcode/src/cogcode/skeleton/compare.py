"""Structural comparison and ``.pyi`` round-trip (blueprint §6.3)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from ..domain.fourstate import FourState, merge_states
from ..skeleton.ir import ModuleIR, SkeletonIR, SymbolIR
from ..skeleton.signature import UNSPECIFIED
from ..skeleton.stub import StubModule, StubSymbol, parse_stub, render_stub

__all__ = [
    "CheckResult",
    "RoundTripResult",
    "compare_symbol",
    "compare_module",
    "roundtrip",
]


@dataclass(frozen=True)
class CheckResult:
    status: FourState
    reason: str
    subject_key: str
    differences: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "reason": self.reason,
            "subject_key": self.subject_key,
            "differences": list(self.differences),
        }


def _fail(reason: str, subject: str,
          differences: Iterable[dict[str, Any]] = ()) -> CheckResult:
    return CheckResult(FourState.FAIL, reason, subject, tuple(differences))


def _unknown(reason: str, subject: str) -> CheckResult:
    return CheckResult(FourState.UNKNOWN, reason, subject)


def _pass(subject: str) -> CheckResult:
    return CheckResult(FourState.PASS, "matched", subject)


def compare_symbol(expected: SymbolIR,
                   actual: StubSymbol | None) -> CheckResult:
    """Compare one declared symbol with its re-read stub projection."""
    if actual is None:
        return _fail("missing_symbol", expected.symbol_key)
    if actual.kind != expected.kind:
        return _fail("kind_mismatch", expected.symbol_key, (
            {"field": "kind", "expected": expected.kind, "actual": actual.kind},
        ))
    if actual.qualname != expected.qualname:
        return _fail("qualname_mismatch", expected.symbol_key, (
            {"field": "qualname", "expected": expected.qualname,
             "actual": actual.qualname},
        ))
    differences: list[dict[str, Any]] = []

    if expected.kind == "function":
        if actual.async_ != expected.async_:
            differences.append({"field": "async", "expected": expected.async_,
                                "actual": actual.async_})
        if expected.type_params and tuple(expected.type_params) != tuple(
                actual.type_params):
            differences.append({"field": "type_params",
                                "expected": list(expected.type_params),
                                "actual": list(actual.type_params)})
        expected_params = [param.to_dict() for param in expected.params]
        actual_params = [param.to_dict() for param in actual.params]
        if expected_params != actual_params:
            differences.append({"field": "params", "expected": expected_params,
                                "actual": actual_params})
        if expected.returns != UNSPECIFIED and expected.returns != actual.returns:
            differences.append({"field": "returns", "expected": expected.returns,
                                "actual": actual.returns})
        if expected.decorators is not None and tuple(expected.decorators) != tuple(
                actual.decorators):
            differences.append({"field": "decorators",
                                "expected": list(expected.decorators),
                                "actual": list(actual.decorators)})
    elif expected.kind == "class":
        if tuple(expected.bases) != tuple(actual.bases):
            differences.append({"field": "bases", "expected": list(expected.bases),
                                "actual": list(actual.bases)})
        if expected.decorators is not None and tuple(expected.decorators) != tuple(
                actual.decorators):
            differences.append({"field": "decorators",
                                "expected": list(expected.decorators),
                                "actual": list(actual.decorators)})
    else:  # constant
        if expected.annotation != UNSPECIFIED and expected.annotation != actual.annotation:
            differences.append({"field": "annotation",
                                "expected": expected.annotation,
                                "actual": actual.annotation})
        if expected.value != UNSPECIFIED and expected.value != actual.value:
            differences.append({"field": "value", "expected": expected.value,
                                "actual": actual.value})
    if differences:
        return _fail("signature_mismatch", expected.symbol_key, differences)
    return _pass(expected.symbol_key)


def compare_module(module: ModuleIR, actual: StubModule) -> tuple[CheckResult, ...]:
    expected = {symbol.symbol_key: symbol for symbol in module.symbols
                if not symbol.private}
    actual_by_key = {symbol.symbol_key: symbol for symbol in actual.symbols}
    checks: list[CheckResult] = []
    for key in sorted(expected):
        checks.append(compare_symbol(expected[key], actual_by_key.get(key)))
    for key in sorted(set(actual_by_key) - set(expected)):
        checks.append(_fail("unexpected_symbol", key))
    return tuple(checks)


@dataclass(frozen=True)
class RoundTripResult:
    status: FourState
    rendered: dict[str, str]
    checks: tuple[CheckResult, ...]
    diagnostics: tuple[dict[str, Any], ...] = ()
    parsed: dict[str, StubModule] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status.value,
            "rendered": self.rendered,
            "checks": [check.to_dict() for check in self.checks],
            "diagnostics": list(self.diagnostics),
        }


def roundtrip(ir: SkeletonIR) -> RoundTripResult:
    rendered = render_stub(ir)
    parsed: dict[str, StubModule] = {}
    checks: list[CheckResult] = []
    diagnostics: list[dict[str, Any]] = []
    for module in ir.modules:
        text = rendered[module.module]
        stub = parse_stub(module.module, text)
        parsed[module.module] = stub
        diagnostics.extend(stub.diagnostics)
        checks.extend(compare_module(module, stub))
    if not checks:
        status = FourState.NOT_APPLICABLE
    else:
        status = merge_states(check.status for check in checks)
    return RoundTripResult(status=status, rendered=rendered,
                           checks=tuple(checks),
                           diagnostics=tuple(diagnostics), parsed=parsed)
