"""V29 G8-S client stream reader (S3) and its SQL page source.

The reader projects one run's **committed model text entries** into an ordered,
cursor-addressable page.  It is a read adapter only:

* it never writes, drives, claims, cancels or settles anything;
* it never imports the G4 session cursor or uses ``after_event_seq``;
* it never advances a cursor past an entry whose bytes were not verified;
* it never keeps a database transaction open while bytes are read or while a
  client waits.

Authoritative inputs (all read from migration 17's tables in one statement so
binding, entries, watermark, terminal marker and debt share one snapshot):

* ``v29_cordis.run_stream_state``  -- recorded principal/session/generation and
  the terminal marker;
* ``v29_cordis.run_stream_entries`` + ``v29_cordis.events`` -- the committed
  entry/index chain; only ``model_text_chunk`` events written by the S2 narrow
  append seam are projected.  The event must be effect-associated
  (``events.effect_id`` equals the payload ``effect_id``); a bare migration-17
  append leaves that column NULL and is never treated as a text chunk.  The
  event payload is the closed D.5 shape;
* ``v29_cordis.run_stream_payloads`` -- the durable payload index (exact bytes
  live in the R2 content-addressed store, read through an injected source);
* ``v29_cordis.runs`` -- run status for tail/degradation reporting;
* ``v29_cordis.debts`` -- open/reconciling debt counts for the pause decision.

High watermark safety.  ``high_watermark`` is the terminal marker when the
stream is sealed, otherwise the greatest committed entry ``global_seq`` for the
run (or 0).  Every stream append for one run takes the run row lock before it
allocates a ``global_seq`` and holds it until commit, so same-run entries
commit in allocation order: seeing entry ``G`` proves that every same-run
entry below ``G`` is already committed (or was rolled back).  An empty page may
therefore advance to that watermark.  A page source that cannot prove this
returns ``watermark_proven=False`` and the reader leaves the cursor unchanged.

Stopping semantics.  A structurally invalid entry, an unreadable retention
class, an unauthorized payload reference, a missing index row, or bytes whose
length/digest/UTF-8 fails verification stop the page **before** that entry.
The response carries ``paused`` plus a ``stop_reason`` and a cursor that never
passes the bad entry, so a later read resumes at the same place instead of
skipping bytes.  ``blocked_unknown`` runs and open non-cleanup debt also report
``paused`` (never ``terminal``); post-terminal cleanup debt is visible through
``cleanup_status`` but does not rewrite the original terminal marker.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Protocol, Sequence

from v29.contracts.envelope import canonical_json_bytes
from v29.contracts.errors import CanonicalJSONError
from v29.cordis.sql_port_boundary import (
    PortError,
    ensure_idle_connection,
    transaction_status,
)
from v29.streams import cursor as stream_cursor
from v29.streams import retention

READ_SCHEMA = "v29-stream-read/v1"
READ_VERSION = 1

#: Hard page bounds (G8-S §16.1: page <= 64 entries and a byte cap).
MAX_PAGE_ENTRIES = 64
DEFAULT_PAGE_ENTRIES = 32
MAX_PAGE_BYTES = 256 * 1024
MAX_CHUNK_BYTES = 16 * 1024
#: Per-run text budget; enforced by the writer, surfaced here for documentation.
MAX_RUN_TEXT_BYTES = 256 * 1024

TERMINAL_STATUSES = frozenset(
    {"terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked"}
)
NON_TERMINAL_STATUSES = frozenset(
    {
        "running",
        "waiting_interaction",
        "awaiting_reconciliation",
        "blocked_unknown",
        "compensating",
    }
)
RUN_STATUSES = TERMINAL_STATUSES | NON_TERMINAL_STATUSES

DEBT_KINDS = (
    "delivery",
    "dispatch",
    "inverse",
    "compensation",
    "execution",
    "cleanup",
    "settlement",
)
#: Cleanup debt is reported separately and never pauses a terminal stream.
BLOCKING_DEBT_KINDS = frozenset(DEBT_KINDS) - {"cleanup"}
CLEANUP_STATUSES = frozenset({"none", "pending"})

#: The only entry kind projected by the first-version read surface.  This is the
#: exact string frozen by migration step 29 (``v29/cordis/schema_v11_model_text.sql``
#: and ``v29/streams/contracts.py``); §D.5's shorter ``model_text_chunk`` names
#: the same event family but is never the stored kind.
TEXT_ENTRY_KINDS = frozenset({"model_text_chunk/v1"})

PAYLOAD_EVENT_KEYS = frozenset(
    {
        "v",
        "run_id",
        "effect_id",
        "attempt",
        "fence",
        "message_id",
        "delta_index",
        "payload_ref",
    }
)
PAYLOAD_REF_KEYS = frozenset({"sha256", "byte_length"})
SNAPSHOT_KEYS = frozenset(
    {
        "stream_present",
        "binding",
        "sealed",
        "terminal_global_seq",
        "high_watermark",
        "watermark_proven",
        "run_status",
        "cleanup_status",
        "debt_summary",
        "entries",
        "final",
    }
)
SNAPSHOT_REQUIRED_KEYS = SNAPSHOT_KEYS - {"final"}
FINAL_KIND = "model_text_final/v1"
FINAL_RENDER = "replace"
FINAL_KEYS = frozenset(
    {
        "kind",
        "render",
        "message_id",
        "settled_model_effect",
        "replaces_through_seq",
        "outcome_digest",
        "terminal_global_seq",
        "text",
    }
)
BINDING_KEYS = frozenset({"principal_id", "session_id", "binding_generation"})
ENTRY_KEYS = frozenset(
    {
        "global_seq",
        "stream_id",
        "producer_id",
        "producer_seq",
        "kind",
        "retention_class",
        "event_id",
        "event_kind",
        "event_effect_id",
        "entry_payload_ref",
        "entry_byte_length",
        "event_entity_type",
        "event_entity_id",
        "event_payload_digest",
        "payload",
        "payload_index",
    }
)
PAYLOAD_INDEX_KEYS = frozenset(
    {
        "payload_ref",
        "cas_digest",
        "cas_offset",
        "byte_length",
        "visibility",
        "retention_class",
    }
)

STOP_REASONS = frozenset(
    {
        "invalid_entry",
        "retention_blocked",
        "chunk_too_large",
        "payload_index_missing",
        "payload_not_visible",
        "payload_index_mismatch",
        "payload_quarantine",
        "payload_unavailable",
        "blocked_unknown",
        "debt_pending",
    }
)
READ_ERROR_CODES = frozenset(
    {
        "invalid_request",
        "invalid_cursor",
        "not_found_or_denied",
        "binding_mismatch",
        "cursor_expired",
        "reader_unavailable",
        "reader_contract",
    }
)

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_UUID_TEXT_LOWER = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


class StreamReaderError(Exception):
    """Stable read failure surface (no SQL text, DSN, principal or bytes)."""

    def __init__(
        self,
        code: str,
        *,
        retryable: bool = False,
        hint_after_global_seq: int | None = None,
    ) -> None:
        if code not in READ_ERROR_CODES:
            raise ValueError(f"unknown stream read error code: {code}")
        self.code = code
        self.retryable = bool(retryable)
        self.hint_after_global_seq = hint_after_global_seq
        super().__init__(code)


class _Stop(Exception):
    """Internal page stop; converted into a paused page, never an error."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


