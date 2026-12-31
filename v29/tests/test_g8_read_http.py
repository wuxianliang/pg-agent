#!/usr/bin/env python3
"""V29 G8-A A1-read gate: real loopback HTTP reads over the S3/S4-min stack.

Everything here is offline and local: a stdlib loopback server on an ephemeral
port, a real :class:`~v29.cordis.stream_reader.StreamReader` over a scripted
committed-snapshot source, and an injected bearer authenticator.  No external
network, no provider, no PostgreSQL, no writer.

The gate proves: exact response shape; principal/session/run/generation
authorization and explicit 400/401/403/409 rejections; bounded long-poll
paginating and timing out; disconnect releasing the subscription without any
cancel/drive; request counters staying read-only; the page source's
transaction window never overlapping an HTTP wait; and the server closing its
loopback port afterwards.
"""
from __future__ import annotations

import ast
import hashlib
import http.client
import json
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.cordis.stream_reader import (  # noqa: E402
    MAX_PAGE_BYTES,
    MAX_PAGE_ENTRIES,
    ReadPrincipal,
    StreamReader,
)
from v29.runtime import local_stream_http as http_adapter  # noqa: E402
from v29.streams import cursor as sc  # noqa: E402
from v29.streams.subscriptions import StreamSubscriptions  # noqa: E402

CASES = 0
TOKEN = "tok-read-a"
OTHER_TOKEN = "tok-read-b"
R2 = "R2 text bytes"
R1 = "R1 authority"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Stream fixture and scripted page source
# ---------------------------------------------------------------------------


def make_entry(run_id: str, seq: int, text: str) -> tuple[dict, bytes]:
    """One step-29 shaped committed entry: no payload-index row, entry ref only."""

    data = text.encode("utf-8")
    effect_id = str(uuid.uuid4())
    payload = {
        "v": 1,
        "run_id": run_id,
        "effect_id": effect_id,
        "attempt": 1,
        "fence": 1,
        "message_id": effect_id,
        "delta_index": seq,
        "payload_ref": {"sha256": sha(data), "byte_length": len(data)},
    }
    entry = {
        "global_seq": seq,
        "stream_id": f"model:{effect_id}",
        "producer_id": f"model:{effect_id}:1:1",
        "producer_seq": seq,
        "kind": "model_text_chunk/v1",
        "retention_class": R1,
        "event_id": str(uuid.uuid4()),
        "event_kind": "model_text_chunk/v1",
        "event_effect_id": effect_id,
        "entry_payload_ref": f"sha256:{sha(data)}",
        "entry_byte_length": len(data),
        "event_entity_type": "run",
        "event_entity_id": run_id,
        "event_payload_digest": sha(canonical_json_bytes(payload)),
        "payload": payload,
        "payload_index": None,
    }
    return entry, data


class Fixture:
    def __init__(self) -> None:
        self.principal = ReadPrincipal(
            principal_id="principal-a",
            session_id=str(uuid.uuid4()),
            run_id=str(uuid.uuid4()),
            binding_generation=2,
        )
        self.entries: list[dict] = []
        self.blobs: dict[str, bytes] = {}

    def add(self, text: str) -> dict:
        entry, data = make_entry(self.principal.run_id, len(self.entries) + 1, text)
        self.entries.append(entry)
        self.blobs[entry["entry_payload_ref"]] = data
        return entry

    def snapshot(
        self,
        *,
        sealed: bool = False,
        terminal: int | None = None,
        run_status: str = "running",
        cleanup_status: str = "none",
        debt: dict | None = None,
        present: bool = True,
        binding: dict | None = None,
        watermark: int | None = None,
        entries: list[dict] | None = None,
    ) -> dict:
        if watermark is not None:
            high_watermark = watermark
        elif sealed and terminal is not None:
            high_watermark = terminal
        else:
            high_watermark = max((entry["global_seq"] for entry in self.entries), default=0)
        return {
            "stream_present": present,
            "binding": binding
            if binding is not None
            else {
                "principal_id": self.principal.principal_id,
                "session_id": self.principal.session_id,
                "binding_generation": self.principal.binding_generation,
            },
            "sealed": sealed,
            "terminal_global_seq": terminal,
            "high_watermark": high_watermark,
            "watermark_proven": True,
            "run_status": run_status,
            "cleanup_status": cleanup_status,
            "debt_summary": dict(debt or {}),
            "entries": list(self.entries if entries is None else entries),
        }


