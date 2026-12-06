"""Run-scoped W5 evidence writers with transaction-idle O_EXCL discipline.

This adapts the W4 writer discipline but keeps every artifact immutable under a
run-scoped directory.  It deliberately does not implement or emulate W4's
singleton handoff overwrite mechanism.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, Iterable

from .schema import CELL_EVIDENCE_SCHEMA, INDEX_SCHEMA, SUMMARY_SCHEMA

PQTRANS_IDLE = 0
EVIDENCE_FILE_MODE = 0o600
EVIDENCE_DIR_MODE = 0o700


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_json(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


class EvidenceWriteError(RuntimeError):
    pass


def write_json_new(path: Path, value: Any) -> None:
    """Write formatted JSON with O_EXCL and mode 0600; never overwrite evidence.

    If the write fails, the partial file is left in place as failure scene
    evidence rather than silently removed or rewritten.
    """
    path.parent.mkdir(parents=True, exist_ok=True, mode=EVIDENCE_DIR_MODE)
    payload = json_text(value).encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, EVIDENCE_FILE_MODE)
    try:
        os.fchmod(fd, EVIDENCE_FILE_MODE)
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd >= 0:
            os.close(fd)


_SAFE_PATH_COMPONENT = re.compile(r"\A[A-Za-z0-9_.:-]+\Z")


def safe_path_component(value: object, *, label: str) -> str:
    text = str(value)
    if not text or not _SAFE_PATH_COMPONENT.match(text):
        raise EvidenceWriteError(f"unsafe evidence path component for {label}: {text!r}")
    if text in {".", ".."} or text.startswith("."):
        raise EvidenceWriteError(f"unsafe hidden/traversal evidence path component for {label}: {text!r}")
    return text


def prepare_run_dir(root: Path, run_id: str, *, label: str = "evidence") -> Path:
    component = safe_path_component(run_id, label=f"{label} run_id")
    if not component.startswith("w5-"):
        raise EvidenceWriteError(f"{label} run_id must start with w5-: {component!r}")
    root.mkdir(parents=True, exist_ok=True)
    run_dir = root / component
    try:
        run_dir.mkdir(mode=EVIDENCE_DIR_MODE, exist_ok=False)
    except FileExistsError as exc:
        raise EvidenceWriteError(f"{label} run directory already exists: {run_dir}") from exc
    os.chmod(run_dir, EVIDENCE_DIR_MODE)
    return run_dir


def _chmod_directories_up_to(path: Path, stop: Path) -> None:
    current = path.parent
    stop = stop.resolve()
    try:
        current.resolve().relative_to(stop)
    except (OSError, ValueError) as exc:
        raise EvidenceWriteError(f"evidence path escapes run directory: {path}") from exc
    while True:
        os.chmod(current, EVIDENCE_DIR_MODE)
        if current.resolve() == stop:
            return
        if current.parent == current:
            raise EvidenceWriteError(f"evidence path does not reach run directory: {path}")
        current = current.parent


class EvidenceWriter:
    """Exclusive run-scoped writer guarded by registered connection state."""

    def __init__(
        self,
        run_dir: Path,
        *,
        connections: Iterable[Any] = (),
        cell_validator: Callable[[dict[str, Any]], list[str]] | None = None,
    ) -> None:
        self.run_dir = run_dir
        self.connections = list(connections)
        self.cell_validator = cell_validator
        self._broken_backend_confirmations: dict[int, bool] = {}
        self._index_written = False
        self.write_log: list[dict[str, Any]] = []

    @property
    def index_written(self) -> bool:
        return self._index_written

    def register_connection(self, conn: Any) -> None:
        if conn not in self.connections:
            self.connections.append(conn)

    def confirm_broken_backend_exit(self, conn: Any, *, confirmed: bool = True) -> None:
        self._broken_backend_confirmations[id(conn)] = bool(confirmed)

    def assert_outside_transactions(self) -> None:
        problems: list[str] = []
        for index, conn in enumerate(self.connections):
            if conn is None:
                continue
            if getattr(conn, "broken", False) and not self._broken_backend_confirmations.get(id(conn), False):
                problems.append(f"connection[{index}] is broken without confirmed backend exit")
                continue
            if getattr(conn, "closed", False):
                continue
            try:
                status = conn.transaction_status()
                status_name = conn.transaction_status_name()
            except Exception as exc:  # noqa: BLE001 - closed-world evidence writes refuse inspection failure
                problems.append(f"connection[{index}] transaction status unreadable: {type(exc).__name__}: {exc}")
                continue
            if status != PQTRANS_IDLE:
                problems.append(f"connection[{index}] is {status_name}, not PQTRANS_IDLE")
        if problems:
            raise EvidenceWriteError("refusing evidence write while transaction state is not idle: " + "; ".join(problems))

    def write_json_exclusive(self, relative_path: Path, value: Any) -> Path:
        if self._index_written:
            raise EvidenceWriteError("refusing to write evidence after index.json; index must be last")
        self.assert_outside_transactions()
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise EvidenceWriteError(f"unsafe evidence relative path: {relative_path}")
        path = self.run_dir / relative_path
        try:
            path.parent.resolve().relative_to(self.run_dir.resolve())
        except (OSError, ValueError) as exc:
            raise EvidenceWriteError(f"evidence path escapes run directory before write: {path}") from exc
        write_json_new(path, value)
        _chmod_directories_up_to(path, self.run_dir)
        self.write_log.append({"path": str(relative_path), "written_at": utc_now(), "sha256": sha256_file(path)})
        return path

    def write_cell_evidence(self, cell_id: str, label: object, document: dict[str, Any]) -> Path:
        cell_component = safe_path_component(cell_id, label="cell_id")
        label_component = safe_path_component(label, label="cell evidence label")
        if document.get("schema_version") != CELL_EVIDENCE_SCHEMA:
            raise EvidenceWriteError(f"cell evidence schema_version is not {CELL_EVIDENCE_SCHEMA}")
        if self.cell_validator is not None:
            errors = self.cell_validator(document)
            if errors:
                raise EvidenceWriteError("refusing schema-invalid cell evidence: " + "; ".join(errors))
        return self.write_json_exclusive(Path("cells") / cell_component / f"{label_component}.json", document)

    def write_summary(self, summary: dict[str, Any]) -> Path:
        if summary.get("schema_version") != SUMMARY_SCHEMA:
            raise EvidenceWriteError(f"summary schema_version is not {SUMMARY_SCHEMA}")
        return self.write_json_exclusive(Path("summary.json"), summary)

    def write_index(self, index: dict[str, Any]) -> Path:
        """Write index.json last and permanently close this writer."""
        if index.get("schema_version") != INDEX_SCHEMA:
            raise EvidenceWriteError(f"index schema_version is not {INDEX_SCHEMA}")
        path = self.write_json_exclusive(Path("index.json"), index)
        self._index_written = True
        return path


@dataclass(frozen=True)
class FakeConnectionForTest:
    """Tiny local test double; narrow tests use it without opening sockets."""

    status: int = PQTRANS_IDLE
    status_name: str = "PQTRANS_IDLE"
    closed: bool = False
    broken: bool = False

    def transaction_status(self) -> int:
        return self.status

    def transaction_status_name(self) -> str:
        return self.status_name