def _text(value: Any, field: str, *, maximum: int = 512) -> str:
    if type(value) is not str or not value or len(value) > maximum:
        raise StreamReaderError("reader_contract" if field.startswith("page.") else "invalid_request")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise StreamReaderError("reader_contract" if field.startswith("page.") else "invalid_request")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:  # pragma: no cover - Python text is always encodable
        raise StreamReaderError("invalid_request") from exc
    return value


def _uuid_text(value: Any, field: str, *, contract: bool = False) -> str:
    error = "reader_contract" if contract else "invalid_request"
    if type(value) is not str or _UUID_TEXT_LOWER.fullmatch(value) is None:
        raise StreamReaderError(error)
    try:
        if str(uuid.UUID(value)) != value:
            raise StreamReaderError(error)
    except (ValueError, AttributeError, TypeError) as exc:
        raise StreamReaderError(error) from exc
    return value


def _uint(value: Any, field: str, *, minimum: int = 0, contract: bool = False) -> int:
    if type(value) is not int or value < minimum:
        raise StreamReaderError("reader_contract" if contract else "invalid_request")
    return value


@dataclass(frozen=True)
class ReadPrincipal:
    """One authenticated read identity; supplied by the composition root.

    The local HTTP adapter resolves an opaque bearer token to one of these; a
    browser-supplied ``run_id``/``threadId`` is never trusted as identity.
    """

    principal_id: str
    session_id: str
    run_id: str
    binding_generation: int

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "principal_id", _text(self.principal_id, "principal_id", maximum=256)
        )
        object.__setattr__(
            self, "session_id", _uuid_text(self.session_id, "session_id")
        )
        object.__setattr__(self, "run_id", _uuid_text(self.run_id, "run_id"))
        object.__setattr__(
            self,
            "binding_generation",
            _uint(self.binding_generation, "binding_generation", minimum=1),
        )


class StreamPageSource(Protocol):
    """One committed snapshot of a run's text stream page.

    Implementations must return only after ending their own transaction and
    must return exactly the keys in :data:`SNAPSHOT_KEYS`.  ``page`` must not
    read payload bytes (the reader does that outside the snapshot) and must not
    write, claim or drive anything.
    """

    def page(
        self, run_id: str, after_global_seq: int, limit: int, max_bytes: int
    ) -> Mapping[str, Any]:
        ...


class StreamPayloadSource(Protocol):
    """Reads exact bytes from the R2 content-addressed store (transaction-free)."""

    def read(self, payload_ref: str, cas_offset: int, byte_length: int) -> bytes:
        ...


@dataclass(frozen=True)
class StreamChunk:
    """One verified, displayable model text chunk."""

    global_seq: int
    message_id: str
    delta_index: int
    effect_id: str
    attempt: int
    fence: int
    text: str
    payload_sha256: str
    byte_length: int
    kind: str

    def to_wire(self) -> dict[str, Any]:
        return {
            "global_seq": self.global_seq,
            "kind": self.kind,
            "message_id": self.message_id,
            "delta_index": self.delta_index,
            "effect_id": self.effect_id,
            "attempt": self.attempt,
            "fence": self.fence,
            "text": self.text,
            "payload_sha256": self.payload_sha256,
            "byte_length": self.byte_length,
        }


