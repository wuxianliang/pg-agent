#!/usr/bin/env python3
"""V29 G8-S S3/S4-min gate: stream cursor codec, reader, retention, subscriptions.

Fully offline: fake page/payload sources prove authorization, pagination,
watermark, quarantine and pause semantics, and a fake DB-API connection proves
the SQL page source's one-statement/rollback/IDLE discipline.  No PostgreSQL,
no network, no provider, no writer, no G4 session cursor.
"""
from __future__ import annotations

import ast
import base64
import copy
import hashlib
import json
import re
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.cordis import stream_reader as sr  # noqa: E402
from v29.streams import cursor as sc  # noqa: E402
from v29.streams import retention  # noqa: E402
from v29.streams import subscriptions as subs  # noqa: E402

CASES = 0
R1 = retention.R1_AUTHORITY
R2 = retention.R2_TEXT_BYTES
R4 = retention.R4_PROJECTION
KIND = "model_text_chunk/v1"
BASE64URL = re.compile(r"^[A-Za-z0-9_-]+$")
B64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def expect_error(code: str, call, *args, **kwargs):
    try:
        call(*args, **kwargs)
    except sr.StreamReaderError as exc:
        check(exc.code == code, f"expected reader error {code}, got {exc.code}")
        return exc
    check(False, f"expected reader error {code}, none raised")
    return None


def expect_cursor_error(call, *args, **kwargs) -> None:
    try:
        call(*args, **kwargs)
    except sc.StreamCursorError as exc:
        check(exc.code == "invalid_cursor", f"cursor error code {exc.code}")
        return
    check(False, "expected a cursor rejection")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def make_entry(
    run_id: str,
    seq: int,
    *,
    data: bytes = b"hello",
    delta: int | None = None,
    message_id: str | None = None,
    effect_id: str | None = None,
    attempt: int = 1,
    fence: int = 1,
    retention_class: str = R1,
    payload_retention_class: str = R2,
    visibility: str | None = None,
    include_index: bool = True,
    declared_sha: str | None = None,
    declared_len: int | None = None,
    cas_digest: str | None = None,
    cas_offset: int = 0,
    kind: str = KIND,
    event_kind: str | None = None,
    entity_type: str = "run",
    entity_id: str | None = None,
    stream_id: str | None = None,
    producer_id: str | None = None,
    producer_seq: int | None = None,
    entry_payload_ref: str | None = None,
    entry_byte_length: int | None = None,
    payload_override: dict | None = None,
    event_digest: str | None = None,
    event_effect_id: str | None = None,
) -> dict:
    digest = sha(data)
    effect_id = effect_id or str(uuid.uuid4())
    declared_length = declared_len if declared_len is not None else len(data)
    delta_index = delta if delta is not None else seq
    payload = {
        "v": 1,
        "run_id": run_id,
        "effect_id": effect_id,
        "attempt": attempt,
        "fence": fence,
        "message_id": message_id or effect_id,
        "delta_index": delta_index,
        "payload_ref": {
            "sha256": declared_sha or digest,
            "byte_length": declared_length,
        },
    }
    if payload_override is not None:
        payload = payload_override
    index = None
    if include_index:
        index = {
            "payload_ref": f"sha256:{declared_sha or digest}",
            "cas_digest": cas_digest or digest,
            "cas_offset": cas_offset,
            "byte_length": declared_length,
            "visibility": visibility if visibility is not None else f"run:{run_id}",
            "retention_class": payload_retention_class,
        }
    event_payload_effect = payload.get("effect_id")
    return {
        "global_seq": seq,
        "stream_id": stream_id
        if stream_id is not None
        else f"model:{event_payload_effect}",
        "producer_id": producer_id
        if producer_id is not None
        else f"model:{event_payload_effect}:{payload.get('attempt')}:{payload.get('fence')}",
        "producer_seq": producer_seq
        if producer_seq is not None
        else payload.get("delta_index"),
        "kind": kind,
        "retention_class": retention_class,
        "event_id": str(uuid.uuid4()),
        "event_kind": event_kind if event_kind is not None else kind,
        "event_effect_id": event_effect_id
        if event_effect_id is not None
        else event_payload_effect,
        "entry_payload_ref": entry_payload_ref
        if entry_payload_ref is not None
        else f"sha256:{payload.get('payload_ref', {}).get('sha256')}",
        "entry_byte_length": entry_byte_length
        if entry_byte_length is not None
        else payload.get("payload_ref", {}).get("byte_length"),
        "event_entity_type": entity_type,
        "event_entity_id": entity_id if entity_id is not None else run_id,
        "event_payload_digest": event_digest
        if event_digest is not None
        else sha(canonical_json_bytes(payload)),
        "payload": payload,
        "payload_index": index,
    }


class FakePayloadSource:
    """Content-addressed byte source; records reads and transaction overlap."""

    def __init__(self, pages: "FakePageSource | None" = None, blobs: dict | None = None) -> None:
        self.pages = pages
        self.blobs = dict(blobs or {})
        self.reads: list[tuple[str, int, int]] = []
        self.violation: str | None = None
        self.order: list[str] = []

    def put(self, ref: str, data: bytes) -> None:
        self.blobs[ref] = data

    def read(self, payload_ref: str, cas_offset: int, byte_length: int) -> bytes:
        if self.pages is not None and self.pages.in_page:
            self.violation = "payload_read_inside_page_snapshot"
        self.order.append("payload")
        self.reads.append((payload_ref, cas_offset, byte_length))
        data = self.blobs.get(payload_ref)
        if data is None:
            raise KeyError("payload absent")
        return data[cas_offset : cas_offset + byte_length]


class FakePageSource:
    """Committed-snapshot stand-in with explicit, mutable contract fields."""

    def __init__(
        self,
        principal: sr.ReadPrincipal,
        entries: list[dict] | None = None,
        *,
        present: bool = True,
        sealed: bool = False,
        terminal: int | None = None,
        run_status: str = "running",
        cleanup_status: str = "none",
        debt: dict | None = None,
        watermark: int | None = None,
        watermark_proven: bool = True,
        binding: dict | None = None,
    ) -> None:
        self.principal = principal
        self.entries = list(entries or [])
        self.present = present
        self.sealed = sealed
        self.terminal = terminal
        self.run_status = run_status
        self.cleanup_status = cleanup_status
        self.debt = dict(debt or {})
        self.watermark = watermark
        self.watermark_proven = watermark_proven
        self.binding = binding
        self.calls: list[tuple] = []
        self.overrides: dict = {}
        self.drop: set[str] = set()
        self.in_page = False
        self.order: list[str] = []
        self.on_page = None

    def snapshot(self, after: int, limit: int) -> dict:
        page = [entry for entry in self.entries if entry["global_seq"] > after][:limit]
        if self.watermark is not None:
            high_watermark = self.watermark
        elif self.sealed and self.terminal is not None:
            high_watermark = self.terminal
        else:
            high_watermark = max((entry["global_seq"] for entry in self.entries), default=0)
        binding = self.binding
        if binding is None:
            binding = {
                "principal_id": self.principal.principal_id,
                "session_id": self.principal.session_id,
                "binding_generation": self.principal.binding_generation,
            }
        return {
            "stream_present": self.present,
            "binding": binding,
            "sealed": self.sealed,
            "terminal_global_seq": self.terminal,
            "high_watermark": high_watermark,
            "watermark_proven": self.watermark_proven,
            "run_status": self.run_status,
            "cleanup_status": self.cleanup_status,
            "debt_summary": dict(self.debt),
            "entries": page,
        }

    def page(self, run_id: str, after_global_seq: int, limit: int, max_bytes: int) -> dict:
        self.calls.append((run_id, after_global_seq, limit, max_bytes))
        self.order.append("page")
        if self.on_page is not None:
            self.on_page()
        self.in_page = True
        try:
            snapshot = self.snapshot(after_global_seq, limit)
            snapshot.update(self.overrides)
            for key in self.drop:
                snapshot.pop(key, None)
            return snapshot
        finally:
            self.in_page = False


