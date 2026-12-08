"""Run-scoped hardened evidence primitives for the W8 crash-matrix spike.

The writer is intentionally local-only and spike-only.  It follows the W7 /
v26-integration evidence discipline: a fresh run directory, strict permissions,
O_EXCL creation, no overwrite/truncate/unlink/symlink following, canonical JSON
with trailing newline, byte-oriented secret scanning before every write, fsync
before close, and an append-only observations stream opened at most once.

Absence of ``writer-close.json`` is the writer-crash/incomplete signal: a run
id is never reused, so a partially written tree remains evidence of an
INCOMPLETE run rather than being repaired in place.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
from typing import Any, Mapping

EVIDENCE_API_VERSION = "w8-evidence-writer-v1"
AUTHORIZATION_BOUNDARY = "spike_only_not_production"
RUN_ID_PREFIX = "w8-"
EVIDENCE_DIR_MODE = 0o700
EVIDENCE_FILE_MODE = 0o600
MAX_POSTMASTER_EXCERPT_BYTES = 256 * 1024

_SAFE_COMPONENT = re.compile(r"\A[A-Za-z0-9_.:-]+\Z")
_SHA256_RE = re.compile(r"\A[0-9a-f]{64}\Z")

# Byte patterns are deliberately strict and run before any bytes reach disk.
# W8 evidence must contain status, hashes, row state, and excerpts only; it
# never needs provider keys, authorization headers, conninfo passwords, or PG*
# environment assignments.
SECRET_PATTERNS = [
    re.compile(rb"sk-[A-Za-z0-9_-]{16,}"),
    re.compile(rb"Bearer\s+[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE),
    re.compile(rb"Authorization\s*:\s*[^\s,\"']{8,}", re.IGNORECASE),
    re.compile(rb"postgres(?:ql)?://[^\s\"']+", re.IGNORECASE),
    re.compile(rb"PG(?:PASSWORD|HOST|USER|DATABASE|SERVICE)\s*=", re.IGNORECASE),
    re.compile(rb"(?:api[_-]?key|secret[_-]?key|access[_-]?token)\s*[:=]\s*[A-Za-z0-9._~+/=-]{12,}", re.IGNORECASE),
    re.compile(rb"(?:deepseek|openai|stepfun|anthropic)[_-]?api[_-]?key\s*[:=]", re.IGNORECASE),
    re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(rb"aws_access_key_id\s*[:=]", re.IGNORECASE),
    re.compile(rb"v26_synthetic_secret_marker", re.IGNORECASE),
]


class EvidenceError(RuntimeError):
    """Base evidence discipline failure."""


class SecretScanError(EvidenceError):
    """Secret-like bytes were rejected in memory before any write."""


class EvidenceWriteError(EvidenceError):
    """Filesystem write discipline failure."""

    def __init__(self, step: str, target: str, detail: str):
        super().__init__(f"evidence write failure at {step}/{target}: {detail}")
        self.step = step
        self.target = target
        self.detail = detail


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def canonical_json_bytes(value: Any) -> bytes:
    """Strict canonical JSON plus one trailing newline.

    ``allow_nan=False`` keeps NaN/Infinity out of evidence.  JSON object keys
    must be strings so the bytes are strict JSON rather than Python literal
    serialization.
    """

    def validate(value: Any, path: str = "$") -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                if not isinstance(key, str):
                    raise EvidenceError(f"non-string JSON object key at {path}: {key!r}")
                validate(item, f"{path}.{key}")
        elif isinstance(value, (list, tuple)):
            for index, item in enumerate(value):
                validate(item, f"{path}[{index}]")
        elif value is not None and not isinstance(value, (str, int, float, bool)):
            raise EvidenceError(f"value at {path} is not strict JSON-compatible: {type(value).__name__}")

    validate(value)
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while True:
            chunk = handle.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def canonical_json_sha256(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def secret_scan_bytes(data: bytes, context: str) -> None:
    for pattern in SECRET_PATTERNS:
        if pattern.search(data):
            raise SecretScanError(f"secret-like byte pattern rejected in memory before write: {context}")


def safe_component(value: object, *, label: str) -> str:
    text = str(value)
    if not text or not _SAFE_COMPONENT.fullmatch(text) or text in {".", ".."} or text.startswith("."):
        raise EvidenceError(f"unsafe {label}: {text!r}")
    return text


def safe_relative_path(rel: str | Path) -> Path:
    path = Path(rel)
    if path.is_absolute() or not str(rel):
        raise EvidenceWriteError("path-validation", str(rel), "path must be nonempty and relative")
    parts = path.parts
    if any(part in {"", ".", ".."} for part in parts):
        raise EvidenceWriteError("path-validation", str(rel), "path must not contain empty/current/parent components")
    if any(part.startswith(".") for part in parts):
        raise EvidenceWriteError("path-validation", str(rel), "hidden path components are not evidence writer inputs")
    return path


def make_run_id(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    stamp = moment.strftime("%Y%m%dT%H%M%SZ")
    # pid plus random hex makes accidental reuse practically impossible; the
    # fresh-directory check remains the hard enforcement mechanism.
    return f"w8-{stamp}-{os.getpid()}x{secrets.token_hex(3)}"


def _ensure_directory(path: Path) -> None:
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_dir():
            raise EvidenceWriteError("directory", str(path), "existing path is not a non-symlink directory")
        return
    _ensure_directory(path.parent)
    try:
        path.mkdir(mode=EVIDENCE_DIR_MODE)
    except FileExistsError:
        pass
    try:
        os.chmod(path, EVIDENCE_DIR_MODE, follow_symlinks=False)
    except (NotImplementedError, TypeError):
        os.chmod(path, EVIDENCE_DIR_MODE)


def _reject_symlink_components(run_dir: Path, target: Path) -> None:
    try:
        relative = target.relative_to(run_dir)
    except ValueError as error:
        raise EvidenceWriteError("path-validation", str(target), "path escapes evidence run directory") from error
    cursor = run_dir
    for part in relative.parts[:-1]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise EvidenceWriteError("path-validation", str(target), f"symlink parent component {cursor}")
        if cursor.exists() and not cursor.is_dir():
            raise EvidenceWriteError("path-validation", str(target), f"non-directory parent component {cursor}")


def _display_path(path: Path, repo_root: Path | None) -> str:
    if repo_root is not None:
        try:
            return str(path.relative_to(repo_root))
        except ValueError:
            pass
    return str(path)


def read_postmaster_log_excerpt(source_path: str | Path, *, start_offset: int = 0, max_bytes: int = MAX_POSTMASTER_EXCERPT_BYTES) -> tuple[dict[str, Any], bytes]:
    """Read a bounded postmaster-log excerpt without following a symlink.

    The returned metadata is strict JSON-compatible; the bytes are returned
    separately so the caller can persist them verbatim through the writer.
    """
    if start_offset < 0:
        raise ValueError("start_offset must be nonnegative")
    if max_bytes <= 0 or max_bytes > MAX_POSTMASTER_EXCERPT_BYTES:
        raise ValueError(f"max_bytes must be in 1..{MAX_POSTMASTER_EXCERPT_BYTES}")
    path = Path(source_path)
    flags = os.O_RDONLY
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    try:
        fd = os.open(path, flags)
    except OSError as error:
        raise EvidenceWriteError("postmaster-log-read", str(path), str(error)) from error
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise EvidenceWriteError("postmaster-log-read", str(path), "source is not a regular file")
        size = int(info.st_size)
        offset = min(start_offset, size)
        os.lseek(fd, offset, os.SEEK_SET)
        data = os.read(fd, max_bytes + 1)
        truncated = len(data) > max_bytes
        data = data[:max_bytes]
    finally:
        os.close(fd)
    meta = {
        "source_path": str(path),
        "source_size_bytes": size,
        "start_offset": int(offset),
        "end_offset": int(offset + len(data)),
        "length_bytes": len(data),
        "truncated": bool(truncated),
        "sha256": sha256_bytes(data),
        "no_follow_symlink": bool(hasattr(os, "O_NOFOLLOW")),
    }
    return meta, data


class W8EvidenceWriter:
    """Single-owner immutable writer for one fresh W8 run directory."""

    def __init__(self, evidence_parent: str | Path, run_id: str | None = None, *, repo_root: str | Path | None = None, open_observations: bool = True):
        self.evidence_parent = Path(evidence_parent)
        self.repo_root = Path(repo_root).resolve() if repo_root is not None else None
        self.run_id = safe_component(run_id or make_run_id(), label="run_id")
        if not self.run_id.startswith(RUN_ID_PREFIX):
            raise EvidenceError(f"run_id must start with {RUN_ID_PREFIX!r}: {self.run_id!r}")
        self.run_dir = self.evidence_parent / self.run_id
        self.records: dict[str, dict[str, Any]] = {}
        self.write_errors: list[dict[str, str]] = []
        self.observations_fd: int | None = None
        self.observations_opened_once = False
        self.observations_closed = False
        self.closed = False
        self.close_record: dict[str, Any] | None = None

        if self.run_dir.exists() or self.run_dir.is_symlink():
            raise EvidenceWriteError("root", str(self.run_dir), "run directory already exists; run ids are never reused")
        _ensure_directory(self.evidence_parent)
        try:
            self.run_dir.mkdir(mode=EVIDENCE_DIR_MODE)
        except FileExistsError as error:
            raise EvidenceWriteError("root", str(self.run_dir), "run directory already exists; run ids are never reused") from error
        try:
            os.chmod(self.run_dir, EVIDENCE_DIR_MODE, follow_symlinks=False)
        except (NotImplementedError, TypeError):
            os.chmod(self.run_dir, EVIDENCE_DIR_MODE)
        if open_observations:
            self.open_observations()

    @classmethod
    def create(cls, evidence_parent: str | Path, run_id: str | None = None, **kwargs: Any) -> "W8EvidenceWriter":
        return cls(evidence_parent, run_id, **kwargs)

    def _target(self, rel: str | Path) -> Path:
        if self.closed:
            raise EvidenceWriteError("path-validation", str(rel), "evidence writer is closed")
        relative = safe_relative_path(rel)
        target = self.run_dir / relative
        try:
            target.relative_to(self.run_dir)
        except ValueError as error:
            raise EvidenceWriteError("path-validation", str(rel), "path escapes evidence run directory") from error
        _reject_symlink_components(self.run_dir, target)
        _ensure_directory(target.parent)
        return target

    def _record_error(self, step: str, target: str, error: Exception) -> None:
        self.write_errors.append({"step": step, "target": target, "error": str(error)[:500]})

    def write_bytes(self, rel: str | Path, data: bytes, *, step: str = "evidence") -> dict[str, Any]:
        key = str(rel)
        if key in self.records:
            error = EvidenceWriteError(step, key, "evidence path was already written by this writer")
            self._record_error(step, key, error)
            raise error
        try:
            target = self._target(rel)
            secret_scan_bytes(data, str(target))
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            if hasattr(os, "O_NOFOLLOW"):
                flags |= os.O_NOFOLLOW
            try:
                fd = os.open(target, flags, EVIDENCE_FILE_MODE)
            except OSError as error:
                raise EvidenceWriteError(step, str(target), str(error)) from error
            try:
                os.fchmod(fd, EVIDENCE_FILE_MODE)
                view = memoryview(data)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise EvidenceWriteError(step, str(target), "os.write made no progress")
                    view = view[written:]
                os.fsync(fd)
            except Exception:
                raise
            finally:
                os.close(fd)
            record = {
                "path": _display_path(target, self.repo_root),
                "relative_path": key,
                "sha256": sha256_bytes(data),
                "length_bytes": len(data),
                "step": step,
                "mode": "0600",
                "o_excl": True,
                "no_follow_symlink": bool(hasattr(os, "O_NOFOLLOW")),
            }
            self.records[key] = record
            return record
        except Exception as error:
            if not isinstance(error, EvidenceError):
                error = EvidenceWriteError(step, key, str(error))
            self._record_error(step, key, error)
            raise

    def write_json(self, rel: str | Path, value: Any, *, step: str = "evidence") -> dict[str, Any]:
        try:
            data = canonical_json_bytes(value)
        except Exception as error:
            self._record_error(step, str(rel), error)
            raise
        return self.write_bytes(rel, data, step=step)

    def open_observations(self) -> None:
        if self.closed:
            raise EvidenceWriteError("observation", "observations.jsonl", "evidence writer is closed")
        if self.observations_opened_once:
            raise EvidenceWriteError("observation", "observations.jsonl", "observation stream may be opened at most once")
        target = self._target("observations.jsonl")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            self.observations_fd = os.open(target, flags, EVIDENCE_FILE_MODE)
            os.fchmod(self.observations_fd, EVIDENCE_FILE_MODE)
        except OSError as error:
            raise EvidenceWriteError("observation", str(target), str(error)) from error
        self.observations_opened_once = True
        self.records["observations.jsonl"] = {
            "path": _display_path(target, self.repo_root),
            "relative_path": "observations.jsonl",
            "sha256": None,
            "length_bytes": 0,
            "step": "observation",
            "mode": "0600",
            "append_only": True,
            "o_excl": True,
            "finalized": False,
        }

    def append_observation(self, value: Any) -> None:
        if self.observations_fd is None or self.observations_closed:
            error = EvidenceWriteError("observation", "observations.jsonl", "observation stream is not open")
            self._record_error("observation", "observations.jsonl", error)
            raise error
        try:
            data = canonical_json_bytes(value)
            secret_scan_bytes(data, "observations.jsonl record")
            view = memoryview(data)
            while view:
                written = os.write(self.observations_fd, view)
                if written <= 0:
                    raise EvidenceWriteError("observation", "observations.jsonl", "os.write made no progress")
                view = view[written:]
            os.fsync(self.observations_fd)
        except Exception as error:
            self._record_error("observation", "observations.jsonl", error)
            raise
        self.records["observations.jsonl"]["length_bytes"] += len(data)

    def close_observations(self) -> dict[str, Any]:
        if self.observations_closed:
            return dict(self.records.get("observations.jsonl") or {})
        if self.observations_fd is not None:
            os.fsync(self.observations_fd)
            os.close(self.observations_fd)
            self.observations_fd = None
        self.observations_closed = True
        target = self.run_dir / "observations.jsonl"
        if target.exists() and "observations.jsonl" in self.records:
            digest, length = sha256_file(target)
            self.records["observations.jsonl"].update({"sha256": digest, "length_bytes": length, "finalized": True})
        return dict(self.records.get("observations.jsonl") or {})

    def write_case_pod(self, case_id: str, pod: Mapping[str, Any], *, step: str = "case-pod") -> dict[str, Any]:
        component = safe_component(case_id, label="case_id")
        return self.write_json(Path("cases") / component / "case-pod.json", dict(pod), step=step)

    def write_crash_case_pod(
        self,
        case_id: str,
        *,
        pre_export: Mapping[str, Any],
        post_export: Mapping[str, Any],
        kill_evidence: Mapping[str, Any],
        case_pod: Mapping[str, Any],
        postmaster_log_excerpt: Mapping[str, Any] | None = None,
        postmaster_log_bytes: bytes | None = None,
    ) -> dict[str, dict[str, Any]]:
        """Immediately persist one crash case pod, file by file, without waiting for summary.

        This is deliberately not transactional across files.  If a later write
        fails or the writer process dies, earlier files remain byte-immutable
        partial evidence and the missing tail makes the case/run incomplete.
        """
        component = safe_component(case_id, label="case_id")
        base = Path("cases") / component
        records: dict[str, dict[str, Any]] = {}
        if postmaster_log_excerpt is not None:
            records["postmaster_log_excerpt"] = self.write_json(base / "postmaster-log-excerpt.json", dict(postmaster_log_excerpt), step="crash-pod-postmaster-log")
        if postmaster_log_bytes is not None:
            records["postmaster_log_bytes"] = self.write_bytes(base / "postmaster-log-excerpt.log", postmaster_log_bytes, step="crash-pod-postmaster-log-bytes")
        records["pre_export"] = self.write_json(base / "pre-export.json", dict(pre_export), step="crash-pod-pre-export")
        records["post_export"] = self.write_json(base / "post-export.json", dict(post_export), step="crash-pod-post-export")
        records["kill_evidence"] = self.write_json(base / "kill-evidence.json", dict(kill_evidence), step="crash-pod-kill-evidence")
        records["case_pod"] = self.write_json(base / "case-pod.json", dict(case_pod), step="crash-pod-case")
        return records

    def copy_postmaster_log_excerpt(
        self,
        case_id: str,
        source_path: str | Path,
        *,
        start_offset: int = 0,
        max_bytes: int = MAX_POSTMASTER_EXCERPT_BYTES,
    ) -> dict[str, Any]:
        """Copy a bounded postmaster log excerpt before scratch cleanup."""
        component = safe_component(case_id, label="case_id")
        meta, data = read_postmaster_log_excerpt(source_path, start_offset=start_offset, max_bytes=max_bytes)
        base = Path("cases") / component
        data_record = self.write_bytes(base / "postmaster-log-excerpt.log", data, step="postmaster-log-excerpt")
        meta = dict(meta)
        meta["data_record"] = data_record
        meta_record = self.write_json(base / "postmaster-log-excerpt-meta.json", meta, step="postmaster-log-excerpt-meta")
        return {"metadata": meta, "metadata_record": meta_record, "data_record": data_record}

    def write_handoff(self, handoff_dir: str | Path, value: Mapping[str, Any], *, run_id: str | None = None) -> dict[str, Any]:
        """Hardened green-handoff primitive reserved for Lane E.

        Lane D exposes but never invokes this primitive.  Lane E remains
        responsible for calling it only after the full matrix is green.
        """
        expected_run_id = run_id or self.run_id
        if expected_run_id != self.run_id:
            raise EvidenceWriteError("handoff", str(expected_run_id), "handoff run id does not match writer run id")
        component = safe_component(expected_run_id, label="handoff run_id")
        directory = Path(handoff_dir)
        _ensure_directory(directory)
        if directory.is_symlink() or not directory.is_dir():
            raise EvidenceWriteError("handoff", str(directory), "handoff directory is not a non-symlink directory")
        target = directory / f"{component}.json"
        data = canonical_json_bytes(dict(value))
        secret_scan_bytes(data, "green handoff")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        if hasattr(os, "O_NOFOLLOW"):
            flags |= os.O_NOFOLLOW
        try:
            fd = os.open(target, flags, EVIDENCE_FILE_MODE)
        except OSError as error:
            raise EvidenceWriteError("handoff", str(target), str(error)) from error
        try:
            os.fchmod(fd, EVIDENCE_FILE_MODE)
            view = memoryview(data)
            while view:
                written = os.write(fd, view)
                if written <= 0:
                    raise EvidenceWriteError("handoff", str(target), "os.write made no progress")
                view = view[written:]
            os.fsync(fd)
        finally:
            os.close(fd)
        record = {
            "path": _display_path(target, self.repo_root),
            "sha256": sha256_bytes(data),
            "length_bytes": len(data),
            "step": "handoff",
            "mode": "0600",
            "o_excl": True,
            "no_follow_symlink": bool(hasattr(os, "O_NOFOLLOW")),
        }
        self.records[f"handoff/{component}.json"] = record
        return record

    def close(self, *, close_reason: str = "writer_completed") -> dict[str, Any]:
        if self.closed:
            return dict(self.close_record or {})
        observations = self.close_observations()
        payload = {
            "schema_version": EVIDENCE_API_VERSION,
            "authorization_boundary": AUTHORIZATION_BOUNDARY,
            "run_id": self.run_id,
            "closed_utc": utc_now(),
            "close_reason": close_reason,
            "writer_close_semantics": "presence means observations were fsynced/closed and this manifest was written; absence means writer crash or incomplete run",
            "run_id_reuse": "never_reuse_fresh_directory_required",
            "observations": observations,
            "records": self.records,
            "write_errors": self.write_errors,
        }
        record = self.write_json("writer-close.json", payload, step="writer-close")
        self.closed = True
        self.close_record = record
        return record

    def __enter__(self) -> "W8EvidenceWriter":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if not self.closed:
            reason = "writer_completed" if exc_type is None else "writer_incomplete_context_exception"
            self.close(close_reason=reason)


__all__ = [
    "AUTHORIZATION_BOUNDARY",
    "EVIDENCE_API_VERSION",
    "EVIDENCE_DIR_MODE",
    "EVIDENCE_FILE_MODE",
    "MAX_POSTMASTER_EXCERPT_BYTES",
    "RUN_ID_PREFIX",
    "SECRET_PATTERNS",
    "EvidenceError",
    "EvidenceWriteError",
    "SecretScanError",
    "W8EvidenceWriter",
    "canonical_json_bytes",
    "canonical_json_sha256",
    "make_run_id",
    "read_postmaster_log_excerpt",
    "safe_component",
    "safe_relative_path",
    "secret_scan_bytes",
    "sha256_bytes",
    "sha256_file",
    "utc_now",
]