class ScriptedPayloads:
    def __init__(self, blobs: dict[str, bytes], pages: "ScriptedPages") -> None:
        self.blobs = dict(blobs)
        self.pages = pages
        self.reads = 0
        self.violation = None

    def read(self, payload_ref: str, cas_offset: int, byte_length: int) -> bytes:
        if self.pages.in_page:
            self.violation = "payload_read_inside_snapshot"
        self.reads += 1
        data = self.blobs[payload_ref]
        return data[cas_offset : cas_offset + byte_length]


class ScriptedPages:
    """Committed-snapshot source with an explicit, observable transaction window.

    ``factory(call_index, after, limit)`` returns the next committed snapshot.
    ``in_page``/``tx`` are 1 only while the simulated short transaction runs,
    which is exactly the window an HTTP wait must never overlap.
    """

    def __init__(self, factory) -> None:
        self.factory = factory
        self.calls: list[dict] = []
        self.in_page = False
        self.tx = 0
        self.order: list[str] = []

    def page(self, run_id: str, after_global_seq: int, limit: int, max_bytes: int) -> dict:
        call_index = len(self.calls)
        self.in_page = True
        self.tx = 1
        started = time.monotonic()
        try:
            time.sleep(0.001)  # a real read transaction is non-zero, never zero
            snapshot = self.factory(call_index, after_global_seq, limit)
        finally:
            self.in_page = False
            self.tx = 0
            self.calls.append(
                {
                    "started": started,
                    "finished": time.monotonic(),
                    "run_id": run_id,
                    "after": after_global_seq,
                    "limit": limit,
                    "max_bytes": max_bytes,
                }
            )
        snapshot = dict(snapshot)
        snapshot["entries"] = [
            entry
            for entry in snapshot.get("entries", [])
            if entry["global_seq"] > after_global_seq
        ][:limit]
        return snapshot


class IdleMonitor:
    """Samples the page source's transaction window while the client waits."""

    def __init__(self, pages: ScriptedPages, interval: float = 0.002) -> None:
        self.pages = pages
        self.interval = interval
        self.samples: list[tuple[float, bool, int]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.samples.append((time.monotonic(), self.pages.in_page, self.pages.tx))
            time.sleep(self.interval)

    def start(self) -> "IdleMonitor":
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2.0)

    def idle_count(self) -> int:
        return sum(1 for _at, in_page, tx in self.samples if not in_page and tx == 0)

    def idle_between_pages(self) -> bool:
        checked = 0
        calls = self.pages.calls
        for first, second in zip(calls, calls[1:]):
            between = [
                in_page
                for at, in_page, _tx in self.samples
                if first["finished"] <= at <= second["started"]
            ]
            if not between:
                continue
            checked += 1
            if any(between):
                return False
        return checked >= 1


# ---------------------------------------------------------------------------
# Server / client helpers
# ---------------------------------------------------------------------------


def start_server(
    fixture: Fixture,
    factory,
    *,
    poll_interval_s: float = 0.02,
    max_pages: int = 8,
    monitor: bool = False,
):
    pages = ScriptedPages(factory)
    payloads = ScriptedPayloads(fixture.blobs, pages)
    reader = StreamReader(pages, payloads)
    registry = StreamSubscriptions()
    server = http_adapter.LocalStreamHTTP(
        reader=reader,
        authenticator=http_adapter.MappingAuthenticator({TOKEN: fixture.principal}),
        subscriptions=registry,
        poll_interval_s=poll_interval_s,
        max_pages=max_pages,
    )
    server.start()
    samples = IdleMonitor(pages).start() if monitor else None
    return server, registry, pages, payloads, samples


def stop_server(server, samples=None) -> None:
    if samples is not None:
        samples.stop()
    server.stop()


def call(port: int, path: str, *, method: str = "GET", token: str | None = TOKEN,
         timeout: float = 8.0):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    headers = {}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    connection.request(method, path, headers=headers)
    response = connection.getresponse()
    raw = response.read()
    status = response.status
    response_headers = {name.lower(): value for name, value in response.getheaders()}
    connection.close()
    payload = json.loads(raw.decode("utf-8")) if raw else None
    return status, response_headers, raw, payload