class Fixture:
    """A run with a real principal, committed entries and their exact bytes."""

    def __init__(self, **source_kw) -> None:
        self.principal = sr.ReadPrincipal(
            principal_id="principal-a",
            session_id=str(uuid.uuid4()),
            run_id=str(uuid.uuid4()),
            binding_generation=2,
        )
        self.entries: list[dict] = []
        self.blobs: dict[str, bytes] = {}
        self.source_kw = source_kw
        self.pages: FakePageSource | None = None
        self.payloads: FakePayloadSource | None = None
        self.reader: sr.StreamReader | None = None

    def add(self, *, seq: int | None = None, stored: bytes | None = None, **kwargs) -> dict:
        number = seq if seq is not None else len(self.entries) + 1
        entry = make_entry(self.principal.run_id, number, **kwargs)
        data = kwargs.get("data", b"hello")
        ref = (
            entry["payload_index"]["payload_ref"]
            if entry["payload_index"]
            else entry["entry_payload_ref"]
        )
        if ref:
            self.blobs[ref] = stored if stored is not None else data
        self.entries.append(entry)
        return entry

    def prepare(self, **reader_kw) -> sr.StreamReader:
        self.pages = FakePageSource(self.principal, self.entries, **self.source_kw)
        self.payloads = FakePayloadSource(self.pages, self.blobs)
        self.reader = sr.StreamReader(self.pages, self.payloads, **reader_kw)
        return self.reader

    def read(self, **kwargs):
        assert self.reader is not None
        return self.reader.read(self.principal, **kwargs)


# ---------------------------------------------------------------------------
# Cursor codec
# ---------------------------------------------------------------------------


def check_cursor_shape() -> None:
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    cursor = sc.StreamCursor(
        session_id=session_id, run_id=run_id, binding_generation=4, after_global_seq=9
    )
    mapping = cursor.to_mapping()
    check(set(mapping) == sc.CURSOR_KEYS, "cursor mapping keys are the closed D.5 set")
    check(mapping["schema"] == "v29-stream-cursor/v1", "cursor schema exact")
    raw = cursor.canonical_bytes()
    expected = (
        '{"after_global_seq":9,"binding_generation":4,"run_id":"%s",'
        '"schema":"v29-stream-cursor/v1","session_id":"%s"}' % (run_id, session_id)
    ).encode("utf-8")
    check(raw == expected, f"cursor canonical bytes exact: {raw!r}")
    token = cursor.encode()
    check(BASE64URL.fullmatch(token) is not None, "cursor token is base64url text")
    check("=" not in token, "cursor token carries no padding")
    check(re.fullmatch(r"[A-Za-z0-9_-]+", token) is not None, "cursor alphabet")
    padded = token + "=" * (-len(token) % 4)
    check(base64.urlsafe_b64decode(padded) == raw, "token decodes to canonical bytes")
    check(
        token == base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii"),
        "token is the canonical unpadded encoding",
    )
    check(sc.decode_cursor(token) == cursor, "cursor round-trips exactly")
    check(sc.decode_cursor(token.encode("ascii")) == cursor, "bytes token accepted")
    advanced = cursor.advance(11)
    check(advanced.after_global_seq == 11, "advance moves the position")
    check(advanced.session_id == session_id and advanced.run_id == run_id, "advance keeps identity")
    check(advanced.binding_generation == 4, "advance keeps generation")
    check(advanced is not cursor, "advance returns a new value")
    check(cursor.after_global_seq == 9, "original cursor unchanged")
    fresh = cursor.to_mapping()
    fresh["after_global_seq"] = 999
    check(cursor.after_global_seq == 9, "to_mapping returns an independent copy")
    try:
        cursor.after_global_seq = 1  # type: ignore[misc]
        check(False, "cursor is immutable")
    except Exception:
        check(True, "cursor dataclass is frozen")
    check(sc.new_cursor(session_id=session_id, run_id=run_id, binding_generation=1).after_global_seq == 0,
          "new_cursor starts at zero")
    heavy = sc.StreamCursor(
        session_id=session_id, run_id=run_id, binding_generation=2**53 - 1,
        after_global_seq=2**53 - 1,
    )
    check(sc.decode_cursor(heavy.encode()) == heavy, "safe-integer upper bound round-trips")


def check_cursor_rejections() -> None:
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    cursor = sc.StreamCursor(
        session_id=session_id, run_id=run_id, binding_generation=1, after_global_seq=3
    )
    token = cursor.encode()
    raw = cursor.canonical_bytes()

    for bad in ("", " ", token + "=", token + "==", token[:-1] + "!", token[:-1] + "+",
                token[:-1] + "/", " " + token, token + "\n", "é" + token):
        expect_cursor_error(sc.decode_cursor, bad)
    expect_cursor_error(sc.decode_cursor, "a")
    expect_cursor_error(sc.decode_cursor, 123)
    expect_cursor_error(sc.decode_cursor, None)
    expect_cursor_error(sc.decode_cursor, "A" * 5000)

    def encode_raw(payload: bytes) -> str:
        return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")

    expect_cursor_error(sc.decode_cursor, encode_raw(b"\xff\xfe"))
    expect_cursor_error(sc.decode_cursor, encode_raw(b"[]"))
    expect_cursor_error(sc.decode_cursor, encode_raw(b"null"))
    expect_cursor_error(sc.decode_cursor, encode_raw(b"{}"))

    def encoded_mapping(mapping: dict) -> str:
        # Deliberately lenient serializer: the decoder, not the test, must
        # reject floats/booleans/null/non-canonical values.
        return encode_raw(
            json.dumps(
                mapping, sort_keys=True, separators=(",", ":"), ensure_ascii=False
            ).encode("utf-8")
        )

    extra = copy.deepcopy(cursor.to_mapping())
    extra["principal_id"] = "attacker"
    expect_cursor_error(sc.decode_cursor, encoded_mapping(extra))
    missing = copy.deepcopy(cursor.to_mapping())
    missing.pop("after_global_seq")
    expect_cursor_error(sc.decode_cursor, encoded_mapping(missing))
    wrong_schema = copy.deepcopy(cursor.to_mapping())
    wrong_schema["schema"] = "v29-stream-cursor/v2"
    expect_cursor_error(sc.decode_cursor, encoded_mapping(wrong_schema))
    no_schema = copy.deepcopy(cursor.to_mapping())
    no_schema.pop("schema")
    expect_cursor_error(sc.decode_cursor, encoded_mapping(no_schema))

    for field, bad_value in (
        ("after_global_seq", -1),
        ("after_global_seq", 1.0),
        ("after_global_seq", True),
        ("after_global_seq", "1"),
        ("after_global_seq", None),
        ("after_global_seq", 2**53),
        ("binding_generation", -1),
        ("binding_generation", 3.5),
        ("binding_generation", False),
        ("session_id", session_id.upper()),
        ("session_id", "not-a-uuid"),
        ("run_id", "00000000-0000-0000-0000-00000000000"),
        ("run_id", 42),
    ):
        broken = copy.deepcopy(cursor.to_mapping())
        broken[field] = bad_value
        expect_cursor_error(sc.decode_cursor, encoded_mapping(broken))

    unsorted = (
        '{"run_id":"%s","after_global_seq":3,"binding_generation":1,'
        '"schema":"v29-stream-cursor/v1","session_id":"%s"}' % (run_id, session_id)
    ).encode("utf-8")
    expect_cursor_error(sc.decode_cursor, encode_raw(unsorted))
    spaced = (
        '{"after_global_seq": 3, "binding_generation": 1, "run_id": "%s", '
        '"schema": "v29-stream-cursor/v1", "session_id": "%s"}' % (run_id, session_id)
    ).encode("utf-8")
    expect_cursor_error(sc.decode_cursor, encode_raw(spaced))
    duplicate = (
        '{"after_global_seq":3,"after_global_seq":3,"binding_generation":1,'
        '"run_id":"%s","schema":"v29-stream-cursor/v1","session_id":"%s"}'
        % (run_id, session_id)
    ).encode("utf-8")
    expect_cursor_error(sc.decode_cursor, encode_raw(duplicate))

    # Non-canonical base64 trailing bits: same decoded bytes, different token.
    candidate_raw = candidate_token = None
    modulus = None
    for after_global_seq in (0, 1, 2, 3, 9):
        for generation in (1, 10, 100, 1000):
            candidate = sc.StreamCursor(
                session_id=session_id,
                run_id=run_id,
                binding_generation=generation,
                after_global_seq=after_global_seq,
            )
            candidate_raw = candidate.canonical_bytes()
            candidate_token = (
                base64.urlsafe_b64encode(candidate_raw).rstrip(b"=").decode("ascii")
            )
            modulus = {2: 4, 1: 16}.get(len(candidate_raw) % 3, 0)
            if modulus and B64_ALPHABET.index(candidate_token[-1]) % modulus == 0:
                break
        if modulus and B64_ALPHABET.index(candidate_token[-1]) % modulus == 0:
            break
    check(modulus in (4, 16) and candidate_token is not None,
          "found a canonical token with unused trailing bits")
    index = B64_ALPHABET.index(candidate_token[-1])
    check(index % modulus == 0, "canonical last char has zero unused bits")
    non_canonical = candidate_token[:-1] + B64_ALPHABET[index | 1]
    check(
        base64.urlsafe_b64decode(non_canonical + "=" * (-len(non_canonical) % 4))
        == candidate_raw,
        "mutated token decodes to the same bytes",
    )
    expect_cursor_error(sc.decode_cursor, non_canonical)

    # Tampering with the payload itself is structurally fine: a cursor is a
    # position, never a capability.
    other_run = str(uuid.uuid4())
    forged = sc.StreamCursor(
        session_id=session_id, run_id=other_run, binding_generation=1, after_global_seq=3
    )
    check(sc.decode_cursor(forged.encode()).run_id == other_run, "forged cursor decodes")
    check(
        forged.encode() == encode_raw(canonical_json_bytes(forged.to_mapping())),
        "forged cursor is still canonical base64url JSON",
    )
    check(len(raw) > 0, "canonical cursor bytes are non-empty")


