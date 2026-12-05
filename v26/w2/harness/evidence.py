"""Shared W2 evidence recording helpers.

The format is intentionally small and language-neutral so both candidate
extensions can emit comparable evidence without depending on each other.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from typing import Any, Mapping

EVIDENCE_SCHEMA = "v26-w2-evidence-v1"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_bytes(data: bytes, limit: int = 500) -> str:
    text = data.decode("utf-8", errors="replace")
    text = " ".join(text.strip().split())
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def compact_text(text: str, limit: int = 500) -> str:
    return compact_bytes(text.encode("utf-8", errors="replace"), limit)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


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
    """Collect command, SQL, event, and artifact evidence.

    Command records contain exact argv, cwd, exit code, durations, output byte
    lengths, SHA-256 hashes, and bounded previews. Raw stdout/stderr are not
    embedded wholesale; callers can add a separate artifact when full output is
    deliberately evidence-bearing.
    """

    def __init__(self, name: str, *, repo_root: Path, metadata: Mapping[str, Any] | None = None) -> None:
        self.data: dict[str, Any] = {
            "schema": EVIDENCE_SCHEMA,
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
        """Record a command run outside this helper when the caller already captured its output."""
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