def ok_read(port: int, path: str = "/stream", **kwargs):
    status, headers, raw, payload = call(port, path, **kwargs)
    check(status == 200, f"expected 200, got {status}: {raw[:200]!r}")
    check(isinstance(payload, dict) and payload.get("ok") is True, "ok envelope")
    check(payload["v"] == 1, "http envelope version")
    check(payload["schema"] == "v29-stream-http/v1", "http envelope schema")
    check("read" in payload and "wait" in payload, "read and wait sections")
    check(headers.get("cache-control") == "no-store", "no-store caching")
    check(headers.get("content-type", "").startswith("application/json"),
          "json content type")
    return payload


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------


def check_happy_path_and_shape() -> None:
    fixture = Fixture()
    fixture.add("hello ")
    fixture.add("world")
    snapshot = fixture.snapshot()
    server, registry, pages, payloads, _ = start_server(
        fixture, lambda _i, _after, _limit: snapshot
    )
    try:
        status, _headers, raw, payload = call(server.port, "/stream")
        check(status == 200 and payload["ok"] is True, "ok envelope")
        check(server.host == "127.0.0.1", "server binds loopback only")
        check(server.port > 0, "ephemeral port assigned")
        read = payload["read"]
        check(read["schema"] == "v29-stream-read/v1", "read schema")
        check(read["run_id"] == fixture.principal.run_id, "authorized run echoed")
        check(read["session_id"] == fixture.principal.session_id, "authorized session echoed")
        check(read["binding_generation"] == fixture.principal.binding_generation,
              "binding generation echoed")
        check([entry["text"] for entry in read["entries"]] == ["hello ", "world"],
              "committed text in order")
        check([entry["global_seq"] for entry in read["entries"]] == [1, 2], "global seqs")
        check(read["entries"][0]["message_id"] and read["entries"][0]["delta_index"] == 1,
              "stable message identity")
        check(read["after_global_seq"] == 2, "cursor advanced to the last entry")
        check(read["high_watermark"] == 2, "watermark reported")
        check(read["tail_state"] == "open" and read["terminal"] is False,
              "open tail is not terminal")
        check(read["paused"] is False and read["stop_reason"] is None, "not paused")
        check(sc.decode_cursor(read["cursor"]).after_global_seq == 2, "wire cursor decodes")
        wait = payload["wait"]
        check(wait["schema"] == "v29-stream-subscription/v1", "wait schema")
        check(wait["status"] == "ready", "wait status ready")
        check(wait["pages"] == 1, "one page delivered")
        check(isinstance(wait["elapsed_ms"], int) and wait["elapsed_ms"] >= 0, "elapsed ms")
        check(payloads.violation is None, "payload bytes read after the snapshot")
        check(payloads.reads == 2, "one byte read per entry")
        check(len(pages.calls) == 1, "one snapshot for the request")
        check(pages.calls[0]["run_id"] == fixture.principal.run_id, "run id passed through")
        check(pages.calls[0]["after"] == 0, "first read starts at zero")
        check(pages.calls[0]["limit"] == MAX_PAGE_ENTRIES, "server page cap")
        check(pages.calls[0]["max_bytes"] == MAX_PAGE_BYTES, "server byte cap")
        stats = server.stats()
        check(stats["requests"] == 1, "one request counted")
        check(stats["authorized"] == 1, "authorized request counted")
        check(stats["pages"] == 1, "page counted")
        check(stats["active_handlers"] == 0, "handler released")
        check(registry.active_count == 0, "subscription released after delivery")
        check(TOKEN not in json.dumps(payload), "token never echoed")
        check(TOKEN.encode() not in raw, "raw response carries no token")

        # Continue from the returned cursor: no new bytes, safe empty page that
        # stays a bounded long poll because the run is still open.
        continued = ok_read(
            server.port, f"/stream?cursor={read['cursor']}&timeout_ms=80"
        )
        check(continued["read"]["entries"] == [], "cursor replay returns no duplicates")
        check(continued["read"]["after_global_seq"] == 2, "cursor replay keeps the watermark")
        check(continued["read"]["from_global_seq"] == 2, "from seq reflects the cursor")
        check(continued["wait"]["status"] == "timeout", "open empty tail times out")
        check(continued["wait"]["pages"] >= 1, "open empty tail polled at least once")
        check(continued["read"]["tail_state"] == "open", "open tail stays open")

        clamped = ok_read(
            server.port, f"/stream?limit=1000&max_bytes={MAX_PAGE_BYTES * 4}"
        )
        check(pages.calls[-1]["limit"] == MAX_PAGE_ENTRIES, "limit clamped to 64")
        check(pages.calls[-1]["max_bytes"] == MAX_PAGE_BYTES, "byte cap clamped")
        server_port = server.port
    finally:
        stop_server(server)
    try:
        call(server_port, "/stream", timeout=1.0)
        check(False, "stopped server refuses connections")
    except (ConnectionRefusedError, OSError):
        check(True, "stopped server refuses connections")