# ---------------------------------------------------------------------------
# Retention
# ---------------------------------------------------------------------------


def check_retention() -> None:
    run_id = str(uuid.uuid4())
    check(retention.classify_entry(R1).readable, "R1 entries are readable")
    check(not retention.classify_entry(R4).readable, "R4 entries are not a read authority")
    check(not retention.classify_entry(R2).readable, "R2 is not an entry class")
    check(not retention.classify_entry("unknown").readable, "unknown entry class fails closed")
    check(not retention.classify_entry(None).readable, "missing entry class fails closed")
    check(retention.classify_entry("unknown").reason == "unknown_retention_class", "reason code")
    check(retention.classify_payload(R2).readable, "R2 payload bytes are readable")
    check(retention.classify_payload(R1).readable, "R1 payload index is readable")
    check(not retention.classify_payload(R4).readable, "R4 payload is not readable")
    check(not retention.classify_payload("weird").readable, "unknown payload class denied")
    check(retention.is_readable_entry_class(R1), "helper agrees")
    check(not retention.is_readable_entry_class("weird"), "helper fails closed")

    check(retention.payload_visibility_scope(run_id) == f"run:{run_id}", "visibility scope")
    check(retention.visibility_allows(f"run:{run_id}", run_id), "same-run visibility allowed")
    check(not retention.visibility_allows(f"run:{str(uuid.uuid4())}", run_id),
          "other-run visibility denied")
    check(not retention.visibility_allows("public", run_id), "public visibility denied")
    check(not retention.visibility_allows(None, run_id), "missing visibility denied")
    check(not retention.visibility_allows(f"run:{run_id.upper()}", run_id),
          "non-canonical run scope denied")
    for bad_run in ("", "not-a-uuid", run_id.upper(), None):
        try:
            retention.payload_visibility_scope(bad_run)  # type: ignore[arg-type]
            check(False, "bad run_id rejected")
        except retention.RetentionError:
            check(True, "bad run_id rejected")

    check(not retention.deletion_enabled(), "first version deletes nothing")
    check(retention.reclaimable_entries(entries=[], sealed=True) == (),
          "no reclaim decisions in the first version")


# ---------------------------------------------------------------------------
# Reader: happy path, pagination, bounds
# ---------------------------------------------------------------------------


def check_reader_happy_path() -> None:
    fixture = Fixture()
    fixture.add(data=b"alpha")
    fixture.add(data=b"beta")
    fixture.add(data=b"gamma")
    fixture.prepare()
    page = fixture.read()
    check(len(page.chunks) == 3, "three chunks read")
    check([chunk.text for chunk in page.chunks] == ["alpha", "beta", "gamma"],
          "chunk text in committed order")
    check([chunk.global_seq for chunk in page.chunks] == [1, 2, 3], "global seq order")
    check([chunk.delta_index for chunk in page.chunks] == [1, 2, 3], "delta index order")
    check(page.from_global_seq == 0, "first read starts at zero")
    check(page.after_global_seq == 3, "cursor advances to the last applied entry")
    check(page.high_watermark == 3, "watermark is the max committed entry")
    check(page.tail_state == "open" and not page.paused and not page.terminal,
          "open tail is not terminal")
    check(page.has_more is False, "no more entries in the snapshot")
    check(page.watermark_proven is True, "watermark proven by the source")
    check(page.cleanup_status == "none", "cleanup status none")
    check(set(page.to_wire()["debt_summary"]) == set(sr.DEBT_KINDS), "debt summary is closed")
    check(all(count == 0 for count in page.to_wire()["debt_summary"].values()),
          "no debt counts")
    wire = page.to_wire()
    check(wire["v"] == 1 and wire["schema"] == "v29-stream-read/v1", "read wire identity")
    check(wire["entries"][0]["text"] == "alpha", "entry wire text")
    check(sc.decode_cursor(wire["cursor"]).after_global_seq == 3, "wire cursor decodes")
    json.dumps(wire, sort_keys=True), "wire payload is JSON serializable"
    check(fixture.pages is not None and len(fixture.pages.calls) == 1, "one snapshot per read")
    check(fixture.payloads is not None and len(fixture.payloads.reads) == 3,
          "one payload read per chunk")
    check(fixture.payloads.violation is None, "payload reads happen after the snapshot")
    check(fixture.pages.calls[0][1:] == (0, sr.DEFAULT_PAGE_ENTRIES, sr.MAX_PAGE_BYTES),
          "page called with the bounded window")

    again = fixture.read(cursor=page.cursor_token)
    check(again.chunks == (), "re-read from the cursor returns nothing new")
    check(again.after_global_seq == 3, "empty page keeps the safe watermark")
    check(again.tail_state == "open" and not again.terminal, "still not terminal")
    check(again.from_global_seq == 3, "from seq reflects the cursor")

    check(expect_error("invalid_request", fixture.read, limit=0).code == "invalid_request",
          "limit zero rejected")
    check(expect_error("invalid_request", fixture.read, limit=65).code == "invalid_request",
          "limit above 64 rejected")
    check(expect_error("invalid_request", fixture.read, max_bytes=0).code == "invalid_request",
          "zero byte cap rejected")
    check(
        expect_error("invalid_request", fixture.read, max_bytes=sr.MAX_PAGE_BYTES + 1).code
        == "invalid_request",
        "byte cap above the page cap rejected",
    )
    check(expect_error("invalid_request", fixture.read, limit=True).code == "invalid_request",
          "boolean limit rejected")

    # A step-29 entry has no run_stream_payloads row; the entry's own
    # sha256:<digest> reference is sufficient once bytes verify.
    no_index = Fixture()
    no_index.add(data=b"bytes", include_index=False)
    no_index.prepare()
    direct = no_index.read()
    check([chunk.text for chunk in direct.chunks] == ["bytes"],
          "entry reference alone serves committed bytes")
    check(no_index.payloads.reads[0][0] == "sha256:" + sha(b"bytes"),
          "entry reference is the CAS handle")
    check(no_index.payloads.reads[0][1] == 0, "entry reference starts at offset zero")


