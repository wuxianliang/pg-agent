"""Run-scoped immutable evidence primitives for the W7 spike."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

EVIDENCE_DIR_MODE = 0o700
EVIDENCE_FILE_MODE = 0o600
SAFE_COMPONENT = re.compile(r"\A[A-Za-z0-9_.:-]+\Z")


class EvidenceError(RuntimeError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def safe_component(value: object, *, label: str) -> str:
    text = str(value)
    if not text or not SAFE_COMPONENT.fullmatch(text) or text in {".", ".."} or text.startswith("."):
        raise EvidenceError(f"unsafe {label}: {text!r}")
    return text


def prepare_run_dir(root: Path, run_id: str) -> Path:
    component = safe_component(run_id, label="run_id")
    if not component.startswith("w7-"):
        raise EvidenceError("run_id must start with w7-")
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / component
    try:
        run_dir.mkdir(mode=EVIDENCE_DIR_MODE, exist_ok=False)
    except FileExistsError as exc:
        raise EvidenceError(f"run directory already exists: {run_dir}") from exc
    os.chmod(run_dir, EVIDENCE_DIR_MODE)
    return run_dir


def assert_no_secret_text(text: str) -> None:
    lowered = text.lower()
    markers = ("private key", "authorization: bearer", "authorization\": \"bearer", "aws_access_key_id", "deepseek_api_key=", "api_key=", "v26_synthetic_secret_marker")
    if any(marker in lowered for marker in markers):
        raise EvidenceError("refusing to write possible secret material")


class EvidenceWriter:
    def __init__(self, run_dir: Path) -> None:
        self.run_dir = run_dir
        self.records: list[dict[str, Any]] = []
        self.closed = False

    def write_bytes(self, relative_path: str, data: bytes, *, label: str = "evidence") -> Path:
        if self.closed:
            raise EvidenceError("evidence writer is closed")
        rel = Path(relative_path)
        if rel.is_absolute() or ".." in rel.parts:
            raise EvidenceError(f"unsafe evidence path: {relative_path}")
        path = self.run_dir / rel
        try:
            path.parent.resolve().relative_to(self.run_dir.resolve())
        except (OSError, ValueError) as exc:
            raise EvidenceError(f"evidence path escapes run directory: {path}") from exc
        path.parent.mkdir(parents=True, exist_ok=True, mode=EVIDENCE_DIR_MODE)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, EVIDENCE_FILE_MODE)
        except FileExistsError as exc:
            raise EvidenceError(f"evidence file already exists: {path}") from exc
        try:
            os.fchmod(fd, EVIDENCE_FILE_MODE)
            with os.fdopen(fd, "wb") as handle:
                fd = -1
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            if fd >= 0:
                os.close(fd)
        self.records.append({"path": relative_path, "label": label, "sha256": sha256_file(path), "length_bytes": len(data)})
        return path

    def write_json(self, relative_path: str, value: Any, *, label: str = "evidence") -> Path:
        payload = canonical_json_bytes(value) + b"\n"
        assert_no_secret_text(payload.decode("utf-8"))
        return self.write_bytes(relative_path, payload, label=label)

    def close(self) -> None:
        self.closed = True
