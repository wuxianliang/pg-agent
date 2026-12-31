"""V29 G8-A trusted loopback HTTP adapter for the local Control plane.

The adapter exposes exactly the two verbs A2 already consumes -- ``POST /start``
and ``GET /snapshot`` -- over a loopback-only ``http.server.ThreadingHTTPServer``.
It uses the standard library only: no web framework, no new dependency, no second
scheduler, and no worker entry point.  A request can only enqueue the control
wake through :meth:`LocalControl.start`; nothing here can claim, settle, or run
the worker loop.

Trust model (frozen by plan §A):

* the server binds ``127.0.0.1``/``::1``/``localhost`` only and refuses any other
  host before binding; the bound address is re-proved loopback after bind;
* ``Authorization: Bearer <opaque token>`` maps to a server-side principal, and
  the client-asserted ``principal`` in the body is never trusted -- a mismatch is
  refused;
* ``Origin`` must be absent (server-to-server BFF) or a loopback origin;
* request bodies are capped at :data:`MAX_BODY_BYTES`;
* the token, the ``Authorization`` header, and the request body are never logged
  (request logging is disabled entirely);
* HTTP status is transport-level.  A well-formed, authenticated request always
  receives ``200`` with the exact :mod:`v29.runtime.local_control` DTO, whose
  ``ok``/``error.code`` is the business contract; transport refusals use
  ``400/401/403/404/405/413/500`` with the same closed error shape.

No CORS headers are emitted on purpose: the only intended caller is A2's local
BFF process, not a browser page.
"""
from __future__ import annotations

import hmac
import http.server
import ipaddress
import json
import re
import threading
import urllib.parse
from typing import Any, Mapping

from v29.contracts.envelope import SAFE_INTEGER_MAX
from v29.runtime.local_control import (
    CONTROL_VERSION,
    DISPOSITIONS,
    ERROR_CODES,
    LocalControl,
)