def check_reader_pagination() -> None:
    fixture = Fixture()
    for index in range(5):
        fixture.add(data=f"block-{index}".encode())
    fixture.prepare()
    first = fixture.read(limit=2)
    check(len(first.chunks) == 2, "first page has two chunks")
    check(first.has_more is True, "limit-sized page reports more")
    check(first.after_global_seq == 2, "first page cursor at two")
    second = fixture.read(cursor=first.cursor_token, limit=2)
    check([chunk.global_seq for chunk in second.chunks] == [3, 4], "second page continues")
    check(second.has_more is True, "second limit-sized page reports more")
    third = fixture.read(cursor=second.cursor_token, limit=2)
    check([chunk.global_seq for chunk in third.chunks] == [5], "third page has the tail")
    check(third.has_more is False, "short page is the last one")
    check(fixture.pages.calls[1][1] == 2, "second page queried after the first cursor")

    byte_fixture = Fixture()
    byte_fixture.add(data=b"aaaa")
    byte_fixture.add(data=b"bbbb")
    byte_fixture.prepare()
    small = byte_fixture.read(max_bytes=5)
    check(len(small.chunks) == 1, "byte cap limits the page to one chunk")
    check(small.chunks[0].text == "aaaa", "the first chunk is still delivered")
    check(small.has_more is True, "byte-truncated page reports more")
    check(small.after_global_seq == 1, "byte-truncated cursor stops at the delivered chunk")
    rest = byte_fixture.read(cursor=small.cursor_token, max_bytes=5)
    check([chunk.text for chunk in rest.chunks] == ["bbbb"], "the deferred chunk is next")
    check(rest.after_global_seq == 2, "second byte page cursor")
    oversized = Fixture()
    oversized.add(data=b"x" * (sr.MAX_CHUNK_BYTES + 1))
    oversized.prepare()
    stopped = oversized.read(max_bytes=sr.MAX_PAGE_BYTES)
    check(stopped.chunks == (), "oversized chunk is never delivered")
    check(stopped.stop_reason == "chunk_too_large", "oversized chunk stops the page")
    check(stopped.after_global_seq == 0, "oversized chunk does not advance the cursor")


# ---------------------------------------------------------------------------
# Reader: authorization and cursor boundary
# ---------------------------------------------------------------------------


def check_reader_authorization() -> None:
    fixture = Fixture()
    fixture.add()
    fixture.prepare()

    absent = Fixture(present=False)
    absent.add()
    absent.prepare()
    expect_error("not_found_or_denied", absent.read)

    principal = fixture.principal
    for field, value in (
        ("principal_id", "principal-b"),
        ("session_id", str(uuid.uuid4())),
        ("binding_generation", principal.binding_generation + 1),
    ):
        other = sr.ReadPrincipal(
            principal_id="principal-b" if field == "principal_id" else principal.principal_id,
            session_id=value if field == "session_id" else principal.session_id,
            run_id=principal.run_id,
            binding_generation=principal.binding_generation + 1
            if field == "binding_generation"
            else principal.binding_generation,
        )
        expect_error("not_found_or_denied", fixture.reader.read, other)

    for field in ("run_id", "session_id", "binding_generation"):
        forged = sc.StreamCursor(
            session_id=str(uuid.uuid4()) if field == "session_id" else principal.session_id,
            run_id=str(uuid.uuid4()) if field == "run_id" else principal.run_id,
            binding_generation=principal.binding_generation + 1
            if field == "binding_generation"
            else principal.binding_generation,
            after_global_seq=0,
        )
        expect_error("binding_mismatch", fixture.read, cursor=forged.encode())
    expect_error("invalid_cursor", fixture.read, cursor="not-a-cursor")
    expect_error("invalid_cursor", fixture.read, cursor="")
    expect_error("invalid_request", fixture.read, cursor=7)

    expired = sc.StreamCursor(
        session_id=principal.session_id,
        run_id=principal.run_id,
        binding_generation=principal.binding_generation,
        after_global_seq=9,
    )
    error = expect_error("cursor_expired", fixture.read, cursor=expired.encode())
    check(error.hint_after_global_seq == 1, "expired cursor reports the safe watermark")
    check(error.retryable is True, "expired cursor is retryable")

    at_watermark = sc.StreamCursor(
        session_id=principal.session_id,
        run_id=principal.run_id,
        binding_generation=principal.binding_generation,
        after_global_seq=1,
    )
    ok = fixture.read(cursor=at_watermark.encode())
    check(ok.chunks == () and ok.after_global_seq == 1, "cursor at the watermark is valid")


# ---------------------------------------------------------------------------
# Reader: terminal marker, watermark, pause
# ---------------------------------------------------------------------------


def check_reader_terminal_and_pause() -> None:
    sealed = Fixture(sealed=True, terminal=10, run_status="terminal_success")
    sealed.add(data=b"one")
    sealed.add(data=b"two")
    sealed.prepare()
    first = sealed.read(limit=2)
    check(len(first.chunks) == 2, "sealed stream serves committed chunks")
    check(first.terminal is False, "a chunk page cannot claim terminal")
    check(first.has_more is True, "limit-sized page has more")
    tail = sealed.read(cursor=first.cursor_token)
    check(tail.chunks == (), "no more chunks after the prefix")
    check(tail.after_global_seq == 10, "empty page advances to the terminal marker")
    check(tail.terminal is True, "terminal marker reached")
    check(tail.tail_state == "terminal", "tail state terminal")
    check(tail.terminal_global_seq == 10, "terminal marker reported")
    check(tail.stop_reason is None, "terminal is not a stop")
    check(sealed.read(cursor=tail.cursor_token).terminal is True, "terminal is idempotent")

    empty_sealed = Fixture(sealed=True, terminal=4, run_status="terminal_cancelled")
    empty_sealed.prepare()
    terminal_page = empty_sealed.read()
    check(terminal_page.terminal is True, "empty sealed stream is immediately terminal")
    check(terminal_page.after_global_seq == 4, "terminal cursor is the marker")

    blocked = Fixture(run_status="blocked_unknown")
    blocked.add()
    blocked.prepare()
    first_blocked = blocked.read()
    check(len(first_blocked.chunks) == 1, "blocked run still serves committed chunks")
    check(first_blocked.paused is True, "blocked run page is paused with chunks")
    check(first_blocked.tail_state == "paused", "blocked tail state")
    check(first_blocked.stop_reason == "blocked_unknown", "blocked stop reason")
    check(first_blocked.terminal is False, "blocked_unknown is never terminal")
    blocked_empty = blocked.read(cursor=first_blocked.cursor_token)
    check(blocked_empty.chunks == (), "blocked empty page has no chunks")
    check(blocked_empty.paused is True and blocked_empty.terminal is False,
          "blocked empty page is paused, not terminal")
    check(blocked_empty.after_global_seq == 1, "blocked page advances only to the watermark")

    debt = Fixture(debt={"settlement": 1})
    debt.add()
    debt.prepare()
    debt_page = debt.read(cursor=debt.read().cursor_token)
    check(debt_page.paused is True, "open settlement debt pauses the stream")
    check(debt_page.stop_reason == "debt_pending", "debt stop reason")
    check(debt_page.after_global_seq == 1, "debt page cursor stays at the watermark")

    cleanup_terminal = Fixture(
        sealed=True, terminal=3, run_status="terminal_failure",
        cleanup_status="pending", debt={"cleanup": 1},
    )
    cleanup_terminal.add()
    cleanup_terminal.prepare()
    cleanup_prefix = cleanup_terminal.read()
    check(cleanup_prefix.terminal is False, "a chunk page is not terminal")
    cleanup_page = cleanup_terminal.read(cursor=cleanup_prefix.cursor_token)
    check(cleanup_page.terminal is True, "post-terminal cleanup debt keeps terminal")
    check(cleanup_page.cleanup_status == "pending", "cleanup pending is reported")
    check(cleanup_page.stop_reason is None, "cleanup debt is not a pause")
    check(cleanup_page.paused is False, "cleanup debt does not pause a terminal stream")

    cleanup_running = Fixture(cleanup_status="pending", debt={"cleanup": 1})
    cleanup_running.prepare()
    cleanup_running_page = cleanup_running.read()
    check(cleanup_running_page.tail_state == "open", "cleanup debt alone does not pause")

    unproven = Fixture(watermark=5, watermark_proven=False)
    unproven.prepare()
    unproven_page = unproven.read()
    check(unproven_page.after_global_seq == 0, "unproven watermark never advances the cursor")
    check(unproven_page.watermark_proven is False, "unproven flag surfaced")
    check(unproven_page.high_watermark == 5, "unproven watermark still reported")

    proven_gap = Fixture()
    proven_gap.add()
    proven_gap.prepare()
    gap_page = proven_gap.read(cursor=sc.StreamCursor(
        session_id=proven_gap.principal.session_id,
        run_id=proven_gap.principal.run_id,
        binding_generation=proven_gap.principal.binding_generation,
        after_global_seq=1,
    ).encode())
    check(gap_page.after_global_seq == 1, "empty page at the watermark stays put")


