"""V29 G10 N2: the `native_service` executor / supervisor.

One generation, one child, one in-flight call. The executor owns everything the
Cordis plane must never own:

* the process handle and the pipes (they are **local state**, never identity and
  never persisted as authority);
* the artifact self-check (V29 hashes the bytes before spawn; the child's
  self-report is not evidence);
* the environment allowlist (`LC_ALL`, `LANG`, `TZ` only - no `PG*`, no provider
  keys) and `close_fds`;
* the per-call deadline, request/output caps and the serial in-flight rule;
* dispose: logical refusal first, then drain, close, bounded kill and reap. A
  release is only `confirmed` when the child was reaped; otherwise the cleanup
  stays `pending`/`unknown` and the caller must not claim the process is gone.

Deliberately absent: restart, retry, resend, a second scheduler, a database
connection, any network access, and any trust in a child-reported generation or
artifact digest.
"""
from __future__ import annotations

import os
import stat
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping

from v29.native import protocol as proto
from v29.native.binding import (
    DispatchCorrelationV1,
    NativeQualificationPolicyV1,
    QualificationDisabled,
    RuntimeBindingV1,
)
from v29.native.contracts import RESOURCE_POLICY_DEFAULTS, NativeServiceDescriptorV1

ENV_ALLOWLIST = ("LC_ALL", "LANG", "TZ")
FORBIDDEN_ENV_PREFIXES = ("PG", "DEEPSEEK_", "OPENAI_", "ANTHROPIC_", "AWS_", "GITHUB_", "STEPFUN_")

EXECUTOR_STATES = ("idle", "spawning", "handshaking", "ready", "disposing", "disposed", "failed")
CLEANUP_STATUSES = ("none", "pending", "unknown", "confirmed")

#: The child is launched from a fixed, harmless working directory: the host
#: never resolves a bare name, and a relative path can never be resolved against
#: the caller's cwd by accident.
CHILD_CWD = "/"

DEFAULT_GRACE_MS = 2_000
DEFAULT_REAP_MS = 5_000


class NativeExecutorError(RuntimeError):
    """Supervisor refusal with a stable ``code``."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(code if not detail else f"{code}: {detail}")


class NativeStartLost(NativeExecutorError):
    """The startup reservation was lost (slow start vs dispose); the child is closed."""

    def __init__(self, detail: str = "") -> None:
        super().__init__("start_lost", detail)


class NativeArtifactMismatch(NativeExecutorError):
    def __init__(self, detail: str = "") -> None:
        super().__init__("artifact_mismatch", detail)


@dataclass
class CleanupResult:
    """What the supervisor can actually prove about the child's disappearance."""

    status: str
    exit_code: int | None = None
    killed: bool = False
    reaped: bool = False
    stdin_closed: bool = False
    stderr_bytes: int = 0
    stderr_clean: bool = True
    detail: str = ""

    @property
    def confirmed(self) -> bool:
        return self.status == "confirmed"


@dataclass
class ExecutorStats:
    spawn_count: int = 0
    call_count: int = 0
    deadline_count: int = 0
    kill_count: int = 0
    reap_count: int = 0
    cleanup_confirmations: int = 0
    cleanup_unknowns: int = 0
    db_connections: int = 0
    restarts: int = 0


@dataclass
class ExecutorHooks:
    """Test-only observation points. They never change what the executor trusts."""

    after_spawn: Callable[["NativeServiceExecutor"], None] | None = None
    after_request_sent: Callable[["NativeServiceExecutor"], None] | None = None
    after_child_frame_received: Callable[["NativeServiceExecutor"], None] | None = None


