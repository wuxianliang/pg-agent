"""Content-addressed ContextPack store with one CAS head per scope.

The store is deliberately filesystem-only: v24 host owns the scope, context
plugins only see ``V24_CONTEXT_ROOT``, and no PostgreSQL credential is exposed
to a plugin.  A committed pack is immutable; every update appends a pack file
and atomically replaces ``head.json`` under an exclusive file lock.
"""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any

from ..domain.canonical import canonical_bytes
from .model import (
    ContextConflict,
    ContextCorrupt,
    ContextError,
    ContextNotFound,
    ContextPack,
)

__all__ = ["ContextStore"]

_HEAD_SCHEMA = 1
_PACK_DIR = "packs"
_HEAD = "head.json"
_LOCK = ".lock"


def _uuid(value: object, path: str = "$.scope_id") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise ContextError("invalid UUID", path=path) from None


class ContextStore:
    """One private directory per scope, with content-addressed packs."""

    def __init__(self, root: str | Path):
        path = Path(root).expanduser()
        if not path.is_absolute():
            raise ContextError("store root must be absolute", path="$.root")
        if path.is_symlink():
            raise ContextError("store root must not be a symlink", path="$.root")
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=True)
        except OSError as exc:
            raise ContextError("store root could not be created", path="$.root") from exc
        info = path.lstat()
        if not path.is_dir() or info.st_mode & 0o077:
            raise ContextError("store root must be a private directory", path="$.root")
        self.root = path

    # -- paths ---------------------------------------------------------
    def _scope_dir(self, scope_id: object, *, create: bool) -> Path:
        scope = _uuid(scope_id)
        directory = self.root / scope
        if directory.is_symlink():
            raise ContextCorrupt("scope directory is a symlink", path="$.scope_id")
        if create:
            try:
                directory.mkdir(mode=0o700, exist_ok=True)
                (directory / _PACK_DIR).mkdir(mode=0o700, exist_ok=True)
            except OSError as exc:
                raise ContextError("scope directory could not be created",
                                   path="$.scope_id") from exc
        if directory.exists() and (not directory.is_dir()
                                   or directory.lstat().st_mode & 0o077):
            raise ContextCorrupt("scope directory is not private", path="$.scope_id")
        return directory

    @staticmethod
    def _pack_path(directory: Path, context_id: str) -> Path:
        return directory / _PACK_DIR / f"{context_id}.json"

    # -- low-level JSON -------------------------------------------------
    @staticmethod
    def _atomic_write(path: Path, payload: dict[str, Any]) -> None:
        data = canonical_bytes(payload) + b"\n"
        fd, temporary = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
            directory_fd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
        except BaseException:
            try:
                os.unlink(temporary)
            except FileNotFoundError:
                pass
            raise

    @staticmethod
    def _read_json(path: Path) -> dict[str, Any]:
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            raise ContextNotFound("context file is absent", path=str(path)) from None
        except OSError as exc:
            raise ContextCorrupt("context file could not be read", path=str(path)) from exc
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ContextCorrupt("context file is not JSON", path=str(path)) from None
        if not isinstance(value, dict):
            raise ContextCorrupt("context file is not an object", path=str(path))
        return value

    # -- head -----------------------------------------------------------
    def head(self, scope_id: object) -> dict[str, Any] | None:
        directory = self._scope_dir(scope_id, create=False)
        path = directory / _HEAD
        if not path.exists():
            return None
        head = self._read_json(path)
        if (head.get("schema") != _HEAD_SCHEMA
                or not isinstance(head.get("context_id"), str)
                or type(head.get("revision")) is not int
                or head["revision"] < 1):
            raise ContextCorrupt("head is invalid", path=str(path))
        return head

    def load(self, scope_id: object) -> ContextPack:
        directory = self._scope_dir(scope_id, create=False)
        head = self.head(scope_id)
        if head is None:
            raise ContextNotFound("scope has no context head", path="$.scope_id")
        path = self._pack_path(directory, head["context_id"])
        try:
            pack = ContextPack.from_dict(self._read_json(path))
        except ContextError as exc:
            raise ContextCorrupt("head references an invalid pack",
                                 path="$.context_id") from exc
        if pack.scope_id != _uuid(scope_id):
            raise ContextCorrupt("pack scope differs from head", path="$.scope_id")
        if (pack.context_id != head["context_id"]
                or pack.revision != head["revision"]):
            raise ContextCorrupt("pack does not match head", path="$.context_id")
        return pack

    # -- commit ---------------------------------------------------------
    def commit(self, pack: ContextPack, *, expected_revision: int | None = None) -> ContextPack:
        if not isinstance(pack, ContextPack):
            raise ContextError("pack must be ContextPack", path="$.pack")
        directory = self._scope_dir(pack.scope_id, create=True)
        lock_path = directory / _LOCK
        lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(lock_fd, fcntl.LOCK_EX)
            head_path = directory / _HEAD
            head = self._read_json(head_path) if head_path.exists() else None
            if head is None:
                if expected_revision not in (None, 0, 1):
                    raise ContextConflict("scope has no context head",
                                          path="$.expected_revision")
                if pack.revision != 1:
                    raise ContextConflict("first context must have revision 1",
                                          path="$.revision")
            else:
                if expected_revision is None:
                    raise ContextConflict("expected_revision is required",
                                          path="$.expected_revision")
                if head.get("revision") != expected_revision:
                    raise ContextConflict("context head moved",
                                          path="$.expected_revision")
                if pack.revision != head["revision"] + 1:
                    raise ContextConflict("context revision is not the next one",
                                          path="$.revision")
                if (pack.parent_context_id is not None
                        and pack.parent_context_id != head["context_id"]):
                    raise ContextConflict("parent context differs from head",
                                          path="$.parent_context_id")
            pack_path = self._pack_path(directory, pack.context_id)
            if pack_path.exists():
                existing = ContextPack.from_dict(self._read_json(pack_path))
                if existing.to_dict() != pack.to_dict():
                    raise ContextCorrupt("content-addressed pack collides",
                                         path="$.context_id")
            else:
                self._atomic_write(pack_path, pack.to_dict())
            head_payload = {
                "schema": _HEAD_SCHEMA,
                "scope_id": pack.scope_id,
                "context_id": pack.context_id,
                "revision": pack.revision,
                "digest": pack.digest,
            }
            self._atomic_write(head_path, head_payload)
            return pack
        finally:
            fcntl.flock(lock_fd, fcntl.LOCK_UN)
            os.close(lock_fd)

    def gc(self, scope_id: object, *, keep: int = 64) -> int:
        """Delete old pack files, keeping the newest ``keep`` revisions."""
        if type(keep) is not int or keep < 1:
            raise ContextError("keep must be >= 1", path="$.keep")
        directory = self._scope_dir(scope_id, create=False)
        packs = sorted((directory / _PACK_DIR).glob("*.json"),
                       key=lambda path: path.stat().st_mtime, reverse=True)
        removed = 0
        for path in packs[keep:]:
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
        return removed
