"""Deprecated rollback helper for the v24 legacy session-control compatibility store.

SQL session bindings/commands are authoritative; this is an explicit offline
data operation only, not a control authority or feature path. Compatibility
status: deprecated-control-plane.

Archive v2 state and restore the v1 snapshot written by migration.

The v2 store keeps ``sessions.json.v1.bak`` and ``turns.jsonl.v1.bak``.  A
rollback is a data operation, not a feature switch: archive the v2 files first,
then replace each store with its v1 copy and validate the restored pair.
The shared data-directory lock is held throughout. The archive is
create-once and content-hashed so an interrupted run cannot overwrite evidence.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import locking
from .store import atomic_bytes, atomic_json, now


class RollbackError(RuntimeError):
    pass


_CHUNK_SIZE = 1024 * 1024


def _hash_file(path):
    digest, size = hashlib.sha256(), 0
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(_CHUNK_SIZE), b""):
            digest.update(chunk)
            size += len(chunk)
    return {"sha256": digest.hexdigest(), "bytes": size}


def _copy_file(source, target):
    digest, size = hashlib.sha256(), 0
    with source.open("rb") as stream:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as out:
            os.fchmod(out.fileno(), 0o600)
            for chunk in iter(lambda: stream.read(_CHUNK_SIZE), b""):
                out.write(chunk)
                digest.update(chunk)
                size += len(chunk)
            out.flush()
            os.fsync(out.fileno())
    return {"sha256": digest.hexdigest(), "bytes": size}


def _fsync_dir(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _configured_path(data_dir, path):
    path = Path(path)
    return path if path.is_absolute() else data_dir / path


def archive_v2(data_dir, *, label=None, journal_path=None, transcript_paths=()):
    """Copy only named files; callers must quiesce writers before archiving.

    The default journal is data_dir/journal.jsonl when present. Explicit journal
    and transcript paths are required to exist, and relative paths use data_dir.
    Journal bytes use the stable member journal.jsonl; transcripts use ordered
    transcripts/<index>-<basename> members, including for paths outside data_dir.
    """
    data_dir = Path(data_dir)
    source = data_dir / "sessions.json"
    if not source.exists():
        raise RollbackError("sessions_missing")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = re.sub(r"[^A-Za-z0-9_.-]", "_", label or "")[:48]
    name = f"v2-archive-{stamp}-{suffix + '-' if suffix else ''}{uuid.uuid4().hex[:8]}"
    target = data_dir / name
    try:
        os.mkdir(target, 0o700)
    except FileExistsError:
        raise RollbackError("archive_exists") from None
    files = {}
    try:
        os.chmod(target, 0o700)
        sources = {name: data_dir / name for name in (
            "sessions.json", "turns.jsonl", "sessions.json.prev", "turns.jsonl.prev")
            if (data_dir / name).exists()}
        journal = (_configured_path(data_dir, journal_path) if journal_path is not None
                   else data_dir / "journal.jsonl")
        if journal_path is not None or journal.exists():
            sources["journal.jsonl"] = journal
        for index, path in enumerate(transcript_paths):
            path = _configured_path(data_dir, path)
            sources[f"transcripts/{index:04d}-{path.name}"] = path
        for filename, path in sources.items():
            copy = target / filename
            if copy.parent != target:
                copy.parent.mkdir(mode=0o700, exist_ok=True)
                os.chmod(copy.parent, 0o700)
            files[filename] = _copy_file(path, copy)
        if (target / "transcripts").exists():
            _fsync_dir(target / "transcripts")
        manifest = {"format": "v24-rollback-archive-1", "created_at": now(),
                    "source": str(data_dir), "files": files}
        atomic_json(target / "manifest.json", manifest, keep_prev=False)
        _fsync_dir(target)
        _fsync_dir(data_dir)
    except BaseException:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return target


def _validate_v1(raw, turns_raw):
    if not isinstance(raw, dict) or raw.get("format_version") != 1:
        raise RollbackError("v1_format_invalid")
    rows = raw.get("conversations")
    if not isinstance(rows, list):
        raise RollbackError("v1_sessions_invalid")
    seen = set()
    for row in rows:
        if not isinstance(row, dict):
            raise RollbackError("v1_session_invalid")
        sid = row.get("conversation_id")
        try:
            uuid.UUID(sid)
        except (TypeError, ValueError, AttributeError):
            raise RollbackError("v1_session_invalid") from None
        if sid in seen:
            raise RollbackError("v1_session_duplicate")
        seen.add(sid)
        if not isinstance(row.get("bindings", []), list):
            raise RollbackError("v1_bindings_invalid")
        for binding in row.get("bindings", []):
            if not isinstance(binding, dict) or "run_id" not in binding or "scope_id" not in binding:
                raise RollbackError("v1_bindings_invalid")
    if turns_raw:
        for line in turns_raw.splitlines():
            try:
                turn = json.loads(line)
            except (ValueError, TypeError):
                raise RollbackError("v1_turns_invalid") from None
            if not isinstance(turn, dict) or not isinstance(turn.get("user_text"), str):
                raise RollbackError("v1_turns_invalid")
            if turn.get("session_id", turn.get("conversation_id")) not in seen:
                raise RollbackError("v1_turns_invalid")


def restore_v1(data_dir, *, confirm=False, journal_path=None, transcript_paths=()):
    data_dir = Path(data_dir)
    if not confirm:
        raise RollbackError("confirmation_required")
    # Always open a fresh description: a lock held by this process is still a
    # live writer, not permission to restore. Probe before any archive writes.
    try:
        fd = locking.acquire_lock(data_dir)
    except locking.AlreadyRunning:
        raise RollbackError("service_running") from None
    try:
        sessions = data_dir / "sessions.json.v1.bak"
        turns = data_dir / "turns.jsonl.v1.bak"
        if not sessions.exists():
            raise RollbackError("v1_backup_missing")
        raw = sessions.read_bytes()
        turn_raw = turns.read_bytes() if turns.exists() else b""
        try:
            _validate_v1(json.loads(raw), turn_raw)
        except (ValueError, TypeError):
            raise RollbackError("v1_format_invalid") from None
        archive = archive_v2(data_dir, label="pre-rollback", journal_path=journal_path,
                             transcript_paths=transcript_paths)
        manifest = json.loads((archive / "manifest.json").read_text())
        for name, expected in manifest["files"].items():
            if _hash_file(archive / name) != expected:
                raise RollbackError("archive_hash_mismatch")
        try:
            atomic_bytes(data_dir / "sessions.json", raw, keep_prev=True)
            atomic_bytes(data_dir / "turns.jsonl", turn_raw, keep_prev=True)
        except BaseException:
            raise RollbackError("rollback_write_failed") from None
        _validate_v1(json.loads((data_dir / "sessions.json").read_bytes()),
                     (data_dir / "turns.jsonl").read_bytes())
        return {"status": "rolled_back", "archive": str(archive)}
    finally:
        locking.release_lock(fd)
