#!/usr/bin/env python3
"""V29 G8-A control HTTP gate: routing, bearer auth, closed errors, zero drive.

Run with ``uv run --frozen python v29/tests/test_g8_control_http.py``.
Exit code 0 means every case passed.

The first half drives :class:`v29.runtime.local_control_http.ControlServer` with a
DB-free fake control that has no worker entry points at all, so a request can
only reach ``start``/``snapshot``.  The second half is a real loopback
end-to-end: disposable scratch PostgreSQL, frozen ``g4v2`` provisioning,
``LocalControl`` and ``LocalAgent`` behind the HTTP adapter; the run is driven by
the test (never by the server) and the cluster is destroyed at the end.
"""
from __future__ import annotations

import ast
import contextlib
import http.client
import io
import ipaddress
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.cordis.sql_port_boundary import TRANSACTION_STATUS_IDLE, transaction_status
from v29.runtime.local_agent import LocalAgent, provision
from v29.runtime.local_control import LocalControl
from v29.runtime.local_control_http import (
    JSON_CONTENT_TYPE,
    MAX_BODY_BYTES,
    SNAPSHOT_PATH,
    START_PATH,
    ControlServer,
    error_dto,
)
import v29.migrations as migrations

CASES = 0
MODULE_PATH = "v29/runtime/local_control_http.py"
ALLOWED_IMPORT_ROOTS = frozenset({
    "__future__", "hmac", "http", "ipaddress", "json", "re", "threading",
    "urllib", "typing", "v29",
})
FORBIDDEN_NAMES = ("run_pending", "drive", "claim")
FRAMEWORK_ROOTS = frozenset({
    "aiohttp", "django", "fastapi", "flask", "quart", "sanic", "socketio",
    "starlette", "tornado", "uvicorn", "werkzeug",
})
SESSION_ID = "11111111-1111-4111-8111-111111111111"
RUN_ID = "22222222-2222-4222-8222-222222222222"
EFFECT_KEYS = (
    "total", "model", "tool", "settled", "ready", "claimed",
    "succeeded", "failed", "unknown", "cancelled",
)


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


# ---------------------------------------------------------------------------
# fakes and client helpers
# ---------------------------------------------------------------------------


class FakeControl:
    """DB-free control stand-in with no worker entry points whatsoever."""

    def __init__(self) -> None:
        self.starts: list[dict[str, Any]] = []
        self.snapshots: list[dict[str, Any]] = []

    def start(self, request: Mapping[str, Any]) -> dict[str, Any]:
        self.starts.append(dict(request))
        if request.get("text") == "please-conflict":
            return error_dto("conflict", "request_conflict")
        if request.get("text") == "please-wide-budget":
            return error_dto("invalid", "invalid_args")
        return {
            "v": 1, "ok": True, "disposition": "committed",
            "session_id": SESSION_ID, "run_id": RUN_ID, "generation": 1,
            "status": "running", "wake": "enqueued",
        }

    def snapshot(self, request: Mapping[str, Any]) -> dict[str, Any]:
        self.snapshots.append(dict(request))
        if request.get("generation") == 9:
            return error_dto("stale", "stale_generation", retryable=True)
        return {
            "v": 1, "ok": True, "disposition": "committed",
            "session_id": request["session_id"], "run_id": request["run_id"],
            "generation": request["generation"], "status": "running",
            "terminal": False, "blocked_unknown": False, "cancel_requested": False,
            "remaining_steps": 8, "steps_settled": 0,
            "effects": {name: 0 for name in EFFECT_KEYS},
            "result": None,
        }

    def __getattr__(self, name: str) -> Any:
        if name in FORBIDDEN_NAMES:
            raise AssertionError(f"control server touched forbidden control verb {name!r}")
        raise AttributeError(name)


class Client:
    """Minimal HTTP client bound to the adapter's loopback port."""

    def __init__(self, port: int) -> None:
        self.port = port

    def call(self, method: str, path: str, *, body: Any = None,
             token: str | None = None, headers: Mapping[str, str] | None = None,
             timeout: float = 10.0) -> tuple[int, dict[str, str], Any]:
        outgoing = dict(headers or {})
        if token is not None:
            outgoing["Authorization"] = "Bearer " + token
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
            outgoing.setdefault("Content-Type", "application/json")
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            connection.request(method, path, body=body, headers=outgoing)
            response = connection.getresponse()
            raw = response.read()
            status = response.status
            received = {key.lower(): value for key, value in response.getheaders()}
        finally:
            connection.close()
        payload = json.loads(raw) if raw else None
        return status, received, payload