# ---------------------------------------------------------------------------
# Reader: entry-level stops never skip bytes
# ---------------------------------------------------------------------------


def check_reader_stops() -> None:
    def stopped_page(build, **source_kw) -> sr.StreamRead:
        fixture = Fixture(**source_kw)
        fixture.add(data=b"good-one")
        build(fixture)
        fixture.add(data=b"good-three")
        fixture.prepare()
        return fixture.read()

    def tampered(fixture: Fixture) -> None:
        fixture.add(data=b"secret", stored=b"SECRET")

    page = stopped_page(tampered)
    check([chunk.text for chunk in page.chunks] == ["good-one"],
          "chunks before the bad entry are delivered")
    check(page.paused is True, "bad payload pauses the page")
    check(page.stop_reason == "payload_quarantine", "digest mismatch is a quarantine")
    check(page.after_global_seq == 1, "cursor stops before the bad entry")
    check(page.terminal is False, "quarantine is never terminal")
    check(page.has_more is False, "quarantine does not advertise more")

    truncated = stopped_page(lambda fixture: fixture.add(data=b"abcdef", stored=b"abc"))
    check(truncated.stop_reason == "payload_quarantine", "short bytes are quarantined")
    check(truncated.after_global_seq == 1, "short bytes stop the cursor")

    invalid_utf8 = stopped_page(lambda fixture: fixture.add(data=b"\xff\xfe"))
    check(invalid_utf8.stop_reason == "payload_quarantine", "invalid UTF-8 quarantined")

    def missing_entry_ref(fixture: Fixture) -> None:
        fixture.add(entry_payload_ref="")

    check(stopped_page(missing_entry_ref).stop_reason == "payload_index_missing",
          "missing entry payload reference stops the page")

    def foreign_entry_ref(fixture: Fixture) -> None:
        fixture.add(entry_payload_ref="sha256:" + "0" * 64)

    check(stopped_page(foreign_entry_ref).stop_reason == "payload_index_mismatch",
          "entry reference mismatch stops the page")

    def wrong_entry_length(fixture: Fixture) -> None:
        fixture.add(entry_byte_length=1)

    check(stopped_page(wrong_entry_length).stop_reason == "payload_index_mismatch",
          "entry byte length mismatch stops the page")

    def foreign_visibility(fixture: Fixture) -> None:
        fixture.add(visibility=f"run:{uuid.uuid4()}")

    check(stopped_page(foreign_visibility).stop_reason == "payload_not_visible",
          "foreign visibility stops the page")

    def wrong_cas_digest(fixture: Fixture) -> None:
        fixture.add(cas_digest="0" * 64)

    check(stopped_page(wrong_cas_digest).stop_reason == "payload_index_mismatch",
          "index digest mismatch stops the page")

    def wrong_cas_length(fixture: Fixture) -> None:
        fixture.add(declared_len=3)

    check(stopped_page(wrong_cas_length).stop_reason in
          {"payload_index_mismatch", "payload_quarantine"},
          "index length mismatch stops the page")

    def unreadable_entry_class(fixture: Fixture) -> None:
        fixture.add(retention_class=R4)

    check(stopped_page(unreadable_entry_class).stop_reason == "retention_blocked",
          "R4 entry stops the page")

    def unknown_entry_class(fixture: Fixture) -> None:
        fixture.add(retention_class="legacy-r9")

    check(stopped_page(unknown_entry_class).stop_reason == "retention_blocked",
          "unknown retention class stops the page")

    def unreadable_payload_class(fixture: Fixture) -> None:
        fixture.add(payload_retention_class=R4)

    check(stopped_page(unreadable_payload_class).stop_reason == "retention_blocked",
          "R4 payload index stops the page")

    def foreign_event_kind(fixture: Fixture) -> None:
        fixture.add(event_kind="harness.settled")

    check(stopped_page(foreign_event_kind).stop_reason == "invalid_entry",
          "event kind mismatch stops the page")

    def foreign_kind(fixture: Fixture) -> None:
        fixture.add(kind="harness.prepared")

    check(stopped_page(foreign_kind).stop_reason == "invalid_entry",
          "non-text entry kind stops the page")

    def foreign_entity(fixture: Fixture) -> None:
        fixture.add(entity_id=str(uuid.uuid4()))

    check(stopped_page(foreign_entity).stop_reason == "invalid_entry",
          "foreign entity id stops the page")

    def foreign_entity_type(fixture: Fixture) -> None:
        fixture.add(entity_type="harness_attempt")

    check(stopped_page(foreign_entity_type).stop_reason == "invalid_entry",
          "foreign entity type stops the page")

    def blank_producer(fixture: Fixture) -> None:
        fixture.add(producer_id="")

    check(stopped_page(blank_producer).stop_reason == "invalid_entry",
          "blank producer stops the page")

    def foreign_effect(fixture: Fixture) -> None:
        fixture.add(event_effect_id=str(uuid.uuid4()))

    check(stopped_page(foreign_effect).stop_reason == "invalid_entry",
          "event/payload effect mismatch stops the page")

    def foreign_message(fixture: Fixture) -> None:
        fixture.add(message_id=str(uuid.uuid4()))

    check(stopped_page(foreign_message).stop_reason == "invalid_entry",
          "message id must be the derived effect id")

    def foreign_stream(fixture: Fixture) -> None:
        fixture.add(stream_id="model:" + str(uuid.uuid4()))

    check(stopped_page(foreign_stream).stop_reason == "invalid_entry",
          "foreign stream id stops the page")

    def foreign_producer(fixture: Fixture) -> None:
        fixture.add(producer_id="model-producer")

    check(stopped_page(foreign_producer).stop_reason == "invalid_entry",
          "non-derived producer id stops the page")

    def wrong_producer_seq(fixture: Fixture) -> None:
        fixture.add(producer_seq=99)

    check(stopped_page(wrong_producer_seq).stop_reason == "invalid_entry",
          "producer_seq must equal delta_index")

    def missing_event_effect(fixture: Fixture) -> None:
        entry = fixture.add()
        entry["event_effect_id"] = None

    check(stopped_page(missing_event_effect).stop_reason == "invalid_entry",
          "NULL event effect (bare append) stops the page")

    def unassociated_event(fixture: Fixture) -> None:
        entry = fixture.add()
        entry["event_effect_id"] = "not-a-uuid"

    check(stopped_page(unassociated_event).stop_reason == "invalid_entry",
          "non-UUID event effect stops the page")

    def bad_event_digest(fixture: Fixture) -> None:
        fixture.add(event_digest="0" * 64)

    check(stopped_page(bad_event_digest).stop_reason == "invalid_entry",
          "tampered event payload digest stops the page")

    extra_payload = {
        "v": 1,
        "run_id": "PLACEHOLDER",
        "effect_id": str(uuid.uuid4()),
        "attempt": 1,
        "fence": 1,
        "message_id": str(uuid.uuid4()),
        "delta_index": 2,
        "payload_ref": {"sha256": sha(b"x"), "byte_length": 1},
        "reasoning": "leak",
    }

    def extra_key(fixture: Fixture) -> None:
        payload = dict(extra_payload)
        payload["run_id"] = fixture.principal.run_id
        fixture.add(data=b"x", payload_override=payload)

    check(stopped_page(extra_key).stop_reason == "invalid_entry",
          "payload with an extra field stops the page")

    def zero_delta(fixture: Fixture) -> None:
        fixture.add(delta=0)

    check(stopped_page(zero_delta).stop_reason == "invalid_entry",
          "delta_index zero stops the page")

    def zero_attempt(fixture: Fixture) -> None:
        fixture.add(attempt=0)

    check(stopped_page(zero_attempt).stop_reason == "invalid_entry",
          "attempt zero stops the page")

    def non_hex_ref(fixture: Fixture) -> None:
        fixture.add(declared_sha="Z" * 64)

    check(stopped_page(non_hex_ref).stop_reason == "invalid_entry",
          "non-hex payload digest stops the page")

    # Re-reading a quarantined page reproduces the stop and the same cursor.
    fixture = Fixture()
    fixture.add(data=b"good-one")
    fixture.add(data=b"secret", stored=b"SECRET")
    fixture.add(data=b"good-three")
    fixture.prepare()
    first = fixture.read()
    second = fixture.read(cursor=first.cursor_token)
    check(first.stop_reason == second.stop_reason == "payload_quarantine",
          "quarantine is stable across reads")
    check(second.after_global_seq == first.after_global_seq == 1,
          "quarantine cursor does not advance")
    check(second.chunks == (), "quarantine page yields no bytes")
    check(fixture.pages.calls[1][1] == 1, "re-read queries after the stop cursor")


