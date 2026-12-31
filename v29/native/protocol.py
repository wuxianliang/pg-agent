"""V29 G10 N2: client for the `repoprompt-tool-framed-json@1` host protocol.

The N0 artifact (`v29/native/repoprompt_host`) speaks:

    frame   := length(4 bytes, big-endian uint32) ++ payload(length bytes)
    payload := UTF-8 canonical JSON, exactly the declared length

Nothing here trusts the child: the length prefix is validated *before* the body
is read or allocated, every received body is re-encoded and compared byte for
byte, and the correlation identity a request carries must come back unchanged.
A reply that does not correlate is never delivered as a result.

The module is transport-only. It opens no socket, touches no database and keeps
no process handle; `v29/native/executor.py` owns the pipes and the child.
"""
from __future__ import annotations

import hashlib
import json
import os
import select
import struct
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from v29.native.contracts import (
    PROTOCOL_ID,
    PROTOCOL_VERSION,
    is_hex64,
    is_uuid_text,
)

HEADER_BYTES = 4
LENGTH_ENCODING = "big_endian_uint32"
MAX_REQUEST_BYTES = 65_536
MAX_RESPONSE_BYTES = 262_144
MAX_STDERR_BYTES = 4_096

#: Error codes the client itself can produce. The host's own vocabulary is
#: larger; both are reported through the same typed surface.
CLIENT_ERROR_CODES = (
    "deadline_exceeded",
    "empty_frame",
    "eof_before_frame",
    "frame_too_large",
    "invalid_utf8",
    "non_canonical_json",
    "request_too_large",
    "short_frame",
    "stderr_overflow",
    "unexpected_eof",
    "uncorrelated_reply",
    "unknown_kind",
)

#: Exit codes the host documents (PROTOCOL.md section 6).
HOST_EXIT_CODES = {0: "clean_eof", 10: "framing", 11: "usage_or_root", 12: "internal", 13: "handshake_pin"}

_TOKEN_ALPHABET = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._:/-")


class NativeProtocolError(RuntimeError):
    """A framing/correlation refusal with a stable ``code``."""

    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        self.detail = detail
        super().__init__(code if not detail else f"{code}: {detail}")


def is_token(value: Any) -> bool:
    return (
        isinstance(value, str)
        and 1 <= len(value) <= 128
        and all(character in _TOKEN_ALPHABET for character in value)
    )


_SHORT_ESCAPES = {
    0x08: "\\b", 0x09: "\\t", 0x0A: "\\n", 0x0C: "\\f", 0x0D: "\\r",
}


def _dump_string(value: str) -> str:
    pieces = ['"']
    for char in value:
        codepoint = ord(char)
        if char == '"':
            pieces.append('\\"')
        elif char == "\\":
            pieces.append("\\\\")
        elif codepoint in _SHORT_ESCAPES:
            pieces.append(_SHORT_ESCAPES[codepoint])
        elif codepoint <= 0x1F:
            pieces.append(f"\\u{codepoint:04x}")
        elif 0xD800 <= codepoint <= 0xDFFF:
            raise NativeProtocolError("invalid_utf8", "lone surrogate")
        else:
            pieces.append(char)
    pieces.append('"')
    return "".join(pieces)


def _dump(value: Any) -> str:
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    if type(value) is float:
        raise NativeProtocolError("non_canonical_json", "float rejected")
    if type(value) is str:
        return _dump_string(value)
    if type(value) is list:
        return "[" + ",".join(_dump(item) for item in value) + "]"
    if type(value) is dict:
        for key in value:
            if type(key) is not str:
                raise NativeProtocolError("non_canonical_json", "non-string key")
        ordered = sorted(value, key=lambda key: key.encode("utf-8"))
        return "{" + ",".join(_dump_string(key) + ":" + _dump(value[key])
                              for key in ordered) + "}"
    raise NativeProtocolError("non_canonical_json", type(value).__name__)


def canonical_text(value: Any) -> str:
    """The host's canonical JSON dialect.

    Deliberately *not* `v29.contracts.envelope.canonical_json_bytes`: the Cordis
    wire escapes every C0 control as `\\u00xx`, while
    `repoprompt-tool-framed-json@1` uses the short `\\n`/`\\t`/... escapes that
    `json.dumps(..., ensure_ascii=False)` produces (PROTOCOL.md section 1). The
    two forms differ for any string containing a newline, which every
    `read_file` result does.
    """
    return _dump(value)


def canonical_bytes(value: Any) -> bytes:
    return _dump(value).encode("utf-8")


def parse_canonical_bytes(raw: bytes) -> Any:
    try:
        text = bytes(raw).decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise NativeProtocolError("invalid_utf8", str(exc)) from exc
    seen: list[str] = []

    def _object(pairs):
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise NativeProtocolError("non_canonical_json", f"duplicate key {key!r}")
            result[key] = item
        return result

    def _reject_float(_text: str):
        raise NativeProtocolError("non_canonical_json", "float rejected")

    try:
        value = json.loads(text, object_pairs_hook=_object, parse_float=_reject_float,
                           parse_constant=_reject_float)
    except NativeProtocolError:
        raise
    except (ValueError, RecursionError) as exc:
        raise NativeProtocolError("non_canonical_json", str(exc)) from exc
    if _dump(value) != text:
        raise NativeProtocolError("non_canonical_json", "re-encoding differs")
    return value


