"""SkeletonIR: the internal structural truth (blueprint §4.2).

``.pyi`` is a projection of this IR; behavioural contracts, write scopes,
allowed calls and evidence requirements are bypass data that must never be
lost when a stub is re-read.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, fields
from typing import Any, Iterable

from ..domain.canonical import content_hash
from ..domain.envelope import Envelope
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import contract_key_ok, validate_relative_path
from ..skeleton.signature import (
    REQUIRED, UNSPECIFIED, Param, Signature,
)

__all__ = [
    "LocalContract",
    "GlobalInvariant",
    "TraceRow",
    "SymbolIR",
    "ModuleIR",
    "SkeletonIR",
    "CHECK_MODES",
    "CONTRACT_KINDS",
    "SYMBOL_KINDS",
]

CHECK_MODES = frozenset({
    "ast", "test", "runtime", "manual", "ast+test", "ast+runtime",
    "test+runtime", "ast+test+runtime",
})
CONTRACT_KINDS = frozenset({
    "precondition", "postcondition", "side_effect", "invariant",
})
SYMBOL_KINDS = frozenset({"function", "class", "constant"})
_VISIBILITY = frozenset({"public", "private"})
_DOTTED = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")
_QUALNAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")


def _err(message: str, path: str = "$") -> CogcodeError:
    return CogcodeError(ErrorCode.INVALID_CANDIDATE, message, path=path)


def _check_check_mode(value: object, path: str) -> str:
    if not isinstance(value, str) or value not in CHECK_MODES:
        raise _err(f"invalid check_mode: {value!r}", path)
    return value


def _tuple_of_strings(value: object, path: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)) or any(
            not isinstance(item, str) or not item for item in value):
        raise _err("expected a list of non-empty strings", path)
    return tuple(value)


@dataclass(frozen=True)
class LocalContract:
    contract_key: str
    kind: str
    expression: str
    check_mode: str

    def __post_init__(self) -> None:
        if not contract_key_ok(self.contract_key):
            raise _err("invalid contract_key", "$.contract_key")
        if self.kind not in CONTRACT_KINDS:
            raise _err(f"invalid contract kind: {self.kind}", "$.kind")
        if not isinstance(self.expression, str) or not self.expression.strip():
            raise _err("empty contract expression", "$.expression")
        _check_check_mode(self.check_mode, "$.check_mode")

    def to_dict(self) -> dict[str, str]:
        return {"contract_key": self.contract_key, "kind": self.kind,
                "expression": self.expression, "check_mode": self.check_mode}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "LocalContract":
        if not isinstance(raw, dict):
            raise _err("contract must be an object", "$.local_contracts")
        return cls(contract_key=raw.get("contract_key"),
                   kind=raw.get("kind"),
                   expression=raw.get("expression"),
                   check_mode=raw.get("check_mode"))


@dataclass(frozen=True)
class GlobalInvariant:
    invariant_key: str
    expression: str
    applies_to: tuple[str, ...] = ()
    required_evidence: tuple[str, ...] = ()
    check_mode: str = "test"

    def __post_init__(self) -> None:
        if not contract_key_ok(self.invariant_key):
            raise _err("invalid invariant_key", "$.invariant_key")
        if not isinstance(self.expression, str) or not self.expression.strip():
            raise _err("empty invariant expression", "$.expression")
        object.__setattr__(self, "applies_to",
                           _tuple_of_strings(self.applies_to, "$.applies_to"))
        object.__setattr__(
            self, "required_evidence",
            _tuple_of_strings(self.required_evidence, "$.required_evidence"))
        _check_check_mode(self.check_mode, "$.check_mode")

    def to_dict(self) -> dict[str, Any]:
        return {"invariant_key": self.invariant_key,
                "expression": self.expression,
                "applies_to": list(self.applies_to),
                "required_evidence": list(self.required_evidence),
                "check_mode": self.check_mode}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "GlobalInvariant":
        if not isinstance(raw, dict):
            raise _err("invariant must be an object", "$.global_invariants")
        return cls(invariant_key=raw.get("invariant_key"),
                   expression=raw.get("expression"),
                   applies_to=tuple(raw.get("applies_to") or ()),
                   required_evidence=tuple(raw.get("required_evidence") or ()),
                   check_mode=raw.get("check_mode", "test"))


@dataclass(frozen=True)
class TraceRow:
    concept_key: str
    design_section: str
    symbol_keys: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not contract_key_ok(self.concept_key):
            raise _err("invalid concept_key", "$.trace_matrix")
        if not isinstance(self.design_section, str) or not self.design_section:
            raise _err("empty design_section", "$.trace_matrix")
        object.__setattr__(self, "symbol_keys",
                           _tuple_of_strings(self.symbol_keys, "$.trace_matrix"))

    def to_dict(self) -> dict[str, Any]:
        return {"concept_key": self.concept_key,
                "design_section": self.design_section,
                "symbol_keys": list(self.symbol_keys)}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "TraceRow":
        if not isinstance(raw, dict):
            raise _err("trace row must be an object", "$.trace_matrix")
        return cls(concept_key=raw.get("concept_key"),
                   design_section=raw.get("design_section"),
                   symbol_keys=tuple(raw.get("symbol_keys") or ()))


@dataclass(frozen=True)
class SymbolIR:
    symbol_key: str
    kind: str
    qualname: str
    visibility: str = "public"
    async_: bool = False
    type_params: tuple[str, ...] = ()
    params: tuple[Param, ...] = ()
    returns: str = UNSPECIFIED
    decorators: tuple[str, ...] | None = None  # None == UNSPECIFIED
    bases: tuple[str, ...] = ()
    annotation: str = UNSPECIFIED
    value: str = UNSPECIFIED
    allowed_calls: tuple[str, ...] = ()
    local_contracts: tuple[LocalContract, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.symbol_key, str) or not self.symbol_key:
            raise _err("empty symbol_key", "$.symbols")
        if self.kind not in SYMBOL_KINDS:
            raise _err(f"invalid symbol kind: {self.kind}", "$.kind")
        if not isinstance(self.qualname, str) or not _QUALNAME.fullmatch(self.qualname):
            raise _err("invalid qualname", "$.qualname")
        if self.visibility not in _VISIBILITY:
            raise _err("invalid visibility", "$.visibility")
        if self.kind == "class" and self.async_:
            raise _err("a class cannot be async", "$.async")
        if self.kind != "function" and self.params:
            raise _err("only functions have parameters", "$.params")
        if self.kind != "function" and self.returns != UNSPECIFIED:
            raise _err("only functions have returns", "$.returns")
        if self.kind == "class" and self.annotation != UNSPECIFIED:
            raise _err("a class has no annotation", "$.annotation")
        if self.kind == "constant" and (self.bases or self.decorators):
            raise _err("a constant has no bases/decorators", "$.symbols")
        object.__setattr__(self, "type_params",
                           _tuple_of_strings(self.type_params, "$.type_params"))
        object.__setattr__(self, "params", tuple(self.params))
        object.__setattr__(self, "bases",
                           _tuple_of_strings(self.bases, "$.bases"))
        object.__setattr__(self, "allowed_calls",
                           _tuple_of_strings(self.allowed_calls,
                                             "$.allowed_calls"))
        object.__setattr__(self, "local_contracts",
                           tuple(self.local_contracts))
        if self.decorators is not None:
            object.__setattr__(self, "decorators",
                               _tuple_of_strings(self.decorators,
                                                 "$.decorators"))
        for contract in self.local_contracts:
            if not isinstance(contract, LocalContract):
                raise _err("local_contracts must be LocalContract objects",
                           "$.local_contracts")

    # -- projection ------------------------------------------------------
    @property
    def module(self) -> str:
        return self.symbol_key.split(":", 1)[0]

    @property
    def private(self) -> bool:
        return self.visibility == "private"

    def expected_signature(self) -> Signature | None:
        if self.kind != "function":
            return None
        return Signature(params=self.params, returns=self.returns,
                         async_=self.async_,
                         decorators=tuple(self.decorators or ()))

    def declared_structural_fields(self) -> dict[str, Any]:
        result: dict[str, Any] = {"kind": self.kind, "visibility": self.visibility}
        if self.kind == "function":
            result["async"] = self.async_
            result["type_params"] = list(self.type_params)
            result["params"] = [param.to_dict() for param in self.params]
            result["returns"] = self.returns
            if self.decorators is not None:
                result["decorators"] = list(self.decorators)
            result["allowed_calls"] = list(self.allowed_calls)
        elif self.kind == "class":
            result["bases"] = list(self.bases)
            if self.decorators is not None:
                result["decorators"] = list(self.decorators)
        elif self.kind == "constant":
            result["annotation"] = self.annotation
            result["value"] = self.value
        return result

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "symbol_key": self.symbol_key,
            "kind": self.kind,
            "qualname": self.qualname,
            "visibility": self.visibility,
            "async": self.async_,
            "type_params": list(self.type_params),
            "params": [param.to_dict() for param in self.params],
            "returns": self.returns,
            "decorators": ("UNSPECIFIED" if self.decorators is None
                           else list(self.decorators)),
            "allowed_calls": list(self.allowed_calls),
            "local_contracts": [item.to_dict() for item in self.local_contracts],
        }
        if self.kind == "class":
            result["bases"] = list(self.bases)
        if self.kind == "constant":
            result["annotation"] = self.annotation
            result["value"] = self.value
        return result

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SymbolIR":
        if not isinstance(raw, dict):
            raise _err("symbol must be an object", "$.symbols")
        known = {"symbol_key", "kind", "qualname", "visibility", "async",
                 "type_params", "params", "returns", "decorators", "bases",
                 "annotation", "value", "allowed_calls", "local_contracts"}
        unknown = set(raw) - known
        if unknown:
            raise _err(f"unknown symbol fields: {sorted(unknown)}", "$.symbols")
        decorators = raw.get("decorators", None)
        if decorators == "UNSPECIFIED":
            decorators = None
        elif decorators is not None:
            decorators = tuple(decorators)
        params = tuple(Param.from_dict(item) for item in raw.get("params") or ())
        contracts = tuple(LocalContract.from_dict(item)
                          for item in raw.get("local_contracts") or ())
        return cls(
            symbol_key=raw.get("symbol_key"),
            kind=raw.get("kind"),
            qualname=raw.get("qualname"),
            visibility=raw.get("visibility", "public"),
            async_=bool(raw.get("async", False)),
            type_params=tuple(raw.get("type_params") or ()),
            params=params,
            returns=raw.get("returns", UNSPECIFIED),
            decorators=decorators,
            bases=tuple(raw.get("bases") or ()),
            annotation=raw.get("annotation", UNSPECIFIED),
            value=raw.get("value", UNSPECIFIED),
            allowed_calls=tuple(raw.get("allowed_calls") or ()),
            local_contracts=contracts,
        )


@dataclass(frozen=True)
class ModuleIR:
    module: str
    path: str
    stub_path: str
    responsibility_concepts: tuple[str, ...] = ()
    allowed_imports: tuple[str, ...] = ()
    write_scope: tuple[str, ...] = ()
    symbols: tuple[SymbolIR, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.module, str) or not _DOTTED.fullmatch(self.module):
            raise _err("invalid module name", "$.module")
        object.__setattr__(self, "path",
                           _safe_path(self.path, "$.path"))
        object.__setattr__(self, "stub_path",
                           _safe_path(self.stub_path, "$.stub_path"))
        if not self.path.endswith(".py"):
            raise _err("module path must end with .py", "$.path")
        if not self.stub_path.endswith(".pyi"):
            raise _err("stub_path must end with .pyi", "$.stub_path")
        object.__setattr__(
            self, "responsibility_concepts",
            _tuple_of_strings(self.responsibility_concepts,
                              "$.responsibility_concepts"))
        object.__setattr__(self, "allowed_imports",
                           _tuple_of_strings(self.allowed_imports,
                                             "$.allowed_imports"))
        object.__setattr__(self, "write_scope",
                           _tuple_of_strings(self.write_scope, "$.write_scope"))
        object.__setattr__(self, "symbols", tuple(self.symbols))
        keys = [symbol.symbol_key for symbol in self.symbols]
        if len(set(keys)) != len(keys):
            raise _err("duplicate symbol_key", "$.symbols")
        for symbol in self.symbols:
            if not isinstance(symbol, SymbolIR):
                raise _err("symbols must be SymbolIR objects", "$.symbols")
            if symbol.module != self.module:
                raise _err(
                    f"symbol {symbol.symbol_key} is not in module {self.module}",
                    "$.symbols")
        if self.write_scope and self.path not in self.write_scope:
            raise _err("module path is outside its own write_scope",
                       "$.write_scope")

    def to_dict(self) -> dict[str, Any]:
        return {
            "module": self.module,
            "path": self.path,
            "stub_path": self.stub_path,
            "responsibility_concepts": list(self.responsibility_concepts),
            "allowed_imports": list(self.allowed_imports),
            "write_scope": list(self.write_scope),
            "symbols": [symbol.to_dict() for symbol in self.symbols],
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ModuleIR":
        if not isinstance(raw, dict):
            raise _err("module must be an object", "$.modules")
        return cls(
            module=raw.get("module"),
            path=raw.get("path"),
            stub_path=raw.get("stub_path"),
            responsibility_concepts=tuple(
                raw.get("responsibility_concepts") or ()),
            allowed_imports=tuple(raw.get("allowed_imports") or ()),
            write_scope=tuple(raw.get("write_scope") or ()),
            symbols=tuple(SymbolIR.from_dict(item)
                          for item in raw.get("symbols") or ()),
        )


def _safe_path(value: object, path: str) -> str:
    try:
        return validate_relative_path(value, path=path)
    except ValueError as exc:
        raise _err(str(exc), path) from None


@dataclass(frozen=True)
class SkeletonIR:
    skeleton_key: str
    modules: tuple[ModuleIR, ...]
    language: str = "python"
    python_version: str = "3.12"
    global_invariants: tuple[GlobalInvariant, ...] = ()
    trace_matrix: tuple[TraceRow, ...] = ()
    unresolved_decisions: tuple[dict[str, Any], ...] = ()
    envelope: Envelope | dict[str, Any] | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise _err("unsupported schema_version", "$.schema_version")
        if not isinstance(self.skeleton_key, str) or not self.skeleton_key:
            raise _err("empty skeleton_key", "$.skeleton_key")
        if self.language != "python":
            raise _err("only python is supported in v1", "$.language")
        if not isinstance(self.python_version, str) or not self.python_version:
            raise _err("empty python_version", "$.python_version")
        object.__setattr__(self, "modules", tuple(self.modules))
        module_names = [module.module for module in self.modules]
        if len(set(module_names)) != len(module_names):
            raise _err("duplicate module", "$.modules")
        if not all(isinstance(module, ModuleIR) for module in self.modules):
            raise _err("modules must be ModuleIR objects", "$.modules")
        object.__setattr__(self, "global_invariants",
                           tuple(self.global_invariants))
        object.__setattr__(self, "trace_matrix", tuple(self.trace_matrix))
        object.__setattr__(self, "unresolved_decisions",
                           tuple(dict(item) for item in self.unresolved_decisions))
        if isinstance(self.envelope, dict):
            object.__setattr__(self, "envelope",
                               Envelope.from_dict(self.envelope))
        self._validate_cross_references()

    # -- cross references ------------------------------------------------
    def all_symbols(self) -> tuple[SymbolIR, ...]:
        return tuple(symbol for module in self.modules
                     for symbol in module.symbols)

    def public_symbols(self) -> tuple[SymbolIR, ...]:
        return tuple(symbol for symbol in self.all_symbols()
                     if not symbol.private)

    def symbol(self, symbol_key: str) -> SymbolIR | None:
        for symbol in self.all_symbols():
            if symbol.symbol_key == symbol_key:
                return symbol
        return None

    def module(self, name: str) -> ModuleIR | None:
        for module in self.modules:
            if module.module == name:
                return module
        return None

    def contract_keys(self) -> tuple[str, ...]:
        keys = [contract.contract_key for symbol in self.all_symbols()
                for contract in symbol.local_contracts]
        keys.extend(item.invariant_key for item in self.global_invariants)
        return tuple(keys)

    def _validate_cross_references(self) -> None:
        symbols = {symbol.symbol_key: symbol for symbol in self.all_symbols()}
        for row in self.trace_matrix:
            if not isinstance(row, TraceRow):
                raise _err("trace_matrix entries must be TraceRow", "$.trace_matrix")
            for key in row.symbol_keys:
                if key not in symbols:
                    raise _err(f"trace row references unknown symbol {key}",
                               "$.trace_matrix")
        for invariant in self.global_invariants:
            if not isinstance(invariant, GlobalInvariant):
                raise _err("invalid global invariant", "$.global_invariants")
            for key in invariant.applies_to:
                if key not in symbols:
                    raise _err(
                        f"invariant references unknown symbol {key}",
                        "$.global_invariants")
        keys = self.contract_keys()
        if len(set(keys)) != len(keys):
            raise _err("duplicate contract key", "$.global_invariants")
        # A class symbol must precede/precede-not its methods in qualname
        # space; methods are standalone function symbols whose qualname starts
        # with an existing class qualname.
        class_qualnames = {module.module + "." + symbol.qualname
                           for module in self.modules
                           for symbol in module.symbols if symbol.kind == "class"}
        for symbol in self.all_symbols():
            if "." in symbol.qualname:
                parent = symbol.qualname.rsplit(".", 1)[0]
                full = symbol.module + "." + parent
                if full not in class_qualnames and not any(
                        candidate.module == symbol.module
                        and candidate.qualname.startswith(parent + ".")
                        and candidate.kind == "class"
                        for candidate in self.all_symbols()):
                    raise _err(
                        f"qualname {symbol.qualname} has no class parent",
                        "$.symbols")

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "skeleton_key": self.skeleton_key,
            "language": self.language,
            "python_version": self.python_version,
            "modules": [module.to_dict() for module in self.modules],
            "global_invariants": [item.to_dict()
                                  for item in self.global_invariants],
            "trace_matrix": [row.to_dict() for row in self.trace_matrix],
            "unresolved_decisions": [dict(item)
                                      for item in self.unresolved_decisions],
        }

    @property
    def content_hash(self) -> str:
        return content_hash(self.content())

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        if self.envelope is not None:
            payload["envelope"] = self.envelope.to_dict()
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SkeletonIR":
        if not isinstance(raw, dict):
            raise _err("SkeletonIR must be an object", "$")
        known = {"schema_version", "envelope", "skeleton_key", "language",
                 "python_version", "modules", "global_invariants",
                 "trace_matrix", "unresolved_decisions"}
        unknown = set(raw) - known
        if unknown:
            raise _err(f"unknown SkeletonIR fields: {sorted(unknown)}", "$")
        return cls(
            schema_version=int(raw.get("schema_version", 1)),
            skeleton_key=raw.get("skeleton_key"),
            language=raw.get("language", "python"),
            python_version=raw.get("python_version", "3.12"),
            modules=tuple(ModuleIR.from_dict(item)
                          for item in raw.get("modules") or ()),
            global_invariants=tuple(
                GlobalInvariant.from_dict(item)
                for item in raw.get("global_invariants") or ()),
            trace_matrix=tuple(TraceRow.from_dict(item)
                               for item in raw.get("trace_matrix") or ()),
            unresolved_decisions=tuple(raw.get("unresolved_decisions") or ()),
            envelope=raw.get("envelope"),
        )

    def validate(self) -> "SkeletonIR":
        """Return self after re-running all constructors' checks."""
        self._validate_cross_references()
        return self