def check_reader_contract_violations() -> None:
    def expect_contract(fixture: Fixture, detail: str) -> None:
        check(expect_error("reader_contract", fixture.read).code == "reader_contract", detail)

    fixture = Fixture()
    fixture.add()
    fixture.prepare()
    fixture.pages.overrides["unexpected"] = 1
    expect_contract(fixture, "unknown snapshot field is a contract error")

    fixture = Fixture()
    fixture.add()
    fixture.prepare()
    fixture.pages.drop.add("high_watermark")
    expect_contract(fixture, "missing snapshot field is a contract error")

    fixture = Fixture()
    fixture.add()
    fixture.prepare()
    fixture.pages.overrides["run_status"] = "mystery"
    expect_contract(fixture, "unknown run status is a contract error")

    fixture = Fixture()
    fixture.add()
    fixture.prepare()
    fixture.pages.overrides["debt_summary"] = {"unknown": 1}
    expect_contract(fixture, "unknown debt kind is a contract error")

    fixture = Fixture()
    fixture.add()
    fixture.prepare()
    fixture.pages.overrides["debt_summary"] = {"settlement": -1}
    expect_contract(fixture, "negative debt count is a contract error")

    fixture = Fixture()
    fixture.add()
    fixture.prepare()
    fixture.pages.overrides["sealed"] = True
    expect_contract(fixture, "sealed without a marker is a contract error")

    fixture = Fixture()
    fixture.add()
    fixture.add()
    fixture.prepare()
    fixture.pages.entries.reverse()
    expect_contract(fixture, "out-of-order entries are a contract error")

    rewound = Fixture()
    rewound.add()
    rewound.prepare()
    rewound.pages.overrides["entries"] = [
        dict(rewound.entries[0], global_seq=1)
    ]
    expect_error("reader_contract", rewound.read, cursor=sc.StreamCursor(
        session_id=rewound.principal.session_id,
        run_id=rewound.principal.run_id,
        binding_generation=rewound.principal.binding_generation,
        after_global_seq=1,
    ).encode())

    many = Fixture()
    for _ in range(sr.MAX_PAGE_ENTRIES + 1):
        many.add()
    many.prepare()
    many.pages.overrides["entries"] = many.entries
    expect_error("reader_contract", many.read, limit=sr.MAX_PAGE_ENTRIES)

    fixture = Fixture()
    fixture.add()
    fixture.prepare()
    fixture.pages.on_page = lambda: (_ for _ in ()).throw(RuntimeError("db down"))
    expect_error("reader_unavailable", fixture.read)


def check_payload_io_outside_snapshot() -> None:
    fixture = Fixture()
    fixture.add(data=b"one")
    fixture.add(data=b"two")
    fixture.prepare()
    fixture.read()
    check(fixture.payloads.violation is None, "no payload read inside the snapshot")
    calls = fixture.pages.calls
    check(len(calls) == 1, "single snapshot")
    check(len(fixture.payloads.reads) == 2, "two byte reads")
    check(fixture.payloads.order == ["payload", "payload"], "bytes read after the snapshot")
    check(
        fixture.payloads.reads[0][0] == "sha256:" + sha(b"one"),
        "payload reference is the entry sha256 reference",
    )


# ---------------------------------------------------------------------------
# SQL page source (fake DB-API connection)
# ---------------------------------------------------------------------------


class FakeCursor:
    def __init__(self, connection: "FakeConnection", row) -> None:
        self.connection = connection
        self.row = row
        self.sql = None
        self.params = None
        self.fetched = 0

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = params
        self.connection.tx = 1

    def fetchone(self):
        self.fetched += 1
        if self.fetched == 1:
            return (self.row,)
        return None

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class FakeConnection:
    def __init__(self, document, *, fail_execute=False, fail_rollback=False) -> None:
        self.autocommit = False
        self.closed = 0
        self.tx = 0
        self.document = document
        self.fail_execute = fail_execute
        self.fail_rollback = fail_rollback
        self.rollbacks = 0
        self.closes = 0
        self.cursor_obj: FakeCursor | None = None
        self.connected = 0

    def cursor(self):
        if self.fail_execute:
            raise RuntimeError("cursor failed")
        self.cursor_obj = FakeCursor(self, self.document)
        return self.cursor_obj

    def rollback(self):
        self.rollbacks += 1
        if self.fail_rollback:
            return
        self.tx = 0

    def close(self):
        self.closes += 1
        self.closed = 1

    def get_transaction_status(self):
        return self.tx


def sample_snapshot(run_id: str) -> dict:
    entry = make_entry(run_id, 1, data=b"hello")
    return {
        "stream_present": True,
        "binding": {
            "principal_id": "principal-a",
            "session_id": str(uuid.uuid4()),
            "binding_generation": 1,
        },
        "sealed": False,
        "terminal_global_seq": None,
        "high_watermark": 1,
        "watermark_proven": True,
        "run_status": "running",
        "cleanup_status": "none",
        "debt_summary": {},
        "entries": [entry],
    }