def _start_body(**overrides: Any) -> dict[str, Any]:
    body = {"v": 1, "client_session_key": "g8-http-client",
            "request_key": "g8-http-start", "text": "inspect the fixture"}
    body.update(overrides)
    return body


def _snapshot_path(*, session_id: str = SESSION_ID, run_id: str = RUN_ID,
                   generation: Any = 1) -> str:
    return (f"{SNAPSHOT_PATH}?session_id={session_id}&run_id={run_id}"
            f"&generation={generation}")


# ---------------------------------------------------------------------------
# static surface
# ---------------------------------------------------------------------------


def _static() -> None:
    source = (ROOT / MODULE_PATH).read_text(encoding="utf-8")
    tree = ast.parse(source, filename=MODULE_PATH)
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".", 1)[0])
    check(roots <= ALLOWED_IMPORT_ROOTS,
          f"adapter imports only the stdlib and v29: extra={sorted(roots - ALLOWED_IMPORT_ROOTS)}")
    check(not (roots & FRAMEWORK_ROOTS), "adapter imports no web framework")
    check("run_pending" not in source, "adapter source has no worker-drain reference")
    check("def drive" not in source, "adapter source defines no drive path")
    attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
    for forbidden in FORBIDDEN_NAMES:
        check(forbidden not in attributes,
              f"adapter never reads attribute {forbidden!r}")
        check(forbidden not in names, f"adapter never binds name {forbidden!r}")
    check("class ControlServer" in source and "ThreadingHTTPServer" in source,
          "adapter is a ThreadingHTTPServer-based ControlServer")
    check("http.server" in source and "BaseHTTPRequestHandler" in source,
          "adapter uses the stdlib http.server surface")

    import inspect

    signature = inspect.signature(ControlServer.__init__)
    parameters = list(signature.parameters)
    check(parameters == ["self", "control", "tokens", "host", "port"],
          f"ControlServer signature is frozen: {parameters}")
    check(signature.parameters["host"].default == "127.0.0.1",
          "ControlServer defaults to the loopback host")
    check(signature.parameters["port"].default == 0,
          "ControlServer defaults to a kernel-assigned port")

    check(MAX_BODY_BYTES == 64 * 1024, "request body cap is exactly 64 KiB")
    check(START_PATH == "/start" and SNAPSHOT_PATH == "/snapshot",
          "the two frozen routes are documented paths")
    shape = error_dto("invalid", "invalid_args")
    check(set(shape) == {"v", "ok", "disposition", "error"}
          and set(shape["error"]) == {"code", "retryable"}
          and shape["v"] == 1 and shape["ok"] is False,
          "transport errors reuse the local-control error shape")

    # Constructor refusals: loopback only, real port range, usable tokens.
    fake = FakeControl()
    for host in ("0.0.0.0", "::", "10.0.0.1", "example.com", "", None, 1):
        try:
            ControlServer(fake, {"t": "p"}, host=host)  # type: ignore[arg-type]
        except ValueError:
            pass
        else:
            raise AssertionError(f"ControlServer accepted non-loopback host {host!r}")
    check(True, "ControlServer refuses every non-loopback host")
    for port in (True, -1, 65536, "0", 1.5):
        try:
            ControlServer(fake, {"t": "p"}, port=port)  # type: ignore[arg-type]
        except ValueError:
            pass
        else:
            raise AssertionError(f"ControlServer accepted invalid port {port!r}")
    check(True, "ControlServer refuses invalid ports")
    for tokens in ({}, None, {"": "p"}, {"t": ""}, {1: "p"}, {"t": 1}):
        try:
            ControlServer(fake, tokens)  # type: ignore[arg-type]
        except ValueError:
            pass
        else:
            raise AssertionError(f"ControlServer accepted invalid tokens {tokens!r}")
    check(True, "ControlServer refuses unusable token maps")
    try:
        ControlServer(object(), {"t": "p"})  # type: ignore[arg-type]
    except ValueError:
        pass
    else:
        raise AssertionError("ControlServer accepted a control without start/snapshot")
    check(True, "ControlServer refuses a control without start/snapshot")

    server = ControlServer(fake, {"t": "p"})
    check(server.base_url is None, "base_url is unset before start")
    check(server.stop() is None, "stop before start returns no base URL")
    check(not hasattr(server, "run_pending") and not hasattr(server, "drive"),
          "ControlServer exposes no worker entry point")