@dataclass
class NativeServiceExecutor:
    binding: RuntimeBindingV1
    descriptor: NativeServiceDescriptorV1
    root_path: str
    artifact_path: str | None = None
    policy: NativeQualificationPolicyV1 = field(default_factory=NativeQualificationPolicyV1)
    hooks: ExecutorHooks = field(default_factory=ExecutorHooks)
    state: str = "idle"
    cleanup_status: str = "none"
    generation: int = 0
    stats: ExecutorStats = field(default_factory=ExecutorStats)
    pid: int | None = None
    spawn_env: dict[str, str] = field(default_factory=dict)
    spawn_argv: list[str] = field(default_factory=list)
    dispose_reason: str | None = None
    handshake: dict[str, Any] | None = None

    _proc: subprocess.Popen | None = field(default=None, repr=False)
    _inflight: bool = False
    _reader: proto.FrameReader | None = field(default=None, repr=False)
    _stderr: bytes = b""

    # -- lifecycle ---------------------------------------------------------

    def __post_init__(self) -> None:
        self.binding.validate()
        self.descriptor.validate()
        self.generation = self.binding.generation_id

    # -- environment -------------------------------------------------------

    @staticmethod
    def child_environment(source: Mapping[str, str] | None = None) -> dict[str, str]:
        source = os.environ if source is None else source
        env = {name: source[name] for name in ENV_ALLOWLIST if name in source}
        for name in env:
            if name.upper().startswith(FORBIDDEN_ENV_PREFIXES):
                raise NativeExecutorError("env_forbidden", name)
        return env

    # -- artifact verification --------------------------------------------

    def verify_artifact(self) -> str:
        if not self.artifact_path:
            raise NativeExecutorError(
                "artifact_path_required",
                "the trusted composition must pass the vetted absolute artifact path",
            )
        path = Path(self.artifact_path)
        if not path.is_absolute():
            raise NativeExecutorError("artifact_not_absolute", str(path))
        if path.is_symlink():
            raise NativeExecutorError("artifact_symlink", str(path))
        try:
            info = path.stat()
        except OSError as exc:
            raise NativeExecutorError("artifact_missing", str(exc)) from exc
        if not stat.S_ISREG(info.st_mode):
            raise NativeExecutorError("artifact_not_regular", str(path))
        if not os.access(path, os.X_OK):
            raise NativeExecutorError("artifact_not_executable", str(path))
        digest = proto.sha256_file(path)
        if digest != self.binding.artifact_digest:
            raise NativeArtifactMismatch(f"{digest}!={self.binding.artifact_digest}")
        if info.st_size != self.descriptor.artifact.size_bytes:
            raise NativeArtifactMismatch(f"size {info.st_size}!={self.descriptor.artifact.size_bytes}")
        return digest

    def _root(self) -> str:
        root = Path(self.root_path)
        if not root.is_absolute():
            raise NativeExecutorError("root_not_absolute", str(root))
        if root.is_symlink():
            raise NativeExecutorError("root_symlink", str(root))
        if not root.is_dir():
            raise NativeExecutorError("root_not_directory", str(root))
        return str(root)

    @property
    def deadline_seconds(self) -> float:
        policy = dict(RESOURCE_POLICY_DEFAULTS)
        policy.update({key: int(value) for key, value in self.descriptor.resource_policy.items()})
        return max(policy["deadline_ms"], 1) / 1000.0

    @property
    def max_request_bytes(self) -> int:
        return min(int(self.descriptor.resource_policy.get("max_request_bytes",
                                                           proto.MAX_REQUEST_BYTES)),
                   proto.MAX_REQUEST_BYTES)

    @property
    def max_output_bytes(self) -> int:
        return min(int(self.descriptor.resource_policy.get("max_output_bytes",
                                                           proto.MAX_RESPONSE_BYTES)),
                   proto.MAX_RESPONSE_BYTES)

    # -- start -------------------------------------------------------------

    def start(self, publish_ready: Callable[[RuntimeBindingV1], bool] | None = None) -> dict[str, Any]:
        """Spawn (outside any transaction), handshake, then ask for the CAS.

        `publish_ready` is the caller's CAS. Returning ``False`` means the
        reservation lost (dispose or owner change won): this method then closes
        the child and raises `NativeStartLost`. The child is never re-registered.
        """
        if self.state not in ("idle",):
            raise NativeExecutorError("already_started", self.state)
        self.policy.require_enabled()
        self.policy.require_no_restart()
        self.policy.require_host_owned(self.descriptor.artifact.trust_class)
        if not self.binding.may_dispatch() and self.binding.state != "starting":
            raise NativeExecutorError("binding_not_starting", self.binding.state)
        self.verify_artifact()
        root = self._root()
        env = self.child_environment()
        argv = [str(self.artifact_path), "--root", root]
        self.spawn_argv = list(argv)
        self.spawn_env = dict(env)
        self.state = "spawning"
        self.stats.spawn_count += 1
        try:
            self._proc = subprocess.Popen(
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                cwd=CHILD_CWD,
                close_fds=True,
                bufsize=0,
                start_new_session=False,
            )
        except OSError as exc:
            self.state = "failed"
            raise NativeExecutorError("spawn_failed", str(exc)) from exc
        self.pid = self._proc.pid
        self._reader = proto.FrameReader(self._proc.stdout.fileno())
        if self.hooks.after_spawn is not None:
            self.hooks.after_spawn(self)
        self.state = "handshaking"
        try:
            handshake = self._handshake()
        except Exception:
            self._abandon("handshake_failed")
            raise
        if publish_ready is not None and not publish_ready(self.binding):
            self._abandon("start_lost")
            raise NativeStartLost("publish_ready refused")
        self.state = "ready"
        self.cleanup_status = "none"
        return handshake

    def _handshake(self) -> dict[str, Any]:
        request_id = f"native/hs/{self.binding.generation_id}"
        # `artifact_digest` is deliberately absent from `require`: the shipped
        # N0 host cannot match either digest form (see protocol.require_block).
        # V29 pins the bytes itself in `verify_artifact` before the spawn.
        require = proto.require_block(
            self.descriptor.protocol.digest,
            self.binding.implemented_catalog_digest,
        )
        frame = proto.encode_frame(proto.handshake_payload(request_id, require),
                                   limit=self.max_request_bytes)
        self._write(frame)
        if self.hooks.after_request_sent is not None:
            self.hooks.after_request_sent(self)
        try:
            response = self._read_frame()
        except proto.NativeProtocolError as exc:
            if exc.code == "deadline_exceeded":
                self.stats.deadline_count += 1
            raise
        if self.hooks.after_child_frame_received is not None:
            self.hooks.after_child_frame_received(self)
        checked = proto.check_handshake(response, request_id=request_id,
                                        artifact_digest=self.binding.artifact_digest)
        self.descriptor.check_handshake_identity(checked)
        if checked.get("artifact", {}).get("size_bytes") != self.descriptor.artifact.size_bytes:
            raise NativeExecutorError("handshake_size", str(checked.get("artifact")))
        self.handshake = checked
        return checked

    # -- call --------------------------------------------------------------

    def call_deadline_seconds(self, deadline_ms: int | None = None) -> float:
        """Per-call budget, never above the descriptor's declared ceiling."""
        ceiling = self.deadline_seconds
        if deadline_ms is None:
            return ceiling
        if type(deadline_ms) is not int or deadline_ms < 1:
            raise NativeExecutorError("invalid_deadline", repr(deadline_ms))
        return min(ceiling, deadline_ms / 1000.0)

    def request(self, *, tool: str, arguments: Mapping[str, Any],
                correlation: DispatchCorrelationV1,
                deadline_ms: int | None = None) -> dict[str, Any]:
        if self.state != "ready":
            raise NativeExecutorError("not_ready", self.state)
        if self.dispose_reason is not None:
            raise NativeExecutorError("disposing", self.dispose_reason)
        if correlation.generation_id != self.binding.generation_id:
            raise NativeExecutorError(
                "stale_generation",
                f"{correlation.generation_id}!={self.binding.generation_id}",
            )
        if not self.binding.matches_correlation(correlation):
            raise NativeExecutorError("stale_identity", "activation/epoch mismatch")
        if self._inflight:
            raise NativeExecutorError("in_flight", "one call per generation")
        request_id = correlation.request_id()
        call_id = correlation.call_id()
        frame = proto.encode_frame(
            proto.request_payload(tool, arguments, request_id=request_id, call_id=call_id),
            limit=self.max_request_bytes,
        )
        self._inflight = True
        self.stats.call_count += 1
        try:
            self._write(frame)
            if self.hooks.after_request_sent is not None:
                self.hooks.after_request_sent(self)
            try:
                response = self._read_frame(limit=self.max_output_bytes,
                                            timeout=self.call_deadline_seconds(deadline_ms))
            except proto.NativeProtocolError as exc:
                if exc.code == "deadline_exceeded":
                    self.stats.deadline_count += 1
                    self._abandon("deadline")
                raise
            if self.hooks.after_child_frame_received is not None:
                self.hooks.after_child_frame_received(self)
            try:
                return proto.check_response(response, request_id=request_id,
                                            call_id=call_id, tool=tool)
            except proto.NativeProtocolError:
                # A reply that does not correlate poisons the generation: the
                # child is closed instead of being trusted or re-asked.
                self._abandon("uncorrelated_reply")
                raise
        finally:
            self._inflight = False

    # -- pipes -------------------------------------------------------------

    def _write(self, frame: bytes) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise NativeExecutorError("no_child")
        try:
            self._proc.stdin.write(frame)
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise proto.NativeProtocolError("unexpected_eof", str(exc)) from exc

    def _read_frame(self, *, limit: int | None = None,
                    timeout: float | None = None) -> dict[str, Any]:
        if self._reader is None:
            raise NativeExecutorError("no_child")
        return self._reader.read_frame(
            timeout=self.deadline_seconds if timeout is None else timeout,
            limit=self.max_output_bytes if limit is None else limit)

    # -- dispose -----------------------------------------------------------

    def begin_dispose(self, reason: str) -> None:
        """Logical refusal first: after this returns, no new call is accepted."""
        if self.dispose_reason is None:
            self.dispose_reason = reason
        if self.state in ("ready", "handshaking", "spawning"):
            self.state = "disposing"
            self.cleanup_status = "pending"

    def _abandon(self, reason: str) -> None:
        """Refuse further calls and mark the generation unhealthy (no restart)."""
        self.begin_dispose(reason)
        if self.state in ("spawning", "handshaking"):
            self.state = "disposing"

    def kill(self) -> bool:
        if self._proc is None or self._proc.poll() is not None:
            return False
        try:
            self._proc.kill()
        except OSError:
            return False
        self.stats.kill_count += 1
        return True

    def reap(self, timeout_ms: int = DEFAULT_REAP_MS) -> bool:
        if self._proc is None:
            return True
        try:
            self._proc.wait(timeout=max(timeout_ms, 0) / 1000.0)
        except subprocess.TimeoutExpired:
            return False
        self.stats.reap_count += 1
        self._collect_stderr()
        self._close_pipes()
        return True

    def dispose(self, *, grace_ms: int = DEFAULT_GRACE_MS,
                reap_timeout_ms: int = DEFAULT_REAP_MS) -> CleanupResult:
        """Drain, close, bounded kill, reap. Confirmation only when reaped."""
        if self._proc is None:
            self.cleanup_status = "confirmed"
            self.state = "disposed"
            self.stats.cleanup_confirmations += 1
            return CleanupResult(status="confirmed", detail="no child was ever spawned")
        self.begin_dispose(self.dispose_reason or "dispose")
        stdin_closed = self._close_stdin()
        reaped = False
        killed = False
        try:
            self._proc.wait(timeout=max(grace_ms, 0) / 1000.0)
            reaped = True
        except subprocess.TimeoutExpired:
            killed = self.kill()
            try:
                self._proc.wait(timeout=max(reap_timeout_ms, 0) / 1000.0)
                reaped = True
            except subprocess.TimeoutExpired:
                reaped = False
        if reaped:
            self.stats.reap_count += 1
        self._collect_stderr()
        self._close_pipes()
        if reaped:
            self.state = "disposed"
            self.cleanup_status = "confirmed"
            self.stats.cleanup_confirmations += 1
            return CleanupResult(
                status="confirmed",
                exit_code=self._proc.returncode,
                killed=killed,
                reaped=True,
                stdin_closed=stdin_closed,
                stderr_bytes=len(self._stderr),
                stderr_clean=proto.stderr_is_clean(self._stderr),
            )
        # The child may still exist: the supervisor refuses to claim otherwise.
        self.cleanup_status = "unknown"
        self.stats.cleanup_unknowns += 1
        return CleanupResult(
            status="unknown",
            exit_code=self._proc.poll(),
            killed=killed,
            reaped=False,
            stdin_closed=stdin_closed,
            stderr_bytes=len(self._stderr),
            stderr_clean=proto.stderr_is_clean(self._stderr),
            detail="child not reaped within the reap window",
        )

    def _close_stdin(self) -> bool:
        if self._proc is None or self._proc.stdin is None:
            return True
        try:
            if not self._proc.stdin.closed:
                self._proc.stdin.close()
            return True
        except (BrokenPipeError, OSError, ValueError):
            return False

    def _collect_stderr(self) -> None:
        if self._proc is None or self._proc.stderr is None:
            return
        try:
            self._stderr = self._proc.stderr.read() or b""
        except (ValueError, OSError):
            self._stderr = b""

    def _close_pipes(self) -> None:
        if self._proc is None:
            return
        for stream in (self._proc.stdin, self._proc.stdout, self._proc.stderr):
            try:
                if stream is not None and not stream.closed:
                    stream.close()
            except (BrokenPipeError, OSError, ValueError):
                pass

    # -- observations ------------------------------------------------------

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def stderr_bytes(self) -> bytes:
        return self._stderr

    def stderr_is_clean(self) -> bool:
        return proto.stderr_is_clean(self._stderr)

    def identity_is_process_free(self) -> bool:
        """The persisted identity payload must not mention a process coordinate."""
        return not ({"pid", "process_handle", "fd"} & set(self.binding.payload()))

    def summary(self) -> dict[str, Any]:
        return {
            "binding_id": self.binding.binding_id,
            "generation_id": self.generation,
            "state": self.state,
            "cleanup_status": self.cleanup_status,
            "pid_local_only": self.pid,
            "spawn_count": self.stats.spawn_count,
            "call_count": self.stats.call_count,
            "kill_count": self.stats.kill_count,
            "reap_count": self.stats.reap_count,
            "restarts": self.stats.restarts,
            "db_connections": self.stats.db_connections,
        }


__all__ = [
    "CHILD_CWD",
    "CLEANUP_STATUSES",
    "CleanupResult",
    "DEFAULT_GRACE_MS",
    "DEFAULT_REAP_MS",
    "ENV_ALLOWLIST",
    "ExecutorHooks",
    "ExecutorStats",
    "EXECUTOR_STATES",
    "FORBIDDEN_ENV_PREFIXES",
    "NativeArtifactMismatch",
    "NativeExecutorError",
    "NativeServiceExecutor",
    "NativeStartLost",
    "QualificationDisabled",
]