def check_auth_and_authorization() -> None:
    fixture = Fixture()
    fixture.add("secret")
    snapshot = fixture.snapshot()
    server, registry, _pages, _payloads, _ = start_server(
        fixture, lambda _i, _after, _limit: snapshot
    )
    try:
        for token in (None, "", OTHER_TOKEN, "  ", TOKEN + "x"):
            status, _headers, raw, payload = call(
                server.port, "/stream", token=token
            )
            check(status == 401, f"token {token!r} rejected: {status}")
            check(payload["error"]["code"] == "unauthenticated", "unauthenticated code")
            check(payload["error"]["retryable"] is False, "unauthenticated not retryable")
        # Malformed Authorization headers are rejected without echoing them.
        for header in ("Basic abc", "Bearer", "Bearer ", "bearer " + TOKEN,
                       "Bearer " + TOKEN + " extra"):
            connection = http.client.HTTPConnection("127.0.0.1", server.port, timeout=5)
            connection.request("GET", "/stream", headers={"Authorization": header})
            response = connection.getresponse()
            raw = response.read()
            connection.close()
            check(response.status == 401, f"malformed header rejected: {header!r}")
            check(TOKEN.encode() not in raw, "token not echoed in a rejection")

        # Wrong principal / session / generation: the reader denies, HTTP 403.
        for principal in (
            ReadPrincipal("principal-b", fixture.principal.session_id,
                          fixture.principal.run_id, fixture.principal.binding_generation),
            ReadPrincipal("principal-a", str(uuid.uuid4()),
                          fixture.principal.run_id, fixture.principal.binding_generation),
            ReadPrincipal("principal-a", fixture.principal.session_id,
                          fixture.principal.run_id,
                          fixture.principal.binding_generation + 1),
        ):
            server._authenticator = http_adapter.MappingAuthenticator({TOKEN: principal})
            status, _headers, _raw, payload = call(server.port, "/stream")
            check(status == 403, f"wrong binding denied: {status}")
            check(payload["error"]["code"] == "not_found_or_denied", "denied code")
        server._authenticator = http_adapter.MappingAuthenticator({TOKEN: fixture.principal})

        # Missing stream state is indistinguishable from unauthorized.
        absent = Fixture()
        absent.add("gone")
        absent_snapshot = absent.snapshot(present=False)
        absent_server, _reg, _p, _pl, _s = start_server(
            absent, lambda _i, _after, _limit: absent_snapshot
        )
        try:
            status, _headers, _raw, payload = call(absent_server.port, "/stream")
            check(status == 403, "absent stream denied")
            check(payload["error"]["code"] == "not_found_or_denied", "absent code")
        finally:
            stop_server(absent_server)

        # Wrong-run cursor and stale generation cursors are refused as bindings.
        for cursor in (
            sc.StreamCursor(
                session_id=fixture.principal.session_id,
                run_id=str(uuid.uuid4()),
                binding_generation=fixture.principal.binding_generation,
                after_global_seq=0,
            ),
            sc.StreamCursor(
                session_id=fixture.principal.session_id,
                run_id=fixture.principal.run_id,
                binding_generation=fixture.principal.binding_generation + 1,
                after_global_seq=0,
            ),
        ):
            status, _headers, _raw, payload = call(
                server.port, f"/stream?cursor={cursor.encode()}"
            )
            check(status == 403, "cross-binding cursor denied")
            check(payload["error"]["code"] == "binding_mismatch", "binding mismatch code")

        # Expired cursor: past the visible watermark.
        expired = sc.StreamCursor(
            session_id=fixture.principal.session_id,
            run_id=fixture.principal.run_id,
            binding_generation=fixture.principal.binding_generation,
            after_global_seq=99,
        )
        status, _headers, _raw, payload = call(
            server.port, f"/stream?cursor={expired.encode()}"
        )
        check(status == 409, "expired cursor is a conflict")
        check(payload["error"]["code"] == "cursor_expired", "expired code")
        check(payload["error"]["retryable"] is True, "expired retryable")
        check(payload["hint_after_global_seq"] == 1, "expired hint watermark")

        # Bad cursors never reach the reader.
        for bad in ("not-a-cursor", "", "AAAA", "e30"):
            status, _headers, _raw, payload = call(
                server.port, f"/stream?cursor={bad}"
            )
            check(status == 400, f"bad cursor rejected: {bad!r} -> {status}")
            check(payload["error"]["code"] == "invalid_cursor", "invalid cursor code")

        # Method and route discipline.
        for method in ("POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"):
            status, headers, _raw, _payload = call(server.port, "/stream", method=method)
            check(status == 405, f"{method} not allowed: {status}")
            check(headers.get("allow") == "GET", f"{method} advertises GET only")
        for path in ("/", "/start", "/snapshot", "/stream/extra", "/streamx"):
            status, _headers, _raw, payload = call(server.port, path)
            check(status == 404, f"unknown route {path}: {status}")
            check(payload["error"]["code"] == "not_found", "not found code")
        for query in (
            "?unknown=1",
            "?cursor=a&cursor=b",
            "?limit=0",
            "?limit=abc",
            "?max_bytes=0",
            "?limit=-1",
            "?timeout_ms=-5",
            "?cursor=a&limit=1&max_bytes=2&timeout_ms=3&extra=4",
        ):
            status, _headers, _raw, payload = call(server.port, "/stream" + query)
            check(status == 400, f"bad query rejected: {query} -> {status}")
            check(payload["error"]["code"] == "invalid_request", "invalid request code")
        stats = server.stats()
        check(stats["denied"] > 0, "denials counted")
        check(registry.active_count == 0, "no subscription left behind")
    finally:
        stop_server(server)


