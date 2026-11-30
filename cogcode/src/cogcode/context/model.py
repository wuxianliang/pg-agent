"""Immutable context-plane objects (v24 design §4).

The model is intentionally independent of PostgreSQL, DuckDB and v24.  It
validates content, canonicalizes order, and makes every identity a content
hash.  The store in :mod:`cogcode.context.store` owns the CAS head; the model
never mutates a committed pack.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Iterable

from ..domain.canonical import content_hash
from ..domain.ids import validate_relative_path

__all__ = [
    "ContextError",
    "ContextConflict",
    "ContextCorrupt",
    "ContextNotFound",
    "validate_sha256",
    "LineRange",
    "SelectionEntry",
    "Selection",
    "CodeSymbol",
    "CodeEdge",
    "Codemap",
    "CognitionCard",
    "ContextItem",
    "ContextPack",
]

SCHEMA_VERSION = 1
MAX_SELECTION_ENTRIES = 128
MAX_ITEMS = 512
MAX_CARD_BYTES = 4096


class ContextError(ValueError):
    """Stable context-plane failure; callers map ``code`` to a stop state."""

    code = "context_invalid"

    def __init__(self, message: str, *, path: str = "$"):
        self.path = path
        super().__init__(f"{self.code}: {message} at {path}")


class ContextConflict(ContextError):
    code = "context_conflict"


class ContextCorrupt(ContextError):
    code = "context_corrupt"


class ContextNotFound(ContextError):
    code = "context_not_found"


def _invalid(message: str, path: str = "$") -> None:
    raise ContextError(message, path=path)


def validate_sha256(value: object, path: str = "$") -> str:
    if not isinstance(value, str) or len(value) != 64 or any(
            char not in "0123456789abcdef" for char in value):
        _invalid("expected lowercase sha256", path)
    return value


def _uuid(value: object, path: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        _invalid("invalid UUID", path)


def _int(value: object, path: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        _invalid(f"expected integer >= {minimum}", path)
    return value


def _text(value: object, path: str, *, allow_empty: bool = False,
          max_len: int | None = None) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        _invalid("expected non-empty text", path)
    if max_len is not None and len(value) > max_len:
        _invalid("text is too long", path)
    return value


def _strings(value: object, path: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, (list, tuple)):
        _invalid("expected a list", path)
    result = tuple(value)
    if any(not isinstance(item, str) or not item for item in result):
        _invalid("expected non-empty strings", path)
    return result


@dataclass(frozen=True, order=True)
class LineRange:
    start_line: int
    end_line: int

    def __post_init__(self) -> None:
        if type(self.start_line) is not int or self.start_line < 1:
            _invalid("start_line must be >= 1", "$.start_line")
        if type(self.end_line) is not int or self.end_line < self.start_line:
            _invalid("end_line must be >= start_line", "$.end_line")

    def to_dict(self) -> dict[str, int]:
        return {"start_line": self.start_line, "end_line": self.end_line}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "LineRange":
        if not isinstance(raw, dict):
            _invalid("range must be an object", "$.ranges")
        return cls(raw.get("start_line"), raw.get("end_line"))


@dataclass(frozen=True, order=True)
class SelectionEntry:
    path: str
    mode: str = "full"
    ranges: tuple[LineRange, ...] = ()
    reason: str = ""
    blob_sha256: str | None = None
    stale: bool = False

    def __post_init__(self) -> None:
        try:
            path = validate_relative_path(self.path, path="$.path")
        except ValueError as exc:
            _invalid(str(exc), "$.path")
        object.__setattr__(self, "path", path)
        if self.mode not in ("full", "slices", "codemap_only"):
            _invalid("invalid selection mode", "$.mode")
        ranges = tuple(self.ranges)
        if any(not isinstance(item, LineRange) for item in ranges):
            _invalid("ranges must be LineRange", "$.ranges")
        ranges = tuple(sorted(set(ranges)))
        if self.mode == "slices":
            if not ranges:
                _invalid("slices mode needs ranges", "$.ranges")
            previous = 0
            for item in ranges:
                if item.start_line <= previous:
                    _invalid("ranges overlap or are unsorted", "$.ranges")
                previous = item.end_line
        elif ranges:
            _invalid("only slices mode accepts ranges", "$.ranges")
        object.__setattr__(self, "ranges", ranges)
        if not isinstance(self.reason, str):
            _invalid("reason must be text", "$.reason")
        if self.blob_sha256 is not None:
            validate_sha256(self.blob_sha256, "$.blob_sha256")
        if type(self.stale) is not bool:
            _invalid("stale must be boolean", "$.stale")

    def to_dict(self) -> dict[str, Any]:
        payload = {"path": self.path, "mode": self.mode,
                   "ranges": [item.to_dict() for item in self.ranges],
                   "reason": self.reason, "stale": self.stale}
        if self.blob_sha256 is not None:
            payload["blob_sha256"] = self.blob_sha256
        return payload

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SelectionEntry":
        if not isinstance(raw, dict):
            _invalid("selection entry must be an object", "$.entries")
        return cls(
            path=raw.get("path"),
            mode=raw.get("mode", "full"),
            ranges=tuple(LineRange.from_dict(item) for item in raw.get("ranges", [])),
            reason=raw.get("reason", ""),
            blob_sha256=raw.get("blob_sha256"),
            stale=raw.get("stale", False),
        )


@dataclass(frozen=True)
class Selection:
    revision: int = 1
    entries: tuple[SelectionEntry, ...] = ()
    digest: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        _int(self.revision, "$.revision", minimum=1)
        entries = tuple(self.entries)
        if len(entries) > MAX_SELECTION_ENTRIES:
            _invalid("selection has too many entries", "$.entries")
        if any(not isinstance(item, SelectionEntry) for item in entries):
            _invalid("entries must be SelectionEntry", "$.entries")
        by_path: dict[str, SelectionEntry] = {}
        for item in entries:
            if item.path in by_path:
                _invalid(f"duplicate selection path: {item.path}", "$.entries")
            by_path[item.path] = item
        entries = tuple(by_path[key] for key in sorted(by_path))
        object.__setattr__(self, "entries", entries)
        computed = content_hash({"revision": self.revision,
                                 "entries": [item.to_dict() for item in entries]})
        if self.digest and self.digest != computed:
            _invalid("selection digest mismatch", "$.digest")
        object.__setattr__(self, "digest", computed)

    def to_dict(self) -> dict[str, Any]:
        return {"revision": self.revision,
                "entries": [item.to_dict() for item in self.entries],
                "digest": self.digest}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Selection":
        if not isinstance(raw, dict):
            _invalid("selection must be an object", "$.selection")
        return cls(revision=raw.get("revision", 1),
                   entries=tuple(SelectionEntry.from_dict(item)
                                 for item in raw.get("entries", [])),
                   digest=raw.get("digest", ""))

    def with_entries(self, entries: Iterable[SelectionEntry],
                     revision: int | None = None) -> "Selection":
        return Selection(entries=tuple(entries),
                         revision=self.revision if revision is None else revision)


@dataclass(frozen=True, order=True)
class CodeSymbol:
    symbol_key: str
    kind: str
    qualname: str
    path: str
    signature: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    visibility: str = "public"
    body_hash: str | None = None
    extractor: str = "cogcode"

    def __post_init__(self) -> None:
        _text(self.symbol_key, "$.symbol_key", max_len=512)
        _text(self.kind, "$.kind", max_len=64)
        _text(self.qualname, "$.qualname", max_len=512)
        try:
            object.__setattr__(self, "path", validate_relative_path(self.path))
        except ValueError as exc:
            _invalid(str(exc), "$.path")
        if self.signature is not None:
            _text(self.signature, "$.signature", allow_empty=True, max_len=4096)
        for name in ("start_line", "end_line"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value < 1):
                _invalid(f"{name} must be a positive integer", f"$.{name}")
        if self.start_line is not None and self.end_line is not None and self.end_line < self.start_line:
            _invalid("end_line is before start_line", "$.end_line")
        if self.visibility not in ("public", "private", "protected"):
            _invalid("invalid visibility", "$.visibility")
        if self.body_hash is not None:
            validate_sha256(self.body_hash, "$.body_hash")
        _text(self.extractor, "$.extractor", max_len=64)

    def to_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in (
            "symbol_key", "kind", "qualname", "path", "signature",
            "start_line", "end_line", "visibility", "body_hash", "extractor")}


@dataclass(frozen=True, order=True)
class CodeEdge:
    source: str
    target: str
    kind: str
    confidence: str = "strong"
    reason: str = ""

    def __post_init__(self) -> None:
        _text(self.source, "$.source", max_len=512)
        _text(self.target, "$.target", max_len=512)
        _text(self.kind, "$.kind", max_len=64)
        if self.confidence not in ("strong", "weak", "unknown"):
            _invalid("invalid confidence", "$.confidence")
        if not isinstance(self.reason, str) or len(self.reason) > 512:
            _invalid("invalid reason", "$.reason")

    def to_dict(self) -> dict[str, Any]:
        return {"source": self.source, "target": self.target,
                "kind": self.kind, "confidence": self.confidence,
                "reason": self.reason}


@dataclass(frozen=True)
class Codemap:
    files: tuple[dict[str, Any], ...] = ()
    symbols: tuple[CodeSymbol, ...] = ()
    edges: tuple[CodeEdge, ...] = ()
    diagnostics: tuple[dict[str, Any], ...] = ()
    unresolved: tuple[str, ...] = ()
    truncated: bool = False
    digest: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        files = tuple(sorted((dict(item) for item in self.files),
                             key=lambda item: str(item.get("path", ""))))
        for item in files:
            if not isinstance(item.get("path"), str):
                _invalid("file entry needs a path", "$.files")
            validate_relative_path(item["path"], path="$.files.path")
        symbols = tuple(sorted(set(self.symbols),
                               key=lambda item: (item.symbol_key, item.path)))
        if any(not isinstance(item, CodeSymbol) for item in symbols):
            _invalid("symbols must be CodeSymbol", "$.symbols")
        edges = tuple(sorted(set(self.edges),
                             key=lambda item: (item.source, item.target, item.kind)))
        if any(not isinstance(item, CodeEdge) for item in edges):
            _invalid("edges must be CodeEdge", "$.edges")
        diagnostics = tuple(sorted((dict(item) for item in self.diagnostics),
                                   key=lambda item: str(item.get("code", ""))))
        if type(self.truncated) is not bool:
            _invalid("truncated must be boolean", "$.truncated")
        object.__setattr__(self, "files", files)
        object.__setattr__(self, "symbols", symbols)
        object.__setattr__(self, "edges", edges)
        object.__setattr__(self, "diagnostics", diagnostics)
        object.__setattr__(self, "unresolved", tuple(sorted(set(self.unresolved))))
        computed = content_hash(self.content())
        if self.digest and self.digest != computed:
            _invalid("codemap digest mismatch", "$.digest")
        object.__setattr__(self, "digest", computed)

    def content(self) -> dict[str, Any]:
        return {
            "files": list(self.files),
            "symbols": [item.to_dict() for item in self.symbols],
            "edges": [item.to_dict() for item in self.edges],
            "diagnostics": list(self.diagnostics),
            "unresolved": list(self.unresolved),
            "truncated": self.truncated,
        }

    def to_dict(self) -> dict[str, Any]:
        return {"digest": self.digest, **self.content()}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Codemap":
        if not isinstance(raw, dict):
            _invalid("codemap must be an object", "$.codemap")
        return cls(
            files=tuple(raw.get("files", [])),
            symbols=tuple(CodeSymbol(**item) for item in raw.get("symbols", [])),
            edges=tuple(CodeEdge(**item) for item in raw.get("edges", [])),
            diagnostics=tuple(raw.get("diagnostics", [])),
            unresolved=tuple(raw.get("unresolved", [])),
            truncated=raw.get("truncated", False),
            digest=raw.get("digest", ""),
        )


_CARD_KINDS = frozenset({
    "cognition_node", "review_finding", "design_row", "skeleton_symbol",
    "snapshot", "analysis_fact", "verification_failure", "alignment_drift",
})
_CARD_STATUS = frozenset({
    "pass", "fail", "unknown", "not_applicable", "active", "deferred",
    "contested", "escalated", "proposed_fix", "declined", "stale",
})


@dataclass(frozen=True, order=True)
class CognitionCard:
    card_id: str
    kind: str
    title: str
    status: str
    summary: str
    source_revision_id: str | None = None
    source_hash: str | None = None
    evidence_refs: tuple[str, ...] = ()
    confidence: float | None = None
    token_estimate: int = 0
    priority: int = 0

    def __post_init__(self) -> None:
        _text(self.card_id, "$.card_id", max_len=128)
        if self.kind not in _CARD_KINDS:
            _invalid("invalid card kind", "$.kind")
        _text(self.title, "$.title", max_len=256)
        if self.status not in _CARD_STATUS:
            _invalid("invalid card status", "$.status")
        _text(self.summary, "$.summary", max_len=MAX_CARD_BYTES)
        if self.source_revision_id is not None:
            _uuid(self.source_revision_id, "$.source_revision_id")
        if self.source_hash is not None:
            validate_sha256(self.source_hash, "$.source_hash")
        object.__setattr__(self, "evidence_refs", _strings(self.evidence_refs, "$.evidence_refs"))
        if self.confidence is not None:
            if (isinstance(self.confidence, bool)
                    or not isinstance(self.confidence, (int, float))
                    or not 0.0 <= float(self.confidence) <= 1.0):
                _invalid("confidence must be in [0,1]", "$.confidence")
        _int(self.token_estimate, "$.token_estimate")
        if type(self.priority) is not int or not 0 <= self.priority <= 100:
            _invalid("priority must be 0..100", "$.priority")

    def to_dict(self) -> dict[str, Any]:
        return {
            "card_id": self.card_id, "kind": self.kind, "title": self.title,
            "status": self.status, "summary": self.summary,
            "source_revision_id": self.source_revision_id,
            "source_hash": self.source_hash,
            "evidence_refs": list(self.evidence_refs),
            "confidence": self.confidence,
            "token_estimate": self.token_estimate,
            "priority": self.priority,
        }


@dataclass(frozen=True, order=True)
class ContextItem:
    item_id: str
    kind: str
    content_digest: str
    token_estimate: int
    score: float = 0.0
    reason: str = ""
    path: str | None = None
    symbol_key: str | None = None
    card_id: str | None = None

    def __post_init__(self) -> None:
        _text(self.item_id, "$.item_id", max_len=256)
        if self.kind not in ("file", "slice", "codemap", "cognition", "data"):
            _invalid("invalid item kind", "$.kind")
        validate_sha256(self.content_digest, "$.content_digest")
        _int(self.token_estimate, "$.token_estimate")
        if isinstance(self.score, bool) or not isinstance(self.score, (int, float)):
            _invalid("score must be numeric", "$.score")
        if not isinstance(self.reason, str) or len(self.reason) > 512:
            _invalid("invalid reason", "$.reason")
        if self.path is not None:
            try:
                object.__setattr__(self, "path", validate_relative_path(self.path))
            except ValueError as exc:
                _invalid(str(exc), "$.path")
        for value, path in ((self.symbol_key, "$.symbol_key"),
                            (self.card_id, "$.card_id")):
            if value is not None:
                _text(value, path, max_len=256)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id, "kind": self.kind,
            "content_digest": self.content_digest,
            "token_estimate": self.token_estimate,
            "score": float(self.score), "reason": self.reason,
            "path": self.path, "symbol_key": self.symbol_key,
            "card_id": self.card_id,
        }


@dataclass(frozen=True)
class ContextPack:
    scope_id: str
    revision: int
    workspace_root: str
    workspace_digest: str
    selection: Selection
    cognition_digest: str
    items: tuple[ContextItem, ...] = ()
    codemap_digest: str | None = None
    data_digest: str | None = None
    parent_context_id: str | None = None
    token_estimate: int = 0
    token_budget: int = 6000
    stale: bool = False
    context_id: str = field(default="", compare=False)
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "scope_id", _uuid(self.scope_id, "$.scope_id"))
        _int(self.revision, "$.revision", minimum=1)
        if not isinstance(self.workspace_root, str) or not self.workspace_root:
            _invalid("workspace_root is required", "$.workspace_root")
        if "\x00" in self.workspace_root or not self.workspace_root.startswith("/"):
            _invalid("workspace_root must be absolute", "$.workspace_root")
        validate_sha256(self.workspace_digest, "$.workspace_digest")
        if not isinstance(self.selection, Selection):
            _invalid("selection must be Selection", "$.selection")
        validate_sha256(self.cognition_digest, "$.cognition_digest")
        if self.codemap_digest is not None:
            validate_sha256(self.codemap_digest, "$.codemap_digest")
        if self.data_digest is not None:
            validate_sha256(self.data_digest, "$.data_digest")
        if self.parent_context_id is not None:
            validate_sha256(self.parent_context_id, "$.parent_context_id")
        items = tuple(sorted(self.items, key=lambda item: item.item_id))
        if len(items) > MAX_ITEMS:
            _invalid("context has too many items", "$.items")
        if any(not isinstance(item, ContextItem) for item in items):
            _invalid("items must be ContextItem", "$.items")
        if len({item.item_id for item in items}) != len(items):
            _invalid("duplicate item_id", "$.items")
        _int(self.token_estimate, "$.token_estimate")
        _int(self.token_budget, "$.token_budget", minimum=1)
        if type(self.stale) is not bool:
            _invalid("stale must be boolean", "$.stale")
        if type(self.schema_version) is not int or self.schema_version != SCHEMA_VERSION:
            _invalid("unsupported schema_version", "$.schema_version")
        object.__setattr__(self, "items", items)
        computed = content_hash(self.content())
        if self.context_id and self.context_id != computed:
            _invalid("context_id mismatch", "$.context_id")
        object.__setattr__(self, "context_id", computed)

    @property
    def digest(self) -> str:
        return self.context_id

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "scope_id": self.scope_id,
            "revision": self.revision,
            "workspace_root": self.workspace_root,
            "workspace_digest": self.workspace_digest,
            "selection": self.selection.to_dict(),
            "codemap_digest": self.codemap_digest,
            "cognition_digest": self.cognition_digest,
            "data_digest": self.data_digest,
            "parent_context_id": self.parent_context_id,
            "items": [item.to_dict() for item in self.items],
            "token_estimate": self.token_estimate,
            "token_budget": self.token_budget,
            "stale": self.stale,
        }

    def to_dict(self) -> dict[str, Any]:
        return {"context_id": self.context_id, "digest": self.digest,
                **self.content()}

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ContextPack":
        if not isinstance(raw, dict):
            _invalid("context pack must be an object", "$.context")
        try:
            selection = Selection.from_dict(raw["selection"])
            items = tuple(ContextItem(**item) for item in raw.get("items", []))
        except (KeyError, TypeError) as exc:
            _invalid("context pack is incomplete", "$.context")
        return cls(
            scope_id=raw.get("scope_id"),
            revision=raw.get("revision"),
            workspace_root=raw.get("workspace_root"),
            workspace_digest=raw.get("workspace_digest"),
            selection=selection,
            cognition_digest=raw.get("cognition_digest"),
            items=items,
            codemap_digest=raw.get("codemap_digest"),
            data_digest=raw.get("data_digest"),
            parent_context_id=raw.get("parent_context_id"),
            token_estimate=raw.get("token_estimate", 0),
            token_budget=raw.get("token_budget", 6000),
            stale=raw.get("stale", False),
            context_id=raw.get("context_id", ""),
            schema_version=raw.get("schema_version", SCHEMA_VERSION),
        )
