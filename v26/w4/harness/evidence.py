"""W4 evidence recording and transaction-boundary-safe JSON writers.

The W4 plan forbids evidence-file writes while a database transaction is open.
`EvidenceWriter` therefore checks every registered libpq-like connection is
idle (or already closed) before creating evidence JSON, refuses unconfirmed
broken backends, and uses O_EXCL so a run never overwrites previously written
evidence.  This is adapted from the W3 writer discipline with W4 schema names.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time
from typing import Any, Callable, Iterable, Mapping

EVIDENCE_SCHEMA = "w4-evidence-v1"
SUMMARY_SCHEMA = "w4-summary-v1"
HANDOFF_SCHEMA = "w4-to-w5-v1"
HARNESS_LOG_SCHEMA = "w4-harness-log-v1"
CATALOG_SCHEMA = "w4-catalog-scan-v1"
SCHEDULES_SCHEMA = "w4-schedules-v1"
INVERSE_SCHEMA = "w4-inverse-v1"
INDEX_SCHEMA = "w4-evidence-index-v1"
AUTHORIZATION_BOUNDARY = "spike_only_not_production"

# Numeric libpq constant.  Keeping the constant here avoids making the
# transaction-idle evidence discipline depend on Lane B's module being present.
PQTRANS_IDLE = 0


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


def compact_bytes(data: bytes, limit: int = 500) -> str:
    text = data.decode("utf-8", errors="replace")
    text = " ".join(text.strip().split())
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def compact_text(text: str, limit: int = 500) -> str:
    return compact_bytes(text.encode("utf-8", errors="replace"), limit)


def json_text(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_json(path: Path, value: Any) -> None:
    """Write formatted JSON, replacing `path` (reserved for non-evidence caches)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json_text(value), encoding="utf-8")


