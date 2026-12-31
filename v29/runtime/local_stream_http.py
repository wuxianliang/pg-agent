"""V29 G8-A A1-read: local loopback HTTP read adapter for the run stream.

One route, one verb::

    GET /stream?cursor=<v29-stream-cursor/v1>&limit=&max_bytes=&timeout_ms=

Identity comes from an opaque ``Authorization: Bearer <token>`` resolved **on
the server** by an injected authenticator; a browser-declared principal, run,
``threadId`` or ``runId`` is never trusted.  The adapter then delegates
authorization to :class:`v29.cordis.stream_reader.StreamReader`, which re-checks
principal/session/run/binding-generation against the authoritative snapshot on
every page.

Hard properties of this adapter:

* **GET never drives, claims, starts or cancels.**  It owns no worker, driver,
  gateway or SessionAPI reference and exposes no start/snapshot route.  The
  only side effects are local: reading committed rows and registering/releasing
  an in-process subscription handle.
* **No database transaction covers an HTTP wait.**  Each page read opens and
  immediately closes its own short snapshot (see ``SqlStreamPageSource``); the
  long-poll sleeps only in :mod:`v29.streams.subscriptions`.
* **Disconnect releases the listener.**  A closed browser socket is detected by
  peeking at the connection between poll slices; the handler releases its
  subscription and returns.  Nothing is cancelled and the run is untouched, so
  a later authorized ``GET`` resumes from the client's last cursor.
* **Self-managed loopback server.**  Stdlib ``ThreadingHTTPServer`` bound to
  ``127.0.0.1`` only, port ``0`` allowed for tests, always closed by ``stop()``.
  No second server framework, no asyncio scheduler, no ``NOTIFY``/``LISTEN``.

Error surface is explicit and stable: bad cursor -> 400, unauthenticated ->
401, wrong principal/session/generation/binding -> 403, expired cursor -> 409,
temporary reader unavailability -> 503.  Responses never contain the bearer
token, SQL, DSNs, payload paths or raw bytes.
"""
from __future__ import annotations

import json
import re
import select
import socket
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Mapping, Protocol
from urllib.parse import parse_qs, urlsplit

from v29.cordis.stream_reader import (
    MAX_PAGE_BYTES,
    MAX_PAGE_ENTRIES,
    ReadPrincipal,
    StreamReaderError,
)
from v29.streams.subscriptions import (
    DEFAULT_MAX_PAGES,
    DEFAULT_POLL_INTERVAL_S,
    BoundedLongPoll,
    PollLimits,
    StreamSubscriptions,
    SubscriptionError,
    SubscriptionLimitError,
)

HTTP_SCHEMA = "v29-stream-http/v1"
HTTP_VERSION = 1
LOOPBACK_HOST = "127.0.0.1"
STREAM_PATH = "/stream"
MAX_TIMEOUT_MS = 25_000
DEFAULT_TIMEOUT_MS = MAX_TIMEOUT_MS
MAX_REQUEST_TARGET = 2048
MAX_TOKEN_CHARS = 512
MAX_ACTIVE_HANDLERS = 64
SHUTDOWN_GRACE_S = 5.0
QUERY_KEYS = frozenset({"cursor", "limit", "max_bytes", "timeout_ms"})
_DIGITS = re.compile(r"^[0-9]{1,9}$")
_TOKEN_TEXT = re.compile(r"^[A-Za-z0-9._~+/-]{1,%d}$" % MAX_TOKEN_CHARS)

ERROR_STATUS = {
    "invalid_request": 400,
    "invalid_cursor": 400,
    "unauthenticated": 401,
    "not_found_or_denied": 403,
    "binding_mismatch": 403,
    "method_not_allowed": 405,
    "not_found": 404,
    "cursor_expired": 409,
    "reader_unavailable": 503,
    "subscription_limit": 503,
    "reader_contract": 500,
    "internal": 500,
}
ERROR_RETRYABLE = {
    "invalid_request": False,
    "invalid_cursor": False,
    "unauthenticated": False,
    "not_found_or_denied": False,
    "binding_mismatch": False,
    "method_not_allowed": False,
    "not_found": False,
    "cursor_expired": True,
    "reader_unavailable": True,
    "subscription_limit": True,
    "reader_contract": False,
    "internal": False,
}


class StreamAuthenticator(Protocol):
    """Resolve an opaque bearer token to one authenticated read principal."""

    def authenticate(self, token: str) -> ReadPrincipal | None:
        ...