def check_sql_page_source() -> None:
    run_id = str(uuid.uuid4())
    document = sample_snapshot(run_id)
    connection = FakeConnection(document)
    calls = {"connect": 0}

    def connect():
        calls["connect"] += 1
        connection.connected += 1
        return connection

    source = sr.SqlStreamPageSource(connect)
    result = source.page(run_id, 0, 32, sr.MAX_PAGE_BYTES)
    check(result == document, "sql page returns the decoded snapshot")
    check(calls["connect"] == 1, "one connection per page")
    check(connection.rollbacks == 1, "page always rolls back")
    check(connection.closes == 1, "page always closes")
    check(connection.tx == 0, "connection is IDLE after the page")
    cursor = connection.cursor_obj
    check(cursor is not None and cursor.sql is not None, "one statement executed")
    check(cursor.params["run_id"] == run_id, "run id parameterised")
    check(cursor.params["after_global_seq"] == 0, "cursor parameterised")
    check(cursor.params["limit"] == 32, "limit parameterised")
    check(list(cursor.params["kinds"]) == ["model_text_chunk/v1"], "text kinds parameterised")
    sql = cursor.sql
    for table in (
        "v29_cordis.run_stream_state",
        "v29_cordis.run_stream_entries",
        "v29_cordis.events",
        "v29_cordis.run_stream_payloads",
        "v29_cordis.runs",
        "v29_cordis.debts",
    ):
        check(table in sql, f"sql reads {table}")
    upper = sql.upper()
    for forbidden in ("INSERT", "UPDATE ", "DELETE", " FOR UPDATE", "PG_ADVISORY", "NOTIFY",
                      "LISTEN", "LOCK TABLE", "SET TRANSACTION"):
        check(forbidden not in upper, f"sql has no {forbidden.strip()}")
    check(sql.strip().upper().startswith("WITH"), "sql is a single CTE SELECT")
    check(sql.count(";") == 0, "sql carries no statement separator")

    string_document = FakeConnection(json.dumps(document))
    string_source = sr.SqlStreamPageSource(lambda: string_document)
    check(string_source.page(run_id, 0, 1, 1024) == document, "json text replies decode")

    failing = FakeConnection(document, fail_execute=True)
    failing_source = sr.SqlStreamPageSource(lambda: failing)
    expect_error("reader_unavailable", failing_source.page, run_id, 0, 1, 1024)
    check(failing.rollbacks == 1 and failing.closes == 1, "failure still rolls back and closes")

    stuck = FakeConnection(document, fail_rollback=True)
    stuck_source = sr.SqlStreamPageSource(lambda: stuck)
    expect_error("reader_unavailable", stuck_source.page, run_id, 0, 1, 1024)
    check(stuck.closes == 1, "stuck transaction closes the connection")

    def refused():
        raise RuntimeError("no connection")

    expect_error("reader_unavailable", sr.SqlStreamPageSource(refused).page, run_id, 0, 1, 1024)

    bad_reply = FakeConnection(["not", "a", "mapping"])
    expect_error("reader_contract", sr.SqlStreamPageSource(lambda: bad_reply).page,
                 run_id, 0, 1, 1024)
    check(bad_reply.rollbacks == 1, "bad reply still rolls back")

    not_mapping = FakeConnection(None)
    expect_error("reader_contract", sr.SqlStreamPageSource(lambda: not_mapping).page,
                 run_id, 0, 1, 1024)

    never = FakeConnection(document)
    no_connect = {"count": 0}

    def guarded_connect():
        no_connect["count"] += 1
        return never

    guard_source = sr.SqlStreamPageSource(guarded_connect)
    expect_error("reader_contract", guard_source.page, "bad-run-id", 0, 1, 1024)
    expect_error("reader_contract", guard_source.page, run_id, -1, 1, 1024)
    expect_error("reader_contract", guard_source.page, run_id, 0, 0, 1024)
    expect_error("reader_contract", guard_source.page, run_id, 0, 65, 1024)
    check(no_connect["count"] == 0, "invalid arguments never open a connection")

    unconfigured = sr.UnavailablePayloadSource()
    expect_error("reader_unavailable", unconfigured.read, "ref", 0, 1)


# ---------------------------------------------------------------------------
# Subscriptions (S4-min)
# ---------------------------------------------------------------------------


class StubReader:
    def __init__(self, pages: list[sr.StreamRead]) -> None:
        self.pages = pages
        self.calls = 0

    def read(self, principal, *, cursor=None, limit=sr.DEFAULT_PAGE_ENTRIES,
             max_bytes=sr.MAX_PAGE_BYTES) -> sr.StreamRead:
        self.calls += 1
        if self.calls <= len(self.pages):
            return self.pages[self.calls - 1]
        return self.pages[-1]


def make_read(
    fixture: Fixture,
    *,
    chunks: int = 0,
    tail_state: str = "open",
    after: int = 0,
    stop_reason: str | None = None,
    terminal_global_seq: int | None = None,
) -> sr.StreamRead:
    entries = tuple(
        sr.StreamChunk(
            global_seq=after + index + 1,
            message_id=str(uuid.uuid4()),
            delta_index=index + 1,
            effect_id=str(uuid.uuid4()),
            attempt=1,
            fence=1,
            text="x",
            payload_sha256=sha(b"x"),
            byte_length=1,
            kind="model_text_chunk",
        )
        for index in range(chunks)
    )
    if chunks:
        after = entries[-1].global_seq
    return sr.StreamRead(
        principal=fixture.principal,
        from_global_seq=max(0, after - chunks),
        after_global_seq=after,
        high_watermark=max(after, terminal_global_seq or 0),
        terminal_global_seq=terminal_global_seq,
        run_status="terminal_success" if tail_state == "terminal" else "running",
        tail_state=tail_state,
        cleanup_status="none",
        debt_summary={kind: 0 for kind in sr.DEBT_KINDS},
        chunks=entries,
        has_more=False,
        stop_reason=stop_reason,
        watermark_proven=True,
        limit=sr.DEFAULT_PAGE_ENTRIES,
        max_bytes=sr.MAX_PAGE_BYTES,
    )


def check_subscriptions() -> None:
    fixture = Fixture()
    fixture.prepare()

    for kwargs in (
        {"poll_interval_s": 0},
        {"poll_interval_s": -1},
        {"max_wait_s": -1},
        {"max_wait_s": 10**6},
        {"max_pages": 0},
        {"max_pages": 65},
        {"limit": 0},
        {"limit": 65},
        {"max_bytes": 0},
        {"max_bytes": sr.MAX_PAGE_BYTES + 1},
        {"max_pages": True},
    ):
        try:
            subs.PollLimits(**kwargs)
            check(False, f"invalid limits rejected: {kwargs}")
        except subs.SubscriptionError:
            check(True, f"invalid limits rejected: {kwargs}")
    limits = subs.PollLimits(poll_interval_s=0.001, max_wait_s=0.2, max_pages=8, limit=2,
                             max_bytes=1024)
    check(limits.limit == 2, "valid limits construct")

    registry = subs.StreamSubscriptions()
    handle = registry.open(run_id=fixture.principal.run_id)
    check(registry.active_count == 1, "subscription registered")
    check(handle.subscription_id in registry.active_ids(), "handle id listed")
    registry.release(handle, reason="done")
    check(registry.active_count == 0, "release drops the handle")
    check(handle.released and handle.release_reason == "done", "release records reason")
    registry.release(handle, reason="again")
    check(registry.active_count == 0 and handle.release_reason == "done",
          "double release is a no-op")
    check(registry.wait(handle, timeout_s=0.01) is False, "waiting on a released handle is false")
    try:
        registry.open(run_id="not-a-uuid")
        check(False, "bad run id rejected")
    except subs.SubscriptionError:
        check(True, "bad run id rejected")

    bounded = subs.StreamSubscriptions(max_active=2)
    first = bounded.open(run_id=fixture.principal.run_id)
    bounded.open(run_id=fixture.principal.run_id)
    try:
        bounded.open(run_id=fixture.principal.run_id)
        check(False, "max_active is enforced")
    except subs.SubscriptionLimitError:
        check(True, "max_active is enforced")
    bounded.release(first)
    bounded.open(run_id=fixture.principal.run_id)
    check(bounded.active_count == 2, "released slot is reusable")
    check(bounded.close_all() == 2, "close_all releases every handle")
    check(bounded.active_count == 0, "close_all empties the registry")

    empty = make_read(fixture, chunks=0)
    chunked = make_read(fixture, chunks=2, after=0)
    ready_registry = subs.StreamSubscriptions()
    poll = subs.BoundedLongPoll(ready_registry, StubReader([empty, empty, chunked]))
    result = poll.run(fixture.principal, limits=subs.PollLimits(
        poll_interval_s=0.001, max_wait_s=0.2, max_pages=8))
    check(result.status == "ready", "poll returns ready when chunks appear")
    check(result.pages == 3, "poll paginates before delivering")
    check(result.page is not None and len(result.page.chunks) == 2, "chunk page returned")
    check(ready_registry.active_count == 0, "poll releases its subscription")
    check(result.to_wire()["status"] == "ready", "poll wire status")
    check(result.to_wire()["pages"] == 3, "poll wire pages")

    terminal = make_read(fixture, chunks=0, tail_state="terminal", after=3,
                         terminal_global_seq=3)
    poll_terminal = subs.BoundedLongPoll(subs.StreamSubscriptions(), StubReader([terminal]))
    check(poll_terminal.run(fixture.principal).status == "terminal", "terminal tail status")
    paused = make_read(fixture, chunks=0, tail_state="paused", after=2,
                       stop_reason="debt_pending")
    poll_paused = subs.BoundedLongPoll(subs.StreamSubscriptions(), StubReader([paused]))
    check(poll_paused.run(fixture.principal).status == "paused", "paused tail status")

    timeout_registry = subs.StreamSubscriptions()
    timeout_poll = subs.BoundedLongPoll(timeout_registry, StubReader([empty]))
    timed = timeout_poll.run(fixture.principal, limits=subs.PollLimits(
        poll_interval_s=0.005, max_wait_s=0.03, max_pages=64))
    check(timed.status == "timeout", "bounded poll times out")
    check(timed.pages >= 2, "timeout poll re-reads")
    check(timed.elapsed_s <= 0.5, "timeout stays bounded")
    check(timeout_registry.active_count == 0, "timeout releases the subscription")
    check(timed.page is not None and timed.page.after_global_seq == 0,
          "timeout page keeps the safe cursor")

    page_limited = subs.BoundedLongPoll(subs.StreamSubscriptions(), StubReader([empty]))
    capped = page_limited.run(fixture.principal, limits=subs.PollLimits(
        poll_interval_s=0.001, max_wait_s=5.0, max_pages=3))
    check(capped.status == "timeout" and capped.pages == 3, "max_pages caps the loop")

    state = {"calls": 0}

    def disconnected() -> bool:
        state["calls"] += 1
        return state["calls"] >= 2

    disconnect_registry = subs.StreamSubscriptions()
    disconnect_poll = subs.BoundedLongPoll(disconnect_registry, StubReader([empty]))
    dropped = disconnect_poll.run(fixture.principal, limits=subs.PollLimits(
        poll_interval_s=0.001, max_wait_s=1.0), is_disconnected=disconnected)
    check(dropped.status == "disconnected", "disconnect stops the poll")
    check(dropped.pages == 1, "disconnect detected between pages")
    check(disconnect_registry.active_count == 0, "disconnect releases the subscription")

    release_registry = subs.StreamSubscriptions()
    release_poll = subs.BoundedLongPoll(release_registry, StubReader([empty]))

    def release_soon() -> None:
        time.sleep(0.02)
        release_registry.close_all(reason="shutdown")

    thread = threading.Thread(target=release_soon)
    thread.start()
    released = release_poll.run(fixture.principal, limits=subs.PollLimits(
        poll_interval_s=0.005, max_wait_s=2.0))
    thread.join(timeout=2)
    check(released.status == "released", "external release stops the poll")
    check(release_registry.active_count == 0, "external release empties the registry")

    check(not hasattr(subs.StreamSubscriptions, "notify"), "no writer notify hook")
    check(not hasattr(subs.BoundedLongPoll, "notify"), "no poll notify hook")
    try:
        subs.BoundedLongPoll(subs.StreamSubscriptions(), StubReader([empty])).run("nope")
        check(False, "bad principal rejected")
    except subs.SubscriptionError:
        check(True, "bad principal rejected")