def write_json_new(path: Path, value: Any) -> None:
    """Write formatted JSON with O_EXCL; fail rather than overwrite evidence."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = json_text(value).encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd >= 0:
            os.close(fd)


@dataclass
class CommandResult:
    argv: list[str]
    exit_code: int
    stdout: bytes
    stderr: bytes
    record: dict[str, Any]

    @property
    def stdout_text(self) -> str:
        return self.stdout.decode("utf-8", errors="replace")

    @property
    def stderr_text(self) -> str:
        return self.stderr.decode("utf-8", errors="replace")


class EvidenceLog:
    """Collect command, SQL, event, and artifact evidence for one gate run."""

    def __init__(self, name: str, *, repo_root: Path, metadata: Mapping[str, Any] | None = None) -> None:
        self.data: dict[str, Any] = {
            "schema": HARNESS_LOG_SCHEMA,
            "name": name,
            "created_at": utc_now(),
            "repo_root": str(repo_root),
            "metadata": dict(metadata or {}),
            "commands": [],
            "sql": [],
            "events": [],
            "artifacts": {},
        }

    def run(
        self,
        argv: list[str | os.PathLike[str]],
        *,
        cwd: Path,
        env: Mapping[str, str] | None = None,
        timeout: float = 30,
        input_bytes: bytes | None = None,
    ) -> CommandResult:
        argv_text = [os.fspath(part) for part in argv]
        started = time.monotonic()
        timed_out = False
        error: str | None = None
        try:
            done = subprocess.run(
                argv_text,
                cwd=cwd,
                env=dict(env) if env is not None else os.environ.copy(),
                input=input_bytes,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=timeout,
                check=False,
            )
            exit_code = done.returncode
            stdout = done.stdout
            stderr = done.stderr
        except FileNotFoundError as exc:
            exit_code = 127
            stdout = b""
            stderr = str(exc).encode("utf-8", errors="replace")
            error = "missing-executable"
        except subprocess.TimeoutExpired as exc:
            exit_code = 124
            stdout = exc.stdout if isinstance(exc.stdout, bytes) else (exc.stdout or "").encode()
            stderr = exc.stderr if isinstance(exc.stderr, bytes) else (exc.stderr or "").encode()
            timed_out = True
            error = "timeout"
        duration_ms = round((time.monotonic() - started) * 1000, 3)
        return self.record_command(
            argv_text,
            cwd=cwd,
            exit_code=exit_code,
            stdout=stdout,
            stderr=stderr,
            duration_ms=duration_ms,
            timeout_seconds=timeout,
            timed_out=timed_out,
            error=error,
        )

    def record_command(
        self,
        argv: list[str],
        *,
        cwd: Path,
        exit_code: int,
        stdout: bytes,
        stderr: bytes,
        duration_ms: float,
        timeout_seconds: float | None = None,
        timed_out: bool = False,
        error: str | None = None,
    ) -> CommandResult:
        record = {
            "argv": argv,
            "cwd": str(cwd),
            "exit_code": exit_code,
            "duration_ms": duration_ms,
            "timeout_seconds": timeout_seconds,
            "timed_out": timed_out,
            "error": error,
            "stdout_bytes": len(stdout),
            "stderr_bytes": len(stderr),
            "stdout_sha256": sha256_bytes(stdout),
            "stderr_sha256": sha256_bytes(stderr),
            "stdout_preview": compact_bytes(stdout),
            "stderr_preview": compact_bytes(stderr),
        }
        self.data["commands"].append(record)
        return CommandResult(argv, exit_code, stdout, stderr, record)

    def event(self, kind: str, **fields: Any) -> None:
        self.data["events"].append({"at": utc_now(), "kind": kind, **fields})

    def sql(self, label: str, statement: str, outcome: str, **fields: Any) -> None:
        encoded = statement.encode("utf-8", errors="replace")
        self.data["sql"].append(
            {
                "at": utc_now(),
                "label": label,
                "outcome": outcome,
                "statement_sha256": sha256_bytes(encoded),
                "statement_preview": compact_bytes(encoded, 240),
                **fields,
            }
        )

    def artifact(self, path: Path, *, role: str, repo_root: Path | None = None) -> dict[str, Any]:
        digest = sha256_file(path)
        try:
            display = str(path.relative_to(repo_root)) if repo_root is not None else str(path)
        except ValueError:
            display = str(path)
        entry = {"path": display, "role": role, "sha256": digest, "bytes": path.stat().st_size}
        self.data["artifacts"][display] = entry
        return entry

    def finish(self) -> None:
        self.data["finished_at"] = utc_now()

    def write(self, path: Path) -> None:
        if "finished_at" not in self.data:
            self.finish()
        write_json(path, self.data)


class EvidenceWriteError(RuntimeError):
    pass


_SAFE_PATH_COMPONENT = re.compile(r"\A[A-Za-z0-9_.-]+\Z")


def safe_path_component(value: object, *, label: str) -> str:
    text = str(value)
    if not text or not _SAFE_PATH_COMPONENT.match(text):
        raise EvidenceWriteError(f"unsafe evidence path component for {label}: {text!r}")
    return text


class EvidenceWriter:
    """Exclusive evidence writer guarded by libpq transaction state.

    A closed connection is acceptable because it cannot hold an open database
    transaction.  An open connection must report PQTRANS_IDLE; PQTRANS_UNKNOWN
    is refused because the writer cannot prove the no-transaction invariant.
    Connections marked broken by a lane driver must additionally have been
    confirmed as backend-exited before any summary/index is publishable.
    """

    def __init__(
        self,
        run_dir: Path,
        *,
        connections: Iterable[Any] = (),
        iteration_validator: Callable[[dict[str, Any]], list[str]] | None = None,
    ) -> None:
        self.run_dir = run_dir
        self.connections = list(connections)
        self.iteration_validator = iteration_validator
        self._broken_backend_confirmations: dict[int, bool] = {}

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
            except Exception as exc:  # noqa: BLE001 - refuse closed-world evidence writes on inspection failure
                problems.append(f"connection[{index}] transaction status unreadable: {type(exc).__name__}: {exc}")
                continue
            if status != PQTRANS_IDLE:
                problems.append(f"connection[{index}] is {status_name}, not PQTRANS_IDLE")
        if problems:
            raise EvidenceWriteError("refusing evidence write while transaction state is not idle: " + "; ".join(problems))

    def write_json_exclusive(self, relative_path: Path, value: Any) -> Path:
        self.assert_outside_transactions()
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise EvidenceWriteError(f"unsafe evidence relative path: {relative_path}")
        path = self.run_dir / relative_path
        write_json_new(path, value)
        return path

    def write_iteration(self, case_id: str, iteration_or_attempt: object, document: dict[str, Any]) -> Path:
        case_component = safe_path_component(case_id, label="case_id")
        iteration_component = safe_path_component(iteration_or_attempt, label="iteration_or_attempt")
        if self.iteration_validator is not None:
            errors = self.iteration_validator(document)
            if errors:
                raise EvidenceWriteError("refusing to write schema-invalid iteration evidence: " + "; ".join(errors))
        return self.write_json_exclusive(Path(case_component) / f"{iteration_component}.json", document)

    def write_catalog(self, document: dict[str, Any]) -> Path:
        if document.get("schema_version") != CATALOG_SCHEMA:
            raise EvidenceWriteError("catalog schema_version is not w4-catalog-scan-v1")
        return self.write_json_exclusive(Path("catalog.json"), document)

    def write_schedules(self, document: dict[str, Any]) -> Path:
        if document.get("schema_version") != SCHEDULES_SCHEMA:
            raise EvidenceWriteError("schedules schema_version is not w4-schedules-v1")
        return self.write_json_exclusive(Path("schedules.json"), document)

    def write_inverse(self, document: dict[str, Any]) -> Path:
        if document.get("schema_version") != INVERSE_SCHEMA:
            raise EvidenceWriteError("inverse schema_version is not w4-inverse-v1")
        return self.write_json_exclusive(Path("inverse.json"), document)

    def write_summary(self, summary: dict[str, Any]) -> Path:
        if summary.get("schema_version") != SUMMARY_SCHEMA:
            raise EvidenceWriteError("summary schema_version is not w4-summary-v1")
        return self.write_json_exclusive(Path("summary.json"), summary)

    def write_harness_log(self, log: EvidenceLog) -> Path:
        if "finished_at" not in log.data:
            log.finish()
        return self.write_json_exclusive(Path("harness-log.json"), log.data)

    def write_index(self, index: dict[str, Any]) -> Path:
        """Write the run index last.  Its presence means earlier writes completed."""
        if index.get("schema_version") != INDEX_SCHEMA:
            raise EvidenceWriteError("index schema_version is not w4-evidence-index-v1")
        return self.write_json_exclusive(Path("index.json"), index)
