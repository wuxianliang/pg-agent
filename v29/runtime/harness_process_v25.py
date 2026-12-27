"""H4-05: V25 owner-backed invoker for the harness process adapter.

The harness adapter speaks the frame protocol; V25's native owner executes one
process invocation under a durable obligation.  This module is the seam between
them: the caller supplies an ``owner_execute(frame, timeout_ms)`` callable that
runs ``NativeOwnerExecute`` (or an equivalent test double) and returns a
mapping in the V25 outcome vocabulary.  The invoker maps that mapping back to
the bounded response frame the adapter expects.

It never retries and never fabricates a settled outcome.
"""
from __future__ import annotations

import base64
import json
from typing import Any, Callable, Mapping

STATUS_MAP = {
    "succeeded": "ok",
    "responded_ok": "ok",
    "failed": "error",
    "responded_error": "error",
    "not_sent": "not_started",
    "known_not_sent": "not_started",
    "unknown": "timeout",
    "send_uncertain": "timeout",
}


class V25ProcessInvoker:
    """Adapt a V25 owner execution into the adapter's response frame."""

    def __init__(self, owner_execute: Callable[[bytes, int], Mapping[str, Any]]) -> None:
        if not callable(owner_execute):
            raise ValueError("owner_execute must be callable")
        self._execute = owner_execute
        self.calls = 0

    def _frame(self, status: str, output: bytes, stderr: bytes, exit_code: int | None) -> bytes:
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
        self.calls += 1
        try:
            outcome = self._execute(frame, timeout_ms)
        except Exception:
            return self._frame("timeout", b"", b"", None)
        if not isinstance(outcome, Mapping):
            return self._frame("timeout", b"", b"", None)
        disposition = outcome.get("disposition") or outcome.get("status")
        status = STATUS_MAP.get(str(disposition))
        if status is None:
            return self._frame("timeout", b"", b"", None)
        output = outcome.get("output") or b""
        stderr = outcome.get("stderr") or b""
        if type(output) is not bytes:
            output = bytes(output)
        if type(stderr) is not bytes:
            stderr = bytes(stderr)
        exit_code = outcome.get("exit_code")
        if exit_code is not None and (type(exit_code) is not int or exit_code < 0):
            exit_code = None
        return self._frame(status, output, stderr, exit_code)


__all__ = ["V25ProcessInvoker", "STATUS_MAP"]