START_PATH = "/start"
SNAPSHOT_PATH = "/snapshot"
SNAPSHOT_QUERY_KEYS = frozenset({"session_id", "run_id", "generation"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
ORIGIN_SCHEMES = frozenset({"http", "https"})
TOKEN_SCHEME = "bearer"
MAX_BODY_BYTES = 64 * 1024
JSON_CONTENT_TYPE = "application/json; charset=utf-8"
GENERATION_TEXT = re.compile(r"(?:0|[1-9][0-9]{0,15})")


class ControlHttpError(Exception):
    """Internal closed transport refusal; never carries caller text."""

    def __init__(self, status: int, payload: Mapping[str, Any],
                 headers: tuple[tuple[str, str], ...] = ()) -> None:
        self.status = status
        self.payload = dict(payload)
        self.headers = tuple(headers)
        super().__init__(f"control_http:{status}")


def error_dto(disposition: str, code: str, *, retryable: bool = False) -> dict[str, Any]:
    """Build the exact local-control error shape for a transport refusal."""
    if disposition not in DISPOSITIONS:
        raise ValueError("disposition")
    if code not in ERROR_CODES:
        raise ValueError("code")
    return {
        "v": CONTROL_VERSION,
        "ok": False,
        "disposition": disposition,
        "error": {"code": code, "retryable": bool(retryable)},
    }


class _ControlHTTPServer(http.server.ThreadingHTTPServer):
    """Threaded loopback server carrying the adapter context."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address: tuple[str, int], handler: type, context: "ControlServer") -> None:
        self.context = context
        super().__init__(address, handler)


class _ControlRequestHandler(http.server.BaseHTTPRequestHandler):
    """One request; every path funnels through the closed dispatch below."""

    protocol_version = "HTTP/1.1"
    server_version = "v29-local-control"
    sys_version = ""

    # Request/response logging is disabled: tokens and bodies must never reach a
    # log line (the default handler logs the request line, including the path).
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib name
        return

    def log_error(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib name
        return

    # -- entry points ------------------------------------------------------

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:
        self._dispatch("DELETE")

    def do_OPTIONS(self) -> None:
        self._dispatch("OPTIONS")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    # -- dispatch ----------------------------------------------------------

    @property
    def context(self) -> "ControlServer":
        return self.server.context  # type: ignore[attr-defined]

    def _dispatch(self, method: str) -> None:
        self._body_consumed = False
        try:
            self._handle(method)
        except ControlHttpError as refusal:
            self._send_json(refusal.status, refusal.payload, refusal.headers)
        except Exception:  # noqa: BLE001 - a transport fault is a closed 500
            self._send_json(500, error_dto("unknown", "unknown"))

    def _handle(self, method: str) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path == START_PATH:
            allowed = "POST"
        elif path == SNAPSHOT_PATH:
            allowed = "GET"
        else:
            raise ControlHttpError(404, error_dto("invalid", "not_found_or_denied"))
        if method != allowed:
            raise ControlHttpError(
                405, error_dto("invalid", "invalid_args"), (("Allow", allowed),)
            )
        self._require_loopback_origin()
        principal = self._authenticate()
        if path == START_PATH:
            self._handle_start(principal, parsed.query)
        else:
            self._handle_snapshot(principal, parsed.query)

    # -- transport guards --------------------------------------------------

    def _require_loopback_origin(self) -> None:
        origin = self.headers.get("Origin")
        if origin is None or origin == "":
            return
        parts = urllib.parse.urlsplit(origin)
        if (parts.scheme not in ORIGIN_SCHEMES or parts.hostname is None
                or parts.username is not None or parts.password is not None
                or parts.hostname not in LOOPBACK_HOSTS):
            raise ControlHttpError(403, error_dto("invalid", "not_found_or_denied"))

    def _authenticate(self) -> str:
        header = self.headers.get("Authorization")
        if header is None:
            raise ControlHttpError(401, error_dto("invalid", "not_found_or_denied"))
        parts = header.split(" ")
        if len(parts) != 2 or parts[0].lower() != TOKEN_SCHEME or not parts[1]:
            raise ControlHttpError(401, error_dto("invalid", "not_found_or_denied"))
        presented = parts[1]
        principal: str | None = None
        # Compare against every configured token so the lookup time does not
        # depend on which token matched.  The token itself is never copied into
        # an error, a header, or a log line.
        for token, mapped in self.context.tokens.items():
            if hmac.compare_digest(token, presented):
                principal = mapped
        if principal is None:
            raise ControlHttpError(401, error_dto("invalid", "not_found_or_denied"))
        return principal

    def _read_body(self, limit: int) -> bytes:
        if self.headers.get("Transfer-Encoding") is not None:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        declared = self.headers.get("Content-Length")
        if declared is None:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        try:
            length = int(declared)
        except (TypeError, ValueError):
            raise ControlHttpError(400, error_dto("invalid", "invalid_args")) from None
        if length < 1:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        if length > limit:
            self.close_connection = True
            raise ControlHttpError(
                413, error_dto("invalid", "invalid_args"), (("Connection", "close"),)
            )
        raw = self.rfile.read(length)
        if len(raw) != length:
            self.close_connection = True
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        self._body_consumed = True
        return raw

    def _parse_json_object(self, raw: bytes) -> dict[str, Any]:
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args")) from None

        def _reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
            result: dict[str, Any] = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError("duplicate key")
                result[key] = value
            return result

        try:
            value = json.loads(text, object_pairs_hook=_reject_duplicates)
        except (ValueError, TypeError):
            raise ControlHttpError(400, error_dto("invalid", "invalid_args")) from None
        if type(value) is not dict or not value:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        return value

    def _send_json(self, status: int, payload: Mapping[str, Any],
                   headers: tuple[tuple[str, str], ...] = ()) -> None:
        body = json.dumps(dict(payload), ensure_ascii=False, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", JSON_CONTENT_TYPE)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in headers:
            self.send_header(name, value)
        if (self.command in {"POST", "PUT", "PATCH"}
                and not getattr(self, "_body_consumed", False)):
            # Never leave an unread request body on a kept-alive connection.
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
            self.wfile.flush()

    # -- verbs -------------------------------------------------------------

    def _handle_start(self, principal: str, query: str) -> None:
        if query:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        body = self._parse_json_object(self._read_body(MAX_BODY_BYTES))
        if "principal" in body and body["principal"] != principal:
            # The token owns the identity; a self-asserted principal never wins.
            raise ControlHttpError(403, error_dto("invalid", "not_found_or_denied"))
        request = dict(body)
        request["principal"] = principal
        with self.context.control_lock:
            dto = self.context.control.start(request)
        self._send_json(200, dto)

    def _handle_snapshot(self, principal: str, query: str) -> None:
        params = urllib.parse.parse_qs(query, keep_blank_values=True)
        if set(params) != SNAPSHOT_QUERY_KEYS:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        if any(len(values) != 1 for values in params.values()):
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        generation_text = params["generation"][0]
        if GENERATION_TEXT.fullmatch(generation_text) is None:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        generation = int(generation_text)
        if generation > SAFE_INTEGER_MAX:
            raise ControlHttpError(400, error_dto("invalid", "invalid_args"))
        request = {
            "v": CONTROL_VERSION,
            "principal": principal,
            "session_id": params["session_id"][0],
            "run_id": params["run_id"][0],
            "generation": generation,
        }
        with self.context.control_lock:
            dto = self.context.control.snapshot(request)
        self._send_json(200, dto)


class ControlServer:
    """Loopback-only HTTP adapter over :class:`LocalControl`.

    ``tokens`` maps an opaque bearer token to the principal it authenticates.
    ``host`` must be a loopback name; ``port=0`` lets the kernel choose.  After
    :meth:`start`, :attr:`port` and :attr:`base_url` report the actual bound
    socket, which is what A2 should treat as the Control API origin.
    """

    def __init__(self, control: LocalControl, tokens: Mapping[str, str],
                 host: str = "127.0.0.1", port: int = 0) -> None:
        if not callable(getattr(control, "start", None)) or not callable(
                getattr(control, "snapshot", None)):
            raise ValueError("control")
        if type(host) is not str or host not in LOOPBACK_HOSTS:
            raise ValueError("host must be a loopback name")
        if type(port) is not int or isinstance(port, bool) or not 0 <= port <= 65535:
            raise ValueError("port")
        if not isinstance(tokens, Mapping) or not tokens:
            raise ValueError("tokens")
        normalized: dict[str, str] = {}
        for token, principal in tokens.items():
            if type(token) is not str or not token:
                raise ValueError("token")
            if type(principal) is not str or not principal:
                raise ValueError("principal")
            normalized[token] = principal
        self.control = control
        self._tokens = normalized
        self.host = host
        self.port = port
        self._httpd: _ControlHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._base_url: str | None = None
        self._bound_port: int = port
        # One control invocation at a time: the underlying LocalControl shares
        # dedicated DB connections, and the local plane is single-principal.
        self.control_lock = threading.Lock()

    # -- lifecycle ---------------------------------------------------------

    @property
    def tokens(self) -> Mapping[str, str]:
        return dict(self._tokens)

    @property
    def base_url(self) -> str | None:
        return self._base_url

    def start(self) -> str:
        """Bind, serve in a daemon thread, and return the actual base URL."""
        if self._httpd is not None:
            return self._base_url  # type: ignore[return-value]
        httpd = _ControlHTTPServer((self.host, self.port), _ControlRequestHandler, self)
        bound = httpd.server_address
        bound_host = str(bound[0])
        bound_port = int(bound[1])
        try:
            if not ipaddress.ip_address(bound_host).is_loopback:
                raise ValueError("bound address is not loopback")
        except (ValueError, TypeError):
            httpd.server_close()
            raise ValueError("bound address is not loopback") from None
        host_text = f"[{bound_host}]" if ":" in bound_host else bound_host
        self._base_url = f"http://{host_text}:{bound_port}"
        self._bound_port = bound_port
        self.port = bound_port
        thread = threading.Thread(
            target=httpd.serve_forever, kwargs={"poll_interval": 0.02},
            name="v29-local-control-http", daemon=True,
        )
        thread.start()
        self._httpd = httpd
        self._thread = thread
        return self._base_url

    def stop(self) -> str | None:
        """Stop accepting, close the socket, and return the last base URL."""
        httpd, thread = self._httpd, self._thread
        self._httpd = None
        self._thread = None
        if httpd is None:
            return self._base_url
        httpd.shutdown()
        httpd.server_close()
        if thread is not None:
            thread.join(timeout=5)
        return self._base_url

    def __enter__(self) -> "ControlServer":
        self.start()
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.stop()


__all__ = [
    "START_PATH", "SNAPSHOT_PATH", "SNAPSHOT_QUERY_KEYS", "LOOPBACK_HOSTS",
    "MAX_BODY_BYTES", "JSON_CONTENT_TYPE", "TOKEN_SCHEME", "ControlHttpError",
    "error_dto", "ControlServer",
]
