"""File/entity drift classification (blueprint §12.1)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from ..domain.fourstate import FourState
from ..domain.errors import CogcodeError, ErrorCode

__all__ = [
    "FileChange",
    "FileDrift",
    "EntityChange",
    "DriftReport",
    "compare_files",
    "compare_entities",
    "compare_drift",
]

_FILE_KINDS = {"added", "deleted", "unchanged", "content_changed", "moved"}
_ENTITY_KINDS = {
    "unchanged", "formatting_or_comment_only", "signature_changed",
    "body_changed", "removed_or_renamed", "added", "added_bound",
    "extractor_unknown", "coordinate_changed", "ambiguous",
}


@dataclass(frozen=True)
class FileChange:
    path: str
    kind: str
    old_blob_sha256: str | None = None
    new_blob_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in _FILE_KINDS:
            raise ValueError("invalid file change kind")

    def to_dict(self) -> dict[str, Any]:
        return {"path": self.path, "kind": self.kind,
                "old_blob_sha256": self.old_blob_sha256,
                "new_blob_sha256": self.new_blob_sha256}


@dataclass(frozen=True)
class FileDrift:
    changes: tuple[FileChange, ...]
    moved: tuple[tuple[str, str], ...] = ()
    diagnostics: tuple[dict[str, Any], ...] = ()

    @property
    def changed_paths(self) -> tuple[str, ...]:
        return tuple(sorted({change.path for change in self.changes
                             if change.kind != "unchanged"}))


def compare_files(old: Mapping[str, str],
                  new: Mapping[str, str]) -> FileDrift:
    changes: list[FileChange] = []
    diagnostics: list[dict[str, Any]] = []
    old_paths, new_paths = set(old), set(new)
    removed_by_blob: dict[str, list[str]] = {}
    for path in sorted(old_paths - new_paths):
        removed_by_blob.setdefault(old[path], []).append(path)
    moved: list[tuple[str, str]] = []
    for path in sorted(new_paths - old_paths):
        candidates = removed_by_blob.get(new[path], [])
        if len(candidates) == 1 and candidates[0] not in new:
            moved.append((candidates[0], path))
            removed_by_blob[new[path]] = []
            changes.append(FileChange(path, "moved", new[path], new[path]))
        else:
            changes.append(FileChange(path, "added", None, new[path]))
    matched_removed = {source for source, _ in moved}
    for path in sorted(old_paths - new_paths):
        if path not in matched_removed:
            changes.append(FileChange(path, "deleted", old[path], None))
    for path in sorted(old_paths & new_paths):
        if old[path] == new[path]:
            changes.append(FileChange(path, "unchanged", old[path], new[path]))
        else:
            changes.append(FileChange(path, "content_changed", old[path],
                                      new[path]))
    if len(moved) != len(set(source for source, _ in moved)):
        diagnostics.append({"code": "moved_ambiguous",
                            "count": len(moved)})
    return FileDrift(tuple(sorted(changes, key=lambda item: item.path)),
                     tuple(sorted(moved)), tuple(diagnostics))


@dataclass(frozen=True)
class EntityChange:
    semantic_key: str
    kind: str
    old_path: str | None = None
    new_path: str | None = None
    old_signature_hash: str | None = None
    new_signature_hash: str | None = None
    old_body_hash: str | None = None
    new_body_hash: str | None = None
    extractor_status: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in _ENTITY_KINDS:
            raise ValueError("invalid entity change kind")

    def to_dict(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in
                ("semantic_key", "kind", "old_path", "new_path",
                 "old_signature_hash", "new_signature_hash",
                 "old_body_hash", "new_body_hash", "extractor_status")}


@dataclass(frozen=True)
class DriftReport:
    files: FileDrift
    entities: tuple[EntityChange, ...]
    diagnostics: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    @property
    def structural_status(self) -> FourState:
        if any(item.kind in ("signature_changed", "removed_or_renamed")
               for item in self.entities):
            return FourState.FAIL
        if any(item.kind in ("extractor_unknown", "ambiguous", "added")
               for item in self.entities):
            return FourState.UNKNOWN
        return FourState.PASS

    @property
    def behavior_stale(self) -> bool:
        return any(item.kind in ("body_changed", "formatting_or_comment_only",
                                 "coordinate_changed")
                   for item in self.entities)

    def to_dict(self) -> dict[str, Any]:
        return {"files": [item.to_dict() for item in self.files.changes],
                "moved": [list(item) for item in self.files.moved],
                "entities": [item.to_dict() for item in self.entities],
                "diagnostics": list(self.diagnostics)}


def _entity_view(row: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "semantic_key": row.get("semantic_key"),
        "path": row.get("path"),
        "signature_hash": row.get("signature_hash"),
        "body_hash": row.get("body_hash"),
        "extractor_status": row.get("extractor_status", "agreed"),
        "ambiguous": bool(row.get("match_ambiguous", False)),
    }


def compare_entities(old: Mapping[str, Mapping[str, Any]],
                     new: Mapping[str, Mapping[str, Any]],
                     *,
                     coordinate_changed: bool = False,
                     bound_keys: frozenset[str] = frozenset()
                     ) -> tuple[EntityChange, ...]:
    changes: list[EntityChange] = []
    for key in sorted(set(old) | set(new)):
        before = old.get(key)
        after = new.get(key)
        if before is None:
            after_view = _entity_view(after)
            changes.append(EntityChange(
                key, "added_bound" if key in bound_keys else "added",
                new_path=after_view["path"],
                new_signature_hash=after_view["signature_hash"],
                new_body_hash=after_view["body_hash"],
                extractor_status=after_view["extractor_status"],
            ))
            continue
        if after is None:
            before_view = _entity_view(before)
            changes.append(EntityChange(
                key, "removed_or_renamed", old_path=before_view["path"],
                old_signature_hash=before_view["signature_hash"],
                old_body_hash=before_view["body_hash"],
                extractor_status=before_view["extractor_status"],
            ))
            continue
        a, b = _entity_view(before), _entity_view(after)
        status = a["extractor_status"]
        if status != "agreed" or b["extractor_status"] != "agreed" or a["ambiguous"]:
            changes.append(EntityChange(key, "extractor_unknown",
                                        old_path=a["path"], new_path=b["path"],
                                        extractor_status=status))
            continue
        if a["signature_hash"] != b["signature_hash"]:
            changes.append(EntityChange(
                key, "signature_changed", a["path"], b["path"],
                a["signature_hash"], b["signature_hash"],
                a["body_hash"], b["body_hash"], status))
        elif a["body_hash"] != b["body_hash"]:
            changes.append(EntityChange(
                key, "body_changed", a["path"], b["path"],
                a["signature_hash"], b["signature_hash"],
                a["body_hash"], b["body_hash"], status))
        elif a["path"] != b["path"]:
            changes.append(EntityChange(
                key, "coordinate_changed", a["path"], b["path"],
                a["signature_hash"], b["signature_hash"],
                a["body_hash"], b["body_hash"], status))
        elif coordinate_changed:
            changes.append(EntityChange(
                key, "coordinate_changed", a["path"], b["path"],
                a["signature_hash"], b["signature_hash"],
                a["body_hash"], b["body_hash"], status))
        else:
            changes.append(EntityChange(
                key, "unchanged", a["path"], b["path"],
                a["signature_hash"], b["signature_hash"],
                a["body_hash"], b["body_hash"], status))
    return tuple(changes)


def compare_drift(old_files: Mapping[str, str], new_files: Mapping[str, str],
                  old_entities: Mapping[str, Mapping[str, Any]],
                  new_entities: Mapping[str, Mapping[str, Any]],
                  *, coordinate_changed: bool = False,
                  bound_keys: frozenset[str] = frozenset()) -> DriftReport:
    files = compare_files(old_files, new_files)
    entities = compare_entities(old_entities, new_entities,
                                coordinate_changed=coordinate_changed,
                                bound_keys=bound_keys)
    diagnostics = list(files.diagnostics)
    # Formatting-only file changes are not semantic drift.
    if any(change.kind == "content_changed" for change in files.changes) and all(
            entity.kind in ("unchanged", "coordinate_changed")
            for entity in entities):
        diagnostics.append({"code": "formatting_or_comment_only"})
    return DriftReport(files, entities, tuple(diagnostics))
