"""A3 joint UI orchestration: BFF launcher, browser-spec runner, control socket.

This module is the small trusted bridge between the A3 real joint harness (the
Python parent process) and the A2 CopilotKit BFF/browser scene.  It never
starts, claims, cancels or drives a run itself: it only exposes the URLs and the
one same-run identity the A3 fixture produced, plus a loopback Unix socket the
browser spec may use to ask the harness to release the next latched chunk.

Provider credentials never reach a child: every spawn uses the v29 environment
scrubber, so neither the BFF nor the browser nor the spec process inherits
``DEEPSEEK_API_KEY`` or ``PG*``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = PACKAGE_ROOT.parent
UI_PACKAGE = PACKAGE_ROOT / "ui" / "copilotkit"
UI_DIST = UI_PACKAGE / "dist" / "ui"
BFF_LISTEN_PATTERN = re.compile(r"v29 BFF listening on (http://127\.0\.0\.1:(\d+))")
DEFAULT_TIMEOUT_SECONDS = 180.0


class JointUiError(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code + (": " + detail if detail else ""))
        self.code = code


def _scrubbed_environment(extra: Mapping[str, str] | None = None) -> dict[str, str]:
    from v29.environment_policy import child_environment

    environment, _proof = child_environment()
    result = dict(environment)
    # The scrubber keeps PATH/HOME; the UI children need the pinned toolchain.
    for name in ("PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "TZ"):
        if name in os.environ:
            result.setdefault(name, os.environ[name])
    if extra:
        for key, value in extra.items():
            if not isinstance(key, str) or not isinstance(value, str):
                raise JointUiError("invalid_environment")
            result[key] = value
    return result


class CountingTransport:
    """Observable wrapper around the one provider transport.

    It counts actual ``post_stream`` calls, keeps a SHA-256 of every request
    body (never the body), exposes the adapter's observed response model, and
    refuses a request beyond the frozen A3 budget *before* any byte is sent.
    """

    def __init__(self, inner: Any, *, max_requests: int = 4) -> None:
        if not callable(getattr(inner, "post_stream", None)):
            raise JointUiError("transport_missing_post_stream")
        if type(max_requests) is not int or max_requests < 1:
            raise JointUiError("max_requests")
        self.inner = inner
        self.max_requests = max_requests
        self.post_stream_calls = 0
        self.request_digests: list[str] = []
        self.refusals: list[str] = []

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    def post_stream(self, *, body: bytes, deadline_monotonic: float) -> Any:
        if self.post_stream_calls >= self.max_requests:
            self.refusals.append("joint_request_budget_exceeded")
            from v29.runtime.deepseek_adapter import NotSentError
            raise NotSentError("joint_request_budget_exceeded")
        self.post_stream_calls += 1
        self.request_digests.append(hashlib.sha256(bytes(body)).hexdigest())
        return self.inner.post_stream(body=body, deadline_monotonic=deadline_monotonic)


def free_loopback_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@dataclass
class BffHandle:
    url: str
    port: int
    process: subprocess.Popen[bytes]
    ui_token: str

    def stop(self, timeout: float = 10.0) -> int:
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=timeout)
        return int(self.process.returncode or 0)


def start_bff(*, control_url: str, stream_url: str, control_token: str,
              principal: str = "local-owner", ui_token: str,
              timeout: float = 30.0) -> BffHandle:
    """Start the A2 BFF against the A1 control/stream servers (loopback only)."""
    for name, value in (("control", control_url), ("stream", stream_url)):
        if not isinstance(value, str) or not value.startswith("http://127.0.0.1:"):
            raise JointUiError("non_loopback_" + name)
    if not isinstance(control_token, str) or not control_token:
        raise JointUiError("control_token")
    if not isinstance(ui_token, str) or not ui_token:
        raise JointUiError("ui_token")
    if not (UI_PACKAGE / "src" / "serve.ts").is_file():
        raise JointUiError("bff_missing")
    port = free_loopback_port()
    env = _scrubbed_environment({
        "V29_CONTROL_URL": control_url,
        "V29_STREAM_URL": stream_url,
        "V29_CONTROL_TOKEN": control_token,
        "V29_PRINCIPAL": principal,
        "V29_BFF_PORT": str(port),
        "V29_UI_SESSION_TOKEN": ui_token,
        "V29_UI_DIR": str(UI_DIST),
        "COPILOTKIT_TELEMETRY_DISABLED": "true",
        "DO_NOT_TRACK": "1",
    })
    process = subprocess.Popen(
        ["node", "src/serve.ts"], cwd=str(UI_PACKAGE), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    deadline = time.monotonic() + timeout
    buffer = b""
    url = ""
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise JointUiError("bff_exited", buffer.decode("utf-8", "replace")[-400:])
        line = process.stdout.readline() if process.stdout is not None else b""
        if not line:
            time.sleep(0.02)
            continue
        buffer += line
        match = BFF_LISTEN_PATTERN.search(line.decode("utf-8", "replace"))
        if match is not None:
            url = match.group(1)
            break
    if not url:
        process.kill()
        raise JointUiError("bff_not_ready", buffer.decode("utf-8", "replace")[-400:])
    if not url.startswith("http://127.0.0.1:"):
        process.kill()
        raise JointUiError("bff_non_loopback")
    return BffHandle(url=url, port=port, process=process, ui_token=ui_token)


class JointControlSocket:
    """Loopback Unix socket for the browser spec to coordinate with the harness.

    Only three commands exist; every reply is one JSON line.  A command never
    starts, claims, cancels or drives a run by itself: ``release_chunk`` only
    releases a latch the A3 fixture already installed.
    """

    def __init__(self, path: str, *, release_chunk: Callable[[int], bool],
                 chunk_status: Callable[[], Mapping[str, Any]] | None = None,
                 dispose: Callable[[str], None] | None = None) -> None:
        if not isinstance(path, str) or not path:
            raise JointUiError("control_path")
        self.path = path
        self._release = release_chunk
        self._status = chunk_status or (lambda: {})
        self._dispose = dispose
        self._server: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.commands: list[dict[str, Any]] = []

    def start(self) -> str:
        parent = os.path.dirname(self.path) or "."
        os.makedirs(parent, mode=0o700, exist_ok=True)
        if os.path.exists(self.path):
            os.unlink(self.path)
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(self.path)
        os.chmod(self.path, 0o600)
        server.listen(8)
        server.settimeout(0.2)
        self._server = server
        self._thread = threading.Thread(target=self._serve, name="a3-joint-control", daemon=True)
        self._thread.start()
        return self.path

    def _serve(self) -> None:
        assert self._server is not None
        while not self._stop.is_set():
            try:
                connection, _address = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with connection:
                connection.settimeout(5.0)
                try:
                    raw = connection.makefile("rb").readline(4096)
                    request = json.loads(raw.decode("utf-8")) if raw else {}
                except Exception:
                    request = {}
                reply = self._handle(request)
                try:
                    connection.sendall(json.dumps(reply, sort_keys=True).encode("utf-8") + b"\n")
                except OSError:
                    pass

    def _handle(self, request: Mapping[str, Any]) -> dict[str, Any]:
        command = request.get("command") if isinstance(request, Mapping) else None
        record = {"command": command, "at": round(time.monotonic(), 6)}
        self.commands.append(record)
        if command == "ping":
            return {"ok": True, "status": dict(self._status())}
        if command == "status":
            return {"ok": True, "status": dict(self._status())}
        if command == "release_chunk":
            index = request.get("index")
            if type(index) is not int or index < 1:
                return {"ok": False, "error": "invalid_index"}
            released = bool(self._release(index))
            record["index"] = index
            record["released"] = released
            return {"ok": released, "index": index}
        if command == "dispose":
            reason = request.get("reason", "spec_dispose")
            if not isinstance(reason, str):
                return {"ok": False, "error": "invalid_reason"}
            if self._dispose is not None:
                self._dispose(reason)
            record["reason"] = reason
            return {"ok": True}
        return {"ok": False, "error": "unknown_command"}

    def stop(self) -> None:
        self._stop.set()
        server = self._server
        self._server = None
        if server is not None:
            try:
                server.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        try:
            os.unlink(self.path)
        except OSError:
            pass


def run_joint_spec(*, bff_url: str, ui_token: str, thread_id: str, cursor: str,
                   run_id: str, session_id: str, generation: int,
                   control_path: str, evidence_path: str | None = None,
                   extra_env: Mapping[str, str] | None = None,
                   timeout: float = DEFAULT_TIMEOUT_SECONDS) -> subprocess.CompletedProcess[bytes]:
    """Run the A3-owned browser spec with only loopback/UI material in its env."""
    if not bff_url.startswith("http://127.0.0.1:"):
        raise JointUiError("non_loopback_bff")
    if not (UI_PACKAGE / "tests" / "joint.spec.ts").is_file():
        raise JointUiError("joint_spec_missing")
    environment = _scrubbed_environment({
        "G8A_JOINT_BFF": bff_url,
        "G8A_JOINT_UI_TOKEN": ui_token,
        "G8A_JOINT_THREAD": thread_id,
        "G8A_JOINT_CURSOR": cursor,
        "G8A_JOINT_RUN": run_id,
        "G8A_JOINT_SESSION": session_id,
        "G8A_JOINT_GENERATION": str(int(generation)),
        "G8A_JOINT_CONTROL": control_path,
        "COPILOTKIT_TELEMETRY_DISABLED": "true",
        "DO_NOT_TRACK": "1",
    })
    if isinstance(evidence_path, str) and evidence_path:
        environment["G8A_JOINT_EVIDENCE"] = evidence_path
    if extra_env:
        for key, value in extra_env.items():
            if isinstance(key, str) and isinstance(value, str):
                environment[key] = value
    return subprocess.run(
        ["node", "--test", "tests/joint.spec.ts"],
        cwd=str(UI_PACKAGE), env=environment,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        timeout=timeout,
    )


__all__ = [
    "BffHandle", "CountingTransport", "JointControlSocket", "JointUiError", "free_loopback_port",
    "run_joint_spec", "start_bff",
]
