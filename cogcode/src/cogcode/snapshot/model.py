"""Immutable source snapshots and content-addressed manifests (§10.1-10.2)."""
from __future__ import annotations

import hashlib
import os
import stat
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from ..domain.canonical import content_hash, sha256_hex
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import validate_relative_path

__all__ = [
    "SourceBlob",
    "SnapshotManifest",
    "snapshot_hash_of",
    "workspace_key_of",
    "freeze_directory",
    "materialize",
    "read_file_hashes",
]

_HEX64 = set("0123456789abcdef")


def _uuid(value: object, path: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


@dataclass(frozen=True)
class SourceBlob:
    path: str
    content: bytes
    blob_sha256: str = field(default="", compare=False)

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "path",
                               validate_relative_path(self.path, path="$.path"))
        except ValueError as exc:
            raise CogcodeError(ErrorCode.INVALID_REQUEST, str(exc),
                               path="$.path") from None
        if not isinstance(self.content, (bytes, bytearray)):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "content must be bytes", path="$.content")
        object.__setattr__(self, "content", bytes(self.content))
        digest = sha256_hex(bytes(self.content))
        if self.blob_sha256 and self.blob_sha256 != digest:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "blob hash mismatch", path="$.blob_sha256")
        object.__setattr__(self, "blob_sha256", digest)


def snapshot_hash_of(*, project_id: str,
                     cognition_revision_id: str | None,
                     design_revision_ids: Iterable[str],
                     skeleton_revision_ids: Iterable[str],
                     files: Iterable[SourceBlob],
                     schema_version: int = 1) -> str:
    project = _uuid(project_id, "$.project_id")
    cognition = (None if cognition_revision_id is None
                 else _uuid(cognition_revision_id, "$.cognition_revision_id"))
    design = sorted({_uuid(item, "$.design_revision_ids")
                     for item in design_revision_ids})
    skeleton = sorted({_uuid(item, "$.skeleton_revision_ids")
                       for item in skeleton_revision_ids})
    entries = sorted((blob.path, blob.blob_sha256) for blob in files)
    if len({path for path, _ in entries}) != len(entries):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "duplicate snapshot path", path="$.files")
    return content_hash({
        "schema_version": schema_version,
        "project_id": project,
        "cognition_revision_id": cognition,
        "design_revision_ids": design,
        "skeleton_revision_ids": skeleton,
        "files": [{"path": path, "blob_sha256": digest}
                  for path, digest in entries],
    })


def workspace_key_of(*, snapshot_hash: str, phase: str, config_hash: str,
                     analysis_run_ids: Sequence[str] = (),
                     verification_run_ids: Sequence[str] = ()) -> str:
    if phase not in ("source_ready", "analyzed_ready"):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "invalid workspace phase", path="$.phase")
    for value, path in ((snapshot_hash, "$.snapshot_hash"),
                        (config_hash, "$.config_hash")):
        if not isinstance(value, str) or len(value) != 64 or any(
                char not in _HEX64 for char in value):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "expected lowercase sha256", path=path)
    return content_hash({
        "schema_version": 1,
        "snapshot_hash": snapshot_hash,
        "phase": phase,
        "config_hash": config_hash,
        "analysis_run_ids": sorted(_uuid(item, "$.analysis_run_ids")
                                   for item in analysis_run_ids),
        "verification_run_ids": sorted(_uuid(item, "$.verification_run_ids")
                                       for item in verification_run_ids),
    })