@dataclass(frozen=True)
class StreamRead:
    """One read result: verified chunks plus the same-snapshot tail facts."""

    principal: ReadPrincipal
    from_global_seq: int
    after_global_seq: int
    high_watermark: int
    terminal_global_seq: int | None
    run_status: str
    tail_state: str
    cleanup_status: str
    debt_summary: Mapping[str, int]
    chunks: tuple[StreamChunk, ...]
    has_more: bool
    stop_reason: str | None
    watermark_proven: bool
    limit: int
    max_bytes: int
    final: Mapping[str, Any] | None = None

    @property
    def terminal(self) -> bool:
        return self.tail_state == "terminal"

    @property
    def paused(self) -> bool:
        return self.tail_state == "paused"

    @property
    def cursor_token(self) -> str:
        return stream_cursor.encode_cursor(
            stream_cursor.StreamCursor(
                session_id=self.principal.session_id,
                run_id=self.principal.run_id,
                binding_generation=self.principal.binding_generation,
                after_global_seq=self.after_global_seq,
            )
        )

    def to_wire(self) -> dict[str, Any]:
        return {
            "v": READ_VERSION,
            "schema": READ_SCHEMA,
            "session_id": self.principal.session_id,
            "run_id": self.principal.run_id,
            "binding_generation": self.principal.binding_generation,
            "cursor": self.cursor_token,
            "from_global_seq": self.from_global_seq,
            "after_global_seq": self.after_global_seq,
            "high_watermark": self.high_watermark,
            "terminal_global_seq": self.terminal_global_seq,
            "run_status": self.run_status,
            "tail_state": self.tail_state,
            "cleanup_status": self.cleanup_status,
            "debt_summary": dict(self.debt_summary),
            "entries": [chunk.to_wire() for chunk in self.chunks],
            "final": dict(self.final) if self.final is not None else None,
            "has_more": self.has_more,
            "paused": self.paused,
            "terminal": self.terminal,
            "stop_reason": self.stop_reason,
            "watermark_proven": self.watermark_proven,
            "page": {"limit": self.limit, "max_bytes": self.max_bytes},
        }


@dataclass(frozen=True)
class _Snapshot:
    stream_present: bool
    principal_id: str
    session_id: str
    binding_generation: int
    sealed: bool
    terminal_global_seq: int | None
    high_watermark: int
    watermark_proven: bool
    run_status: str
    cleanup_status: str
    debt_summary: dict[str, int]
    entries: tuple[Mapping[str, Any], ...]
    final: dict[str, Any] | None


def _contract() -> StreamReaderError:
    return StreamReaderError("reader_contract")


def _normalise_final(value: Any, terminal_global_seq: int | None) -> dict[str, Any] | None:
    """Validate the optional final-only projection; absent means normal stream."""

    if value is None:
        return None
    if not isinstance(value, Mapping) or set(value) != FINAL_KEYS:
        raise _contract()
    if value["kind"] != FINAL_KIND or value["render"] != FINAL_RENDER:
        raise _contract()
    message_id = _uuid_text(value["message_id"], "page.final.message_id", contract=True)
    settled = _uuid_text(
        value["settled_model_effect"], "page.final.settled_model_effect", contract=True
    )
    if message_id != settled:
        raise _contract()
    replaces = _uint(
        value["replaces_through_seq"], "page.final.replaces_through_seq",
        minimum=1, contract=True,
    )
    marker = _uint(
        value["terminal_global_seq"], "page.final.terminal_global_seq",
        minimum=1, contract=True,
    )
    if terminal_global_seq is None or marker != terminal_global_seq:
        raise _contract()
    digest = value["outcome_digest"]
    if type(digest) is not str or _HEX64.fullmatch(digest) is None:
        raise _contract()
    text = value["text"]
    if type(text) is not str or not text:
        raise _contract()
    return {
        "kind": FINAL_KIND,
        "render": FINAL_RENDER,
        "message_id": message_id,
        "settled_model_effect": settled,
        "replaces_through_seq": replaces,
        "outcome_digest": digest,
        "terminal_global_seq": marker,
        "text": text,
    }