def check_long_poll_pagination_and_timeout() -> None:
    fixture = Fixture()
    first = fixture.add("one")
    second = fixture.add("two")

    def late_factory(call_index, _after, _limit):
        if call_index < 3:
            return fixture.snapshot(watermark=0, entries=[])
        return fixture.snapshot()

    server, registry, pages, _payloads, monitor = start_server(
        fixture, late_factory, poll_interval_s=0.02, monitor=True
    )
    try:
        payload = ok_read(server.port, "/stream?timeout_ms=3000")
        check(payload["wait"]["status"] == "ready", "late chunk delivered")
        check(payload["wait"]["pages"] >= 3, "long poll paginated until data")
        check([entry["text"] for entry in payload["read"]["entries"]] == ["one", "two"],
              "both chunks delivered after waiting")
        check(monitor.idle_count() >= 2, "waits observed outside the read transaction")
        check(monitor.idle_between_pages(), "no HTTP wait overlaps a snapshot")
        check(len(pages.calls) == payload["wait"]["pages"], "page count matches the wait")
        check(registry.active_count == 0, "long poll released its subscription")
        check(all(call["after"] == 0 for call in pages.calls),
              "empty pages keep the proven zero watermark")
        check(first["global_seq"] == 1 and second["global_seq"] == 2, "fixture sequence")

        def never_factory(_call_index, _after, _limit):
            return fixture.snapshot(watermark=0, entries=[])

        timeouts, _reg2, timeout_pages, _pl2, _mon2 = start_server(
            fixture, never_factory, poll_interval_s=0.02
        )
        try:
            before = time.monotonic()
            payload = ok_read(timeouts.port, "/stream?timeout_ms=150")
            elapsed = time.monotonic() - before
            check(payload["wait"]["status"] == "timeout", "bounded poll times out")
            check(payload["read"]["entries"] == [], "timeout returns no bytes")
            check(payload["read"]["tail_state"] == "open", "timeout keeps an open tail")
            check(payload["read"]["after_global_seq"] == 0, "timeout cursor stays safe")
            check(elapsed < 3.0, "timeout is bounded in wall clock")
            check(len(timeout_pages.calls) >= 2, "timeout polled more than once")
            check(payload["wait"]["pages"] == len(timeout_pages.calls),
                  "timeout page count matches")
        finally:
            stop_server(timeouts)
    finally:
        stop_server(server, monitor)

    terminal_fixture = Fixture()
    terminal_fixture.add("last")

    def terminal_factory(_call_index, after, _limit):
        snapshot = terminal_fixture.snapshot(sealed=True, terminal=5,
                                            run_status="terminal_success")
        if after >= 5:
            snapshot["entries"] = []
        return snapshot

    terminal_server, _reg3, _tp, _tpl, _tm = start_server(terminal_fixture, terminal_factory)
    try:
        first_page = ok_read(terminal_server.port, "/stream")
        check([entry["text"] for entry in first_page["read"]["entries"]] == ["last"],
              "terminal stream serves committed bytes")
        check(first_page["read"]["terminal"] is False, "chunk page is not terminal")
        tail = ok_read(terminal_server.port, f"/stream?cursor={first_page['read']['cursor']}")
        check(tail["read"]["entries"] == [], "terminal page has no entries")
        check(tail["read"]["terminal"] is True, "terminal reported after the marker")
        check(tail["read"]["terminal_global_seq"] == 5, "terminal marker reported")
        check(tail["wait"]["status"] == "terminal", "wait status terminal")
    finally:
        stop_server(terminal_server)

    blocked_fixture = Fixture()
    blocked_fixture.add("prefix")
    blocked_snapshot = blocked_fixture.snapshot(run_status="blocked_unknown")
    blocked_server, _reg4, _bp, _bpl, _bm = start_server(
        blocked_fixture, lambda _i, _after, _limit: blocked_snapshot
    )
    try:
        page = ok_read(blocked_server.port, "/stream")
        check(page["read"]["paused"] is True, "blocked run returns paused")
        check(page["read"]["terminal"] is False, "blocked is never terminal")
        check(page["read"]["stop_reason"] == "blocked_unknown", "blocked stop reason")
        check(page["wait"]["status"] == "ready", "a chunk page is a ready poll")
        blocked_tail = ok_read(
            blocked_server.port, f"/stream?cursor={page['read']['cursor']}"
        )
        check(blocked_tail["read"]["entries"] == [], "blocked tail has no entries")
        check(blocked_tail["wait"]["status"] == "paused", "empty blocked tail is paused")
        check(blocked_tail["read"]["terminal"] is False, "blocked tail is never terminal")
    finally:
        stop_server(blocked_server)

    debt_fixture = Fixture()
    debt_fixture.add("prefix")
    debt_snapshot = debt_fixture.snapshot(debt={"settlement": 2})
    debt_server, _reg5, _dp, _dpl, _dm = start_server(
        debt_fixture, lambda _i, _after, _limit: debt_snapshot
    )
    try:
        page = ok_read(debt_server.port, "/stream")
        check(page["read"]["paused"] is True, "open debt pauses")
        check(page["read"]["stop_reason"] == "debt_pending", "debt stop reason")
        check(page["read"]["debt_summary"]["settlement"] == 2, "debt summary surfaced")
        check(page["read"]["terminal"] is False, "debt is never terminal")
        debt_tail = ok_read(debt_server.port, f"/stream?cursor={page['read']['cursor']}")
        check(debt_tail["wait"]["status"] == "paused", "empty debt tail is paused")
    finally:
        stop_server(debt_server)


