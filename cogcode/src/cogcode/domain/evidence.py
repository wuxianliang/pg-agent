"""Typed evidence references (blueprint §3.1).

An evidence reference is a resolvable identity, never a free-text quote.  The
``evidence_id`` is the content hash of the identity fields, so two references
that differ in byte range, node key or testcase ID are different objects.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field, fields
from enum import StrEnum
from typing import Any

from .canonical import content_hash
from .errors import CogcodeError, ErrorCode
from .ids import validate_relative_path

__all__ = ["EvidenceKind", "EvidenceRef"]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


class EvidenceKind(StrEnum):
    SOURCE = "source"
    AST = "ast"
    TEST = "test"
    DESIGN = "design"
    HUMAN_DECISION = "human_decision"
    RUNTIME = "runtime"


def _is_hex(value: object) -> bool:
    return isinstance(value, str) and bool(_HEX64.fullmatch(value))


def _uuid_text(value: object) -> str | None:
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        return None


@dataclass(frozen=True)
class EvidenceRef:
    kind: EvidenceKind
    snapshot_id: str | None = None
    path: str | None = None
    blob_sha256: str | None = None
    start_byte: int | None = None
    end_byte: int | None = None
    analysis_run_id: str | None = None
    node_key: str | None = None
    verification_run_id: str | None = None
    testcase_id: str | None = None
    decision_record_id: str | None = None
    document_revision_id: str | None = None
    section_key: str | None = None
    content_sha256: str | None = None
    runtime_run_id: str | None = None
    quote_sha256: str | None = None
    evidence_id: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "kind", EvidenceKind(self.kind))
        for name in ("snapshot_id", "analysis_run_id", "verification_run_id",
                     "decision_record_id", "document_revision_id",
                     "runtime_run_id"):
            value = getattr(self, name)
            if value is not None:
                normalized = _uuid_text(value)
                if normalized is None:
                    raise CogcodeError(
                        ErrorCode.EVIDENCE_MISSING,
                        f"{name} must be a UUID",
                        path=f"$.{name}",
                    )
                object.__setattr__(self, name, normalized)
        if self.path is not None:
            try:
                object.__setattr__(
                    self, "path",
                    validate_relative_path(self.path, path="$.path"),
                )
            except ValueError as exc:
                raise CogcodeError(
                    ErrorCode.EVIDENCE_MISSING, str(exc), path="$.path",
                ) from None
        for name in ("blob_sha256", "node_key", "content_sha256", "quote_sha256"):
            value = getattr(self, name)
            if value is not None and not _is_hex(value):
                raise CogcodeError(
                    ErrorCode.EVIDENCE_MISSING,
                    f"{name} must be lowercase sha256 hex",
                    path=f"$.{name}",
                )
        self._validate_shape()
        if not self.evidence_id:
            object.__setattr__(self, "evidence_id", self._identity_hash())

    def _identity(self) -> dict[str, Any]:
        return {item.name: getattr(self, item.name) for item in fields(self)
                if item.name != "evidence_id" and getattr(self, item.name) is not None}

    def _identity_hash(self) -> str:
        return content_hash(self._identity())

    def _validate_shape(self) -> None:
        kind = self.kind
        if kind in (EvidenceKind.SOURCE, EvidenceKind.AST):
            missing = [name for name in
                       ("snapshot_id", "path", "blob_sha256", "start_byte",
                        "end_byte") if getattr(self, name) is None]
            if missing:
                raise CogcodeError(
                    ErrorCode.EVIDENCE_MISSING,
                    f"{kind.value} evidence missing {', '.join(missing)}",
                    path="$.evidence",
                )
            assert self.start_byte is not None and self.end_byte is not None
            if self.start_byte < 0 or self.end_byte <= self.start_byte:
                raise CogcodeError(
                    ErrorCode.EVIDENCE_MISSING,
                    "byte range must satisfy 0 <= start < end",
                    path="$.start_byte",
                )
        if kind is EvidenceKind.AST and not (self.analysis_run_id and self.node_key):
            raise CogcodeError(
                ErrorCode.EVIDENCE_MISSING,
                "ast evidence needs analysis_run_id and node_key",
                path="$.evidence",
            )
        if kind is EvidenceKind.TEST and not (self.verification_run_id
                                              and self.testcase_id):
            raise CogcodeError(
                ErrorCode.EVIDENCE_MISSING,
                "test evidence needs verification_run_id and testcase_id",
                path="$.evidence",
            )
        if kind is EvidenceKind.DESIGN and not (
                self.document_revision_id and self.section_key
                and self.content_sha256):
            raise CogcodeError(
                ErrorCode.EVIDENCE_MISSING,
                "design evidence needs document_revision_id, section_key and "
                "content_sha256",
                path="$.evidence",
            )
        if kind is EvidenceKind.HUMAN_DECISION and not self.decision_record_id:
            raise CogcodeError(
                ErrorCode.EVIDENCE_MISSING,
                "human_decision evidence needs decision_record_id",
                path="$.evidence",
            )
        if kind is EvidenceKind.RUNTIME and not self.runtime_run_id:
            raise CogcodeError(
                ErrorCode.EVIDENCE_MISSING,
                "runtime evidence needs runtime_run_id",
                path="$.evidence",
            )

    def to_dict(self) -> dict[str, Any]:
        return {item.name: getattr(self, item.name) for item in fields(self)
                if getattr(self, item.name) is not None}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "EvidenceRef":
        if not isinstance(raw, dict):
            raise CogcodeError(ErrorCode.EVIDENCE_MISSING,
                               "evidence must be an object", path="$.evidence")
        known = {item.name for item in fields(cls)}
        unknown = set(raw) - known
        if unknown:
            raise CogcodeError(
                ErrorCode.EVIDENCE_MISSING,
                f"unknown evidence fields: {sorted(unknown)}",
                path="$.evidence",
            )
        try:
            kind = EvidenceKind(raw.get("kind"))
        except (ValueError, TypeError):
            raise CogcodeError(ErrorCode.EVIDENCE_MISSING,
                               "invalid evidence kind", path="$.kind") from None
        payload = {key: value for key, value in raw.items() if key != "evidence_id"}
        payload["kind"] = kind
        try:
            return cls(**payload)
        except TypeError as exc:
            raise CogcodeError(ErrorCode.EVIDENCE_MISSING,
                               f"invalid evidence shape: {exc}",
                               path="$.evidence") from None