def _normalise_snapshot(value: Any) -> _Snapshot:
    """Validate the page-source contract; unknown drift fails closed."""

    if not isinstance(value, Mapping) or not (
        set(value) == SNAPSHOT_KEYS or set(value) == SNAPSHOT_REQUIRED_KEYS
    ):
        raise _contract()
    if type(value["stream_present"]) is not bool:
        raise _contract()
    binding = value["binding"]
    if binding is not None:
        if not isinstance(binding, Mapping) or set(binding) != BINDING_KEYS:
            raise _contract()
        principal_id = _text(binding["principal_id"], "page.binding.principal_id", maximum=256)
        session_id = _uuid_text(binding["session_id"], "page.binding.session_id", contract=True)
        binding_generation = _uint(
            binding["binding_generation"], "page.binding.binding_generation", minimum=1, contract=True
        )
    else:
        principal_id = ""
        session_id = ""
        binding_generation = 0
    if type(value["sealed"]) is not bool:
        raise _contract()
    terminal_global_seq = value["terminal_global_seq"]
    if terminal_global_seq is not None:
        terminal_global_seq = _uint(
            terminal_global_seq, "page.terminal_global_seq", minimum=1, contract=True
        )
    if value["sealed"] != (terminal_global_seq is not None):
        raise _contract()
    high_watermark = _uint(value["high_watermark"], "page.high_watermark", contract=True)
    if type(value["watermark_proven"]) is not bool:
        raise _contract()
    run_status = value["run_status"]
    if type(run_status) is not str or run_status not in RUN_STATUSES:
        raise _contract()
    cleanup_status = value["cleanup_status"]
    if type(cleanup_status) is not str or cleanup_status not in CLEANUP_STATUSES:
        raise _contract()
    debt_summary = value["debt_summary"]
    if not isinstance(debt_summary, Mapping):
        raise _contract()
    normalised_debt: dict[str, int] = {kind: 0 for kind in DEBT_KINDS}
    for kind, count in debt_summary.items():
        if type(kind) is not str or kind not in DEBT_KINDS:
            raise _contract()
        if type(count) is not int or count < 0:
            raise _contract()
        normalised_debt[kind] = count
    entries = value["entries"]
    if not isinstance(entries, (list, tuple)):
        raise _contract()
    if len(entries) > MAX_PAGE_ENTRIES:
        raise _contract()
    for entry in entries:
        if not isinstance(entry, Mapping) or set(entry) != ENTRY_KEYS:
            raise _contract()
    if terminal_global_seq is not None and terminal_global_seq < high_watermark:
        raise _contract()
    if high_watermark < 0:  # pragma: no cover - guarded by _uint
        raise _contract()
    final = _normalise_final(value.get("final"), terminal_global_seq)
    return _Snapshot(
        stream_present=value["stream_present"],
        principal_id=principal_id,
        session_id=session_id,
        binding_generation=binding_generation,
        sealed=value["sealed"],
        terminal_global_seq=terminal_global_seq,
        high_watermark=high_watermark,
        watermark_proven=value["watermark_proven"],
        run_status=run_status,
        cleanup_status=cleanup_status,
        debt_summary=normalised_debt,
        entries=tuple(entries),
        final=final,
    )


