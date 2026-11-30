"""Analysis wire models (blueprint §4.4, §8).

These are the normalized projections accepted by the Result Writer.  The raw
Sitting Duck tree lives in DuckDB; only evidence nodes and normalized entities
cross into PostgreSQL.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Iterable

from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode
from ..skeleton.signature import Signature, signature_hash

__all__ = [
    "FileStatus",
    "ExtractorStatus",
    "Confidence",
    "RawNode",
    "Definition",
    "NormalizedEntity",
    "NormalizedEdge",
    "FileAnalysis",
    "AnalysisResultBundle",
    "contract_check",
]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class FileStatus(StrEnum):
    PARSED = "parsed"
    SYNTAX_ERROR = "syntax_error"
    ANALYZER_ERROR = "analyzer_error"
    TOO_LARGE = "too_large"
    EMPTY = "empty"
    SKIPPED = "skipped"


class ExtractorStatus(StrEnum):
    AGREED = "agreed"
    CPYTHON_ONLY = "cpython_only"
    SITTING_DUCK_ONLY = "sitting_duck_only"
    DISAGREED = "disagreed"
    UNKNOWN = "unknown"


class Confidence(StrEnum):
    SYNTACTIC = "syntactic"
    RESOLVED = "resolved"
    INFERRED = "inferred"
    UNRESOLVED = "unresolved"
    OBSERVED = "observed"


@dataclass(frozen=True)
class RawNode:
    analysis_run_id: str
    path: str
    blob_sha256: str
    node_id: str
    parent_id: str | None
    type: str
    semantic_type: int | None = None
    name: str | None = None
    qualified_name: str | None = None
    scope: Any = None
    start_line: int | None = None
    end_line: int | None = None
    start_column: int | None = None
    end_column: int | None = None
    start_byte: int | None = None
    end_byte: int | None = None
    depth: int | None = None
    sibling_index: int | None = None

    def as_row(self) -> tuple:
        return (
            self.analysis_run_id, self.path, self.blob_sha256, self.node_id,
            self.parent_id, self.type, self.semantic_type, self.name,
            self.qualified_name, _jsonish(self.scope), self.start_line,
            self.end_line, self.start_column, self.end_column,
            self.start_byte, self.end_byte, self.depth, self.sibling_index,
        )


def _jsonish(value: Any) -> Any:
    return value


@dataclass(frozen=True)
class Definition:
    semantic_key: str
    module: str
    qualname: str
    kind: str
    path: str
    occurrence: int
    ambiguous: bool
    start_byte: int
    end_byte: int
    lineno: int
    signature: Signature | None = None
    extractor_status: ExtractorStatus = ExtractorStatus.UNKNOWN

    @property
    def signature_hash(self) -> str | None:
        return None if self.signature is None else signature_hash(self.signature)


@dataclass(frozen=True)
class NormalizedEntity:
    analysis_run_id: str
    snapshot_id: str
    path: str
    blob_sha256: str
    semantic_key: str
    occurrence_index: int
    match_ambiguous: bool
    kind: str
    signature_hash: str | None
    body_hash: str | None
    extractor_status: ExtractorStatus
    start_byte: int
    end_byte: int
    signature_json: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        result = {
            "analysis_run_id": self.analysis_run_id,
            "snapshot_id": self.snapshot_id,
            "path": self.path,
            "blob_sha256": self.blob_sha256,
            "semantic_key": self.semantic_key,
            "occurrence_index": self.occurrence_index,
            "match_ambiguous": self.match_ambiguous,
            "kind": self.kind,
            "signature_hash": self.signature_hash,
            "body_hash": self.body_hash,
            "extractor_status": self.extractor_status.value,
            "start_byte": self.start_byte,
            "end_byte": self.end_byte,
        }
        if self.signature_json is not None:
            result["signature_json"] = self.signature_json
        return result


@dataclass(frozen=True)
class NormalizedEdge:
    analysis_run_id: str
    snapshot_id: str
    source_semantic_key: str | None
    callsite_node_key: str
    target_semantic_key: str | None
    candidate_keys: tuple[str, ...]
    confidence: Confidence
    reason: str | None
    evidence_json: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "analysis_run_id": self.analysis_run_id,
            "snapshot_id": self.snapshot_id,
            "source_semantic_key": self.source_semantic_key,
            "callsite_node_key": self.callsite_node_key,
            "target_semantic_key": self.target_semantic_key,
            "candidate_keys": list(self.candidate_keys),
            "confidence": self.confidence.value,
            "reason": self.reason,
            "evidence_json": self.evidence_json,
        }


@dataclass(frozen=True)
class FileAnalysis:
    path: str
    blob_sha256: str
    status: FileStatus
    raw_nodes: int
    entities: tuple[Definition, ...]
    diagnostics: tuple[dict[str, Any], ...] = ()
    content: str | None = None

    @property
    def parsed(self) -> bool:
        return self.status is FileStatus.PARSED


@dataclass(frozen=True)
class AnalysisResultBundle:
    analysis_run_id: str
    run_key: str
    snapshot_id: str
    snapshot_hash: str
    config_hash: str
    toolchain: dict[str, Any]
    files: tuple[dict[str, Any], ...]
    entities: tuple[NormalizedEntity, ...]
    evidence_nodes: tuple[dict[str, Any], ...]
    edges: tuple[NormalizedEdge, ...]
    structural_checks: tuple[dict[str, Any], ...] = ()
    diagnostics: tuple[dict[str, Any], ...] = ()
    raw_artifact: dict[str, Any] | None = None
    schema_version: int = 1
    stats: dict[str, int] = field(default_factory=dict)

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "analysis_run_id": self.analysis_run_id,
            "run_key": self.run_key,
            "snapshot_id": self.snapshot_id,
            "snapshot_hash": self.snapshot_hash,
            "config_hash": self.config_hash,
            "toolchain": self.toolchain,
            "raw_artifact": self.raw_artifact,
            "files": list(self.files),
            "entities": [item.to_dict() for item in self.entities],
            "evidence_nodes": list(self.evidence_nodes),
            "edges": [item.to_dict() for item in self.edges],
            "structural_checks": list(self.structural_checks),
            "diagnostics": list(self.diagnostics),
            "stats": self.stats,
        }

    @property
    def bundle_sha256(self) -> str:
        return content_hash(self.content())

    def validate(self) -> "AnalysisResultBundle":
        """Validate counts, file coverage and bundle-local identities.

        Cross-object (PG) validation belongs to the Result Writer; this method
        only enforces the package's internal consistency.
        """
        paths = [row.get("path") for row in self.files]
        if len(set(paths)) != len(paths):
            raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                               "duplicate file path", path="$.files")
        if any(not isinstance(path, str) or not path for path in paths):
            raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                               "file path must be non-empty", path="$.files")
        expected_stats = {
            "files": len(self.files),
            "entities": len(self.entities),
            "edges": len(self.edges),
        }
        if self.stats and any(self.stats.get(key) != value
                              for key, value in expected_stats.items()):
            raise CogcodeError(
                ErrorCode.RESULT_BUNDLE_INVALID,
                "stats do not match array lengths",
                path="$.stats",
                details={"expected": expected_stats, "actual": self.stats},
            )
        seen_keys: set[tuple[str, int]] = set()
        for entity in self.entities:
            key = (entity.semantic_key, entity.occurrence_index)
            if key in seen_keys:
                raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                                   "duplicate entity occurrence",
                                   path=f"$.entities[{key!r}]")
            seen_keys.add(key)
            if entity.path not in paths:
                raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                                   "entity path missing from file list",
                                   path="$.entities")
            if not _HEX64.fullmatch(entity.blob_sha256):
                raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                                   "invalid entity blob hash", path="$.entities")
        for row in self.files:
            if row.get("blob_sha256") and not _HEX64.fullmatch(row["blob_sha256"]):
                raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                                   "invalid file blob hash", path="$.files")
        return self

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        payload["bundle_sha256"] = self.bundle_sha256
        return payload


def contract_check(subject_key: str, status: str, reason: str,
                   evidence: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    return {
        "result_kind": "structural",
        "subject_key": subject_key,
        "status": status,
        "reason": reason,
        "evidence": list(evidence),
    }


def hash_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()
