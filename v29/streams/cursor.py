"""V29 G8-S client stream cursor ``v29-stream-cursor/v1``.

The cursor is a **position**, not an authorization.  It records where a client
stopped applying committed stream entries for one run incarnation:

    {"schema": "v29-stream-cursor/v1",
     "session_id": UUID,
     "run_id": UUID,
     "binding_generation": non-negative safe integer,
     "after_global_seq": non-negative safe integer}

Wire form is ``base64url(canonical JSON)`` without ``=`` padding.  Decoding is
strict: the token alphabet and padding are checked, the exact bytes are
re-parsed as canonical JSON, and the canonical bytes are recomputed and
compared with the decoded bytes.  A re-encoded token must equal the input, so
non-canonical base64 trailing bits, reordered object keys, duplicate keys,
floats, unsafe integers, extra/missing fields, and non-canonical UUID text are
all rejected.

Deliberate non-goals:

* This module never imports or reuses the G4 ``after_event_seq`` cursor.  A G4
  session cursor tracks session event delivery; a stream cursor tracks one
  run's committed stream entries.  Mixing them would let a client skip or
  replay stream bytes.
* A cursor carries no principal, signature, MAC, or expiry.  Anyone can craft
  bytes for any run.  Every read MUST re-verify principal, session, run,
  binding generation, and the visible high watermark against the authoritative
  snapshot before honoring ``after_global_seq`` (see
  :mod:`v29.cordis.stream_reader`).
* A client cursor never advances by AG-UI event ids, notifications, or
  ``offset`` arithmetic on sparse ``global_seq`` values.
"""
from __future__ import annotations

import base64
import binascii
import re
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

from v29.contracts.envelope import (
    SAFE_INTEGER_MAX,
    canonical_json_bytes,
    parse_canonical_json,
)
from v29.contracts.errors import CanonicalJSONError

CURSOR_SCHEMA = "v29-stream-cursor/v1"
CURSOR_KEYS = frozenset(
    {"schema", "session_id", "run_id", "binding_generation", "after_global_seq"}
)
#: Bound accepted token text.  A well-formed token is far below this.
CURSOR_MAX_TOKEN_CHARS = 4096
#: Bound decoded canonical JSON bytes.
CURSOR_MAX_BYTES = 512

_BASE64URL_TEXT = re.compile(r"^[A-Za-z0-9_-]+$")
_UUID_TEXT_LOWER = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


class StreamCursorError(ValueError):
    """A structural cursor rejection; never a durable result.

    ``code`` is stable so the HTTP read adapter can map it to one status code
    without parsing messages.
    """

    code = "invalid_cursor"

    def __init__(self, detail: str = "invalid_cursor") -> None:
        self.detail = detail
        super().__init__(detail)


def _uuid_text(value: Any, field: str) -> str:
    if type(value) is not str or _UUID_TEXT_LOWER.fullmatch(value) is None:
        raise StreamCursorError(field)
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:  # pragma: no cover - regex already guards
        raise StreamCursorError(field) from exc
    if str(parsed) != value:
        raise StreamCursorError(field)
    return value


def _safe_uint(value: Any, field: str) -> int:
    if type(value) is not int or not 0 <= value <= SAFE_INTEGER_MAX:
        raise StreamCursorError(field)
    return value


@dataclass(frozen=True)
class StreamCursor:
    """One immutable stream position for one run incarnation."""

    session_id: str
    run_id: str
    binding_generation: int
    after_global_seq: int
    schema: str = CURSOR_SCHEMA

    def __post_init__(self) -> None:
        if type(self.schema) is not str or self.schema != CURSOR_SCHEMA:
            raise StreamCursorError("cursor.schema")
        object.__setattr__(
            self, "session_id", _uuid_text(self.session_id, "cursor.session_id")
        )
        object.__setattr__(self, "run_id", _uuid_text(self.run_id, "cursor.run_id"))
        object.__setattr__(
            self,
            "binding_generation",
            _safe_uint(self.binding_generation, "cursor.binding_generation"),
        )
        object.__setattr__(
            self,
            "after_global_seq",
            _safe_uint(self.after_global_seq, "cursor.after_global_seq"),
        )

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "after_global_seq": self.after_global_seq,
        }

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes(self.to_mapping())

    def encode(self) -> str:
        return encode_cursor(self)

    def advance(self, after_global_seq: int) -> "StreamCursor":
        """Return a new cursor at ``after_global_seq``; identity fields are kept."""

        return StreamCursor(
            session_id=self.session_id,
            run_id=self.run_id,
            binding_generation=self.binding_generation,
            after_global_seq=after_global_seq,
        )