class StreamReader:
    """Authorized, paginated, self-verifying reader over one run's text stream."""

    def __init__(
        self,
        pages: StreamPageSource,
        payloads: StreamPayloadSource,
        *,
        text_kinds: frozenset[str] = TEXT_ENTRY_KINDS,
    ) -> None:
        if not isinstance(text_kinds, frozenset) or not text_kinds:
            raise ValueError("text_kinds must be a non-empty frozenset")
        self.pages = pages
        self.payloads = payloads
        self.text_kinds = text_kinds

    def read(
        self,
        principal: ReadPrincipal,
        *,
        cursor: str | stream_cursor.StreamCursor | None = None,
        limit: int = DEFAULT_PAGE_ENTRIES,
        max_bytes: int = MAX_PAGE_BYTES,
    ) -> StreamRead:
        if not isinstance(principal, ReadPrincipal):
            raise StreamReaderError("invalid_request")
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_ENTRIES:
            raise StreamReaderError("invalid_request")
        if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_PAGE_BYTES:
            raise StreamReaderError("invalid_request")

        from_global_seq = 0
        if cursor is not None:
            if isinstance(cursor, stream_cursor.StreamCursor):
                parsed = cursor
            elif type(cursor) is str:
                try:
                    parsed = stream_cursor.decode_cursor(cursor)
                except stream_cursor.StreamCursorError:
                    raise StreamReaderError("invalid_cursor") from None
            else:
                raise StreamReaderError("invalid_request")
            if (
                parsed.run_id != principal.run_id
                or parsed.session_id != principal.session_id
                or parsed.binding_generation != principal.binding_generation
            ):
                # A cursor is a position, never an authorization: one minted
                # for another run/session/generation is refused outright.
                raise StreamReaderError("binding_mismatch")
            from_global_seq = parsed.after_global_seq

        try:
            snapshot_value = self.pages.page(
                principal.run_id, from_global_seq, limit, max_bytes
            )
        except StreamReaderError:
            raise
        except Exception:
            raise StreamReaderError("reader_unavailable", retryable=True) from None
        snapshot = _normalise_snapshot(snapshot_value)

        # One snapshot supplies binding, watermark, marker and debt.
        if not snapshot.stream_present:
            raise StreamReaderError("not_found_or_denied")
        if (
            snapshot.principal_id != principal.principal_id
            or snapshot.session_id != principal.session_id
            or snapshot.binding_generation != principal.binding_generation
        ):
            raise StreamReaderError("not_found_or_denied")
        if snapshot.high_watermark < from_global_seq:
            raise StreamReaderError(
                "cursor_expired",
                retryable=True,
                hint_after_global_seq=snapshot.high_watermark,
            )

        chunks: list[StreamChunk] = []
        used_bytes = 0
        stop_reason: str | None = None
        truncated = False
        last_seq = from_global_seq
        for raw_entry in snapshot.entries:
            global_seq = raw_entry["global_seq"]
            if type(global_seq) is not int or global_seq <= last_seq:
                raise _contract()
            if global_seq > snapshot.high_watermark:
                raise _contract()
            try:
                event = _entry_event(raw_entry, principal, self.text_kinds)
                payload_ref = event["payload_ref"]
                if chunks and used_bytes + payload_ref["byte_length"] > max_bytes:
                    truncated = True
                    break
                chunk, size = self._verified_chunk(
                    raw_entry, event, principal
                )
            except _Stop as exc:
                stop_reason = exc.reason
                break
            chunks.append(chunk)
            used_bytes += size
            last_seq = global_seq

        has_more = stop_reason is None and (truncated or len(snapshot.entries) == limit)

        if stop_reason is not None:
            after_global_seq = last_seq
            watermark_proven = snapshot.watermark_proven
        elif chunks:
            after_global_seq = last_seq
            watermark_proven = snapshot.watermark_proven
        elif snapshot.watermark_proven:
            # Empty page: advance only to the proven snapshot watermark.
            after_global_seq = snapshot.high_watermark
            watermark_proven = True
        else:
            after_global_seq = from_global_seq
            watermark_proven = False

        blocking_debt = sum(
            snapshot.debt_summary[kind] for kind in BLOCKING_DEBT_KINDS
        )
        if stop_reason is None:
            if (
                snapshot.sealed
                and not has_more
                and after_global_seq == snapshot.terminal_global_seq
            ):
                tail_state = "terminal"
            elif snapshot.run_status == "blocked_unknown":
                tail_state = "paused"
                stop_reason = "blocked_unknown"
            elif blocking_debt > 0:
                tail_state = "paused"
                stop_reason = "debt_pending"
            else:
                tail_state = "open"
        else:
            tail_state = "paused"

        final = snapshot.final if tail_state == "terminal" else None
        return StreamRead(
            principal=principal,
            from_global_seq=from_global_seq,
            after_global_seq=after_global_seq,
            high_watermark=snapshot.high_watermark,
            terminal_global_seq=snapshot.terminal_global_seq,
            run_status=snapshot.run_status,
            tail_state=tail_state,
            cleanup_status=snapshot.cleanup_status,
            debt_summary=dict(snapshot.debt_summary),
            chunks=tuple(chunks),
            has_more=has_more,
            stop_reason=stop_reason,
            watermark_proven=watermark_proven,
            limit=limit,
            max_bytes=max_bytes,
            final=final,
        )

    def _verified_chunk(
        self, raw_entry: Mapping[str, Any], event: Mapping[str, Any], principal: ReadPrincipal
    ) -> tuple[StreamChunk, int]:
        payload_ref = event["payload_ref"]
        byte_length = payload_ref["byte_length"]
        if byte_length > MAX_CHUNK_BYTES:
            raise _Stop("chunk_too_large")

        decided = retention.classify_entry(raw_entry["retention_class"])
        if not decided.readable:
            raise _Stop("retention_blocked")

        # Step 29 writes only the entry reference ``sha256:<digest>``; the
        # optional ``run_stream_payloads`` index row is an S6 addition and, when
        # present, supplies the authoritative per-run visibility and CAS offset.
        entry_ref = raw_entry["entry_payload_ref"]
        if type(entry_ref) is not str or not entry_ref:
            raise _Stop("payload_index_missing")
        expected_ref = f"sha256:{payload_ref['sha256']}"
        if entry_ref != expected_ref:
            raise _Stop("payload_index_mismatch")
        if raw_entry["entry_byte_length"] != byte_length:
            raise _Stop("payload_index_mismatch")

        index = raw_entry["payload_index"]
        if index is None:
            payload_ref_text = entry_ref
            cas_offset = 0
        else:
            if not isinstance(index, Mapping) or set(index) != PAYLOAD_INDEX_KEYS:
                raise _Stop("payload_index_mismatch")
            if type(index["payload_ref"]) is not str or not index["payload_ref"]:
                raise _Stop("payload_index_mismatch")
            if type(index["cas_digest"]) is not str or _HEX64.fullmatch(index["cas_digest"]) is None:
                raise _Stop("payload_index_mismatch")
            if type(index["cas_offset"]) is not int or index["cas_offset"] < 0:
                raise _Stop("payload_index_mismatch")
            if type(index["byte_length"]) is not int or index["byte_length"] < 0:
                raise _Stop("payload_index_mismatch")
            if type(index["visibility"]) is not str or type(index["retention_class"]) is not str:
                raise _Stop("payload_index_mismatch")
            if index["payload_ref"] != entry_ref:
                raise _Stop("payload_index_mismatch")
            if not retention.classify_payload(index["retention_class"]).readable:
                raise _Stop("retention_blocked")
            if not retention.visibility_allows(index["visibility"], principal.run_id):
                raise _Stop("payload_not_visible")
            if (
                index["cas_digest"] != payload_ref["sha256"]
                or index["byte_length"] != byte_length
            ):
                raise _Stop("payload_index_mismatch")
            payload_ref_text = index["payload_ref"]
            cas_offset = index["cas_offset"]

        # Bytes are read outside every snapshot/transaction and verified whole.
        try:
            data = self.payloads.read(payload_ref_text, cas_offset, byte_length)
        except Exception:
            raise _Stop("payload_unavailable") from None
        if isinstance(data, (bytearray, memoryview)):
            data = bytes(data)
        if type(data) is not bytes or len(data) != byte_length:
            raise _Stop("payload_quarantine")
        if hashlib.sha256(data).hexdigest() != payload_ref["sha256"]:
            raise _Stop("payload_quarantine")
        try:
            text = data.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            raise _Stop("payload_quarantine") from None

        return (
            StreamChunk(
                global_seq=raw_entry["global_seq"],
                message_id=event["message_id"],
                delta_index=event["delta_index"],
                effect_id=event["effect_id"],
                attempt=event["attempt"],
                fence=event["fence"],
                text=text,
                payload_sha256=payload_ref["sha256"],
                byte_length=byte_length,
                kind=raw_entry["kind"],
            ),
            byte_length,
        )