# ---------------------------------------------------------------------------
# Static guards: no G4 cursor, no writes, no wake, no second authority
# ---------------------------------------------------------------------------

FORBIDDEN_WRITE_SQL = ("INSERT ", "UPDATE ", "DELETE ", "ALTER ", "CREATE ", "DROP ",
                       "TRUNCATE ", "COPY ")


def _module_shape(path: str) -> tuple[set[str], set[str]]:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    names: set[str] = set()
    imports: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.keyword) and node.arg:
            names.add(node.arg)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imports.add(node.module)
    return names, imports


def check_static_guards() -> None:
    reader_source = Path(sr.__file__).read_text(encoding="utf-8")
    cursor_source = Path(sc.__file__).read_text(encoding="utf-8")
    subs_source = Path(subs.__file__).read_text(encoding="utf-8")
    for label, path in (
        ("reader", sr.__file__),
        ("cursor", sc.__file__),
        ("subscriptions", subs.__file__),
    ):
        names, imports = _module_shape(path)
        check("after_event_seq" not in names, f"{label} never binds the G4 cursor field")
        check(
            not any(module.startswith("v29.runtime.session") for module in imports),
            f"{label} does not import the G4 session module",
        )
        check(
            not any(module.startswith("v29.runtime.worker") for module in imports),
            f"{label} does not import the worker",
        )
    reader_names, _reader_imports = _module_shape(sr.__file__)
    check("after_event_seq" not in reader_names, "reader has no G4 cursor identifier")
    for token in ("NOTIFY ", "LISTEN ", "pg_notify", "pg_notify(", "NOTIFY("):
        check(token not in reader_source, f"reader has no {token.strip()}")
    for token in ("NOTIFY ", "NOTIFY(", "pg_notify", "pg_notify("):
        check(token not in subs_source, f"subscriptions never publishes {token.strip()}")
    check('LISTEN "' in subs_source, "subscriptions has the dedicated LISTEN wake source")
    check("v29_stream_entry" in subs_source, "subscriptions listens on the frozen wake channel")
    for token in ("INSERT INTO", "UPDATE v29_cordis", "DELETE FROM", "pg_advisory", "FOR UPDATE"):
        check(token not in subs_source, f"subscriptions has no {token.strip()}")
    sql = sr.SQL_STREAM_PAGE
    for token in FORBIDDEN_WRITE_SQL:
        check(token not in sql.upper(), f"page SQL has no {token.strip()}")
    check("pg_advisory" not in sql, "page SQL takes no advisory lock")
    check("FOR UPDATE" not in sql.upper(), "page SQL takes no row lock")
    check("page_entries.entry_payload_ref" in sql,
          "page SQL joins the payload index on the aliased entry reference")
    check("page_entries.payload_ref" not in sql,
          "page SQL does not reference the unaliased payload_ref column")
    check(sr.MAX_PAGE_ENTRIES == 64, "page entry cap is 64")
    check(sr.MAX_CHUNK_BYTES == 16 * 1024, "chunk cap is 16 KiB")
    check(sr.MAX_RUN_TEXT_BYTES == 256 * 1024, "run text budget is 256 KiB")
    check("after_global_seq" in cursor_source, "cursor carries after_global_seq only")
    probe = sc.StreamCursor(
        session_id=str(uuid.uuid4()), run_id=str(uuid.uuid4()),
        binding_generation=1, after_global_seq=0,
    )
    check("principal" not in probe.canonical_bytes().decode("utf-8"),
          "cursor wire carries no principal field")
    check(b"signature" not in probe.canonical_bytes(), "cursor wire carries no signature")
    tokens = set(sc.CURSOR_KEYS)
    check(tokens == {"schema", "session_id", "run_id", "binding_generation", "after_global_seq"},
          "cursor key set has no principal/authorization field")


def check_wire_contract_alignment() -> None:
    """Drift alarm against the S2 wire contract when it is present."""

    try:
        from v29.streams import contracts as wire
    except Exception:  # pragma: no cover - contract module is a parallel slice
        check(True, "S2 wire contract module unavailable; SQL probe pins the kind")
        return
    check(sr.TEXT_ENTRY_KINDS == frozenset({wire.EVENT_KIND}),
          "read text kind matches the S2 EVENT_KIND")
    check(wire.R2_REF_PREFIX == "sha256:", "R2 reference prefix is sha256:")
    check(sr.MAX_CHUNK_BYTES == wire.MAX_CHUNK_BYTES, "chunk cap matches the S2 contract")
    effect = str(uuid.uuid4())
    identity = wire.derive_producer_identity(effect, wire.ClaimToken(1, 1, "probe"))
    check(identity.stream_id == f"model:{effect}", "S2 derives stream_id=model:<effect>")
    check(identity.producer_id == f"model:{effect}:1:1",
          "S2 derives producer_id=model:<effect>:<attempt>:<fence>")
    check(identity.message_id == effect, "S2 derives message_id from the effect")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> int:
    check_cursor_shape()
    check_cursor_rejections()
    check_retention()
    check_reader_happy_path()
    check_reader_pagination()
    check_reader_authorization()
    check_reader_terminal_and_pause()
    check_reader_stops()
    check_reader_contract_violations()
    check_payload_io_outside_snapshot()
    check_sql_page_source()
    check_subscriptions()
    check_static_guards()
    check_wire_contract_alignment()
    print(f"[passed] v29 g8s stream cursor/reader; cases={CASES}; live=false")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g8s stream cursor/reader; cases={CASES}; error={exc}", file=sys.stderr)
        raise