def sha256_file(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def encode_frame(value: Any, *, limit: int = MAX_REQUEST_BYTES) -> bytes:
    payload = canonical_bytes(value)
    if len(payload) > limit:
        raise NativeProtocolError("request_too_large", f"{len(payload)}>{limit}")
    return struct.pack(">I", len(payload)) + payload


def encode_raw_frame(payload: bytes) -> bytes:
    """Test-only escape hatch for framing negatives; still length-prefixed."""
    return struct.pack(">I", len(payload)) + payload


@dataclass(frozen=True)
class FrameReader:
    """Reads exactly one length-prefixed frame from an fd under a deadline."""

    fd: int

    def read_frame(self, *, timeout: float, limit: int = MAX_RESPONSE_BYTES) -> dict[str, Any]:
        raw = self.read_payload(timeout=timeout, limit=limit)
        value = parse_canonical_bytes(raw)
        if not isinstance(value, dict):
            raise NativeProtocolError("unknown_kind", type(value).__name__)
        return value

    def read_payload(self, *, timeout: float, limit: int = MAX_RESPONSE_BYTES) -> bytes:
        deadline = time.monotonic() + max(timeout, 0.0)
        header = self._read_exact(HEADER_BYTES, deadline)
        length = struct.unpack(">I", header)[0]
        if length == 0:
            raise NativeProtocolError("empty_frame")
        if length > limit:
            # Refuse from the prefix alone: never allocate the declared body.
            raise NativeProtocolError("frame_too_large", f"{length}>{limit}")
        return self._read_exact(length, deadline)

    def _read_exact(self, count: int, deadline: float) -> bytes:
        chunks: list[bytes] = []
        obtained = 0
        while obtained < count:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise NativeProtocolError("deadline_exceeded", f"{obtained}/{count}")
            try:
                ready, _, _ = select.select([self.fd], [], [], remaining)
            except OSError as exc:  # pragma: no cover - platform guard
                raise NativeProtocolError("unexpected_eof", str(exc)) from exc
            if not ready:
                raise NativeProtocolError("deadline_exceeded", f"{obtained}/{count}")
            try:
                chunk = os.read(self.fd, count - obtained)
            except OSError as exc:
                if exc.errno == 4:  # EINTR
                    continue
                raise NativeProtocolError("unexpected_eof", str(exc)) from exc
            if not chunk:
                raise NativeProtocolError(
                    "eof_before_frame" if obtained == 0 else "short_frame",
                    f"{obtained}/{count}",
                )
            chunks.append(chunk)
            obtained += len(chunk)
        return b"".join(chunks)


def handshake_payload(request_id: str, require: Mapping[str, Any] | None = None) -> dict[str, Any]:
    if not is_token(request_id):
        raise NativeProtocolError("uncorrelated_reply", f"bad request_id {request_id!r}")
    payload: dict[str, Any] = {
        "kind": "handshake",
        "protocol": PROTOCOL_ID,
        "request_id": request_id,
    }
    if require is not None:
        payload["require"] = dict(require)
    return payload


def request_payload(tool: str, arguments: Mapping[str, Any], *, request_id: str,
                    call_id: str) -> dict[str, Any]:
    if not is_token(request_id) or not is_token(call_id):
        raise NativeProtocolError("uncorrelated_reply", "request_id/call_id must be tokens")
    if not isinstance(tool, str) or not tool:
        raise NativeProtocolError("unknown_kind", repr(tool))
    if not isinstance(arguments, Mapping):
        raise NativeProtocolError("unknown_kind", type(arguments).__name__)
    return {
        "arguments": dict(arguments),
        "call_id": call_id,
        "kind": "request",
        "protocol": PROTOCOL_ID,
        "request_id": request_id,
        "tool": tool,
    }


def require_block(protocol_digest: str, implemented_catalog_digest: str) -> dict[str, str]:
    """The handshake `require` pins N2 can actually use.

    N0 defect (reported, not papered over): the shipped host rejects
    `require.artifact_digest` in both possible forms. `isValidDigest` demands the
    `sha256:` prefix, while the comparison value (`sha256HexOfFile(argv[0])`) is
    bare hex, so a prefixed value always yields `artifact_digest_mismatch` and a
    bare value always yields `invalid_request`. V29 therefore pins the artifact
    **locally** (it hashes the file before spawn) and cross-checks the child's
    self-reported digest, which is not evidence on its own.
    """
    for name, value in (
        ("protocol_digest", protocol_digest),
        ("implemented_catalog_digest", implemented_catalog_digest),
    ):
        if not is_hex64(value):
            raise NativeProtocolError("non_canonical_json", f"{name} is not a sha256 hex digest")
    return {
        "implemented_catalog_digest": "sha256:" + implemented_catalog_digest,
        "protocol_digest": "sha256:" + protocol_digest,
    }


def check_handshake(response: Mapping[str, Any], *, request_id: str,
                    artifact_digest: str | None = None) -> dict[str, Any]:
    if response.get("kind") != "handshake":
        raise NativeProtocolError("unknown_kind", repr(response.get("kind")))
    if response.get("protocol") != PROTOCOL_ID:
        raise NativeProtocolError("non_canonical_json", "protocol mismatch")
    if response.get("status") != "ok":
        raise NativeProtocolError("unknown_kind", f"handshake status {response.get('status')!r}")
    if response.get("request_id") != request_id:
        raise NativeProtocolError("uncorrelated_reply", "handshake request_id echo")
    if response.get("v") != PROTOCOL_VERSION:
        raise NativeProtocolError("non_canonical_json", "handshake version")
    if response.get("limits", {}).get("max_request_bytes") != MAX_REQUEST_BYTES:
        raise NativeProtocolError("non_canonical_json", "max_request_bytes differs")
    if response.get("limits", {}).get("max_response_bytes") != MAX_RESPONSE_BYTES:
        raise NativeProtocolError("non_canonical_json", "max_response_bytes differs")
    if "generation" in response:
        raise NativeProtocolError("uncorrelated_reply", "the child must not report a generation")
    if artifact_digest is not None:
        reported = str(response.get("artifact", {}).get("artifact_digest", ""))
        reported = reported[len("sha256:"):] if reported.startswith("sha256:") else reported
        if reported != artifact_digest:
            raise NativeProtocolError("uncorrelated_reply", "artifact self-report differs")
    return dict(response)


def check_response(response: Mapping[str, Any], *, request_id: str, call_id: str,
                   tool: str) -> dict[str, Any]:
    if response.get("kind") != "response":
        raise NativeProtocolError("unknown_kind", repr(response.get("kind")))
    if response.get("protocol") != PROTOCOL_ID:
        raise NativeProtocolError("non_canonical_json", "protocol mismatch")
    if response.get("request_id") != request_id:
        raise NativeProtocolError("uncorrelated_reply", f"request_id {response.get('request_id')!r}")
    if response.get("call_id") != call_id:
        raise NativeProtocolError("uncorrelated_reply", f"call_id {response.get('call_id')!r}")
    if response.get("tool") != tool:
        raise NativeProtocolError("uncorrelated_reply", f"tool {response.get('tool')!r}")
    if "generation" in response:
        raise NativeProtocolError("uncorrelated_reply", "the child must not report a generation")
    status = response.get("status")
    if status == "error":
        error = response.get("error")
        if not isinstance(error, Mapping) or not isinstance(error.get("code"), str):
            raise NativeProtocolError("unknown_kind", "malformed error envelope")
        return dict(response)
    if status != "ok":
        raise NativeProtocolError("unknown_kind", f"status {status!r}")
    result = response.get("result")
    if not isinstance(result, Mapping):
        raise NativeProtocolError("unknown_kind", "result is not an object")
    return dict(response)


def usage_of(response: Mapping[str, Any]) -> int | None:
    usage = response.get("usage")
    if not isinstance(usage, Mapping):
        return None
    wall = usage.get("wall_ms")
    return wall if isinstance(wall, int) and not isinstance(wall, bool) else None


def error_code_of(response: Mapping[str, Any]) -> str | None:
    if response.get("status") != "error":
        return None
    error = response.get("error")
    return error.get("code") if isinstance(error, Mapping) else None


def stderr_is_clean(raw: bytes) -> bool:
    """stderr carries only bounded `host: <code>` lines (N0 contract)."""
    if len(raw) > MAX_STDERR_BYTES:
        return False
    for line in raw.split(b"\n"):
        if not line:
            continue
        if not line.startswith(b"host: "):
            return False
        token = line[len(b"host: "):]
        if not token or any(byte < 0x20 or byte > 0x7E for byte in token):
            return False
    return True


def correlation_of(effect_id: str, attempt: int, fence: int) -> tuple[str, str]:
    """`(request_id, call_id)` derived from the effect identity, not from the child."""
    if not is_uuid_text(effect_id):
        raise NativeProtocolError("uncorrelated_reply", f"effect {effect_id!r}")
    if not (isinstance(attempt, int) and isinstance(fence, int) and attempt >= 0 and fence >= 0):
        raise NativeProtocolError("uncorrelated_reply", "attempt/fence")
    return f"native/req/{fence}/{effect_id}", f"native/call/{effect_id}"


__all__ = [
    "CLIENT_ERROR_CODES",
    "HOST_EXIT_CODES",
    "HEADER_BYTES",
    "LENGTH_ENCODING",
    "MAX_REQUEST_BYTES",
    "MAX_RESPONSE_BYTES",
    "MAX_STDERR_BYTES",
    "FrameReader",
    "NativeProtocolError",
    "canonical_bytes",
    "canonical_text",
    "check_handshake",
    "check_response",
    "correlation_of",
    "encode_frame",
    "encode_raw_frame",
    "error_code_of",
    "handshake_payload",
    "is_token",
    "parse_canonical_bytes",
    "request_payload",
    "require_block",
    "sha256_file",
    "stderr_is_clean",
    "usage_of",
]