def _entry_event(
    raw_entry: Mapping[str, Any],
    principal: ReadPrincipal,
    text_kinds: frozenset[str],
) -> dict[str, Any]:
    """Validate the entry/event envelope and return the closed D.5 payload."""

    if raw_entry["kind"] not in text_kinds:
        raise _Stop("invalid_entry")
    if raw_entry["event_kind"] != raw_entry["kind"]:
        raise _Stop("invalid_entry")
    if raw_entry["event_entity_type"] != "run":
        raise _Stop("invalid_entry")
    if raw_entry["event_entity_id"] != principal.run_id:
        raise _Stop("invalid_entry")
    if type(raw_entry["stream_id"]) is not str or not raw_entry["stream_id"]:
        raise _Stop("invalid_entry")
    if type(raw_entry["producer_id"]) is not str or not raw_entry["producer_id"]:
        raise _Stop("invalid_entry")
    if type(raw_entry["producer_seq"]) is not int or raw_entry["producer_seq"] < 1:
        raise _Stop("invalid_entry")

    payload = raw_entry["payload"]
    if not isinstance(payload, Mapping) or set(payload) != PAYLOAD_EVENT_KEYS:
        raise _Stop("invalid_entry")
    if payload["v"] != 1 or type(payload["v"]) is not int:
        raise _Stop("invalid_entry")
    if payload["run_id"] != principal.run_id:
        raise _Stop("invalid_entry")
    for field in ("effect_id", "message_id"):
        value = payload[field]
        if type(value) is not str or _UUID_TEXT_LOWER.fullmatch(value) is None:
            raise _Stop("invalid_entry")
        try:
            if str(uuid.UUID(value)) != value:
                raise _Stop("invalid_entry")
        except (ValueError, AttributeError, TypeError):
            raise _Stop("invalid_entry") from None
    # Step 29 freezes the service-derived identity: message_id == effect_id,
    # stream_id == model:<effect_id>, producer_id == model:<effect>:<attempt>:<fence>
    # and producer_seq == delta_index.  Anything else is not an S2 entry chain.
    if payload["message_id"] != payload["effect_id"]:
        raise _Stop("invalid_entry")
    if raw_entry["stream_id"] != f"model:{payload['effect_id']}":
        raise _Stop("invalid_entry")
    if raw_entry["producer_id"] != (
        f"model:{payload['effect_id']}:{payload['attempt']}:{payload['fence']}"
    ):
        raise _Stop("invalid_entry")
    # Only the S2 narrow append writes an effect-associated model text event;
    # a bare migration-17 append leaves events.effect_id NULL.
    event_effect_id = raw_entry["event_effect_id"]
    if (
        type(event_effect_id) is not str
        or _UUID_TEXT_LOWER.fullmatch(event_effect_id) is None
        or event_effect_id != payload["effect_id"]
    ):
        raise _Stop("invalid_entry")
    for field, minimum in (("attempt", 1), ("fence", 1), ("delta_index", 1)):
        value = payload[field]
        if type(value) is not int or value < minimum:
            raise _Stop("invalid_entry")
    if raw_entry["producer_seq"] != payload["delta_index"]:
        raise _Stop("invalid_entry")
    payload_ref = payload["payload_ref"]
    if not isinstance(payload_ref, Mapping) or set(payload_ref) != PAYLOAD_REF_KEYS:
        raise _Stop("invalid_entry")
    if type(payload_ref["sha256"]) is not str or _HEX64.fullmatch(payload_ref["sha256"]) is None:
        raise _Stop("invalid_entry")
    if (
        type(payload_ref["byte_length"]) is not int
        or not 1 <= payload_ref["byte_length"] <= MAX_PAGE_BYTES
    ):
        raise _Stop("invalid_entry")

    # Recompute the canonical event payload digest; a mismatch is a tampered
    # or mis-projected entry, never a displayable chunk.
    expected_digest = raw_entry["event_payload_digest"]
    if type(expected_digest) is not str or _HEX64.fullmatch(expected_digest) is None:
        raise _Stop("invalid_entry")
    try:
        actual_digest = hashlib.sha256(canonical_json_bytes(dict(payload))).hexdigest()
    except CanonicalJSONError:
        raise _Stop("invalid_entry") from None
    if actual_digest != expected_digest:
        raise _Stop("invalid_entry")
    return dict(payload)


# ---------------------------------------------------------------------------
# SQL page source
# ---------------------------------------------------------------------------

