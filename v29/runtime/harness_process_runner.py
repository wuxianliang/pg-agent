"""H4-02: local subprocess invoker for the harness process adapter.

This is the transport used by the adapter.  It is deliberately *not* the V25
native owner: it proves the frame protocol end to end.  It enforces a hard
timeout, kills on expiry, and never retries.
"""
from __future__ import annotations

import base64
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

TIMEOUT_STATUS = "timeout"
CRASH_STATUS = "crashed"


@dataclass(frozen=True)
class SubprocessOutcome:
    status: str
    output: bytes = b""
    stderr: bytes = b""
    exit_code: int | None = None


class SubprocessInvoker:
    def __init__(self, command: Sequence[str], *, cwd: str | None = None, env: dict[str, str] | None = None) -> None:
        if not command:
            raise ValueError("command must be non-empty")
        self.command = list(command)
        self.cwd = cwd
        self.env = env

    def _response(self, status: str, output: bytes = b"", stderr: bytes = b"", exit_code: int | None = None) -> bytes:
        return (
            json.dumps(
                {
                    "v": 1,
                    "status": status,
                    "output_b64": base64.b64encode(output).decode("ascii"),
                    "stderr_b64": base64.b64encode(stderr[: 16 * 1024]).decode("ascii"),
                    "exit_code": exit_code,
                },
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )

    def __call__(self, frame: bytes, timeout_ms: int) -> bytes:
        process = subprocess.Popen(
            self.command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=self.cwd,
            env=self.env,
        )
        try:
            out, err = process.communicate(frame, timeout=timeout_ms / 1000.0)
        except subprocess.TimeoutExpired:
            process.kill()
            out, err = process.communicate()
            return self._response(TIMEOUT_STATUS, stderr=err or b"", exit_code=None)
        if process.returncode != 0:
            return self._response(CRASH_STATUS, stderr=err or b"", exit_code=process.returncode)
        return out


def script_command(mode: str = "ok", *, python: str | None = None) -> list[str]:
    fixture = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "process_harness.py"
    return [python or sys.executable, str(fixture), mode]


__all__ = ["SubprocessOutcome", "SubprocessInvoker", "script_command", "TIMEOUT_STATUS", "CRASH_STATUS"]