def check_zero_drive_and_disconnect_release() -> None:
    fixture = Fixture()
    fixture.add("chunk")

    class Trap:
        """Any drive/claim/start/cancel on the read path would tick a counter."""

        def __init__(self) -> None:
            self.counts = {"claim": 0, "drive": 0, "start": 0, "cancel": 0, "settle": 0}

        def claim(self, *_a, **_k) -> None:
            self.counts["claim"] += 1

        def drive(self, *_a, **_k) -> None:
            self.counts["drive"] += 1

        def start(self, *_a, **_k) -> None:
            self.counts["start"] += 1

        def cancel(self, *_a, **_k) -> None:
            self.counts["cancel"] += 1

        def settle(self, *_a, **_k) -> None:
            self.counts["settle"] += 1

    trap = Trap()

    def never_factory(_call_index, _after, _limit):
        return fixture.snapshot(watermark=0, entries=[])

    pages = ScriptedPages(never_factory)
    payloads = ScriptedPayloads(fixture.blobs, pages)
    reader = StreamReader(pages, payloads)
    reader.trap = trap  # type: ignore[attr-defined]
    registry = StreamSubscriptions()
    server = http_adapter.LocalStreamHTTP(
        reader=reader,
        authenticator=http_adapter.MappingAuthenticator({TOKEN: fixture.principal}),
        subscriptions=registry,
        poll_interval_s=0.02,
        max_pages=64,
    )
    server.start()

    connection = socket.create_connection(("127.0.0.1", server.port), timeout=5.0)
    request = (
        "GET /stream?timeout_ms=8000 HTTP/1.1\r\n"
        "Host: 127.0.0.1\r\n"
        f"Authorization: Bearer {TOKEN}\r\n"
        "Connection: close\r\n\r\n"
    )
    connection.sendall(request.encode("ascii"))
    deadline = time.monotonic() + 3.0
    while (
        not (registry.active_count == 1 and pages.calls)
        and time.monotonic() < deadline
    ):
        time.sleep(0.005)
    check(registry.active_count == 1, "long poll registers exactly one subscription")
    check(bool(pages.calls), "long poll started reading")
    connection.close()
    deadline = time.monotonic() + 3.0
    while registry.active_count and time.monotonic() < deadline:
        time.sleep(0.01)
    check(registry.active_count == 0, "disconnect releases the subscription")
    deadline = time.monotonic() + 2.0
    while server.stats()["active_handlers"] and time.monotonic() < deadline:
        time.sleep(0.01)
    check(server.stats()["active_handlers"] == 0, "disconnected handler exits")
    check(server.stats()["disconnects"] >= 1, "disconnect observed and counted")
    check(all(value == 0 for value in trap.counts.values()),
          "GET never claims, drives, starts, cancels or settles")

    # The run is untouched: an authorized read still works with a fresh cursor.
    fixture_snapshot = fixture.snapshot()
    ready_pages = ScriptedPages(lambda _i, _after, _limit: fixture_snapshot)
    ready_payloads = ScriptedPayloads(fixture.blobs, ready_pages)
    ready_reader = StreamReader(ready_pages, ready_payloads)
    ready_reader.trap = trap  # type: ignore[attr-defined]
    ready_server = http_adapter.LocalStreamHTTP(
        reader=ready_reader,
        authenticator=http_adapter.MappingAuthenticator({TOKEN: fixture.principal}),
        subscriptions=StreamSubscriptions(),
        poll_interval_s=0.02,
    )
    ready_server.start()
    try:
        payload = ok_read(ready_server.port, "/stream")
        check([entry["text"] for entry in payload["read"]["entries"]] == ["chunk"],
              "post-disconnect read returns the committed prefix")
    finally:
        stop_server(ready_server)
    stop_server(server)
    check(all(value == 0 for value in trap.counts.values()),
          "no drive/claim/start/cancel/settle across the whole read path")

    # Two concurrent clients each get their own subscription and release it.
    concurrent_fixture = Fixture()
    concurrent_fixture.add("shared")
    concurrent_snapshot = concurrent_fixture.snapshot()
    cpages = ScriptedPages(lambda _i, _after, _limit: concurrent_snapshot)
    cpayloads = ScriptedPayloads(concurrent_fixture.blobs, cpages)
    cregistry = StreamSubscriptions()
    creader = StreamReader(cpages, cpayloads)
    cserver = http_adapter.LocalStreamHTTP(
        reader=creader,
        authenticator=http_adapter.MappingAuthenticator({TOKEN: concurrent_fixture.principal}),
        subscriptions=cregistry,
        poll_interval_s=0.02,
    )
    cserver.start()
    results: list[int] = []

    def client() -> None:
        try:
            payload = ok_read(cserver.port, "/stream")
            results.append(len(payload["read"]["entries"]))
        except BaseException:
            results.append(-1)

    threads = [threading.Thread(target=client) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    try:
        check(results == [1, 1], f"two concurrent clients read independently: {results}")
        check(cregistry.active_count == 0, "concurrent subscriptions all released")
        check(cserver.stats()["requests"] == 2, "two requests counted")
        check(cserver.stats()["authorized"] == 2, "two authorizations counted")
    finally:
        stop_server(cserver)


def check_handler_bound_backpressure() -> None:
    """One long poll occupies one handler; the bound refuses excess locally."""

    fixture = Fixture()
    fixture.add("held")
    pages = ScriptedPages(lambda _i, _a, _l: fixture.snapshot(watermark=0, entries=[]))
    payloads = ScriptedPayloads(fixture.blobs, pages)
    registry = StreamSubscriptions()
    server = http_adapter.LocalStreamHTTP(
        reader=StreamReader(pages, payloads),
        authenticator=http_adapter.MappingAuthenticator({TOKEN: fixture.principal}),
        subscriptions=registry,
        poll_interval_s=0.02,
        max_pages=64,
    )
    original = http_adapter.MAX_ACTIVE_HANDLERS
    http_adapter.MAX_ACTIVE_HANDLERS = 1
    server.start()
    connection = None
    try:
        connection = socket.create_connection(("127.0.0.1", server.port), timeout=5.0)
        connection.sendall(
            (
                "GET /stream?timeout_ms=5000 HTTP/1.1\r\n"
                "Host: 127.0.0.1\r\n"
                f"Authorization: Bearer {TOKEN}\r\n"
                "Connection: close\r\n\r\n"
            ).encode("ascii")
        )
        deadline = time.monotonic() + 3.0
        while server.stats()["active_handlers"] < 1 and time.monotonic() < deadline:
            time.sleep(0.005)
        check(server.stats()["active_handlers"] == 1, "long poll holds one handler")
        status, _headers, _raw, payload = call(server.port, "/stream?timeout_ms=100")
        check(status == 503, "excess concurrent read is refused locally")
        check(payload["error"]["code"] == "subscription_limit", "backpressure code")
        check(payload["error"]["retryable"] is True, "backpressure is retryable")
        connection.close()
        connection = None
        deadline = time.monotonic() + 3.0
        while server.stats()["active_handlers"] and time.monotonic() < deadline:
            time.sleep(0.01)
        check(server.stats()["active_handlers"] == 0, "handler slot released")
    finally:
        http_adapter.MAX_ACTIVE_HANDLERS = original
        if connection is not None:
            connection.close()
        stop_server(server)


def check_static_read_only_guards() -> None:
    source = Path(http_adapter.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
    for module in ("v29.runtime.worker", "v29.runtime.harness_gateway",
                   "v29.cordis.sql_command_port", "v29.runtime.session"):
        check(not any(name.startswith(module) for name in imports),
              f"read adapter imports no {module}")
    identifiers: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            identifiers.add(node.id)
        elif isinstance(node, ast.Attribute):
            identifiers.add(node.attr)
        elif isinstance(node, ast.arg):
            identifiers.add(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            identifiers.add(node.arg)
    for forbidden in ("RuntimeWorker", "CordisSqlDriver", "SessionAPI",
                      "sql_command_port", "claim", "drive", "settle", "cancel",
                      "advance", "send", "gateway_send"):
        check(forbidden not in identifiers, f"read adapter binds no {forbidden}")
    check("gateway" not in imports, "read adapter imports no gateway")
    check(http_adapter.STREAM_PATH == "/stream", "exactly one route")
    check(http_adapter.QUERY_KEYS == frozenset({"cursor", "limit", "max_bytes", "timeout_ms"}),
          "closed query surface")
    check(http_adapter.LOOPBACK_HOST == "127.0.0.1", "loopback host constant")
    adapter = http_adapter.LocalStreamHTTP
    for name in ("claim", "drive", "cancel", "start_run", "start_agent"):
        check(not hasattr(adapter, name), f"adapter exposes no {name}")
    check(hasattr(adapter, "resolve"), "adapter resolves reads")
    check(hasattr(adapter, "stop"), "adapter owns its shutdown")
    check("do_POST" in source and "_dispatch(\"POST\")" in source.replace("'", '"'),
          "non-GET verbs are routed to the rejecting dispatcher")


def main() -> int:
    check_happy_path_and_shape()
    check_auth_and_authorization()
    check_long_poll_pagination_and_timeout()
    check_zero_drive_and_disconnect_release()
    check_handler_bound_backpressure()
    check_static_read_only_guards()
    print(f"[passed] v29 g8 read http; cases={CASES}; live=false")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g8 read http; cases={CASES}; error={exc}", file=sys.stderr)
        raise