SQL_STREAM_PAGE = """
WITH stream_state AS (
  SELECT s.principal_id, s.session_id, s.binding_generation, s.closed,
         s.terminal_global_seq
    FROM v29_cordis.run_stream_state AS s
   WHERE s.run_id = %(run_id)s
), run_row AS (
  SELECT r.status
    FROM v29_cordis.runs AS r
   WHERE r.run_id = %(run_id)s
), watermark AS (
  SELECT COALESCE(
           (SELECT stream_state.terminal_global_seq FROM stream_state),
           (SELECT max(e.global_seq)
              FROM v29_cordis.run_stream_entries AS e
             WHERE e.run_id = %(run_id)s),
           0::bigint) AS high_watermark
), final_row AS (
  SELECT f.message_id::text AS message_id,
         f.settled_model_effect::text AS settled_model_effect,
         f.replaces_through_seq,
         f.outcome_digest,
         f.terminal_global_seq,
         r.result->'output'->>'text' AS final_text
    FROM v29_cordis.run_stream_model_final AS f
    JOIN v29_cordis.runs AS r ON r.run_id = f.run_id
    JOIN v29_cordis.effects AS e
      ON e.effect_id = f.settled_model_effect
     AND e.run_id = f.run_id
     AND e.kind = 'model_call'
     AND e.status = 'succeeded'
     AND e.outcome_digest = f.outcome_digest
    JOIN LATERAL (
      SELECT max(x.global_seq) AS prefix_global_seq
        FROM v29_cordis.run_stream_entries AS x
       WHERE x.run_id = f.run_id
         AND x.stream_id = 'model:' || f.message_id::text
         AND x.kind = 'model_text_chunk/v1'
    ) AS prefix ON true
   WHERE f.run_id = %(run_id)s
     AND (SELECT stream_state.closed FROM stream_state)
     AND %(after_global_seq)s >= prefix.prefix_global_seq
     AND r.result->'output'->>'text' IS NOT NULL
   ORDER BY f.terminal_global_seq DESC
   LIMIT 1
), page_entries AS (
  SELECT e.global_seq, e.stream_id, e.producer_id, e.producer_seq, e.kind,
         e.payload_ref AS entry_payload_ref,
         e.byte_length AS entry_byte_length,
         e.retention_class, ev.event_id, ev.event_kind,
         ev.effect_id::text AS event_effect_id,
         ev.entity_type AS event_entity_type,
         ev.entity_id AS event_entity_id,
         ev.payload_digest AS event_payload_digest,
         ev.payload
    FROM v29_cordis.run_stream_entries AS e
    JOIN v29_cordis.events AS ev ON ev.global_seq = e.global_seq
   WHERE e.run_id = %(run_id)s
     AND e.global_seq > %(after_global_seq)s
     AND e.kind = ANY(%(kinds)s::text[])
   ORDER BY e.global_seq
   LIMIT %(limit)s
), payload_index AS (
  SELECT p.payload_ref, p.cas_digest, p.cas_offset, p.byte_length,
         p.visibility, p.retention_class
    FROM v29_cordis.run_stream_payloads AS p
   WHERE p.payload_ref IN (
           SELECT page_entries.entry_payload_ref
             FROM page_entries
            WHERE page_entries.entry_payload_ref IS NOT NULL
         )
), open_debt AS (
  SELECT d.kind, count(*)::integer AS open_count
    FROM v29_cordis.debts AS d
   WHERE d.run_id = %(run_id)s
     AND d.state IN ('open', 'reconciling')
   GROUP BY d.kind
)
SELECT jsonb_build_object(
  'stream_present', (SELECT count(*) FROM stream_state) = 1,
  'binding', (SELECT jsonb_build_object(
                'principal_id', stream_state.principal_id,
                'session_id', stream_state.session_id::text,
                'binding_generation', stream_state.binding_generation)
              FROM stream_state),
  'sealed', COALESCE((SELECT stream_state.closed FROM stream_state), false),
  'terminal_global_seq',
    (SELECT stream_state.terminal_global_seq FROM stream_state),
  'high_watermark', (SELECT watermark.high_watermark FROM watermark),
  'watermark_proven', true,
  'run_status', (SELECT run_row.status FROM run_row),
  'cleanup_status',
    CASE WHEN COALESCE((SELECT sum(open_debt.open_count) FROM open_debt
                         WHERE open_debt.kind = 'cleanup'), 0) > 0
         THEN 'pending' ELSE 'none' END,
  'debt_summary',
    COALESCE((SELECT jsonb_object_agg(open_debt.kind, open_debt.open_count)
                FROM open_debt), '{}'::jsonb),
  'final',
    (SELECT jsonb_build_object(
              'kind', 'model_text_final/v1',
              'render', 'replace',
              'message_id', final_row.message_id,
              'settled_model_effect', final_row.settled_model_effect,
              'replaces_through_seq', final_row.replaces_through_seq,
              'outcome_digest', final_row.outcome_digest,
              'terminal_global_seq', final_row.terminal_global_seq,
              'text', final_row.final_text)
       FROM final_row),
  'entries',
    COALESCE((SELECT jsonb_agg(jsonb_build_object(
                'global_seq', page_entries.global_seq,
                'stream_id', page_entries.stream_id,
                'producer_id', page_entries.producer_id,
                'producer_seq', page_entries.producer_seq,
                'kind', page_entries.kind,
                'retention_class', page_entries.retention_class,
                'event_id', page_entries.event_id::text,
                'event_kind', page_entries.event_kind,
                'event_effect_id', page_entries.event_effect_id,
                'entry_payload_ref', page_entries.entry_payload_ref,
                'entry_byte_length', page_entries.entry_byte_length,
                'event_entity_type', page_entries.event_entity_type,
                'event_entity_id', page_entries.event_entity_id::text,
                'event_payload_digest', page_entries.event_payload_digest,
                'payload', page_entries.payload,
                'payload_index',
                  (SELECT jsonb_build_object(
                            'payload_ref', payload_index.payload_ref,
                            'cas_digest', payload_index.cas_digest,
                            'cas_offset', payload_index.cas_offset,
                            'byte_length', payload_index.byte_length,
                            'visibility', payload_index.visibility,
                            'retention_class', payload_index.retention_class)
                     FROM payload_index
                    WHERE payload_index.payload_ref = page_entries.entry_payload_ref))
              ORDER BY page_entries.global_seq)
              FROM page_entries), '[]'::jsonb)
)
"""