# ---------------------------------------------------------------------------
# fake-control HTTP matrix
# ---------------------------------------------------------------------------


def _http_matrix() -> None:
    fake = FakeControl()
    server = ControlServer(fake, {"token-a": "principal-a", "token-b": "principal-b"}, port=0)
    base_url = server.start()
    try:
        check(base_url.startswith("http://127.0.0.1:"),
              f"base_url is an explicit loopback origin: {base_url}")
        check(base_url.endswith(f":{server.port}") and server.port != 0,
              "base_url carries the actual kernel-assigned port")
        check(ipaddress.ip_address(base_url.rsplit(":", 1)[0].split("//", 1)[1]).is_loopback,
              "base_url names a loopback address")
        check(server.start() == base_url, "start is idempotent and returns the same base_url")
        client = Client(server.port)

        status, headers, payload = client.call("POST", START_PATH, body=_start_body(),
                                               token="token-a")
        check(status == 200 and headers["content-type"] == JSON_CONTENT_TYPE,
              "start returns 200 with the JSON content type")
        check(headers.get("cache-control") == "no-store"
              and headers.get("x-content-type-options") == "nosniff",
              "start response is uncacheable and nosniff")
        check("access-control-allow-origin" not in headers,
              "adapter emits no CORS allowance")
        check(payload["ok"] is True and payload["disposition"] == "committed"
              and payload["run_id"] == RUN_ID and payload["wake"] == "enqueued",
              "start returns the control DTO unchanged")
        check(len(fake.starts) == 1, "one start reached the control exactly once")
        check(set(fake.starts[0]) == {"v", "principal", "client_session_key",
                                      "request_key", "text"},
              "the adapter always sends the full closed start DTO")
        check(fake.starts[0]["principal"] == "principal-a",
              "the bearer token, not the body, fixes the principal")

        status, _headers, payload = client.call(
            "POST", START_PATH, body=_start_body(principal="principal-a"), token="token-a")
        check(status == 200 and payload["ok"] is True,
              "a body principal that matches the token is accepted")
        check(fake.starts[-1]["principal"] == "principal-a",
              "the matching body principal is preserved")

        starts_before = len(fake.starts)
        status, _headers, payload = client.call(
            "POST", START_PATH, body=_start_body(principal="principal-b"), token="token-a")
        check(status == 403 and payload["ok"] is False
              and payload["disposition"] == "invalid"
              and payload["error"]["code"] == "not_found_or_denied",
              "a body principal that differs from the token is refused")
        check(len(fake.starts) == starts_before,
              "a principal mismatch never reaches the control")

        status, _headers, payload = client.call(
            "POST", START_PATH, body=_start_body(principal=None), token="token-a")
        check(status == 403 and payload["error"]["code"] == "not_found_or_denied",
              "a null body principal is refused instead of trusted")

        status, _headers, payload = client.call(
            "POST", START_PATH, body=_start_body(), token="token-b")
        check(status == 200 and fake.starts[-1]["principal"] == "principal-b",
              "the second token maps to its own principal")

        for label, headers, token in (
            ("missing", None, None),
            ("empty", {"Authorization": ""}, None),
            ("basic", {"Authorization": "Basic dXNlcg=="}, None),
            ("no scheme", {"Authorization": "token-a"}, None),
            ("three parts", {"Authorization": "Bearer token-a extra"}, None),
            ("unknown token", None, "token-z"),
        ):
            status, _headers, payload = client.call(
                "POST", START_PATH, body=_start_body(), token=token, headers=headers)
            check(status == 401 and payload["error"]["code"] == "not_found_or_denied",
                  f"authorization refusal ({label}) is a closed 401")
        check(len(fake.starts) == 3, "no unauthenticated start reached the control")

        for origin in (None, "http://127.0.0.1:3000", "http://localhost:3000",
                       "https://localhost", "http://[::1]:3000"):
            headers = {} if origin is None else {"Origin": origin}
            status, _headers, payload = client.call(
                "POST", START_PATH, body=_start_body(), token="token-a", headers=headers)
            check(status == 200 and payload["ok"] is True,
                  f"origin {origin!r} is accepted")
        for origin in ("http://evil.example", "null", "http://127.0.0.1.evil.example",
                       "http://user@127.0.0.1:1", "file:///tmp/x", "ftp://127.0.0.1"):
            status, _headers, payload = client.call(
                "POST", START_PATH, body=_start_body(), token="token-a",
                headers={"Origin": origin})
            check(status == 403 and payload["error"]["code"] == "not_found_or_denied",
                  f"origin {origin!r} is refused")

        status, _headers, payload = client.call("POST", START_PATH, body=None, token="token-a")
        check(status == 400 and payload["error"]["code"] == "invalid_args",
              "an empty body is a closed 400")
        for raw in (b"not json", b"[]", b"{}", b'{"v":1,"v":1}', b"\xff\xfe"):
            status, _headers, payload = client.call(
                "POST", START_PATH, body=raw, token="token-a")
            check(status == 400 and payload["error"]["code"] == "invalid_args",
                  f"malformed body {raw!r} is a closed 400")
        status, _headers, payload = client.call(
            "POST", START_PATH, body=_start_body(extra="x"), token="token-a")
        check(status == 200 and payload["ok"] is True,
              "unknown body fields are forwarded for the control DTO to refuse")
        check(set(fake.starts[-1]) == {"v", "principal", "client_session_key",
                                       "request_key", "text", "extra"},
              "the adapter forwards unknown fields instead of silently dropping them")

        fake_before = len(fake.starts)
        oversized = b"x" * (MAX_BODY_BYTES + 1)
        status, _headers, payload = client.call(
            "POST", START_PATH, body=oversized, token="token-a")
        check(status == 413 and payload["error"]["code"] == "invalid_args",
              "a body above 64 KiB is refused with 413")
        check(len(fake.starts) == fake_before, "an oversized body never reaches the control")

        exact = json.dumps(_start_body(text="")).encode("utf-8")
        pad = MAX_BODY_BYTES - len(exact)
        boundary_body = json.dumps(_start_body(text="x" * pad)).encode("utf-8")
        check(len(boundary_body) == MAX_BODY_BYTES,
              f"boundary body is exactly 64 KiB: {len(boundary_body)}")
        status, _headers, payload = client.call(
            "POST", START_PATH, body=boundary_body, token="token-a")
        check(status == 200 and payload["ok"] is True,
              "a body of exactly 64 KiB is accepted")

        status, _headers, payload = client.call(
            "POST", START_PATH, body=_start_body(text="please-conflict"), token="token-a")
        check(status == 200 and payload["ok"] is False
              and payload["disposition"] == "conflict"
              and payload["error"]["code"] == "request_conflict",
              "a business refusal is a 200 with the control DTO")
        status, _headers, payload = client.call(
            "POST", START_PATH, body=_start_body(text="please-wide-budget"), token="token-a")
        check(status == 200 and payload["error"]["code"] == "invalid_args",
              "a widened budget refusal keeps its invalid_args code over HTTP")

        status, headers, payload = client.call(
            "GET", _snapshot_path(), token="token-a")
        check(status == 200 and payload["ok"] is True
              and payload["session_id"] == SESSION_ID and payload["run_id"] == RUN_ID,
              "snapshot returns the control DTO")
        check(fake.snapshots[-1]["principal"] == "principal-a"
              and fake.snapshots[-1]["generation"] == 1
              and isinstance(fake.snapshots[-1]["generation"], int),
              "snapshot parses the generation as an integer and trusts only the token")
        status, _headers, payload = client.call(
            "GET", _snapshot_path(generation=9), token="token-a")
        check(status == 200 and payload["ok"] is False
              and payload["disposition"] == "stale"
              and payload["error"]["code"] == "stale_generation",
              "a stale generation is a 200 with the stale DTO")

        for label, path in (
            ("missing parameters", f"{SNAPSHOT_PATH}?session_id={SESSION_ID}"),
            ("extra parameter", _snapshot_path() + "&model=x"),
            ("duplicate parameter", _snapshot_path() + "&generation=1"),
            ("negative generation", _snapshot_path(generation=-1)),
            ("leading zero", _snapshot_path(generation="01")),
            ("float generation", _snapshot_path(generation="1.0")),
            ("unicode digit", _snapshot_path(generation="%D9%A1")),
            ("unsafe integer", _snapshot_path(generation=9007199254740992)),
            ("empty generation", _snapshot_path(generation="")),
        ):
            status, _headers, payload = client.call("GET", path, token="token-a")
            check(status == 400 and payload["error"]["code"] == "invalid_args",
                  f"snapshot query refusal ({label}) is a closed 400")

        for method, path, allowed in (
            ("GET", START_PATH, "POST"),
            ("PATCH", START_PATH, "POST"),
            ("PUT", START_PATH, "POST"),
            ("POST", SNAPSHOT_PATH, "GET"),
            ("DELETE", SNAPSHOT_PATH, "GET"),
            ("OPTIONS", SNAPSHOT_PATH, "GET"),
        ):
            status, headers, payload = client.call(method, path, token="token-a")
            check(status == 405 and headers.get("allow") == allowed
                  and payload["error"]["code"] == "invalid_args",
                  f"{method} {path} is 405 with Allow: {allowed}")
        for path in ("/", "/v1/start", "/start/", SNAPSHOT_PATH + "/x"):
            status, _headers, payload = client.call("GET", path, token="token-a")
            check(status == 404 and payload["error"]["code"] == "not_found_or_denied",
                  f"unknown path {path} is a closed 404")
        status, _headers, payload = client.call(
            "POST", START_PATH + "?x=1", body=_start_body(), token="token-a")
        check(status == 400 and payload["error"]["code"] == "invalid_args",
              "start refuses a query string")

        starts_before = len(fake.starts)
        status, headers, _payload = client.call("HEAD", START_PATH, token="token-a")
        check(status == 405 and headers.get("allow") == "POST",
              "HEAD on start is a bodyless 405")
        status, _headers, payload = client.call(
            "GET", f"{START_PATH}?token-a", token="token-a")
        check(status == 405 and len(fake.starts) == starts_before,
              "a GET to start never reaches the control")
        check(len(fake.snapshots) >= 1 and len(fake.starts) == starts_before,
              "snapshot requests never produced an extra start")

        # Request logging is silenced; a refusal path must not echo anything.
        captured = io.StringIO()
        with contextlib.redirect_stderr(captured):
            client.call("GET", "/unknown", token="token-a")
            client.call("POST", START_PATH, body=_start_body(), token="token-z")
            client.call("GET", _snapshot_path(), token="token-a")
        check(captured.getvalue() == "", "the adapter writes nothing to stderr")

        stops = server.stop()
        check(stops == base_url and server.stop() == base_url,
              "stop is idempotent and returns the last base_url")
        check(server.base_url == base_url, "base_url remains readable after stop")
        try:
            client.call("GET", _snapshot_path(), token="token-a", timeout=2.0)
        except (ConnectionError, OSError):
            pass
        else:
            raise AssertionError("the adapter still answered after stop")
        check(True, "stop closes the listening socket")

        restarted = server.start()
        check(restarted == base_url and server.port == int(base_url.rsplit(":", 1)[1]),
              "the adapter can be restarted on the same loopback origin")
        status, _headers, payload = Client(server.port).call(
            "GET", _snapshot_path(), token="token-a")
        check(status == 200 and payload["ok"] is True, "the restarted adapter serves")
    finally:
        server.stop()


