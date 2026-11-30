"""Stage A compiler: approved cognition -> design candidate (§6.1)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable

from ..cognition.models import CognitionCandidate, CognitionRevision, NodeStatus
from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import contract_key_ok, validate_relative_path

__all__ = [
    "DesignSection",
    "DesignModule",
    "DesignTraceRow",
    "DesignDeferral",
    "DesignCandidate",
    "compile_design",
]

_SECTION_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}").fullmatch


def _err(message: str, path: str = "$") -> CogcodeError:
    return CogcodeError(ErrorCode.INVALID_CANDIDATE, message, path=path)


def _strings(value: object, path: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)) or any(
            not isinstance(item, str) or not item for item in value):
        raise _err("expected non-empty strings", path)
    return tuple(value)


@dataclass(frozen=True)
class DesignSection:
    section_key: str
    title: str
    module: str | None
    content: dict[str, Any]

    def __post_init__(self) -> None:
        if not _SECTION_KEY(self.section_key):
            raise _err("invalid section_key", "$.sections.section_key")
        if not isinstance(self.title, str) or not self.title.strip():
            raise _err("empty section title", "$.sections.title")
        if self.module is not None and (not isinstance(self.module, str)
                                        or not self.module):
            raise _err("invalid section module", "$.sections.module")
        if not isinstance(self.content, dict):
            raise _err("section content must be an object", "$.sections.content")

    def to_dict(self) -> dict[str, Any]:
        return {"section_key": self.section_key, "title": self.title,
                "module": self.module, "content": self.content}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DesignSection":
        if not isinstance(raw, dict):
            raise _err("section must be an object", "$.sections")
        return cls(section_key=raw.get("section_key"), title=raw.get("title"),
                   module=raw.get("module"), content=raw.get("content") or {})


@dataclass(frozen=True)
class DesignModule:
    module: str
    path: str
    responsibility_concepts: tuple[str, ...] = ()
    allowed_dependencies: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.module, str) or not self.module:
            raise _err("empty module name", "$.modules.module")
        try:
            object.__setattr__(self, "path",
                               validate_relative_path(self.path, path="$.modules.path"))
        except ValueError as exc:
            raise _err(str(exc), "$.modules.path") from None
        if not self.path.endswith(".py"):
            raise _err("module path must end with .py", "$.modules.path")
        object.__setattr__(self, "responsibility_concepts",
                           _strings(self.responsibility_concepts,
                                    "$.modules.responsibility_concepts"))
        object.__setattr__(self, "allowed_dependencies",
                           _strings(self.allowed_dependencies,
                                    "$.modules.allowed_dependencies"))

    def to_dict(self) -> dict[str, Any]:
        return {"module": self.module, "path": self.path,
                "responsibility_concepts": list(self.responsibility_concepts),
                "allowed_dependencies": list(self.allowed_dependencies)}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DesignModule":
        if not isinstance(raw, dict):
            raise _err("module must be an object", "$.modules")
        return cls(module=raw.get("module"), path=raw.get("path"),
                   responsibility_concepts=tuple(
                       raw.get("responsibility_concepts") or ()),
                   allowed_dependencies=tuple(
                       raw.get("allowed_dependencies") or ()))


@dataclass(frozen=True)
class DesignTraceRow:
    concept_key: str
    design_section: str
    module: str
    symbol_keys: tuple[str, ...] = ()
    contract_keys: tuple[str, ...] = ()
    constraints: tuple[str, ...] = ()
    check_mode: str = "test"

    def __post_init__(self) -> None:
        if not contract_key_ok(self.concept_key):
            raise _err("invalid concept_key", "$.trace_matrix")
        if not _SECTION_KEY(self.design_section):
            raise _err("invalid design_section", "$.trace_matrix")
        if not isinstance(self.module, str) or not self.module:
            raise _err("invalid trace module", "$.trace_matrix")
        if self.check_mode not in {"ast", "test", "runtime", "manual",
                                   "ast+test"}:
            raise _err("invalid check_mode", "$.trace_matrix")

    def to_dict(self) -> dict[str, Any]:
        return {"concept_key": self.concept_key,
                "design_section": self.design_section,
                "module": self.module,
                "symbol_keys": list(self.symbol_keys),
                "contract_keys": list(self.contract_keys),
                "constraints": list(self.constraints),
                "check_mode": self.check_mode}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DesignTraceRow":
        if not isinstance(raw, dict):
            raise _err("trace row must be an object", "$.trace_matrix")
        return cls(concept_key=raw.get("concept_key"),
                   design_section=raw.get("design_section"),
                   module=raw.get("module"),
                   symbol_keys=tuple(raw.get("symbol_keys") or ()),
                   contract_keys=tuple(raw.get("contract_keys") or ()),
                   constraints=tuple(raw.get("constraints") or ()),
                   check_mode=raw.get("check_mode", "test"))


@dataclass(frozen=True)
class DesignDeferral:
    concept_key: str
    reason: str

    def __post_init__(self) -> None:
        if not contract_key_ok(self.concept_key):
            raise _err("invalid deferred concept_key", "$.deferred")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise _err("deferral needs a reason", "$.deferred.reason")

    def to_dict(self) -> dict[str, str]:
        return {"concept_key": self.concept_key, "reason": self.reason}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DesignDeferral":
        if not isinstance(raw, dict):
            raise _err("deferral must be an object", "$.deferred")
        return cls(concept_key=raw.get("concept_key"), reason=raw.get("reason"))


@dataclass(frozen=True)
class DesignCandidate:
    design_key: str
    sections: tuple[DesignSection, ...]
    modules: tuple[DesignModule, ...]
    trace_matrix: tuple[DesignTraceRow, ...]
    deferred: tuple[DesignDeferral, ...] = ()
    unresolved_decisions: tuple[dict[str, Any], ...] = ()
    module_assignments: dict[str, str] = field(default_factory=dict)
    diagnostics: tuple[dict[str, Any], ...] = ()
    content_hash: str = field(default="", compare=False)
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise _err("unsupported schema_version", "$.schema_version")
        if not _SECTION_KEY(self.design_key):
            raise _err("invalid design_key", "$.design_key")
        section_keys = [item.section_key for item in self.sections]
        if len(set(section_keys)) != len(section_keys):
            raise _err("duplicate section_key", "$.sections")
        module_names = [item.module for item in self.modules]
        if len(set(module_names)) != len(module_names):
            raise _err("duplicate module", "$.modules")
        for item in self.modules:
            for dependency in item.allowed_dependencies:
                if dependency not in module_names:
                    raise _err(f"unknown dependency: {dependency}", "$.modules")
        self._validate_dag(module_names, self.modules)
        for row in self.trace_matrix:
            if row.design_section not in section_keys:
                raise _err("trace row references unknown section",
                           "$.trace_matrix")
            if row.module not in module_names:
                raise _err("trace row references unknown module", "$.trace_matrix")
        for key, module in self.module_assignments.items():
            if not contract_key_ok(key):
                raise _err("invalid module assignment key",
                           "$.module_assignments")
            if module not in module_names:
                raise _err("module assignment targets unknown module",
                           "$.module_assignments")
        if not self.content_hash:
            object.__setattr__(self, "content_hash", self.compute_hash())

    @staticmethod
    def _validate_dag(names: Iterable[str],
                      modules: tuple[DesignModule, ...]) -> None:
        graph = {module.module: tuple(module.allowed_dependencies)
                 for module in modules}
        visiting: set[str] = set()
        done: set[str] = set()

        def visit(name: str) -> None:
            if name in done:
                return
            if name in visiting:
                raise _err("module dependency cycle", "$.modules")
            visiting.add(name)
            for dependency in graph.get(name, ()):
                visit(dependency)
            visiting.remove(name)
            done.add(name)

        for name in names:
            visit(name)

    def compute_hash(self) -> str:
        return content_hash(self.content())

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "design_key": self.design_key,
            "sections": [item.to_dict() for item in self.sections],
            "modules": [item.to_dict() for item in self.modules],
            "trace_matrix": [item.to_dict() for item in self.trace_matrix],
            "deferred": [item.to_dict() for item in self.deferred],
            "unresolved_decisions": [dict(item)
                                     for item in self.unresolved_decisions],
            "module_assignments": dict(self.module_assignments),
        }

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        payload["diagnostics"] = list(self.diagnostics)
        payload["content_hash"] = self.content_hash
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "DesignCandidate":
        if not isinstance(raw, dict):
            raise _err("design candidate must be an object", "$")
        known = {"schema_version", "design_key", "sections", "modules",
                 "trace_matrix", "deferred", "unresolved_decisions",
                 "module_assignments", "diagnostics", "content_hash"}
        unknown = set(raw) - known
        if unknown:
            raise _err(f"unknown design fields: {sorted(unknown)}", "$")
        return cls(
            schema_version=int(raw.get("schema_version", 1)),
            design_key=raw.get("design_key"),
            sections=tuple(DesignSection.from_dict(item)
                           for item in raw.get("sections") or ()),
            modules=tuple(DesignModule.from_dict(item)
                          for item in raw.get("modules") or ()),
            trace_matrix=tuple(DesignTraceRow.from_dict(item)
                               for item in raw.get("trace_matrix") or ()),
            deferred=tuple(DesignDeferral.from_dict(item)
                           for item in raw.get("deferred") or ()),
            unresolved_decisions=tuple(raw.get("unresolved_decisions") or ()),
            module_assignments=dict(raw.get("module_assignments") or {}),
            diagnostics=tuple(raw.get("diagnostics") or ()),
        )

    def rows_for(self, concept_key: str) -> tuple[DesignTraceRow, ...]:
        return tuple(row for row in self.trace_matrix
                     if row.concept_key == concept_key)

    def is_deferred(self, concept_key: str) -> bool:
        return any(item.concept_key == concept_key for item in self.deferred)


def _cognition_content(cognition: CognitionCandidate | CognitionRevision
                       | dict[str, Any]) -> tuple[str, dict[str, Any], str]:
    """Return ``(status, content, revision_id)`` for the supported forms."""
    if isinstance(cognition, CognitionRevision):
        return cognition.status, cognition.content, cognition.revision_id
    if isinstance(cognition, CognitionCandidate):
        return "approved", cognition.content(), cognition.content_hash
    if isinstance(cognition, dict):
        status = cognition.get("status", "approved")
        content = cognition.get("content")
        if content is None:
            content = cognition
        if not isinstance(content, dict):
            raise _err("cognition content must be an object", "$.cognition")
        return status, content, cognition.get("revision_id", "candidate")
    raise _err("unsupported cognition value", "$.cognition")


def compile_design(cognition: CognitionCandidate | CognitionRevision
                   | dict[str, Any],
                   proposal: DesignCandidate | dict[str, Any]) -> DesignCandidate:
    status, content, _revision = _cognition_content(cognition)
    if status != "approved":
        raise CogcodeError(ErrorCode.STATE_CONFLICT,
                           "design compilation requires approved cognition",
                           path="$.cognition")
    candidate = (proposal if isinstance(proposal, DesignCandidate)
                 else DesignCandidate.from_dict(proposal))
    nodes = content.get("nodes") or []
    active = [node for node in nodes if node.get("status") == "active"]
    for node in active:
        key = node.get("concept_key")
        if candidate.is_deferred(key):
            continue
        rows = candidate.rows_for(key)
        if not rows and not candidate.is_deferred(key):
            raise CogcodeError(
                ErrorCode.INVALID_CANDIDATE,
                f"uncovered cognition: {key}",
                path="$.trace_matrix",
                details={"concept_key": key},
            )
        contract = node.get("public_contract") or {}
        if contract and not rows and not candidate.is_deferred(key):
            raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                               f"uncovered public contract for {key}",
                               path="$.trace_matrix")
        constraints = node.get("constraints") or []
        covered_constraints = {item for row in rows
                               for item in row.constraints}
        for constraint in constraints:
            if constraint not in covered_constraints:
                raise CogcodeError(
                    ErrorCode.INVALID_CANDIDATE,
                    f"constraint has no verification/runtime guard: {key}",
                    path="$.trace_matrix",
                    details={"concept_key": key, "constraint": constraint},
                )
        assignment = candidate.module_assignments.get(key)
        if assignment is not None and not any(
                row.module == assignment for row in rows):
            raise CogcodeError(
                ErrorCode.INVALID_CANDIDATE,
                f"module assignment disagrees with trace rows: {key}",
                path="$.module_assignments",
            )
    if candidate.unresolved_decisions:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "design has unresolved decisions",
                           path="$.unresolved_decisions")
    return candidate
