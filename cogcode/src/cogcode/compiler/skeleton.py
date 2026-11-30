"""Stage B compiler: approved design + cognition -> SkeletonIR (§6.1)."""
from __future__ import annotations

import sys
from typing import Any

from ..cognition.models import CognitionCandidate, CognitionRevision
from ..domain.errors import CogcodeError, ErrorCode
from ..skeleton.ir import SkeletonIR
from .design import DesignCandidate

__all__ = ["compile_skeleton"]


def _err(message: str, path: str = "$", **details: Any) -> CogcodeError:
    return CogcodeError(ErrorCode.INVALID_CANDIDATE, message, path=path,
                        details=details or None)


def _design_content(design: DesignCandidate | dict[str, Any]) -> tuple[str, DesignCandidate]:
    if isinstance(design, DesignCandidate):
        return "approved", design
    if isinstance(design, dict):
        status = design.get("status", "approved")
        content = design.get("content", design)
        if isinstance(content, DesignCandidate):
            return status, content
        return status, DesignCandidate.from_dict(content)
    raise _err("unsupported design value", "$.design")


def _cognition_content(cognition: CognitionCandidate | CognitionRevision
                       | dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if isinstance(cognition, CognitionRevision):
        return cognition.status, cognition.content
    if isinstance(cognition, CognitionCandidate):
        return "approved", cognition.content()
    if isinstance(cognition, dict):
        status = cognition.get("status", "approved")
        content = cognition.get("content", cognition)
        if not isinstance(content, dict):
            raise _err("cognition content must be an object", "$.cognition")
        return status, content
    raise _err("unsupported cognition value", "$.cognition")


def _is_import_allowed(module_name: str, identifier: str,
                       design_module) -> bool:
    if identifier == module_name:
        return True
    root = identifier.split(".")[0]
    if root in sys.stdlib_module_names:
        return True
    if identifier in design_module.allowed_dependencies:
        return True
    # A submodule of an approved dependency is allowed.
    return any(identifier.startswith(dep + ".")
               or dep.startswith(identifier + ".")
               for dep in design_module.allowed_dependencies)


def compile_skeleton(design: DesignCandidate | dict[str, Any],
                     cognition: CognitionCandidate | CognitionRevision
                     | dict[str, Any],
                     proposal: SkeletonIR | dict[str, Any]) -> SkeletonIR:
    design_status, design_candidate = _design_content(design)
    if design_status != "approved":
        raise CogcodeError(ErrorCode.STATE_CONFLICT,
                           "skeleton compilation requires approved design",
                           path="$.design")
    cognition_status, cognition_content = _cognition_content(cognition)
    if cognition_status != "approved":
        raise CogcodeError(ErrorCode.STATE_CONFLICT,
                           "skeleton compilation requires approved cognition",
                           path="$.cognition")
    ir = proposal if isinstance(proposal, SkeletonIR) else SkeletonIR.from_dict(proposal)
    if ir.unresolved_decisions:
        raise _err("skeleton has unresolved decisions",
                   "$.unresolved_decisions")
    design_modules = {module.module: module for module in design_candidate.modules}
    for module in ir.modules:
        design_module = design_modules.get(module.module)
        if design_module is None:
            raise _err(f"module is not in the approved design: {module.module}",
                       "$.modules")
        if module.path != design_module.path:
            raise _err(
                f"module path differs from design: {module.module}",
                "$.modules.path",
            )
        for identifier in module.allowed_imports:
            if not _is_import_allowed(module.module, identifier, design_module):
                raise _err(
                    f"import {identifier} is not allowed for {module.module}",
                    "$.modules.allowed_imports",
                )
        if module.path not in module.write_scope:
            raise _err(f"module path is outside write_scope: {module.module}",
                       "$.modules.write_scope")
    nodes = {node.get("concept_key"): node
             for node in cognition_content.get("nodes") or []}
    active = {key: node for key, node in nodes.items()
              if node.get("status") == "active"}
    skeleton_symbols = {symbol.symbol_key: symbol for symbol in ir.all_symbols()}
    skeleton_contracts = set(ir.contract_keys())
    traced: set[str] = set()
    for row in ir.trace_matrix:
        if row.concept_key not in nodes:
            raise _err(f"trace row has unknown concept: {row.concept_key}",
                       "$.trace_matrix")
        traced.add(row.concept_key)
        for key in row.symbol_keys:
            if key not in skeleton_symbols:
                raise _err(f"trace row has unknown symbol: {key}",
                           "$.trace_matrix")
        if not row.symbol_keys and not design_candidate.is_deferred(row.concept_key):
            raise _err(f"trace row has no public symbol: {row.concept_key}",
                       "$.trace_matrix")
    deferred = {item.concept_key for item in design_candidate.deferred}
    for key, node in active.items():
        design_rows = design_candidate.rows_for(key)
        if not design_rows and key not in deferred:
            raise _err(f"design does not cover concept: {key}",
                       "$.trace_matrix")
        if design_rows and key not in traced and key not in deferred:
            raise _err(f"skeleton trace misses concept: {key}",
                       "$.trace_matrix")
        contract = node.get("public_contract") or {}
        if contract and key not in deferred:
            public_keys = [symbol_key for symbol_key in {
                item for row in ir.trace_matrix if row.concept_key == key
                for item in row.symbol_keys}
                if skeleton_symbols[symbol_key].kind == "function"
                and not skeleton_symbols[symbol_key].private]
            if not public_keys:
                raise _err(f"public contract has no public function symbol: {key}",
                           "$.trace_matrix")
        for design_row in design_rows:
            for symbol_key in design_row.symbol_keys:
                if symbol_key not in skeleton_symbols:
                    raise _err(
                        f"design symbol missing from skeleton: {symbol_key}",
                        "$.trace_matrix",
                    )
            for contract_key in design_row.contract_keys:
                if contract_key not in skeleton_contracts:
                    raise _err(
                        f"design contract missing from skeleton: {contract_key}",
                        "$.trace_matrix",
                    )
            if design_row.constraints and not design_row.contract_keys:
                raise _err(
                    f"constraint-bearing design row has no contract key "
                    f"({design_row.concept_key})",
                    "$.trace_matrix",
                )
    if design_candidate.unresolved_decisions:
        raise _err("design has unresolved decisions",
                   "$.unresolved_decisions")
    return ir