# ---------------------------------------------------------------------------
# real loopback end-to-end
# ---------------------------------------------------------------------------


def _live() -> None:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g8-control-http")
    agent: LocalAgent | None = None
    server: ControlServer | None = None
    try:
        provisioned = provision(cluster)
        agent = LocalAgent(provisioned)
        control = LocalControl(agent, authorized_principals=(provisioned.runtime.login,))
        runtime_token = "g8-http-" + uuid.uuid4().hex
        operator_token = "g8-http-op-" + uuid.uuid4().hex
        server = ControlServer(
            control,
            {runtime_token: provisioned.runtime.login,
             operator_token: provisioned.operator.login},
            port=0,
        )
        base_url = server.start()
        check(base_url.startswith("http://127.0.0.1:"),
              f"live adapter base_url is loopback: {base_url}")
        client = Client(server.port)

        body = {"v": 1, "client_session_key": "g8-http-live-client",
                "request_key": "g8-http-live-start", "text": "inspect the fixture"}
        status, _headers, started = client.call("POST", START_PATH, body=body,
                                                token=runtime_token)
        check(status == 200 and started["ok"] is True
              and started["disposition"] == "committed",
              "live POST /start commits through the real control")
        run_id = started["run_id"]
        session_id = started["session_id"]
        check(control.pending_wakes == (run_id,), "the HTTP start only enqueued the wake")
        check(control.drive_calls == 0 and agent.drive_calls == 0,
              "the HTTP adapter never ran the worker")
        check(agent.gateway.send_count == 0, "the HTTP start produced no provider dispatch")

        def run_row() -> tuple[Any, ...]:
            try:
                with provisioned.admin.cursor() as cursor:
                    cursor.execute(
                        "SELECT status, revision, remaining_steps FROM v29_cordis.runs "
                        "WHERE run_id=%s::uuid", (run_id,))
                    return tuple(cursor.fetchone())
            finally:
                provisioned.admin.rollback()

        def effect_row() -> tuple[Any, ...]:
            try:
                with provisioned.admin.cursor() as cursor:
                    cursor.execute(
                        "SELECT status, attempt, fence, outcome IS NULL FROM "
                        "v29_cordis.effects WHERE run_id=%s::uuid "
                        "AND kind='model_call' ORDER BY created_at LIMIT 1", (run_id,))
                    return tuple(cursor.fetchone())
            finally:
                provisioned.admin.rollback()

        run_before, effect_before = run_row(), effect_row()
        path = _snapshot_path(session_id=session_id, run_id=run_id, generation=1)
        status, _headers, snapshot = client.call("GET", path, token=runtime_token)
        check(status == 200 and snapshot["ok"] is True
              and snapshot["status"] == "running" and snapshot["terminal"] is False,
              "live GET /snapshot reports the authoritative running state")
        check(snapshot["effects"]["total"] == 1 and snapshot["effects"]["ready"] == 1
              and snapshot["steps_settled"] == 0 and snapshot["remaining_steps"] == 8,
              "live snapshot counts the single ready model effect")
        check(run_row() == run_before and effect_row() == effect_before,
              "live GET /snapshot changed no run or effect row")
        check(agent.drive_calls == 0 and agent.gateway.send_count == 0
              and control.pending_wakes == (run_id,),
              "live GET /snapshot neither drove, claimed, nor consumed the wake")

        status, _headers, stale = client.call(
            "GET", _snapshot_path(session_id=session_id, run_id=run_id, generation=2),
            token=runtime_token)
        check(status == 200 and stale["ok"] is False
              and stale["error"]["code"] == "stale_generation",
              "live stale generation is refused inside the DTO")

        status, _headers, denied = client.call(
            "GET", path, token=operator_token)
        check(status == 200 and denied["ok"] is False
              and denied["error"]["code"] == "not_found_or_denied",
              "a token for an unauthorized principal cannot read the snapshot")

        status, _headers, _payload = client.call(
            "POST", START_PATH, body={**body, "principal": provisioned.operator.login},
            token=runtime_token)
        check(status == 403, "a mismatched body principal is refused before the control")

        status, _headers, replay = client.call("POST", START_PATH, body=body,
                                               token=runtime_token)
        check(status == 200 and replay["ok"] is True
              and replay["disposition"] == "replay"
              and replay["run_id"] == run_id,
              "a replayed HTTP start returns the replay DTO")
        check(len(control.wake_log) == 1 and control.drive_calls == 0,
              "the HTTP replay enqueued no second wake and drove nothing")

        drives = control.run_pending()
        check(len(drives) == 1 and drives[0]["ok"] is True
              and drives[0]["status"] == "terminal_success",
              "the test drives the pending run to terminal_success")
        status, _headers, terminal = client.call("GET", path, token=runtime_token)
        check(status == 200 and terminal["ok"] is True
              and terminal["status"] == "terminal_success" and terminal["terminal"] is True,
              "live snapshot reports the terminal state")
        check(terminal["effects"]["total"] == 4
              and terminal["effects"]["succeeded"] == 4
              and terminal["steps_settled"] == 4
              and terminal["result"] == {"reason": "final"},
              "live snapshot matches the authority after the drive")

        stopped = server.stop()
        check(stopped == base_url, "live stop returns the base_url")
        try:
            client.call("GET", path, token=runtime_token, timeout=2.0)
        except (ConnectionError, OSError):
            pass
        else:
            raise AssertionError("live adapter still answered after stop")
        check(True, "live adapter closed its listener")

        for name, connection in (
            ("admin", provisioned.admin),
            ("loader", provisioned.loader_connection),
            ("session", provisioned.session_connection),
            ("worker", provisioned.worker_connection),
            ("observer", provisioned.observer_connection),
            ("operator", provisioned.operator_connection),
        ):
            check(transaction_status(connection) == TRANSACTION_STATUS_IDLE,
                  f"{name} connection is IDLE after the HTTP gate")
        agent.close()
        agent = None
    finally:
        if server is not None:
            server.stop()
        if agent is not None:
            agent.close()
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof),
          f"scratch cleanup proof is complete: {cluster.cleanup_proof}")


def main() -> int:
    _static()
    _http_matrix()
    _live()
    print(f"[passed] v29 g8 control http; cases={CASES}; live=true; not_run=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