@dataclass(frozen=True)
class SnapshotManifest:
    snapshot_id: str
    project_id: str
    cognition_revision_id: str | None
    design_revision_ids: tuple[str, ...]
    skeleton_revision_ids: tuple[str, ...]
    files: tuple[SourceBlob, ...]
    origin_snapshot_id: str | None = None
    external: dict[str, Any] = field(default_factory=dict)
    publish_status: str = "candidate"
    snapshot_hash: str = field(default="", compare=False)
    schema_version: int = 1

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot_id",
                           _uuid(self.snapshot_id, "$.snapshot_id"))
        object.__setattr__(self, "project_id",
                           _uuid(self.project_id, "$.project_id"))
        object.__setattr__(self, "cognition_revision_id",
                           None if self.cognition_revision_id is None
                           else _uuid(self.cognition_revision_id,
                                      "$.cognition_revision_id"))
        object.__setattr__(self, "design_revision_ids",
                           tuple(sorted({_uuid(item, "$.design_revision_ids")
                                         for item in self.design_revision_ids})))
        object.__setattr__(self, "skeleton_revision_ids",
                           tuple(sorted({_uuid(item, "$.skeleton_revision_ids")
                                         for item in self.skeleton_revision_ids})))
        object.__setattr__(self, "files", tuple(self.files))
        if any(not isinstance(blob, SourceBlob) for blob in self.files):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "files must be SourceBlob objects", path="$.files")
        paths = [blob.path for blob in self.files]
        if len(set(paths)) != len(paths):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "duplicate snapshot path", path="$.files")
        if self.publish_status not in ("candidate", "published"):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "invalid publish_status", path="$.publish_status")
        computed = snapshot_hash_of(
            project_id=self.project_id,
            cognition_revision_id=self.cognition_revision_id,
            design_revision_ids=self.design_revision_ids,
            skeleton_revision_ids=self.skeleton_revision_ids,
            files=self.files,
            schema_version=self.schema_version,
        )
        if self.snapshot_hash and self.snapshot_hash != computed:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "snapshot_hash does not match content",
                               path="$.snapshot_hash")
        object.__setattr__(self, "snapshot_hash", computed)

    @property
    def blob_map(self) -> dict[str, str]:
        return {blob.path: blob.blob_sha256 for blob in self.files}

    def workspace_key(self, *, phase: str, config_hash: str,
                      analysis_run_ids: Sequence[str] = (),
                      verification_run_ids: Sequence[str] = ()) -> str:
        return workspace_key_of(snapshot_hash=self.snapshot_hash, phase=phase,
                                config_hash=config_hash,
                                analysis_run_ids=analysis_run_ids,
                                verification_run_ids=verification_run_ids)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "snapshot_id": self.snapshot_id,
            "snapshot_hash": self.snapshot_hash,
            "project_id": self.project_id,
            "cognition_revision_id": self.cognition_revision_id,
            "design_revision_ids": list(self.design_revision_ids),
            "skeleton_revision_ids": list(self.skeleton_revision_ids),
            "files": [{"path": blob.path, "blob_sha256": blob.blob_sha256,
                       "size": len(blob.content)} for blob in self.files],
            "origin_snapshot_id": self.origin_snapshot_id,
            "external": self.external,
            "publish_status": self.publish_status,
        }


def freeze_directory(root: str | Path, *, include: Sequence[str] = ("*", "**/*"),
                     exclude: Sequence[str] = (".git", ".git/**")) -> tuple[SourceBlob, ...]:
    """Read a directory tree into blobs without following symlinks."""
    import fnmatch
    root_path = Path(root)
    if not root_path.is_dir() or root_path.is_symlink():
        raise CogcodeError(ErrorCode.INVALID_PATH, "source root unavailable",
                           path=str(root))
    blobs: list[SourceBlob] = []
    for base, dirs, names in os.walk(root_path, followlinks=False):
        base_path = Path(base)
        kept_dirs = []
        for name in sorted(dirs):
            rel_dir = (base_path / name).relative_to(root_path).as_posix()
            if (base_path / name).is_symlink():
                continue
            if _matches(rel_dir, exclude):
                continue
            kept_dirs.append(name)
        dirs[:] = kept_dirs
        for name in sorted(names):
            target = base_path / name
            info = target.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise CogcodeError(ErrorCode.INVALID_PATH,
                                   "symlink in source tree", path=str(target))
            if not stat.S_ISREG(info.st_mode):
                continue
            relative = target.relative_to(root_path).as_posix()
            if _matches(relative, exclude):
                continue
            if not any(fnmatch.fnmatchcase(relative, pattern) for pattern in include):
                continue
            blobs.append(SourceBlob(relative, target.read_bytes()))
    return tuple(sorted(blobs, key=lambda blob: blob.path))


def _matches(relative: str, patterns: Sequence[str]) -> bool:
    import fnmatch
    for pattern in patterns:
        if fnmatch.fnmatchcase(relative, pattern):
            return True
        if pattern.endswith("/**") and relative == pattern[:-3]:
            return True
    return False


def materialize(files: Iterable[SourceBlob], destination: str | Path) -> dict[str, str]:
    """Write blobs under ``destination`` with traversal/symlink refusal."""
    dest = Path(destination)
    dest.mkdir(parents=True, exist_ok=True)
    written: dict[str, str] = {}
    for blob in files:
        target = dest
        parts = blob.path.split("/")
        for part in parts[:-1]:
            target = target / part
            if target.exists():
                if target.is_symlink() or not target.is_dir():
                    raise CogcodeError(ErrorCode.INVALID_PATH,
                                       "unsafe materialization path",
                                       path=blob.path)
            else:
                target.mkdir()
        file_path = target / parts[-1]
        if file_path.exists() and (file_path.is_symlink()
                                   or not file_path.is_file()):
            raise CogcodeError(ErrorCode.INVALID_PATH,
                               "unsafe materialization file", path=blob.path)
        file_path.write_bytes(blob.content)
        written[blob.path] = str(file_path)
    return written


def read_file_hashes(root: str | Path,
                     paths: Iterable[str]) -> dict[str, str]:
    base = Path(root)
    result: dict[str, str] = {}
    for path in paths:
        target = base / path
        info = target.lstat()
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            raise CogcodeError(ErrorCode.INVALID_PATH,
                               "not a regular file", path=path)
        result[path] = hashlib.sha256(target.read_bytes()).hexdigest()
    return result
