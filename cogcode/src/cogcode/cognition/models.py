"""CognitionCandidate / ReviewReport / revision models (blueprint §4.1, §5)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Iterable

from ..domain.canonical import content_hash
from ..domain.envelope import Envelope
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.evidence import EvidenceKind, EvidenceRef
from ..domain.ids import concept_key_ok, require_concept_key

__all__ = [
    "Origin",
    "Provenance",
    "NodeStatus",
    "ScopeMode",
    "EdgeStrength",
    "FindingClass",
    "ReviewConclusion",
    "ManagedScope",
    "CognitionNode",
    "CognitionEdge",
    "Binding",
    "RequirementCoverage",
    "CognitionCandidate",
    "ReviewReport",
    "CognitionRevision",
    "REVIEW_RULES_VERSION",
    "BUDGETS",
]

REVIEW_RULES_VERSION = "cogcode-review-v1"
BUDGETS = {
    "max_nodes": 256,
    "max_edges": 1024,
    "max_evidence_per_node": 32,
    "max_total_evidence_bytes": 1_048_576,
    "max_open_questions": 32,
    "max_scope_entries": 64,
}


class Origin(StrEnum):
    GREENFIELD = "greenfield"
    BROWNFIELD = "brownfield"
    EVOLUTION = "evolution"


class Provenance(StrEnum):
    HUMAN_AUTHORED = "human_authored"
    SOURCE_OBSERVED = "source_observed"
    MODEL_INFERRED = "model_inferred"
    REVIEW_CONFIRMED = "review_confirmed"


class NodeStatus(StrEnum):
    ACTIVE = "active"
    DEPRECATED = "deprecated"


class ScopeMode(StrEnum):
    INDEX = "index"
    OBSERVE = "observe"
    EXCLUDE = "exclude"


class EdgeStrength(StrEnum):
    STRONG = "strong"
    WEAK = "weak"


class FindingClass(StrEnum):
    CONTEST = "CONTEST"
    ESCALATE = "ESCALATE"
    PROPOSE_FIX = "PROPOSE_FIX"
    DECLINE = "DECLINE"


class ReviewConclusion(StrEnum):
    """The report's conclusion; separate from per-finding classifications."""

    APPROVE = "APPROVE"
    CONTEST = "CONTEST"
    ESCALATE = "ESCALATE"
    PROPOSE_FIX = "PROPOSE_FIX"
    DECLINE = "DECLINE"


_PROVENANCE = {item.value for item in Provenance}
_STATUS = {item.value for item in NodeStatus}
_MODE = {item.value for item in ScopeMode}
_STRENGTH = {item.value for item in EdgeStrength}
_FINDING = {item.value for item in FindingClass}
_CONCLUSION = {item.value for item in ReviewConclusion}
_EDGE_KINDS = frozenset({
    "read_with", "modifies", "depends_on", "implements", "verifies", "related",
})
_BINDING_KINDS = frozenset({
    "realizes", "satisfies", "implements", "observes", "documents",
})
_BINDING_TARGET = re.compile(
    r"^(design:[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+"
    r"|code:[A-Za-z0-9_./-]+#[A-Za-z0-9_.:-]+"
    r"|database://[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)$")


def _err(message: str, path: str = "$") -> CogcodeError:
    return CogcodeError(ErrorCode.INVALID_CANDIDATE, message, path=path)