def new_cursor(
    *, session_id: str, run_id: str, binding_generation: int, after_global_seq: int = 0
) -> StreamCursor:
    return StreamCursor(
        session_id=session_id,
        run_id=run_id,
        binding_generation=binding_generation,
        after_global_seq=after_global_seq,
    )


def encode_cursor(cursor: StreamCursor | Mapping[str, Any]) -> str:
    """Encode a cursor to ``base64url(canonical JSON)`` without padding."""

    if isinstance(cursor, StreamCursor):
        raw = cursor.canonical_bytes()
    elif isinstance(cursor, Mapping):
        raw = canonical_json_bytes(StreamCursor(**dict(cursor)).to_mapping())
    else:
        raise StreamCursorError("cursor type")
    if not 0 < len(raw) <= CURSOR_MAX_BYTES:
        raise StreamCursorError("cursor size")
    token = base64.urlsafe_b64encode(raw).rstrip(b"=")
    return token.decode("ascii")


def decode_cursor(token: str | bytes) -> StreamCursor:
    """Decode and strictly validate one cursor token.

    Raises :class:`StreamCursorError` for every structural rejection.  The
    caller still owns authorization; a decoded cursor is never sufficient.
    """

    if type(token) is bytes:
        try:
            token = token.decode("ascii")
        except UnicodeDecodeError as exc:
            raise StreamCursorError("cursor alphabet") from exc
    if type(token) is not str or not token:
        raise StreamCursorError("cursor type")
    if len(token) > CURSOR_MAX_TOKEN_CHARS:
        raise StreamCursorError("cursor length")
    if _BASE64URL_TEXT.fullmatch(token) is None:
        # Rejects "=" padding, whitespace, standard-alphabet "+/", and empty.
        raise StreamCursorError("cursor alphabet")
    if len(token) % 4 == 1:
        raise StreamCursorError("cursor length")
    padding = "=" * (-len(token) % 4)
    try:
        raw = base64.urlsafe_b64decode(token + padding)
    except (binascii.Error, ValueError) as exc:
        raise StreamCursorError("cursor base64") from exc
    if not 0 < len(raw) <= CURSOR_MAX_BYTES:
        raise StreamCursorError("cursor size")
    if base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii") != token:
        # Non-canonical base64 trailing bits or a non-canonical alphabet.
        raise StreamCursorError("cursor non-canonical base64")
    try:
        value = parse_canonical_json(raw)
    except (CanonicalJSONError, ValueError) as exc:
        raise StreamCursorError("cursor json") from exc
    if type(value) is not dict:
        raise StreamCursorError("cursor object")
    if set(value) != CURSOR_KEYS:
        # Extra, missing, or reordered-but-equal key sets are rejected here;
        # key *order* is already proven by the canonical byte comparison.
        raise StreamCursorError("cursor keys")
    if canonical_json_bytes(value) != raw:
        raise StreamCursorError("cursor canonical bytes")
    return StreamCursor(
        session_id=value["session_id"],
        run_id=value["run_id"],
        binding_generation=value["binding_generation"],
        after_global_seq=value["after_global_seq"],
        schema=value["schema"],
    )


__all__ = [
    "CURSOR_KEYS",
    "CURSOR_MAX_BYTES",
    "CURSOR_MAX_TOKEN_CHARS",
    "CURSOR_SCHEMA",
    "StreamCursor",
    "StreamCursorError",
    "decode_cursor",
    "encode_cursor",
    "new_cursor",
]