class SqlStreamPageSource:
    """Read-only migration-17 page source using one short statement.

    ``connect`` is a factory returning a fresh DB-API connection.  Each call
    opens one connection, executes exactly one SELECT (one snapshot), rolls
    back immediately, proves the connection is IDLE again, and closes it.  No
    transaction is ever held across payload reads, client waits or HTTP.
    """

    def __init__(
        self,
        connect: Callable[[], Any],
        *,
        text_kinds: Sequence[str] = tuple(sorted(TEXT_ENTRY_KINDS)),
    ) -> None:
        if not callable(connect):
            raise TypeError("connect must be callable")
        kinds = tuple(text_kinds)
        if not kinds or any(type(kind) is not str or not kind for kind in kinds):
            raise ValueError("text_kinds must be non-empty text kinds")
        self._connect = connect
        self._text_kinds = kinds

    @property
    def text_kinds(self) -> tuple[str, ...]:
        return self._text_kinds

    def page(
        self, run_id: str, after_global_seq: int, limit: int, max_bytes: int
    ) -> Mapping[str, Any]:
        _uuid_text(run_id, "run_id", contract=True)
        if type(after_global_seq) is not int or after_global_seq < 0:
            raise _contract()
        if type(limit) is not int or not 1 <= limit <= MAX_PAGE_ENTRIES:
            raise _contract()
        if type(max_bytes) is not int or max_bytes < 1:
            raise _contract()

        params = {
            "run_id": run_id,
            "after_global_seq": after_global_seq,
            "limit": limit,
            "kinds": list(self._text_kinds),
        }
        try:
            connection = self._connect()
        except BaseException:
            raise StreamReaderError("reader_unavailable", retryable=True) from None
        document: Any = None
        failure: BaseException | None = None
        try:
            try:
                ensure_idle_connection(connection, operation="stream_page_read")
            except PortError:
                raise StreamReaderError("reader_unavailable", retryable=True) from None
            with connection.cursor() as db_cursor:
                db_cursor.execute(SQL_STREAM_PAGE, params)
                row = db_cursor.fetchone()
                extra = db_cursor.fetchone() if row is not None else None
            if row is None or extra is not None:
                raise _contract()
            if not isinstance(row, (tuple, list)) or len(row) != 1:
                raise _contract()
            document = row[0]
            if isinstance(document, str):
                try:
                    document = json.loads(document)
                except ValueError:
                    raise _contract() from None
            if not isinstance(document, Mapping):
                raise _contract()
        except BaseException as exc:
            failure = exc
        finally:
            closed = self._finish(connection)
        if failure is not None:
            if isinstance(failure, StreamReaderError):
                raise failure
            raise StreamReaderError("reader_unavailable", retryable=True) from None
        if not closed:
            raise StreamReaderError("reader_unavailable", retryable=True)
        return document

    @staticmethod
    def _finish(connection: Any) -> bool:
        """Roll back immediately, prove IDLE, then close; never leak a tx."""

        try:
            connection.rollback()
            idle = transaction_status(connection) == 0
        except BaseException:
            idle = False
        try:
            connection.close()
        except BaseException:
            return False
        return idle


class UnavailablePayloadSource:
    """Placeholder R2 byte source used until the immutable byte store lands.

    Any read fails closed as ``payload_unavailable``; the reader then reports a
    paused page instead of fabricating or skipping text.
    """

    def read(self, payload_ref: str, cas_offset: int, byte_length: int) -> bytes:
        raise StreamReaderError("reader_unavailable", retryable=True)


__all__ = [
    "BINDING_KEYS",
    "BLOCKING_DEBT_KINDS",
    "DEBT_KINDS",
    "DEFAULT_PAGE_ENTRIES",
    "ENTRY_KEYS",
    "MAX_CHUNK_BYTES",
    "MAX_PAGE_BYTES",
    "MAX_PAGE_ENTRIES",
    "NON_TERMINAL_STATUSES",
    "PAYLOAD_EVENT_KEYS",
    "PAYLOAD_INDEX_KEYS",
    "READ_SCHEMA",
    "READ_VERSION",
    "RUN_STATUSES",
    "SQL_STREAM_PAGE",
    "SNAPSHOT_KEYS",
    "STOP_REASONS",
    "StreamChunk",
    "StreamPageSource",
    "StreamPayloadSource",
    "StreamRead",
    "StreamReader",
    "StreamReaderError",
    "TERMINAL_STATUSES",
    "TEXT_ENTRY_KINDS",
    "ReadPrincipal",
    "SqlStreamPageSource",
    "UnavailablePayloadSource",
]