def _strings(value: object, path: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise _err("expected a list", path)
    result = tuple(value)
    if any(not isinstance(item, str) or (not allow_empty and not item.strip())
           for item in result):
        raise _err("expected non-empty strings", path)
    return result


def _evidence(value: object, path: str) -> tuple[EvidenceRef, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        raise _err("evidence must be a list", path)
    result = []
    for index, item in enumerate(value):
        if isinstance(item, EvidenceRef):
            result.append(item)
        elif isinstance(item, dict):
            result.append(EvidenceRef.from_dict(item))
        else:
            raise _err("evidence must be EvidenceRef objects", f"{path}[{index}]")
    return tuple(result)


def _text(value: object, path: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise _err("expected non-empty text", path)
    return value


@dataclass(frozen=True)
class ManagedScope:
    pattern: str
    mode: ScopeMode
    reason: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "mode", ScopeMode(self.mode))
        pattern = _text(self.pattern, "$.managed_scope.pattern")
        if pattern.startswith("/") or "\\" in pattern or "\x00" in pattern:
            raise _err("scope pattern must be a POSIX relative pattern",
                       "$.managed_scope.pattern")
        parts = pattern.split("/")
        if any(part in ("", ".", "..") for part in parts):
            raise _err("scope pattern has a non-canonical component",
                       "$.managed_scope.pattern")
        if len(pattern) > 512:
            raise _err("scope pattern is too long", "$.managed_scope.pattern")
        if not isinstance(self.reason, str):
            raise _err("scope reason must be text", "$.managed_scope.reason")
        object.__setattr__(self, "pattern", pattern)

    def to_dict(self) -> dict[str, str]:
        return {"pattern": self.pattern, "mode": self.mode.value,
                "reason": self.reason}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ManagedScope":
        if not isinstance(raw, dict):
            raise _err("scope entry must be an object", "$.managed_scope")
        return cls(pattern=raw.get("pattern"), mode=raw.get("mode"),
                   reason=raw.get("reason", ""))


@dataclass(frozen=True)
class CognitionNode:
    concept_key: str
    kind: str
    title: str
    responsibility: str
    relations: tuple[str, ...] = ()
    public_contract: dict[str, Any] = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    side_effects: tuple[str, ...] = ()
    provenance: Provenance = Provenance.MODEL_INFERRED
    confidence: float | None = None
    evidence: tuple[EvidenceRef, ...] = ()
    status: NodeStatus = NodeStatus.ACTIVE
    deprecated_by: str | None = None
    node_hash: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        require_concept_key(self.concept_key, "$.nodes.concept_key")
        _text(self.kind, "$.nodes.kind")
        _text(self.title, "$.nodes.title")
        _text(self.responsibility, "$.nodes.responsibility")
        object.__setattr__(self, "provenance", Provenance(self.provenance))
        object.__setattr__(self, "status", NodeStatus(self.status))
        object.__setattr__(self, "relations",
                           _strings(self.relations, "$.nodes.relations"))
        object.__setattr__(self, "constraints",
                           _strings(self.constraints, "$.nodes.constraints"))
        object.__setattr__(self, "side_effects",
                           _strings(self.side_effects, "$.nodes.side_effects"))
        object.__setattr__(self, "evidence",
                           _evidence(self.evidence, "$.nodes.evidence"))
        if not isinstance(self.public_contract, dict):
            raise _err("public_contract must be an object", "$.nodes.public_contract")
        if self.confidence is not None:
            if (isinstance(self.confidence, bool)
                    or not isinstance(self.confidence, (int, float))
                    or not 0.0 <= float(self.confidence) <= 1.0):
                raise _err("confidence must be in [0, 1]", "$.nodes.confidence")
            object.__setattr__(self, "confidence", float(self.confidence))
        if self.status is NodeStatus.DEPRECATED and not self.deprecated_by:
            raise _err("deprecated node needs deprecated_by",
                       "$.nodes.deprecated_by")
        if self.deprecated_by is not None:
            require_concept_key(self.deprecated_by, "$.nodes.deprecated_by")
        if len(self.constraints) != len(set(self.constraints)):
            raise _err("duplicate constraint", "$.nodes.constraints")
        if self.provenance is Provenance.SOURCE_OBSERVED:
            if not any(item.kind in (EvidenceKind.SOURCE, EvidenceKind.AST)
                       for item in self.evidence):
                raise _err("source_observed node needs source/AST evidence",
                           "$.nodes.evidence")
        if not self.node_hash:
            object.__setattr__(self, "node_hash", self.semantic_hash())

    def semantic_content(self) -> dict[str, Any]:
        """Semantic fields only: evidence positions are not node identity."""
        return {
            "concept_key": self.concept_key,
            "kind": self.kind,
            "title": self.title,
            "responsibility": self.responsibility,
            "relations": list(self.relations),
            "public_contract": self.public_contract,
            "constraints": list(self.constraints),
            "side_effects": list(self.side_effects),
            "provenance": self.provenance.value,
            "confidence": self.confidence,
            "status": self.status.value,
            "deprecated_by": self.deprecated_by,
        }

    def semantic_hash(self) -> str:
        return content_hash(self.semantic_content())

    def evidence_bytes(self) -> int:
        total = 0
        for item in self.evidence:
            if item.start_byte is not None and item.end_byte is not None:
                total += item.end_byte - item.start_byte
        return total

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.semantic_content(),
            "evidence": [item.to_dict() for item in self.evidence],
            "node_hash": self.node_hash,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "CognitionNode":
        if not isinstance(raw, dict):
            raise _err("node must be an object", "$.nodes")
        known = {"concept_key", "kind", "title", "responsibility", "relations",
                 "public_contract", "constraints", "side_effects", "provenance",
                 "confidence", "evidence", "status", "deprecated_by", "node_hash"}
        unknown = set(raw) - known
        if unknown:
            raise _err(f"unknown node fields: {sorted(unknown)}", "$.nodes")
        return cls(
            concept_key=raw.get("concept_key"), kind=raw.get("kind"),
            title=raw.get("title"), responsibility=raw.get("responsibility"),
            relations=tuple(raw.get("relations") or ()),
            public_contract=raw.get("public_contract") or {},
            constraints=tuple(raw.get("constraints") or ()),
            side_effects=tuple(raw.get("side_effects") or ()),
            provenance=raw.get("provenance", "model_inferred"),
            confidence=raw.get("confidence"),
            evidence=tuple(raw.get("evidence") or ()),
            status=raw.get("status", "active"),
            deprecated_by=raw.get("deprecated_by"),
        )


@dataclass(frozen=True)
class CognitionEdge:
    from_key: str
    to_key: str
    kind: str
    strength: EdgeStrength = EdgeStrength.STRONG
    evidence: tuple[EvidenceRef, ...] = ()
    reason: str = ""

    def __post_init__(self) -> None:
        require_concept_key(self.from_key, "$.edges.from")
        require_concept_key(self.to_key, "$.edges.to")
        if self.kind not in _EDGE_KINDS:
            raise _err(f"invalid edge kind: {self.kind}", "$.edges.kind")
        object.__setattr__(self, "strength", EdgeStrength(self.strength))
        object.__setattr__(self, "evidence",
                           _evidence(self.evidence, "$.edges.evidence"))
        if self.from_key == self.to_key and self.strength is EdgeStrength.STRONG:
            raise _err("self-loop strong relation", "$.edges")
        if self.strength is EdgeStrength.STRONG:
            if not self.evidence:
                raise _err("strong relation needs precise evidence",
                           "$.edges.evidence")
            if not self.reason.strip():
                raise _err("strong relation needs a reason", "$.edges.reason")

    def to_dict(self) -> dict[str, Any]:
        return {"from": self.from_key, "to": self.to_key, "kind": self.kind,
                "strength": self.strength.value,
                "evidence": [item.to_dict() for item in self.evidence],
                "reason": self.reason}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "CognitionEdge":
        if not isinstance(raw, dict):
            raise _err("edge must be an object", "$.edges")
        return cls(from_key=raw.get("from"), to_key=raw.get("to"),
                   kind=raw.get("kind"),
                   strength=raw.get("strength", "strong"),
                   evidence=tuple(raw.get("evidence") or ()),
                   reason=raw.get("reason", ""))


@dataclass(frozen=True)
class Binding:
    concept_key: str
    target: str
    binding_kind: str
    evidence: tuple[EvidenceRef, ...] = ()

    def __post_init__(self) -> None:
        require_concept_key(self.concept_key, "$.bindings.concept_key")
        if not isinstance(self.target, str) or not _BINDING_TARGET.fullmatch(
                self.target):
            raise _err("invalid binding target", "$.bindings.target")
        if self.binding_kind not in _BINDING_KINDS:
            raise _err("invalid binding_kind", "$.bindings.binding_kind")
        object.__setattr__(self, "evidence",
                           _evidence(self.evidence, "$.bindings.evidence"))

    def to_dict(self) -> dict[str, Any]:
        return {"concept_key": self.concept_key, "target": self.target,
                "binding_kind": self.binding_kind,
                "evidence": [item.to_dict() for item in self.evidence]}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Binding":
        if not isinstance(raw, dict):
            raise _err("binding must be an object", "$.bindings")
        return cls(concept_key=raw.get("concept_key"),
                   target=raw.get("target"),
                   binding_kind=raw.get("binding_kind"),
                   evidence=tuple(raw.get("evidence") or ()))


@dataclass(frozen=True)
class RequirementCoverage:
    requirement_id: str
    concept_key: str | None = None
    deferred_reason: str | None = None

    def __post_init__(self) -> None:
        _text(self.requirement_id, "$.requirement_coverage.requirement_id")
        if (self.concept_key is None) == (self.deferred_reason is None):
            raise _err("exactly one of concept_key/deferred_reason is required",
                       "$.requirement_coverage")
        if self.concept_key is not None:
            require_concept_key(self.concept_key,
                                "$.requirement_coverage.concept_key")
        if self.deferred_reason is not None:
            _text(self.deferred_reason,
                  "$.requirement_coverage.deferred_reason")

    def to_dict(self) -> dict[str, Any]:
        return {"requirement_id": self.requirement_id,
                "concept_key": self.concept_key,
                "deferred_reason": self.deferred_reason}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "RequirementCoverage":
        if not isinstance(raw, dict):
            raise _err("requirement coverage must be an object",
                       "$.requirement_coverage")
        return cls(requirement_id=raw.get("requirement_id"),
                   concept_key=raw.get("concept_key"),
                   deferred_reason=raw.get("deferred_reason"))


@dataclass(frozen=True)
class CognitionCandidate:
    envelope: Envelope
    origin: Origin
    map_key: str
    nodes: tuple[CognitionNode, ...]
    managed_scope: tuple[ManagedScope, ...]
    base_revision_id: str | None = None
    edges: tuple[CognitionEdge, ...] = ()
    bindings: tuple[Binding, ...] = ()
    open_questions: tuple[str, ...] = ()
    requirement_coverage: tuple[RequirementCoverage, ...] = ()
    diagnostics: tuple[dict[str, Any], ...] = ()
    author_context_id: str | None = None
    candidate_id: str | None = None
    candidate_hash: str = field(default="", compare=False)
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise _err("unsupported schema_version", "$.schema_version")
        if isinstance(self.envelope, dict):
            object.__setattr__(self, "envelope", Envelope.from_dict(self.envelope))
        if not isinstance(self.envelope, Envelope):
            raise _err("envelope is required", "$.envelope")
        object.__setattr__(self, "origin", Origin(self.origin))
        _text(self.map_key, "$.map_key")
        if not isinstance(self.map_key, str) or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", self.map_key):
            raise _err("invalid map_key", "$.map_key")
        object.__setattr__(self, "nodes", tuple(self.nodes))
        object.__setattr__(self, "managed_scope", tuple(self.managed_scope))
        object.__setattr__(self, "edges", tuple(self.edges))
        object.__setattr__(self, "bindings", tuple(self.bindings))
        object.__setattr__(self, "open_questions",
                           _strings(self.open_questions, "$.open_questions"))
        object.__setattr__(self, "requirement_coverage",
                           tuple(self.requirement_coverage))
        if not self.managed_scope:
            raise _err("managed_scope is required", "$.managed_scope")
        if not all(isinstance(item, ManagedScope) for item in self.managed_scope):
            raise _err("managed_scope entries must be ManagedScope",
                       "$.managed_scope")
        self.validate()

    # -- validation ------------------------------------------------------
    def node_map(self) -> dict[str, CognitionNode]:
        return {node.concept_key: node for node in self.nodes}

    def validate(self) -> "CognitionCandidate":
        if len(self.nodes) > BUDGETS["max_nodes"]:
            raise _err("node budget exceeded", "$.nodes")
        if len(self.edges) > BUDGETS["max_edges"]:
            raise _err("edge budget exceeded", "$.edges")
        if len(self.open_questions) > BUDGETS["max_open_questions"]:
            raise _err("open_question budget exceeded", "$.open_questions")
        if len(self.managed_scope) > BUDGETS["max_scope_entries"]:
            raise _err("scope budget exceeded", "$.managed_scope")
        keys = [node.concept_key for node in self.nodes]
        if len(set(keys)) != len(keys):
            raise _err("duplicate concept_key", "$.nodes")
        nodes = self.node_map()
        for node in self.nodes:
            if not isinstance(node, CognitionNode):
                raise _err("nodes must be CognitionNode objects", "$.nodes")
            for relation in node.relations:
                if relation not in nodes:
                    raise _err(f"node relation target missing: {relation}",
                               "$.nodes.relations")
                if relation == node.concept_key:
                    raise _err("node self relation", "$.nodes.relations")
            if node.deprecated_by is not None and node.deprecated_by not in nodes:
                raise _err("deprecated_by target missing", "$.nodes.deprecated_by")
            if len(node.evidence) > BUDGETS["max_evidence_per_node"]:
                raise _err("node evidence budget exceeded", "$.nodes.evidence")
            self._validate_scope_paths(node)
        total_evidence = sum(node.evidence_bytes() for node in self.nodes)
        if total_evidence > BUDGETS["max_total_evidence_bytes"]:
            raise _err("total evidence budget exceeded", "$.nodes.evidence")
        seen_edges: set[tuple[str, str, str]] = set()
        for edge in self.edges:
            if not isinstance(edge, CognitionEdge):
                raise _err("edges must be CognitionEdge objects", "$.edges")
            for key in (edge.from_key, edge.to_key):
                if key not in nodes:
                    raise _err(f"edge endpoint missing: {key}", "$.edges")
            marker = (edge.from_key, edge.to_key, edge.kind)
            if marker in seen_edges:
                raise _err("duplicate edge", "$.edges")
            seen_edges.add(marker)
        for binding in self.bindings:
            if not isinstance(binding, Binding):
                raise _err("bindings must be Binding objects", "$.bindings")
            if binding.concept_key not in nodes:
                raise _err("binding concept missing", "$.bindings.concept_key")
        if self.origin is Origin.GREENFIELD:
            covered = {item.concept_key for item in self.requirement_coverage
                       if item.concept_key is not None}
            for item in self.requirement_coverage:
                if not isinstance(item, RequirementCoverage):
                    raise _err("requirement coverage must be objects",
                               "$.requirement_coverage")
                if item.concept_key is not None and item.concept_key not in nodes:
                    raise _err("requirement coverage concept missing",
                               "$.requirement_coverage")
            if self.requirement_coverage and not covered and self.open_questions:
                raise _err("greenfield coverage has no mapped requirement",
                           "$.requirement_coverage")
        return self

    def _scope_mode_for(self, path: str) -> set[ScopeMode]:
        import fnmatch
        modes = set()
        for scope in self.managed_scope:
            if fnmatch.fnmatchcase(path, scope.pattern):
                modes.add(scope.mode)
        return modes

    def _validate_scope_paths(self, node: CognitionNode) -> None:
        if node.status is NodeStatus.DEPRECATED:
            return
        for item in node.evidence:
            if item.path is None:
                continue
            modes = self._scope_mode_for(item.path)
            if ScopeMode.EXCLUDE in modes and len(modes) == 1:
                raise _err(f"evidence under exclude scope: {item.path}",
                           "$.nodes.evidence")
            if len(modes) > 1:
                raise _err(f"evidence path matches conflicting scopes: {item.path}",
                           "$.managed_scope")
            if node.provenance is Provenance.SOURCE_OBSERVED:
                if ScopeMode.INDEX not in modes:
                    raise _err(
                        "source_observed evidence must be under an index scope",
                        "$.nodes.evidence")
        # A formal node that only has observe evidence is not source-observed.
        if node.provenance is Provenance.SOURCE_OBSERVED:
            for item in node.evidence:
                if item.path is not None:
                    modes = self._scope_mode_for(item.path)
                    if modes == {ScopeMode.OBSERVE}:
                        raise _err(
                            "observe scope cannot produce source_observed "
                            "responsibility", "$.nodes.provenance")

    # -- content ---------------------------------------------------------
    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "origin": self.origin.value,
            "map_key": self.map_key,
            "base_revision_id": self.base_revision_id,
            "managed_scope": [item.to_dict() for item in self.managed_scope],
            "nodes": [node.to_dict() for node in self.nodes],
            "edges": [edge.to_dict() for edge in self.edges],
            "bindings": [binding.to_dict() for binding in self.bindings],
            "open_questions": list(self.open_questions),
            "requirement_coverage": [item.to_dict()
                                     for item in self.requirement_coverage],
        }

    @property
    def content_hash(self) -> str:
        return content_hash(self.content())

    def with_hash(self) -> "CognitionCandidate":
        object.__setattr__(self, "candidate_hash", self.content_hash)
        return self

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        payload["envelope"] = self.envelope.to_dict()
        payload["diagnostics"] = list(self.diagnostics)
        if self.author_context_id is not None:
            payload["author_context_id"] = self.author_context_id
        if self.candidate_id is not None:
            payload["candidate_id"] = self.candidate_id
        if self.candidate_hash:
            payload["candidate_hash"] = self.candidate_hash
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "CognitionCandidate":
        if not isinstance(raw, dict):
            raise _err("candidate must be an object", "$")
        known = {"schema_version", "envelope", "origin", "map_key",
                 "base_revision_id", "managed_scope", "nodes", "edges",
                 "bindings", "open_questions", "requirement_coverage",
                 "diagnostics", "author_context_id", "candidate_id",
                 "candidate_hash"}
        unknown = set(raw) - known
        if unknown:
            raise _err(f"unknown candidate fields: {sorted(unknown)}", "$")
        candidate = cls(
            schema_version=int(raw.get("schema_version", 1)),
            envelope=raw.get("envelope"),
            origin=raw.get("origin"),
            map_key=raw.get("map_key"),
            base_revision_id=raw.get("base_revision_id"),
            managed_scope=tuple(ManagedScope.from_dict(item)
                                for item in raw.get("managed_scope") or ()),
            nodes=tuple(CognitionNode.from_dict(item)
                        for item in raw.get("nodes") or ()),
            edges=tuple(CognitionEdge.from_dict(item)
                        for item in raw.get("edges") or ()),
            bindings=tuple(Binding.from_dict(item)
                           for item in raw.get("bindings") or ()),
            open_questions=tuple(raw.get("open_questions") or ()),
            requirement_coverage=tuple(
                RequirementCoverage.from_dict(item)
                for item in raw.get("requirement_coverage") or ()),
            diagnostics=tuple(raw.get("diagnostics") or ()),
            author_context_id=raw.get("author_context_id"),
            candidate_id=raw.get("candidate_id"),
        ).with_hash()
        return candidate


@dataclass(frozen=True)
class ReviewFinding:
    finding_id: str
    classification: FindingClass
    summary: str
    concept_key: str | None = None

    def __post_init__(self) -> None:
        _text(self.finding_id, "$.findings.finding_id")
        object.__setattr__(self, "classification",
                           FindingClass(self.classification))
        _text(self.summary, "$.findings.summary")
        if self.concept_key is not None:
            require_concept_key(self.concept_key, "$.findings.concept_key")

    def to_dict(self) -> dict[str, Any]:
        result = {"finding_id": self.finding_id,
                  "classification": self.classification.value,
                  "summary": self.summary}
        if self.concept_key is not None:
            result["concept_key"] = self.concept_key
        return result

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ReviewFinding":
        if not isinstance(raw, dict):
            raise _err("finding must be an object", "$.findings")
        return cls(finding_id=raw.get("finding_id"),
                   classification=raw.get("classification"),
                   summary=raw.get("summary"),
                   concept_key=raw.get("concept_key"))


@dataclass(frozen=True)
class ReviewReport:
    candidate_id: str
    candidate_hash: str
    reviewer_context_id: str
    decision: ReviewConclusion
    findings: tuple[ReviewFinding, ...]
    persona_hash: str
    prompt_hash: str
    input_hash: str
    output_hash: str
    report_id: str = ""
    report_hash: str = field(default="", compare=False)
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise _err("unsupported schema_version", "$.schema_version")
        for name in ("candidate_id", "candidate_hash", "reviewer_context_id",
                     "persona_hash", "prompt_hash", "input_hash", "output_hash"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value:
                raise _err(f"missing {name}", f"$.{name}")
        object.__setattr__(self, "decision", ReviewConclusion(self.decision))
        object.__setattr__(self, "findings", tuple(self.findings))
        classes = {item.classification for item in self.findings}
        if self.decision is ReviewConclusion.APPROVE:
            blocking = classes & {FindingClass.CONTEST, FindingClass.ESCALATE,
                                  FindingClass.PROPOSE_FIX}
            if blocking:
                raise _err("APPROVE cannot carry blocking findings",
                           "$.decision")
        elif self.decision is ReviewConclusion.PROPOSE_FIX:
            if FindingClass.PROPOSE_FIX not in classes:
                raise _err("PROPOSE_FIX needs a PROPOSE_FIX finding",
                           "$.findings")
        elif self.decision is ReviewConclusion.CONTEST:
            if FindingClass.CONTEST not in classes:
                raise _err("CONTEST needs a CONTEST finding", "$.findings")
        elif self.decision is ReviewConclusion.ESCALATE:
            if FindingClass.ESCALATE not in classes:
                raise _err("ESCALATE needs an ESCALATE finding", "$.findings")
        elif self.decision is ReviewConclusion.DECLINE:
            if classes and FindingClass.DECLINE not in classes:
                raise _err("DECLINE needs a DECLINE finding", "$.findings")
        if not self.report_id:
            object.__setattr__(self, "report_id", self.content_hash)
        if not self.report_hash:
            object.__setattr__(self, "report_hash", self.content_hash)

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "candidate_id": self.candidate_id,
            "candidate_hash": self.candidate_hash,
            "reviewer_context_id": self.reviewer_context_id,
            "decision": self.decision.value,
            "findings": [item.to_dict() for item in self.findings],
            "persona_hash": self.persona_hash,
            "prompt_hash": self.prompt_hash,
            "input_hash": self.input_hash,
            "output_hash": self.output_hash,
        }

    @property
    def content_hash(self) -> str:
        return content_hash(self.content())

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        payload["report_id"] = self.report_id
        payload["report_hash"] = self.report_hash
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ReviewReport":
        if not isinstance(raw, dict):
            raise _err("review report must be an object", "$")
        return cls(
            candidate_id=raw.get("candidate_id"),
            candidate_hash=raw.get("candidate_hash"),
            reviewer_context_id=raw.get("reviewer_context_id"),
            decision=raw.get("decision"),
            findings=tuple(ReviewFinding.from_dict(item)
                           for item in raw.get("findings") or ()),
            persona_hash=raw.get("persona_hash"),
            prompt_hash=raw.get("prompt_hash"),
            input_hash=raw.get("input_hash"),
            output_hash=raw.get("output_hash"),
            report_id=raw.get("report_id", ""),
        )


@dataclass(frozen=True)
class CognitionRevision:
    revision_id: str
    project_id: str
    revision_no: int
    candidate_id: str
    review_report_id: str
    decision_record_id: str
    content: dict[str, Any]
    status: str = "approved"
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.status not in ("draft", "approved", "superseded"):
            raise _err("invalid revision status", "$.status")
        if self.schema_version != 1:
            raise _err("unsupported schema_version", "$.schema_version")
        if not isinstance(self.content, dict):
            raise _err("revision content must be an object", "$.content")
        if self.revision_no < 1:
            raise _err("revision_no must be positive", "$.revision_no")

    @property
    def content_hash(self) -> str:
        return content_hash(self.content)

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": self.schema_version,
                "revision_id": self.revision_id,
                "project_id": self.project_id,
                "revision_no": self.revision_no,
                "candidate_id": self.candidate_id,
                "review_report_id": self.review_report_id,
                "decision_record_id": self.decision_record_id,
                "content": self.content,
                "status": self.status}
