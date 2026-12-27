"""V29 G5H H4-01: harness process adapter over the V25 process profile.

This module is the *adapter* half of S3: it validates a frozen
``v25-process-invoke-v1`` profile, builds the strict JSON request frame,
parses the bounded response frame, and maps the result to the V29/V25
``ExecutionResult`` vocabulary.  It never spawns a process itself; the
caller injects an ``invoker``.  It never retries: every path calls the
invoker at most once.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from v29.runtime.gateway import ExecutionResult

PROFILE = "v25-process-invoke-v1"
REQUEST_LIMIT = 1024 * 1024
RESPONSE_LIMIT = 64 * 1024
STDERR_LIMIT = 16 * 1024
TIMEOUT_MIN = 1
TIMEOUT_MAX = 86_400_000
STATUSES = frozenset({"ok", "error", "timeout", "not_started", "crashed"})
_FRAME_KEYS = frozenset({"v", "profile", "descriptor_digest", "input_b64", "timeout_ms"})
_RESPONSE_KEYS = frozenset({"v", "status", "output_b64", "stderr_b64", "exit_code"})
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_SECRET_KEY = re.compile(r"(^|_)(key|token|secret)($|_)", re.IGNORECASE)


class ProcessProfileError(ValueError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


class ProcessProtocolError(ValueError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _check_abs_path(value: Any, name: str) -> str:
    if type(value) is not str or not value:
        raise ProcessProfileError(f"invalid_{name}", "must be a non-empty string")
    if "\x00" in value:
        raise ProcessProfileError(f"invalid_{name}", "NUL")
    if not value.startswith("/"):
        raise ProcessProfileError(f"invalid_{name}", "must be absolute")
    if ".." in value.split("/"):
        raise ProcessProfileError(f"invalid_{name}", "must not contain ..")
    return value


def _check_argv(argv: Sequence[str]) -> tuple[str, ...]:
    if not isinstance(argv, (tuple, list)) or not argv:
        raise ProcessProfileError("invalid_argv", "must be a non-empty sequence")
    out: list[str] = []
    for index, item in enumerate(argv):
        if type(item) is not str or not item:
            raise ProcessProfileError("invalid_argv", f"argv[{index}] must be a non-empty string")
        if "\x00" in item or ".." in item.split("/"):
            raise ProcessProfileError("invalid_argv", f"argv[{index}] is not canonical")
        if index == 0 and not item.startswith("/") and "/" in item:
            raise ProcessProfileError("invalid_argv", "argv0 with a separator must be absolute")
        out.append(item)
    return tuple(out)


def _check_env(env: Mapping[str, str]) -> Mapping[str, str]:
    if env is None:
        return {}
    if not isinstance(env, Mapping):
        raise ProcessProfileError("invalid_env", "must be a mapping")
    for key, value in env.items():
        if type(key) is not str or not key or "\x00" in key or "=" in key:
            raise ProcessProfileError("invalid_env", "invalid key")
        if type(value) is not str or "\x00" in value:
            raise ProcessProfileError("invalid_env", "invalid value")
        upper = key.upper()
        if _SECRET_KEY.search(key) or upper.startswith("PG") or upper.startswith("DEEPSEEK"):
            raise ProcessProfileError("forbidden_env", f"{key} is forbidden")
    return dict(env)


@dataclass(frozen=True)
class ProcessProfileV1:
    artifact_path: str
    cwd: str
    argv: Sequence[str]
    timeout_ms: int
    runtime_digest: str
    descriptor_digest: str
    interpreter_path: str | None = None
    launcher_path: str | None = None
    env: Mapping[str, str] = field(default_factory=dict)
    profile: str = PROFILE

    def __post_init__(self) -> None:
        if self.profile != PROFILE:
            raise ProcessProfileError("unsupported_profile", str(self.profile))
        _check_abs_path(self.artifact_path, "artifact_path")
        _check_abs_path(self.cwd, "cwd")
        if self.interpreter_path is not None:
            _check_abs_path(self.interpreter_path, "interpreter_path")
        if self.launcher_path is not None:
            _check_abs_path(self.launcher_path, "launcher_path")
        object.__setattr__(self, "argv", _check_argv(self.argv))
        if type(self.timeout_ms) is not int or not TIMEOUT_MIN <= self.timeout_ms <= TIMEOUT_MAX:
            raise ProcessProfileError("invalid_timeout", str(self.timeout_ms))
        for name, value in (("runtime_digest", self.runtime_digest), ("descriptor_digest", self.descriptor_digest)):
            if type(value) is not str or not _HEX64.match(value):
                raise ProcessProfileError(f"invalid_{name}", str(value))
        object.__setattr__(self, "env", _check_env(self.env))


@dataclass(frozen=True)
class ProcessResult:
    status: str
    output: bytes
    stderr: bytes
    exit_code: int | None = None


def _b64decode(value: Any, name: str) -> bytes:
    if type(value) is not str:
        raise ProcessProtocolError(f"invalid_{name}", "must be base64 text")
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise ProcessProtocolError(f"invalid_{name}", "bad base64") from None


class HarnessProcessAdapter:
    def __init__(
        self,
        profile: ProcessProfileV1,
        *,
        invoker: Callable[[bytes, int], Any],
        output_decoder: Callable[[str, bytes], Any] | None = None,
        cancel: Callable[[], Any] | None = None,
        cleanup: Callable[[], Any] | None = None,
        request_limit: int = REQUEST_LIMIT,
        response_limit: int = RESPONSE_LIMIT,
        stderr_limit: int = STDERR_LIMIT,
    ) -> None:
        if not callable(invoker):
            raise ValueError("invoker must be callable")
        self.profile = profile
        self._invoker = invoker
        self._decoder = output_decoder or (lambda _key, output: output)
        self._cancel = cancel
        self._cleanup = cleanup
        self._request_limit = request_limit
        self._response_limit = response_limit
        self._stderr_limit = stderr_limit

    # ---- frame -----------------------------------------------------------
    def build_frame(self, request_bytes: bytes, timeout_ms: int | None = None) -> bytes:
        if type(request_bytes) is not bytes:
            raise ProcessProtocolError("invalid_request", "must be bytes")
        timeout = self.profile.timeout_ms if timeout_ms is None else timeout_ms
        if type(timeout) is not int or not TIMEOUT_MIN <= timeout <= TIMEOUT_MAX:
            raise ProcessProtocolError("invalid_timeout", str(timeout))
        frame = {
            "v": 1,
            "profile": self.profile.profile,
            "descriptor_digest": self.profile.descriptor_digest,
            "input_b64": base64.b64encode(request_bytes).decode("ascii"),
            "timeout_ms": timeout,
        }
        encoded = (json.dumps(frame, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")
        if len(encoded) > self._request_limit:
            raise ProcessProtocolError("request_too_large", str(len(encoded)))
        return encoded

    # ---- response --------------------------------------------------------
    def parse_response(self, data: bytes) -> ProcessResult:
        if type(data) is not bytes:
            raise ProcessProtocolError("invalid_response", "must be bytes")
        if len(data) > self._response_limit:
            raise ProcessProtocolError("response_too_large", str(len(data)))
        try:
            text = data.decode("utf-8")
            document = json.loads(text)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ProcessProtocolError("invalid_response", "not UTF-8 JSON") from None
        if type(document) is not dict or set(document) != _RESPONSE_KEYS:
            raise ProcessProtocolError("invalid_response", "closed keys")
        if document["v"] != 1:
            raise ProcessProtocolError("unsupported_version", str(document["v"]))
        status = document["status"]
        if status not in STATUSES:
            raise ProcessProtocolError("invalid_status", str(status))
        output = _b64decode(document["output_b64"], "output_b64")
        stderr = _b64decode(document["stderr_b64"], "stderr_b64")[: self._stderr_limit]
        exit_code = document["exit_code"]
        if exit_code is not None and (type(exit_code) is not int or exit_code < 0):
            raise ProcessProtocolError("invalid_exit_code", str(exit_code))
        return ProcessResult(status=status, output=output, stderr=stderr, exit_code=exit_code)

    # ---- mapping ---------------------------------------------------------
    def to_execution_result(self, key: str, result: ProcessResult) -> ExecutionResult:
        if result.status == "ok":
            try:
                value = self._decoder(key, result.output)
            except Exception:
                return ExecutionResult("responded_error", error={"status": "ok", "reason": "output_schema_mismatch"}, cleanup="complete")
            return ExecutionResult("responded_ok", value=value, cleanup="complete")
        if result.status == "error":
            return ExecutionResult(
                "responded_error",
                error={"status": "error", "exit_code": result.exit_code, "stderr_len": len(result.stderr)},
                cleanup="complete",
            )
        if result.status == "not_started":
            return ExecutionResult("known_not_sent", cleanup="complete")
        if result.status in ("timeout", "crashed"):
            return ExecutionResult(
                "send_uncertain",
                cleanup="unknown",
                residual_debt={"reason": "process_unknown", "status": result.status},
            )
        raise ProcessProtocolError("invalid_status", result.status)

    # ---- send ------------------------------------------------------------
    def send(self, key: str, request_bytes: bytes, timeout_ms: int | None = None) -> ExecutionResult:
        frame = self.build_frame(request_bytes, timeout_ms)
        timeout = self.profile.timeout_ms if timeout_ms is None else timeout_ms
        try:
            raw = self._invoker(frame, timeout)
        except Exception:
            return ExecutionResult(
                "send_uncertain",
                cleanup="unknown",
                residual_debt={"reason": "process_invoker_exception"},
            )
        try:
            result = self.parse_response(raw)
        except ProcessProtocolError as exc:
            return ExecutionResult(
                "responded_error",
                error={"status": "protocol", "reason": exc.reason, "detail": exc.detail},
                cleanup="complete",
            )
        return self.to_execution_result(key, result)

    # ---- lifecycle -------------------------------------------------------
    def cancel(self) -> Mapping[str, Any]:
        if self._cancel is None:
            return {"accepted": False, "reason": "unsupported"}
        self._cancel()
        return {"accepted": True}

    def cleanup(self) -> Mapping[str, Any]:
        if self._cleanup is None:
            return {"accepted": False, "reason": "unsupported"}
        self._cleanup()
        return {"accepted": True}


__all__ = [
    "PROFILE",
    "REQUEST_LIMIT",
    "RESPONSE_LIMIT",
    "STDERR_LIMIT",
    "STATUSES",
    "ProcessProfileError",
    "ProcessProtocolError",
    "ProcessProfileV1",
    "ProcessResult",
    "HarnessProcessAdapter",
]


# ---------------------------------------------------------------------------
# H4-03: session wrapper for cancel / unknown / reconcile without retry
# ---------------------------------------------------------------------------

_PENDING = "pending"
_TERMINAL = frozenset({"ok", "error", "unknown", "known_not_sent", "cancelled", "refused"})


@dataclass
class ProcessSessionRecord:
    key: str
    state: str = _PENDING
    result: "ExecutionResult | None" = None
    attempts: int = 0


class HarnessProcessSession:
    """Track process dispatches so unknown is never retried and reconcile is honest."""

    def __init__(self, adapter: "HarnessProcessAdapter") -> None:
        self._adapter = adapter
        self._records: dict[str, ProcessSessionRecord] = {}
        self._closed = False

    def dispatch(self, key: str, request: bytes, timeout_ms: int | None = None) -> "ExecutionResult":
        if self._closed:
            raise ProcessProtocolError("session_closed", "cleanup already ran")
        record = self._records.get(key)
        if record is not None and record.result is not None:
            return record.result  # exact replay: no second invocation
        if record is None:
            record = ProcessSessionRecord(key=key)
            self._records[key] = record
        record.attempts += 1
        result = self._adapter.send(key, request, timeout_ms)
        record.result = result
        record.state = {
            "responded_ok": "ok",
            "responded_error": "error",
            "known_not_sent": "known_not_sent",
            "send_uncertain": "unknown",
        }[result.disposition]
        return result

    def status(self, key: str) -> str:
        record = self._records.get(key)
        if record is None:
            return "unknown"
        if record.result is not None:
            return "found"
        return "pending" if record.state == _PENDING else record.state

    def reconcile(self, key: str, late_evidence: Mapping[str, Any]) -> "ExecutionResult":
        """Never executes.  Trusted negative evidence may classify not_sent."""
        record = self._records.get(key)
        if record is None or record.result is None:
            return ExecutionResult("send_uncertain", cleanup="unknown", residual_debt={"reason": "reconcile_unavailable"})
        if record.state in ("ok", "error"):
            return record.result
        if record.state == "known_not_sent":
            return record.result
        if late_evidence.get("trusted_not_sent") is True:
            result = ExecutionResult("known_not_sent", cleanup="complete")
            record.state = "known_not_sent"
            record.result = result
            return result
        return ExecutionResult(
            "send_uncertain",
            cleanup="unknown",
            residual_debt={"reason": "process_unknown", "reconcile": "unresolved"},
        )

    def cancel(self, key: str) -> Mapping[str, Any]:
        record = self._records.get(key)
        if record is not None and record.result is not None and record.state not in ("unknown",):
            return {"accepted": False, "reason": "already_settled"}
        outcome = self._adapter.cancel()
        if record is not None and record.state == _PENDING and outcome.get("accepted"):
            record.state = "cancelled"
            record.result = ExecutionResult("known_not_sent", cleanup="complete")
        return outcome

    def cleanup(self) -> Mapping[str, Any]:
        outcome = self._adapter.cleanup()
        self._closed = True
        return outcome


__all__ += ["ProcessSessionRecord", "HarnessProcessSession"]