class MappingAuthenticator:
    """In-memory authenticator stub: server-side token -> principal only.

    This is the W0/W1 stand-in for the A1-start auth seam.  It never derives
    identity from request fields and never logs or returns the token.
    """

    def __init__(self, tokens: Mapping[str, ReadPrincipal]) -> None:
        if not isinstance(tokens, Mapping):
            raise TypeError("tokens must be a mapping")
        self._tokens: dict[str, ReadPrincipal] = {}
        for token, principal in tokens.items():
            if type(token) is not str or _TOKEN_TEXT.fullmatch(token) is None:
                raise ValueError("token shape")
            if not isinstance(principal, ReadPrincipal):
                raise TypeError("principal must be ReadPrincipal")
            self._tokens[token] = principal

    def authenticate(self, token: str) -> ReadPrincipal | None:
        if type(token) is not str:
            return None
        return self._tokens.get(token)


@dataclass(frozen=True)
class StreamHTTPResponse:
    status: int
    payload: dict[str, Any]
    headers: tuple[tuple[str, str], ...] = ()

    def body(self) -> bytes:
        return json.dumps(
            self.payload,
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        ).encode("utf-8")


class _HttpRejection(Exception):
    def __init__(self, code: str) -> None:
        if code not in ERROR_STATUS:
            raise ValueError(f"unknown http rejection: {code}")
        self.code = code
        super().__init__(code)


def _reject(code: str) -> _HttpRejection:
    return _HttpRejection(code)


def _error_payload(code: str, *, hint_after_global_seq: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "v": HTTP_VERSION,
        "schema": HTTP_SCHEMA,
        "ok": False,
        "error": {
            "code": code,
            "status": ERROR_STATUS[code],
            "retryable": ERROR_RETRYABLE[code],
        },
    }
    if hint_after_global_seq is not None:
        payload["hint_after_global_seq"] = hint_after_global_seq
    return payload


class LocalStreamHTTP:
    """Loopback ``GET /stream`` adapter combining the S3 reader and S4-min."""

    def __init__(
        self,
        *,
        reader: Any,
        authenticator: StreamAuthenticator,
        subscriptions: StreamSubscriptions | None = None,
        host: str = LOOPBACK_HOST,
        port: int = 0,
        poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
        max_pages: int = DEFAULT_MAX_PAGES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if host != LOOPBACK_HOST:
            raise ValueError("local stream API binds loopback only")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("port")
        if not hasattr(reader, "read"):
            raise TypeError("reader must expose read()")
        if not hasattr(authenticator, "authenticate"):
            raise TypeError("authenticator must expose authenticate()")
        self._reader = reader
        self._authenticator = authenticator
        self._subscriptions = subscriptions if subscriptions is not None else StreamSubscriptions()
        # Validate the configured long-poll bounds once, at construction.
        self._base_limits = PollLimits(
            poll_interval_s=poll_interval_s, max_pages=max_pages
        )
        self._poll = BoundedLongPoll(self._subscriptions, reader, clock=clock)
        self._host = host
        self._requested_port = port
        self._clock = clock
        self._lock = threading.Lock()
        self._stats: dict[str, int] = {
            "requests": 0,
            "authorized": 0,
            "denied": 0,
            "pages": 0,
            "disconnects": 0,
            "timeouts": 0,
            "errors": 0,
            "active_handlers": 0,
        }
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # -- lifecycle ---------------------------------------------------------

    @property
    def host(self) -> str:
        return self._host

    @property
    def port(self) -> int:
        if self._server is None:
            return self._requested_port
        return int(self._server.server_address[1])

    @property
    def base_url(self) -> str:
        return f"http://{self._host}:{self.port}"

    @property
    def subscriptions(self) -> StreamSubscriptions:
        return self._subscriptions

    def start(self) -> "LocalStreamHTTP":
        if self._server is not None:
            return self
        server = _ThreadingLoopbackServer(
            (self._host, self._requested_port), _StreamRequestHandler
        )
        server.adapter = self  # type: ignore[attr-defined]
        if server.server_address[0] != LOOPBACK_HOST:  # pragma: no cover - defensive
            server.server_close()
            raise RuntimeError("bound address is not loopback")
        thread = threading.Thread(
            target=server.serve_forever,
            name="v29-local-stream-http",
            kwargs={"poll_interval": 0.01},
            daemon=True,
        )
        thread.start()
        self._server = server
        self._thread = thread
        return self

    def stop(self) -> None:
        server, thread = self._server, self._thread
        if server is None:
            return
        self._server = None
        self._thread = None
        server.shutdown()
        deadline = time.monotonic() + SHUTDOWN_GRACE_S
        while time.monotonic() < deadline:
            with self._lock:
                active = self._stats["active_handlers"]
            if active == 0:
                break
            time.sleep(0.005)
        server.server_close()
        if thread is not None:
            thread.join(timeout=SHUTDOWN_GRACE_S)
            if thread.is_alive():  # pragma: no cover - defensive
                raise RuntimeError("local stream http thread did not stop")
        self._subscriptions.close_all(reason="shutdown")

    def __enter__(self) -> "LocalStreamHTTP":
        return self.start()

    def __exit__(self, *_exc: object) -> None:
        self.stop()

    # -- stats -------------------------------------------------------------

    def stats(self) -> dict[str, int]:
        with self._lock:
            return dict(self._stats)

    def _note(self, key: str, delta: int = 1) -> None:
        with self._lock:
            self._stats[key] = self._stats.get(key, 0) + delta

    def _enter_handler(self) -> bool:
        """Admit one handler or refuse; the bound is local backpressure only."""

        with self._lock:
            if self._stats["active_handlers"] >= MAX_ACTIVE_HANDLERS:
                return False
            self._stats["active_handlers"] += 1
            return True

    def _leave_handler(self) -> None:
        with self._lock:
            self._stats["active_handlers"] = max(0, self._stats["active_handlers"] - 1)

    # -- request resolution ------------------------------------------------

    def resolve(
        self,
        method: str,
        target: str,
        authorization: str | None,
        *,
        peer_closed: Callable[[], bool] | None = None,
    ) -> StreamHTTPResponse:
        """Resolve one request into a JSON response; never drives anything."""

        self._note("requests")
        try:
            if method != "GET":
                raise _reject("method_not_allowed")
            query = _parse_target(target)
            principal = self._authenticate(authorization)
            limits = _parse_limits(query, self)
            self._note("authorized")
            poll = self._poll.run(
                principal,
                cursor=query.get("cursor"),
                limits=limits,
                is_disconnected=peer_closed,
            )
            self._note("pages", poll.pages)
            if poll.status == "timeout":
                self._note("timeouts")
            if poll.status == "disconnected":
                self._note("disconnects")
            payload: dict[str, Any] = {
                "v": HTTP_VERSION,
                "schema": HTTP_SCHEMA,
                "ok": True,
                "read": poll.page.to_wire() if poll.page is not None else None,
                "wait": poll.to_wire(),
            }
            return StreamHTTPResponse(200, payload, self._headers())
        except _HttpRejection as rejection:
            self._note("denied")
            return StreamHTTPResponse(
                ERROR_STATUS[rejection.code],
                _error_payload(rejection.code),
                self._headers(),
            )
        except StreamReaderError as error:
            self._note("errors")
            status = ERROR_STATUS.get(error.code, 500)
            payload = _error_payload(
                error.code if error.code in ERROR_STATUS else "internal",
                hint_after_global_seq=error.hint_after_global_seq,
            )
            return StreamHTTPResponse(status, payload, self._headers())
        except SubscriptionLimitError:
            self._note("errors")
            return StreamHTTPResponse(
                ERROR_STATUS["subscription_limit"],
                _error_payload("subscription_limit"),
                self._headers(),
            )
        except SubscriptionError:
            self._note("errors")
            return StreamHTTPResponse(
                ERROR_STATUS["invalid_request"],
                _error_payload("invalid_request"),
                self._headers(),
            )
        except Exception:
            self._note("errors")
            return StreamHTTPResponse(
                ERROR_STATUS["internal"],
                _error_payload("internal"),
                self._headers(),
            )

    def _authenticate(self, authorization: str | None) -> ReadPrincipal:
        if type(authorization) is not str:
            raise _reject("unauthenticated")
        value = authorization.strip()
        if not value.startswith("Bearer "):
            raise _reject("unauthenticated")
        token = value[len("Bearer ") :]
        if not token or any(char.isspace() for char in token):
            raise _reject("unauthenticated")
        if _TOKEN_TEXT.fullmatch(token) is None:
            raise _reject("unauthenticated")
        try:
            principal = self._authenticator.authenticate(token)
        except Exception:
            raise _reject("internal") from None
        if not isinstance(principal, ReadPrincipal):
            raise _reject("unauthenticated")
        return principal

    @staticmethod
    def _headers() -> tuple[tuple[str, str], ...]:
        return (
            ("Cache-Control", "no-store"),
            ("X-Content-Type-Options", "nosniff"),
            ("Pragma", "no-cache"),
        )


def _parse_target(target: Any) -> dict[str, str]:
    if type(target) is not str or not target or len(target) > MAX_REQUEST_TARGET:
        raise _reject("invalid_request")
    split = urlsplit(target)
    if split.scheme or split.netloc or split.fragment:
        raise _reject("invalid_request")
    if split.path != STREAM_PATH:
        raise _reject("not_found")
    if not split.query:
        return {}
    try:
        parsed = parse_qs(
            split.query,
            keep_blank_values=True,
            strict_parsing=False,
            max_num_fields=8,
        )
    except ValueError:
        raise _reject("invalid_request") from None
    query: dict[str, str] = {}
    for key, values in parsed.items():
        if key not in QUERY_KEYS or len(values) != 1:
            raise _reject("invalid_request")
        query[key] = values[0]
    return query


def _int_query(query: Mapping[str, str], key: str, default: int) -> int:
    if key not in query:
        return default
    raw = query[key]
    if type(raw) is not str or _DIGITS.fullmatch(raw) is None:
        raise _reject("invalid_request")
    return int(raw)


def _parse_limits(query: Mapping[str, str], adapter: LocalStreamHTTP) -> PollLimits:
    limit = _int_query(query, "limit", MAX_PAGE_ENTRIES)
    if limit < 1:
        raise _reject("invalid_request")
    max_bytes = _int_query(query, "max_bytes", MAX_PAGE_BYTES)
    if max_bytes < 1:
        raise _reject("invalid_request")
    timeout_ms = _int_query(query, "timeout_ms", DEFAULT_TIMEOUT_MS)
    timeout_ms = min(timeout_ms, MAX_TIMEOUT_MS)
    base = adapter._base_limits
    return PollLimits(
        poll_interval_s=base.poll_interval_s,
        max_wait_s=timeout_ms / 1000.0,
        max_pages=base.max_pages,
        limit=min(limit, MAX_PAGE_ENTRIES),
        max_bytes=min(max_bytes, MAX_PAGE_BYTES),
    )


class _ThreadingLoopbackServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    block_on_close = False
    request_queue_size = 16

    adapter: LocalStreamHTTP


class _StreamRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "v29-local-stream"
    sys_version = ""
    timeout = 35

    def log_message(self, _format: str, *args: Any) -> None:
        """Never log request lines, headers, cursors or tokens."""

    def version_string(self) -> str:
        return self.server_version

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler naming
        self._dispatch("GET")

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._dispatch("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch("DELETE")

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch("HEAD")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._dispatch("OPTIONS")

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """Emit a compact JSON rejection for malformed request lines."""

        del message, explain
        body = _error_payload("invalid_request")
        raw = StreamHTTPResponse(code if code >= 400 else 400, body).body()
        try:
            self.send_response(code if code >= 400 else 400)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            self.close_connection = True

    def _peer_closed(self) -> bool:
        try:
            readable, _, _ = select.select([self.connection], [], [], 0)
            if not readable:
                return False
            return self.connection.recv(1, socket.MSG_PEEK) == b""
        except (OSError, ValueError):
            return True

    def _dispatch(self, method: str) -> None:
        adapter = getattr(self.server, "adapter", None)
        if adapter is None:  # pragma: no cover - defensive
            self.send_error(500)
            return
        if not adapter._enter_handler():
            adapter._note("denied")
            self._write(
                StreamHTTPResponse(
                    503, _error_payload("subscription_limit"), adapter._headers()
                ),
                method,
            )
            return
        try:
            authorization = self.headers.get("Authorization")
            response = adapter.resolve(
                method, self.path, authorization, peer_closed=self._peer_closed
            )
        finally:
            adapter._leave_handler()
        self._write(response, method)

    def _write(self, response: StreamHTTPResponse, method: str) -> None:
        adapter = getattr(self.server, "adapter", None)
        raw = response.body()
        try:
            self.send_response(response.status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Connection", "close")
            for name, value in response.headers:
                self.send_header(name, value)
            if response.status == 405:
                self.send_header("Allow", "GET")
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(raw)
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            if adapter is not None:
                adapter._note("disconnects")
        finally:
            self.close_connection = True


__all__ = [
    "DEFAULT_TIMEOUT_MS",
    "ERROR_STATUS",
    "HTTP_SCHEMA",
    "LOOPBACK_HOST",
    "LocalStreamHTTP",
    "MAX_TIMEOUT_MS",
    "MappingAuthenticator",
    "STREAM_PATH",
    "StreamAuthenticator",
    "StreamHTTPResponse",
]
