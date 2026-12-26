"""V29 G5H H2a: ``v29-harness-envelope-v1`` codec, closed schemas, and digests.

This module is the pure-Python, stdlib-only L2 protocol surface described by
``docs/designs/v29-cordis-harness-contract-2026-12-26.md`` (HC) sections 5, 6,
7, and 15.1.  It deliberately has no database, worker, provider, or process
adapter dependency.  The only project imports are the existing canonical-JSON
helper and the existing V25 ``ExecutionResult`` type.

The CBOR profile implemented here is the Harness subset of
``v29-cbor-profile-v1``:

* accepted items: map (text keys only), text, bytes, unsigned integer, bool,
  and array (the schema currently does not use arrays);
* rejected items: floats, tags, null, negative integers, indefinite lengths,
  and every simple value except ``false`` and ``true``;
* maps use definite lengths, RFC 8949 deterministic key order, and duplicate
  keys are rejected at every level;
* decoding enforces shortest-form integers/lengths, strict UTF-8, no trailing
  bytes, depth <= 32, nodes <= 65,536, and document bytes <= 1,048,576.

Errors are always raised as :class:`HarnessProtocolError` with a code from the
closed error-code sets defined below.  Host admission, authority, execution,
and business-schema layers are intentionally *not* implemented here; their
codes are defined as constants only (except response-level structural errors
which are part of this module's response schema validation).

Ambiguities resolved literally from the HC (also listed in the H2a report):

* HC ENV-10 requires a negative integer replacing a ``uint`` to produce
  ``invalid_type``.  The decoder therefore decodes a shortest-form negative
  integer as a value type and rejects it with ``invalid_type``; the same is
  done for ``null`` because the Harness profile forbids it and HC section 5.1
  forbids explicit null.  Floats, tags, and other simple values are malformed
  CBOR items (``malformed_cbor``).
* ``budget.input_bytes`` applies to the complete canonical request bytes (HC
  section 5.5).  The request validators enforce it after canonical encoding;
  the response validators accept an explicit ``output_budget`` because a
  response carries no budget.
* ENV-13 (``operation_not_allowed``), ENV-18 (outer G5 native envelope),
  ENV-29 (``association_unverified``), and ENV-30
  (``output_schema_mismatch``) are admission/outer-layer checks.  Their codes
  are defined here, but the checks themselves live in the gateway/G5/business
  layers.  An optional ``output_validator`` hook is provided so a caller can
  supply the frozen business output schema without coupling this module to it.
* The HC request/assoc schema (sections 5.1-5.6) has no inverse/teardown
  origin fields.  ``origin_effect_id``, ``contribution_id``,
  ``contribution_seq``, and ``inverse_digest`` live in the Host binding object
  (HC section 6.4) and in event payloads (HC section 8.3), not in the guest
  request.  This module therefore does not add them to the closed request
  schema; ``binding_digest`` accepts the Host binding object as canonical-JSON
  bytes or a mapping and does not validate that object's conditional schema.
* A non-text CBOR map key is rejected as ``malformed_cbor`` because it is not a
  legal item under the Harness map-key profile.  Negative integers and null
  are rejected as ``invalid_type`` to satisfy HC ENV-10's required error code.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any, Callable, Iterable, Mapping

from v29.contracts.envelope import canonical_json_bytes
from v29.runtime.gateway import CLEANUP_STATES, EXECUTION_DISPOSITIONS, ExecutionResult

# ---------------------------------------------------------------------------
# Protocol constants and resource limits
# ---------------------------------------------------------------------------

PROTOCOL_ID = "v29-harness-envelope-v1"
CBOR_PROFILE_ID = "v29-cbor-profile-v1"
ENVELOPE_VERSION = 1
OUTPUT_SCHEMA_VERSION = 1

S1_ABI_VERSION = "pgagent:fiber-core@1.0.0#fiber"
S3_ABI_VERSION = "v25-process-invoke-v1"
ABI_VERSIONS = frozenset({S1_ABI_VERSION, S3_ABI_VERSION})

REQUEST_KINDS = frozenset({"dispatch", "inverse", "teardown", "observe"})
DISPOSITIONS = frozenset({"ok", "error", "unknown", "refused"})
INVERSE_OPS = frozenset({"delete_row", "dispose_child"})
KIND_OPS = {
    "inverse": INVERSE_OPS,
    "teardown": frozenset({"teardown"}),
    "observe": frozenset({"observe"}),
}
CLOSED_OPS = INVERSE_OPS | frozenset({"teardown", "observe"})

MAX_DOCUMENT_BYTES = 1_048_576
MAX_DEPTH = 32
MAX_NODES = 65_536
MAX_STATE_BYTES = 65_536
MAX_KEY_TEXT_BYTES = 256
MAX_OP_TEXT_BYTES = 128
MAX_ABI_TEXT_BYTES = 256
MAX_DETAIL_TEXT_BYTES = 1_024

UINT53_MAX = 9_007_199_254_740_991
UINT64_MAX = 18_446_744_073_709_551_615

BUDGET_DEPTH = 1
MAX_FUEL = 1_000_000_000
MAX_INPUT_BYTES = 1_048_576
MAX_MEMORY_BYTES = 16_777_216
MAX_OUTPUT_BYTES = 1_048_576
MAX_TABLE_ELEMENTS = 1_024

REQUEST_REQUIRED_KEYS = frozenset({"v", "kind", "harness", "assoc", "call", "expect"})
REQUEST_OPTIONAL_KEYS = frozenset({"state"})
REQUEST_KEYS = REQUEST_REQUIRED_KEYS | REQUEST_OPTIONAL_KEYS

HARNESS_REQUIRED_KEYS = frozenset({"logical_artifact_id", "abi_version"})
HARNESS_OPTIONAL_KEYS = frozenset({"build_id"})
HARNESS_KEYS = HARNESS_REQUIRED_KEYS | HARNESS_OPTIONAL_KEYS

ASSOC_REQUIRED_KEYS = frozenset({
    "harness_attempt_id", "effect_id", "episode_id", "fiber_id", "attempt", "fence",
})
ASSOC_OPTIONAL_KEYS = frozenset({"run_id", "generation"})
ASSOC_KEYS = ASSOC_REQUIRED_KEYS | ASSOC_OPTIONAL_KEYS

CALL_REQUIRED_KEYS = frozenset({"key", "op", "input", "budget"})
CALL_KEYS = CALL_REQUIRED_KEYS
BUDGET_KEYS = frozenset({
    "depth", "fuel", "input_bytes", "memory_bytes", "output_bytes", "table_elements",
})
STATE_KEYS = frozenset({"revision", "bytes"})
EXPECT_KEYS = frozenset({"output_schema_version"})

RESPONSE_REQUIRED_KEYS = frozenset({"v", "disposition"})
RESPONSE_OPTIONAL_KEYS = frozenset({"output", "state", "error", "usage", "inverse_hint"})
RESPONSE_KEYS = RESPONSE_REQUIRED_KEYS | RESPONSE_OPTIONAL_KEYS

ERROR_KEYS = frozenset({"code", "detail"})
USAGE_KEYS = frozenset({"fuel_consumed", "wall_ms"})
INVERSE_HINT_KEYS = frozenset({"op"})

ZERO_UUID = "00000000-0000-0000-0000-000000000000"

_UUID_RE = re.compile(
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
)
_DIGEST_RE = re.compile(r"[0-9a-f]{64}")

# ---------------------------------------------------------------------------
# Closed error-code sets
# ---------------------------------------------------------------------------

CODEC_ERROR_CODES = frozenset({
    "malformed_cbor", "noncanonical_cbor", "duplicate_key", "trailing_bytes",
})
SCHEMA_ERROR_CODES = frozenset({
    "unknown_field", "missing_field", "invalid_type", "invalid_value",
    "unsupported_version", "invalid_kind",
})
RESOURCE_ERROR_CODES = frozenset({
    "document_too_large", "depth_exceeded", "node_limit_exceeded",
    "input_too_large", "output_too_large", "state_too_large", "budget_exceeded",
})
ADMISSION_ERROR_CODES = frozenset({
    "association_unverified", "pin_mismatch", "artifact_mismatch",
    "operation_not_allowed", "profile_not_admitted",
})
OUTPUT_ERROR_CODES = frozenset({
    "invalid_response", "output_schema_mismatch", "invalid_inverse_hint",
})

GUEST_ERROR_CODES_BY_DISPOSITION = {
    "error": frozenset({
        "invalid_input", "invalid_state", "handler_failed",
        "inverse_failed", "teardown_failed",
    }),
    "refused": frozenset({
        "unsupported_operation", "unsupported_schema", "state_required",
        "operation_refused",
    }),
    "unknown": frozenset({"outcome_unknown", "result_unavailable"}),
}
GUEST_ERROR_CODES = frozenset().union(*GUEST_ERROR_CODES_BY_DISPOSITION.values())

AUTHORITY_ERROR_CODES = frozenset({
    "unauthorized", "stale_claim", "stale_generation", "state_conflict",
    "request_conflict", "attempt_conflict", "event_conflict", "sequence_gap",
    "invalid_transition", "terminal_immutable", "evidence_missing",
    "evidence_mismatch", "stream_sealed", "projection_unavailable",
    "integrity_error",
})
EXECUTION_ERROR_CODES = frozenset({
    "executor_unwired", "guest_trap", "guest_denied", "guest_error",
    "execution_interrupted", "execution_uncertain", "settlement_unavailable",
    "reconcile_required", "internal_error",
})

ALL_ERROR_CODES = (
    CODEC_ERROR_CODES
    | SCHEMA_ERROR_CODES
    | RESOURCE_ERROR_CODES
    | ADMISSION_ERROR_CODES
    | OUTPUT_ERROR_CODES
    | GUEST_ERROR_CODES
    | AUTHORITY_ERROR_CODES
    | EXECUTION_ERROR_CODES
)

# Individual spellings for callers that prefer named constants.  Admission
# and authority/execution codes are constants only: this module never raises
# them.
MALFORMED_CBOR = "malformed_cbor"
NONCANONICAL_CBOR = "noncanonical_cbor"
DUPLICATE_KEY = "duplicate_key"
TRAILING_BYTES = "trailing_bytes"
UNKNOWN_FIELD = "unknown_field"
MISSING_FIELD = "missing_field"
INVALID_TYPE = "invalid_type"
INVALID_VALUE = "invalid_value"
UNSUPPORTED_VERSION = "unsupported_version"
INVALID_KIND = "invalid_kind"
DOCUMENT_TOO_LARGE = "document_too_large"
DEPTH_EXCEEDED = "depth_exceeded"
NODE_LIMIT_EXCEEDED = "node_limit_exceeded"
INPUT_TOO_LARGE = "input_too_large"
OUTPUT_TOO_LARGE = "output_too_large"
STATE_TOO_LARGE = "state_too_large"
BUDGET_EXCEEDED = "budget_exceeded"
ASSOCIATION_UNVERIFIED = "association_unverified"
PIN_MISMATCH = "pin_mismatch"
ARTIFACT_MISMATCH = "artifact_mismatch"
OPERATION_NOT_ALLOWED = "operation_not_allowed"
PROFILE_NOT_ADMITTED = "profile_not_admitted"
INVALID_RESPONSE = "invalid_response"
OUTPUT_SCHEMA_MISMATCH = "output_schema_mismatch"
INVALID_INVERSE_HINT = "invalid_inverse_hint"


class HarnessProtocolError(ValueError):
    """Closed error type for Harness codec/schema validation."""

    def __init__(self, code: str, detail: str = "") -> None:
        if code not in ALL_ERROR_CODES:
            raise ValueError(f"unknown harness protocol error code: {code}")
        self.code = code
        self.detail = detail
        super().__init__(code if not detail else f"{code}: {detail}")


# ---------------------------------------------------------------------------
# Digest domains (HC section 6.3)
# ---------------------------------------------------------------------------

DIGEST_DOMAIN_PREFIXES = {
    "request": b"v29.harness.request.v1\0",
    "response": b"v29.harness.response.v1\0",
    "input": b"v29.harness.input.v1\0",
    "output": b"v29.harness.output.v1\0",
    "state": b"v29.harness.state.v1\0",
    "binding": b"v29.harness.binding.v1\0",
    "budget": b"v29.harness.budget.v1\0",
    "snapshot-binding": b"v29.harness.snapshot-binding.v1\0",
}
DIGEST_DOMAINS = frozenset(DIGEST_DOMAIN_PREFIXES)

# ---------------------------------------------------------------------------
# Disposition -> V25 four-label mapping (HC section 7.4)
# ---------------------------------------------------------------------------

V25_LABELS = frozenset(EXECUTION_DISPOSITIONS)
DISPOSITION_TO_V25 = {
    "ok": "responded_ok",
    "error": "responded_error",
    "refused": "responded_error",
    "unknown": "send_uncertain",
    # Host/V25 labels are included so a Host can map pre-boundary evidence
    # without pretending they came from a guest response.
    "known_not_sent": "known_not_sent",
    "send_uncertain": "send_uncertain",
    # Identity entries make the mapping total over the four V25 labels.
    "responded_ok": "responded_ok",
    "responded_error": "responded_error",
}

# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------


def _fail(code: str, detail: str) -> None:
    raise HarnessProtocolError(code, detail)


def _require_map(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("invalid_type", f"{label} must be a map")
    return value


def _check_unknown_keys(value: Mapping[str, Any], allowed: frozenset[str], label: str) -> None:
    extra = set(value) - allowed
    if extra:
        _fail("unknown_field", f"{label} has unknown field(s): {', '.join(sorted(map(str, extra)))}")


def _require_keys(value: Mapping[str, Any], required: frozenset[str], label: str) -> None:
    missing = required - set(value)
    if missing:
        _fail("missing_field", f"{label} is missing field(s): {', '.join(sorted(missing))}")


def _coerce_bytes(value: Any, label: str) -> bytes:
    if not isinstance(value, (bytes, bytearray, memoryview)):
        _fail("invalid_type", f"{label} must be bytes")
    return bytes(value)


def _text_bytes(value: Any, label: str) -> bytes:
    if type(value) is not str:
        _fail("invalid_type", f"{label} must be text")
    try:
        return value.encode("utf-8", errors="strict")
    except UnicodeEncodeError:
        _fail("invalid_value", f"{label} is not valid UTF-8 text")
    raise AssertionError("unreachable")


def _require_uint(value: Any, label: str) -> int:
    if type(value) is not int:
        _fail("invalid_type", f"{label} must be an unsigned integer")
    if value < 0:
        _fail("invalid_type", f"{label} must be an unsigned integer")
    return value


def _require_bytes_field(value: Any, label: str) -> bytes:
    if type(value) is not bytes:
        _fail("invalid_type", f"{label} must be bytes")
    return value


# ---------------------------------------------------------------------------
# CBOR profile encoder/decoder
# ---------------------------------------------------------------------------


class CborMap:
    """Explicit map value with ordered/duplicate-aware pairs.

    Python ``dict`` cannot represent duplicate keys, so this small wrapper is
    provided for tests and callers that need to exercise encoder duplicate-key
    rejection.  Decoding always returns ordinary ``dict`` objects.
    """

    __slots__ = ("pairs",)

    def __init__(self, pairs: Iterable[tuple[str, Any]]) -> None:
        self.pairs = tuple(pairs)


def _encode_head(major: int, argument: int) -> bytes:
    if argument < 0 or argument > UINT64_MAX:
        _fail("invalid_value", "CBOR unsigned argument out of range")
    prefix = major << 5
    if argument < 24:
        return bytes([prefix | argument])
    if argument <= 0xFF:
        return bytes([prefix | 24, argument])
    if argument <= 0xFFFF:
        return bytes([prefix | 25]) + argument.to_bytes(2, "big")
    if argument <= 0xFFFFFFFF:
        return bytes([prefix | 26]) + argument.to_bytes(4, "big")
    return bytes([prefix | 27]) + argument.to_bytes(8, "big")


def _encode_value(value: Any, depth: int, nodes: list[int]) -> bytes:
    nodes[0] += 1
    if nodes[0] > MAX_NODES:
        _fail("node_limit_exceeded", "CBOR node limit exceeded")

    if type(value) is bool:
        return b"\xf5" if value else b"\xf4"
    if type(value) is int:
        if value < 0:
            _fail("invalid_type", "negative CBOR integer is not allowed")
        if value > UINT64_MAX:
            _fail("invalid_value", "CBOR unsigned integer out of range")
        return _encode_head(0, value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if len(raw) > MAX_DOCUMENT_BYTES:
            _fail("document_too_large", "CBOR byte string exceeds document limit")
        return _encode_head(2, len(raw)) + raw
    if type(value) is str:
        raw = _text_bytes(value, "CBOR text")
        if len(raw) > MAX_DOCUMENT_BYTES:
            _fail("document_too_large", "CBOR text string exceeds document limit")
        return _encode_head(3, len(raw)) + raw
    if type(value) in (list, tuple):
        new_depth = depth + 1
        if new_depth > MAX_DEPTH:
            _fail("depth_exceeded", "CBOR depth limit exceeded")
        parts = [_encode_head(4, len(value))]
        for item in value:
            parts.append(_encode_value(item, new_depth, nodes))
        return b"".join(parts)
    if isinstance(value, (CborMap, Mapping)):
        new_depth = depth + 1
        if new_depth > MAX_DEPTH:
            _fail("depth_exceeded", "CBOR depth limit exceeded")
        if isinstance(value, CborMap):
            pairs = value.pairs
        else:
            pairs = list(value.items())
        encoded_pairs: list[tuple[bytes, Any]] = []
        seen: set[bytes] = set()
        for pair in pairs:
            if not isinstance(pair, (tuple, list)) or len(pair) != 2:
                _fail("invalid_type", "CBOR map entry must be a key/value pair")
            key, item = pair
            if type(key) is not str:
                _fail("invalid_type", "CBOR map key must be text")
            key_bytes = _encode_value(key, new_depth, nodes)
            if key_bytes in seen:
                _fail("duplicate_key", "duplicate CBOR map key")
            seen.add(key_bytes)
            encoded_pairs.append((key_bytes, item))
        encoded_pairs.sort(key=lambda entry: (len(entry[0]), entry[0]))
        parts = [_encode_head(5, len(encoded_pairs))]
        for key_bytes, item in encoded_pairs:
            parts.append(key_bytes)
            parts.append(_encode_value(item, new_depth, nodes))
        return b"".join(parts)
    _fail("invalid_type", "unsupported CBOR value type")
    raise AssertionError("unreachable")


def encode_cbor(value: Any) -> bytes:
    """Encode a supported value into deterministic CBOR bytes."""

    raw = _encode_value(value, 0, [0])
    if len(raw) > MAX_DOCUMENT_BYTES:
        _fail("document_too_large", "CBOR document exceeds 1 MiB")
    return raw


class _Decoder:
    __slots__ = ("data", "pos", "nodes")

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.pos = 0
        self.nodes = 0

    def _need(self, count: int) -> None:
        if count < 0 or count > len(self.data) - self.pos:
            _fail("malformed_cbor", "truncated CBOR item")

    def _read_argument(self, ai: int) -> int:
        if ai < 24:
            return ai
        if ai == 24:
            self._need(1)
            value = self.data[self.pos]
            self.pos += 1
            if value < 24:
                _fail("noncanonical_cbor", "non-shortest CBOR integer or length")
            return value
        if ai == 25:
            self._need(2)
            value = int.from_bytes(self.data[self.pos:self.pos + 2], "big")
            self.pos += 2
            if value < 256:
                _fail("noncanonical_cbor", "non-shortest CBOR integer or length")
            return value
        if ai == 26:
            self._need(4)
            value = int.from_bytes(self.data[self.pos:self.pos + 4], "big")
            self.pos += 4
            if value < 65_536:
                _fail("noncanonical_cbor", "non-shortest CBOR integer or length")
            return value
        if ai == 27:
            self._need(8)
            value = int.from_bytes(self.data[self.pos:self.pos + 8], "big")
            self.pos += 8
            if value < 0x1_0000_0000:
                _fail("noncanonical_cbor", "non-shortest CBOR integer or length")
            return value
        if ai in (28, 29, 30):
            _fail("malformed_cbor", "reserved CBOR additional information")
        _fail("malformed_cbor", "invalid CBOR additional information")
        raise AssertionError("unreachable")

    def item(self, depth: int) -> Any:
        self.nodes += 1
        if self.nodes > MAX_NODES:
            _fail("node_limit_exceeded", "CBOR node limit exceeded")
        if self.pos >= len(self.data):
            _fail("malformed_cbor", "truncated CBOR item")
        initial = self.data[self.pos]
        self.pos += 1
        major = initial >> 5
        ai = initial & 0x1F

        if major == 0:
            if ai == 31:
                _fail("malformed_cbor", "indefinite integer")
            return self._read_argument(ai)

        if major == 1:
            if ai == 31:
                _fail("malformed_cbor", "indefinite integer")
            self._read_argument(ai)
            _fail("invalid_type", "negative CBOR integer is not allowed")
            raise AssertionError("unreachable")

        if major == 2:
            if ai == 31:
                _fail("noncanonical_cbor", "indefinite-length CBOR item")
            length = self._read_argument(ai)
            self._need(length)
            payload = self.data[self.pos:self.pos + length]
            self.pos += length
            return payload

        if major == 3:
            if ai == 31:
                _fail("noncanonical_cbor", "indefinite-length CBOR item")
            length = self._read_argument(ai)
            self._need(length)
            payload = self.data[self.pos:self.pos + length]
            self.pos += length
            try:
                return payload.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                _fail("malformed_cbor", "invalid UTF-8 in CBOR text")
                raise AssertionError("unreachable")

        if major == 4:
            if ai == 31:
                _fail("noncanonical_cbor", "indefinite-length CBOR item")
            count = self._read_argument(ai)
            new_depth = depth + 1
            if new_depth > MAX_DEPTH:
                _fail("depth_exceeded", "CBOR depth limit exceeded")
            if self.nodes + count > MAX_NODES:
                _fail("node_limit_exceeded", "CBOR node limit exceeded")
            if count > len(self.data) - self.pos:
                _fail("malformed_cbor", "truncated CBOR array")
            return [self.item(new_depth) for _ in range(count)]

        if major == 5:
            if ai == 31:
                _fail("noncanonical_cbor", "indefinite-length CBOR item")
            count = self._read_argument(ai)
            new_depth = depth + 1
            if new_depth > MAX_DEPTH:
                _fail("depth_exceeded", "CBOR depth limit exceeded")
            if self.nodes + 2 * count > MAX_NODES:
                _fail("node_limit_exceeded", "CBOR node limit exceeded")
            if 2 * count > len(self.data) - self.pos:
                _fail("malformed_cbor", "truncated CBOR map")
            result: dict[str, Any] = {}
            seen: set[bytes] = set()
            previous: bytes | None = None
            for _ in range(count):
                key_start = self.pos
                key = self.item(new_depth)
                key_end = self.pos
                key_bytes = self.data[key_start:key_end]
                if type(key) is not str:
                    _fail("malformed_cbor", "CBOR map key must be text")
                if key_bytes in seen:
                    _fail("duplicate_key", "duplicate CBOR map key")
                if previous is not None and key_bytes < previous:
                    _fail("noncanonical_cbor", "non-canonical CBOR map key order")
                seen.add(key_bytes)
                previous = key_bytes
                result[key] = self.item(new_depth)
            return result

        if major == 6:
            _fail("malformed_cbor", "CBOR tags are not allowed")

        # major == 7
        if ai == 20:
            return False
        if ai == 21:
            return True
        if ai == 22:
            _fail("invalid_type", "CBOR null is not allowed")
        if ai in (25, 26, 27):
            _fail("malformed_cbor", "CBOR floating-point values are not allowed")
        if ai == 23:
            _fail("malformed_cbor", "CBOR undefined is not allowed")
        if ai == 24:
            _fail("malformed_cbor", "CBOR simple values are not allowed")
        if ai == 31:
            _fail("malformed_cbor", "CBOR break is not allowed")
        if ai in (28, 29, 30):
            _fail("malformed_cbor", "reserved CBOR additional information")
        _fail("malformed_cbor", "CBOR simple values are not allowed")
        raise AssertionError("unreachable")


def decode_cbor(data: bytes | bytearray | memoryview) -> Any:
    """Decode exactly one canonical CBOR item under the Harness profile."""

    raw = _coerce_bytes(data, "CBOR document")
    if len(raw) > MAX_DOCUMENT_BYTES:
        _fail("document_too_large", "CBOR document exceeds 1 MiB")
    if not raw:
        _fail("malformed_cbor", "empty CBOR document")
    decoder = _Decoder(raw)
    value = decoder.item(0)
    if decoder.pos != len(raw):
        _fail("trailing_bytes", "trailing bytes after CBOR item")
    return value


# Convenience aliases for callers that name the codec by its protocol role.
cbor_encode = encode_cbor
cbor_decode = decode_cbor


# ---------------------------------------------------------------------------
# Scalar validators (HC section 5.9)
# ---------------------------------------------------------------------------


def validate_uuid_text(value: Any, *, label: str = "uuid", nonzero: bool = False) -> str:
    if type(value) is not str:
        _fail("invalid_type", f"{label} must be text")
    if _UUID_RE.fullmatch(value) is None:
        _fail("invalid_value", f"{label} is not a lowercase canonical UUID")
    if nonzero and value == ZERO_UUID:
        _fail("invalid_value", f"{label} must not be the zero UUID")
    return value


def validate_digest_hex(value: Any, *, label: str = "digest") -> str:
    if type(value) is not str:
        _fail("invalid_type", f"{label} must be text")
    if _DIGEST_RE.fullmatch(value) is None:
        _fail("invalid_value", f"{label} is not a lowercase 64-hex digest")
    return value


def validate_uint53(value: Any, *, label: str = "uint53") -> int:
    number = _require_uint(value, label)
    if number > UINT53_MAX:
        _fail("invalid_value", f"{label} exceeds Uint53")
    return number


def validate_positive53(value: Any, *, label: str = "positive53") -> int:
    number = _require_uint(value, label)
    if number == 0 or number > UINT53_MAX:
        _fail("invalid_value", f"{label} is not a positive Uint53")
    return number


def validate_key_text(value: Any) -> str:
    raw = _text_bytes(value, "call.key")
    if not 1 <= len(raw) <= MAX_KEY_TEXT_BYTES:
        _fail("invalid_value", "call.key must be 1..256 UTF-8 bytes")
    if any(unicodedata.category(char) == "Cc" for char in value):
        _fail("invalid_value", "call.key contains a control character")
    stripped = value.strip()
    if not stripped or stripped != value:
        _fail("invalid_value", "call.key must be non-whitespace without leading/trailing whitespace")
    return value


def validate_op_text(value: Any) -> str:
    raw = _text_bytes(value, "call.op")
    if not 1 <= len(raw) <= MAX_OP_TEXT_BYTES:
        _fail("invalid_value", "call.op must be 1..128 UTF-8 bytes")
    return value


def validate_abi_text(value: Any) -> str:
    raw = _text_bytes(value, "harness.abi_version")
    if not 1 <= len(raw) <= MAX_ABI_TEXT_BYTES:
        _fail("invalid_value", "harness.abi_version must be 1..256 UTF-8 bytes")
    if value not in ABI_VERSIONS:
        _fail("invalid_value", "harness.abi_version is not an approved ABI")
    return value


def validate_detail_text(value: Any) -> str:
    raw = _text_bytes(value, "error.detail")
    if len(raw) > MAX_DETAIL_TEXT_BYTES:
        _fail("invalid_value", "error.detail exceeds 1,024 UTF-8 bytes")
    return value


def validate_state_bytes(value: Any) -> bytes:
    raw = _require_bytes_field(value, "state.bytes")
    if len(raw) > MAX_STATE_BYTES:
        _fail("state_too_large", "state.bytes exceeds 65,536 bytes")
    return raw


def validate_payload_bytes(value: Any, *, label: str = "call.input") -> bytes:
    raw = _require_bytes_field(value, label)
    if len(raw) > MAX_DOCUMENT_BYTES:
        _fail("document_too_large", f"{label} exceeds the 1 MiB document limit")
    return raw


# ---------------------------------------------------------------------------
# Request schema (HC section 5)
# ---------------------------------------------------------------------------


def validate_kind(value: Any) -> str:
    if type(value) is not str:
        _fail("invalid_type", "kind must be text")
    if value not in REQUEST_KINDS:
        _fail("invalid_kind", "unknown Harness request kind")
    return value


def validate_version(value: Any) -> int:
    version = _require_uint(value, "v")
    if version != ENVELOPE_VERSION:
        _fail("unsupported_version", "unsupported Harness envelope version")
    return version


def validate_harness(value: Any) -> dict[str, Any]:
    doc = _require_map(value, "harness")
    _check_unknown_keys(doc, HARNESS_KEYS, "harness")
    _require_keys(doc, HARNESS_REQUIRED_KEYS, "harness")
    abi_version = validate_abi_text(doc["abi_version"])
    artifact = doc["logical_artifact_id"]
    if type(artifact) is not str:
        _fail("invalid_type", "harness.logical_artifact_id must be text")
    if abi_version == S1_ABI_VERSION:
        if "build_id" not in doc:
            _fail("missing_field", "harness is missing field(s): build_id")
        validate_uuid_text(artifact, label="harness.logical_artifact_id")
        validate_uuid_text(doc["build_id"], label="harness.build_id")
    else:
        if "build_id" in doc:
            _fail("invalid_value", "harness.build_id is forbidden for S3")
        if _UUID_RE.fullmatch(artifact) is None and _DIGEST_RE.fullmatch(artifact) is None:
            _fail("invalid_value", "S3 harness.logical_artifact_id must be a UUID or digest")
    return doc


def validate_assoc(value: Any) -> dict[str, Any]:
    doc = _require_map(value, "assoc")
    _check_unknown_keys(doc, ASSOC_KEYS, "assoc")
    _require_keys(doc, ASSOC_REQUIRED_KEYS, "assoc")
    validate_uuid_text(doc["harness_attempt_id"], label="assoc.harness_attempt_id")
    validate_uuid_text(doc["effect_id"], label="assoc.effect_id", nonzero=True)
    validate_uuid_text(doc["episode_id"], label="assoc.episode_id")
    validate_uuid_text(doc["fiber_id"], label="assoc.fiber_id")
    attempt = validate_positive53(doc["attempt"], label="assoc.attempt")
    fence = validate_uint53(doc["fence"], label="assoc.fence")
    if fence > attempt:
        _fail("invalid_value", "assoc.fence must not exceed assoc.attempt")
    has_run = "run_id" in doc
    has_generation = "generation" in doc
    if has_run != has_generation:
        _fail("invalid_value", "assoc.run_id and assoc.generation must appear together")
    if has_run:
        validate_uuid_text(doc["run_id"], label="assoc.run_id")
        validate_uint53(doc["generation"], label="assoc.generation")
    return doc


def validate_budget(value: Any) -> dict[str, Any]:
    doc = _require_map(value, "budget")
    _check_unknown_keys(doc, BUDGET_KEYS, "budget")
    _require_keys(doc, BUDGET_KEYS, "budget")

    depth = _require_uint(doc["depth"], "budget.depth")
    if depth != BUDGET_DEPTH:
        _fail("invalid_value", "budget.depth must be exactly 1")

    fuel = _require_uint(doc["fuel"], "budget.fuel")
    if fuel < 1:
        _fail("invalid_value", "budget.fuel must be at least 1")
    if fuel > MAX_FUEL:
        _fail("budget_exceeded", "budget.fuel exceeds the frozen ceiling")

    input_bytes = _require_uint(doc["input_bytes"], "budget.input_bytes")
    if input_bytes < 1:
        _fail("invalid_value", "budget.input_bytes must be at least 1")
    if input_bytes > MAX_INPUT_BYTES:
        _fail("budget_exceeded", "budget.input_bytes exceeds the frozen ceiling")

    memory_bytes = _require_uint(doc["memory_bytes"], "budget.memory_bytes")
    if memory_bytes < 1:
        _fail("invalid_value", "budget.memory_bytes must be at least 1")
    if memory_bytes > MAX_MEMORY_BYTES:
        _fail("budget_exceeded", "budget.memory_bytes exceeds the frozen ceiling")

    output_bytes = _require_uint(doc["output_bytes"], "budget.output_bytes")
    if output_bytes < 1:
        _fail("invalid_value", "budget.output_bytes must be at least 1")
    if output_bytes > MAX_OUTPUT_BYTES:
        _fail("budget_exceeded", "budget.output_bytes exceeds the frozen ceiling")

    table_elements = _require_uint(doc["table_elements"], "budget.table_elements")
    if table_elements > MAX_TABLE_ELEMENTS:
        _fail("budget_exceeded", "budget.table_elements exceeds the frozen ceiling")
    return doc


def _validate_op_for_kind(op: str, kind: str) -> None:
    if kind == "dispatch":
        # The frozen handler operation set is a gateway/admission concern.
        # The protocol only requires a non-empty OpText for dispatch.
        return
    if op not in KIND_OPS[kind]:
        _fail("invalid_value", f"call.op is not allowed for kind {kind}")


def validate_call(value: Any, *, kind: str) -> dict[str, Any]:
    doc = _require_map(value, "call")
    _check_unknown_keys(doc, CALL_KEYS, "call")
    _require_keys(doc, CALL_REQUIRED_KEYS, "call")
    validate_key_text(doc["key"])
    op = validate_op_text(doc["op"])
    _validate_op_for_kind(op, kind)
    validate_payload_bytes(doc["input"], label="call.input")
    validate_budget(doc["budget"])
    return doc


def validate_state(value: Any) -> dict[str, Any]:
    doc = _require_map(value, "state")
    _check_unknown_keys(doc, STATE_KEYS, "state")
    _require_keys(doc, STATE_KEYS, "state")
    validate_uint53(doc["revision"], label="state.revision")
    validate_state_bytes(doc["bytes"])
    return doc


def validate_expect(value: Any) -> dict[str, Any]:
    doc = _require_map(value, "expect")
    _check_unknown_keys(doc, EXPECT_KEYS, "expect")
    _require_keys(doc, EXPECT_KEYS, "expect")
    version = _require_uint(doc["output_schema_version"], "expect.output_schema_version")
    if version != OUTPUT_SCHEMA_VERSION:
        _fail("unsupported_version", "unsupported output schema version")
    return doc


def _validate_request_fields(value: Any) -> dict[str, Any]:
    doc = _require_map(value, "request")
    _check_unknown_keys(doc, REQUEST_KEYS, "request")
    if "v" in doc:
        validate_version(doc["v"])
    _require_keys(doc, REQUEST_REQUIRED_KEYS, "request")
    kind = validate_kind(doc["kind"])
    validate_harness(doc["harness"])
    validate_assoc(doc["assoc"])
    validate_call(doc["call"], kind=kind)
    if "state" in doc:
        validate_state(doc["state"])
    validate_expect(doc["expect"])
    return doc


def _check_request_sizes(doc: dict[str, Any], raw_len: int) -> None:
    if raw_len > MAX_DOCUMENT_BYTES:
        _fail("document_too_large", "request document exceeds 1 MiB")
    budget = doc["call"]["budget"]
    input_budget = budget["input_bytes"]
    state = doc.get("state")
    if state is not None and len(state["bytes"]) > input_budget:
        _fail("budget_exceeded", "state bytes exceed budget.input_bytes")
    if len(doc["call"]["input"]) > input_budget:
        _fail("input_too_large", "call.input exceeds budget.input_bytes")
    if raw_len > input_budget:
        _fail("input_too_large", "request document exceeds budget.input_bytes")


def validate_request(value: Any) -> dict[str, Any]:
    """Validate a decoded Harness request and its encoded size/budget."""

    doc = _validate_request_fields(value)
    raw = encode_cbor(doc)
    _check_request_sizes(doc, len(raw))
    return doc


def encode_request(value: Any) -> bytes:
    """Validate and canonically encode a Harness request."""

    doc = _validate_request_fields(value)
    raw = encode_cbor(doc)
    _check_request_sizes(doc, len(raw))
    return raw


def decode_request(data: bytes | bytearray | memoryview) -> dict[str, Any]:
    """Decode and validate a canonical Harness request document."""

    raw = _coerce_bytes(data, "request document")
    value = decode_cbor(raw)
    doc = _validate_request_fields(value)
    _check_request_sizes(doc, len(raw))
    return doc


# ---------------------------------------------------------------------------
# Response schema (HC sections 5.7, 5.8, 7.2)
# ---------------------------------------------------------------------------


def validate_disposition(value: Any) -> str:
    if type(value) is not str:
        _fail("invalid_type", "disposition must be text")
    if value not in DISPOSITIONS:
        _fail("invalid_value", "unknown response disposition")
    return value


def validate_error(value: Any, *, disposition: str, kind: str | None = None) -> dict[str, Any]:
    doc = _require_map(value, "error")
    _check_unknown_keys(doc, ERROR_KEYS, "error")
    _require_keys(doc, ERROR_KEYS, "error")
    code = doc["code"]
    if type(code) is not str:
        _fail("invalid_type", "error.code must be text")
    allowed = GUEST_ERROR_CODES_BY_DISPOSITION.get(disposition, frozenset())
    if code not in allowed:
        _fail("invalid_response", "error.code is not allowed for this disposition")
    if code == "inverse_failed" and kind not in (None, "inverse"):
        _fail("invalid_response", "error.code inverse_failed is only allowed for inverse")
    if code == "teardown_failed" and kind not in (None, "teardown"):
        _fail("invalid_response", "error.code teardown_failed is only allowed for teardown")
    validate_detail_text(doc["detail"])
    return doc


def validate_usage(value: Any) -> dict[str, Any]:
    doc = _require_map(value, "usage")
    _check_unknown_keys(doc, USAGE_KEYS, "usage")
    _require_keys(doc, USAGE_KEYS, "usage")
    validate_uint53(doc["fuel_consumed"], label="usage.fuel_consumed")
    validate_uint53(doc["wall_ms"], label="usage.wall_ms")
    return doc


def validate_inverse_hint(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        _fail("invalid_inverse_hint", "inverse_hint must be a single-key map")
    if set(value) != INVERSE_HINT_KEYS:
        _fail("invalid_inverse_hint", "inverse_hint must contain exactly the op key")
    op = value["op"]
    if type(op) is not str or op not in INVERSE_OPS:
        _fail("invalid_inverse_hint", "inverse_hint.op is not a closed inverse operation")
    return value


def _validate_response_fields(
    value: Any,
    *,
    kind: str | None,
    request_state_revision: int | None,
) -> dict[str, Any]:
    doc = _require_map(value, "response")
    _check_unknown_keys(doc, RESPONSE_KEYS, "response")
    if "v" in doc:
        validate_version(doc["v"])
    _require_keys(doc, RESPONSE_REQUIRED_KEYS, "response")
    if kind is not None:
        validate_kind(kind)
    if request_state_revision is not None:
        validate_uint53(request_state_revision, label="request_state_revision")
    disposition = validate_disposition(doc["disposition"])

    if disposition == "ok":
        if "error" in doc:
            _fail("invalid_response", "ok response must not carry error")
        if "output" not in doc:
            _fail("invalid_response", "ok response must carry output")
    else:
        if "output" in doc:
            _fail("invalid_response", "non-ok response must not carry output")
        if "state" in doc:
            _fail("invalid_response", "non-ok response must not carry state")
        if "inverse_hint" in doc:
            _fail("invalid_response", "non-ok response must not carry inverse_hint")
        if "error" not in doc:
            _fail("invalid_response", "non-ok response must carry error")

    if "state" in doc:
        if disposition != "ok" or kind not in (None, "dispatch"):
            _fail("invalid_response", "response state is only allowed for successful dispatch")
    if "inverse_hint" in doc:
        if disposition != "ok" or kind not in (None, "dispatch"):
            _fail("invalid_response", "inverse_hint is only allowed for successful dispatch")

    if "output" in doc:
        output = validate_payload_bytes(doc["output"], label="output")
        if kind in ("inverse", "teardown") and disposition == "ok" and len(output) != 0:
            _fail("invalid_response", "inverse/teardown success output must be zero length")

    if "state" in doc:
        validate_state(doc["state"])
        if request_state_revision is not None and doc["state"]["revision"] != request_state_revision:
            _fail("invalid_response", "response state revision does not match request revision")

    if "error" in doc:
        validate_error(doc["error"], disposition=disposition, kind=kind)

    if "usage" in doc:
        validate_usage(doc["usage"])

    if "inverse_hint" in doc:
        validate_inverse_hint(doc["inverse_hint"])

    return doc


def _validate_output_budget(output_budget: Any) -> int | None:
    if output_budget is None:
        return None
    budget = _require_uint(output_budget, "output_budget")
    if not 1 <= budget <= MAX_OUTPUT_BYTES:
        _fail("invalid_value", "output_budget must be within 1..1,048,576")
    return budget


def _check_response_sizes(doc: dict[str, Any], raw_len: int, output_budget: int | None) -> None:
    if raw_len > MAX_DOCUMENT_BYTES:
        _fail("document_too_large", "response document exceeds 1 MiB")
    if output_budget is not None and raw_len > output_budget:
        _fail("output_too_large", "response document exceeds budget.output_bytes")


def _run_output_validator(
    doc: dict[str, Any],
    *,
    kind: str | None,
    output_validator: Callable[[bytes, str | None], bool] | None,
) -> None:
    if output_validator is None or doc["disposition"] != "ok":
        return
    if not callable(output_validator):
        _fail("invalid_type", "output_validator must be callable")
    if not output_validator(doc["output"], kind):
        _fail("output_schema_mismatch", "output rejected by the business output schema")


def validate_response(
    value: Any,
    *,
    kind: str | None = None,
    request_state_revision: int | None = None,
    output_budget: int | None = None,
    output_validator: Callable[[bytes, str | None], bool] | None = None,
) -> dict[str, Any]:
    """Validate a decoded Harness response and its encoded size/budget."""

    budget = _validate_output_budget(output_budget)
    doc = _validate_response_fields(
        value, kind=kind, request_state_revision=request_state_revision,
    )
    raw = encode_cbor(doc)
    _check_response_sizes(doc, len(raw), budget)
    _run_output_validator(doc, kind=kind, output_validator=output_validator)
    return doc


def encode_response(
    value: Any,
    *,
    kind: str | None = None,
    request_state_revision: int | None = None,
    output_budget: int | None = None,
    output_validator: Callable[[bytes, str | None], bool] | None = None,
) -> bytes:
    """Validate and canonically encode a Harness response."""

    budget = _validate_output_budget(output_budget)
    doc = _validate_response_fields(
        value, kind=kind, request_state_revision=request_state_revision,
    )
    raw = encode_cbor(doc)
    _check_response_sizes(doc, len(raw), budget)
    _run_output_validator(doc, kind=kind, output_validator=output_validator)
    return raw


def decode_response(
    data: bytes | bytearray | memoryview,
    *,
    kind: str | None = None,
    request_state_revision: int | None = None,
    output_budget: int | None = None,
    output_validator: Callable[[bytes, str | None], bool] | None = None,
) -> dict[str, Any]:
    """Decode and validate a canonical Harness response document."""

    budget = _validate_output_budget(output_budget)
    raw = _coerce_bytes(data, "response document")
    value = decode_cbor(raw)
    doc = _validate_response_fields(
        value, kind=kind, request_state_revision=request_state_revision,
    )
    _check_response_sizes(doc, len(raw), budget)
    _run_output_validator(doc, kind=kind, output_validator=output_validator)
    return doc


# ---------------------------------------------------------------------------
# Digest helpers
# ---------------------------------------------------------------------------


def domain_digest(domain: str, data: bytes | bytearray | memoryview) -> str:
    """Compute SHA-256(domain_prefix + data) as lowercase hex."""

    prefix = DIGEST_DOMAIN_PREFIXES.get(domain)
    if prefix is None:
        _fail("invalid_value", f"unknown digest domain: {domain!r}")
    raw = _coerce_bytes(data, "digest data")
    return hashlib.sha256(prefix + raw).hexdigest()


def _mapping_or_bytes(value: Any, label: str) -> bytes:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value)
    if isinstance(value, Mapping):
        try:
            return canonical_json_bytes(dict(value))
        except (TypeError, ValueError, RecursionError) as exc:
            _fail("invalid_value", f"{label} object is not canonical JSON: {exc}")
    _fail("invalid_type", f"{label} digest input must be bytes or a mapping")
    raise AssertionError("unreachable")


def request_digest(data: bytes | bytearray | memoryview) -> str:
    return domain_digest("request", data)


def response_digest(data: bytes | bytearray | memoryview) -> str:
    return domain_digest("response", data)


def input_digest(data: bytes | bytearray | memoryview) -> str:
    return domain_digest("input", data)


def output_digest(data: bytes | bytearray | memoryview) -> str:
    return domain_digest("output", data)


def state_digest(data: bytes | bytearray | memoryview) -> str:
    return domain_digest("state", data)


def binding_digest(value: bytes | bytearray | memoryview | Mapping[str, Any]) -> str:
    return domain_digest("binding", _mapping_or_bytes(value, "binding"))


def budget_digest(value: bytes | bytearray | memoryview | Mapping[str, Any]) -> str:
    return domain_digest("budget", _mapping_or_bytes(value, "budget"))


def snapshot_binding_digest(value: bytes | bytearray | memoryview | Mapping[str, Any]) -> str:
    return domain_digest("snapshot-binding", _mapping_or_bytes(value, "snapshot_binding"))


# ---------------------------------------------------------------------------
# Disposition mapping and ExecutionResult helper
# ---------------------------------------------------------------------------


def disposition_to_v25(disposition: str) -> str:
    """Map a guest disposition (or Host/V25 label) to the V25 four-label set."""

    if disposition not in DISPOSITION_TO_V25:
        _fail("invalid_value", f"unknown disposition: {disposition!r}")
    label = DISPOSITION_TO_V25[disposition]
    if label not in V25_LABELS:
        raise ValueError(f"mapping produced an unknown V25 label: {label}")
    return label


def to_execution_result(
    response: Mapping[str, Any],
    *,
    kind: str | None = None,
    request_state_revision: int | None = None,
    output_budget: int | None = None,
    output_validator: Callable[[bytes, str | None], bool] | None = None,
    value: Any = None,
    output_decoder: Callable[[bytes, str | None], Any] | None = None,
    cleanup: str | None = None,
    residual_debt: Mapping[str, Any] | None = None,
    wall_ms: int | None = None,
) -> ExecutionResult:
    """Convert a validated Harness response into the existing V25 result type.

    This helper never imports or calls the worker.  Per HC section 5.7, raw
    ``output`` bytes are never placed directly into ``ExecutionResult.value``:
    the caller must pass the decoded business value via ``value`` or an
    ``output_decoder(output, kind)`` callback (for example, a tool/listener
    schema adapter).  Unknown outcomes map to ``send_uncertain`` with
    conservative cleanup/debt defaults; callers may override those fields.
    """

    doc = validate_response(
        response,
        kind=kind,
        request_state_revision=request_state_revision,
        output_budget=output_budget,
        output_validator=output_validator,
    )
    disposition = doc["disposition"]
    label = disposition_to_v25(disposition)
    if output_decoder is not None:
        if value is not None:
            _fail("invalid_value", "value and output_decoder are mutually exclusive")
        if not callable(output_decoder):
            _fail("invalid_type", "output_decoder must be callable")
        if disposition == "ok":
            value = output_decoder(doc["output"], kind)
    error = doc.get("error")
    if wall_ms is None:
        usage = doc.get("usage")
        wall_ms = usage["wall_ms"] if usage is not None else 0
    else:
        validate_uint53(wall_ms, label="wall_ms")
    if cleanup is None:
        cleanup = "unknown" if disposition == "unknown" else "complete"
    if cleanup not in CLEANUP_STATES:
        _fail("invalid_value", "cleanup must be complete, pending, or unknown")
    if residual_debt is None and disposition == "unknown":
        residual_debt = {"reason": "harness_unknown"}
    return ExecutionResult(
        label,
        value=value,
        error=error,
        cleanup=cleanup,
        residual_debt=residual_debt,
        wall_ms=wall_ms,
    )


__all__ = [
    "PROTOCOL_ID",
    "CBOR_PROFILE_ID",
    "ENVELOPE_VERSION",
    "OUTPUT_SCHEMA_VERSION",
    "S1_ABI_VERSION",
    "S3_ABI_VERSION",
    "ABI_VERSIONS",
    "REQUEST_KINDS",
    "DISPOSITIONS",
    "INVERSE_OPS",
    "KIND_OPS",
    "CLOSED_OPS",
    "MAX_DOCUMENT_BYTES",
    "MAX_DEPTH",
    "MAX_NODES",
    "MAX_STATE_BYTES",
    "MAX_KEY_TEXT_BYTES",
    "MAX_OP_TEXT_BYTES",
    "MAX_ABI_TEXT_BYTES",
    "MAX_DETAIL_TEXT_BYTES",
    "UINT53_MAX",
    "BUDGET_DEPTH",
    "MAX_FUEL",
    "MAX_INPUT_BYTES",
    "MAX_MEMORY_BYTES",
    "MAX_OUTPUT_BYTES",
    "MAX_TABLE_ELEMENTS",
    "REQUEST_REQUIRED_KEYS",
    "REQUEST_OPTIONAL_KEYS",
    "REQUEST_KEYS",
    "HARNESS_KEYS",
    "ASSOC_KEYS",
    "CALL_KEYS",
    "BUDGET_KEYS",
    "STATE_KEYS",
    "EXPECT_KEYS",
    "RESPONSE_REQUIRED_KEYS",
    "RESPONSE_OPTIONAL_KEYS",
    "RESPONSE_KEYS",
    "ERROR_KEYS",
    "USAGE_KEYS",
    "INVERSE_HINT_KEYS",
    "ZERO_UUID",
    "CODEC_ERROR_CODES",
    "SCHEMA_ERROR_CODES",
    "RESOURCE_ERROR_CODES",
    "ADMISSION_ERROR_CODES",
    "OUTPUT_ERROR_CODES",
    "GUEST_ERROR_CODES_BY_DISPOSITION",
    "GUEST_ERROR_CODES",
    "AUTHORITY_ERROR_CODES",
    "EXECUTION_ERROR_CODES",
    "ALL_ERROR_CODES",
    "MALFORMED_CBOR",
    "NONCANONICAL_CBOR",
    "DUPLICATE_KEY",
    "TRAILING_BYTES",
    "UNKNOWN_FIELD",
    "MISSING_FIELD",
    "INVALID_TYPE",
    "INVALID_VALUE",
    "UNSUPPORTED_VERSION",
    "INVALID_KIND",
    "DOCUMENT_TOO_LARGE",
    "DEPTH_EXCEEDED",
    "NODE_LIMIT_EXCEEDED",
    "INPUT_TOO_LARGE",
    "OUTPUT_TOO_LARGE",
    "STATE_TOO_LARGE",
    "BUDGET_EXCEEDED",
    "ASSOCIATION_UNVERIFIED",
    "PIN_MISMATCH",
    "ARTIFACT_MISMATCH",
    "OPERATION_NOT_ALLOWED",
    "PROFILE_NOT_ADMITTED",
    "INVALID_RESPONSE",
    "OUTPUT_SCHEMA_MISMATCH",
    "INVALID_INVERSE_HINT",
    "HarnessProtocolError",
    "DIGEST_DOMAIN_PREFIXES",
    "DIGEST_DOMAINS",
    "V25_LABELS",
    "DISPOSITION_TO_V25",
    "CborMap",
    "encode_cbor",
    "decode_cbor",
    "cbor_encode",
    "cbor_decode",
    "validate_uuid_text",
    "validate_digest_hex",
    "validate_uint53",
    "validate_positive53",
    "validate_key_text",
    "validate_op_text",
    "validate_abi_text",
    "validate_detail_text",
    "validate_state_bytes",
    "validate_payload_bytes",
    "validate_kind",
    "validate_version",
    "validate_harness",
    "validate_assoc",
    "validate_budget",
    "validate_call",
    "validate_state",
    "validate_expect",
    "validate_disposition",
    "validate_error",
    "validate_usage",
    "validate_inverse_hint",
    "validate_request",
    "encode_request",
    "decode_request",
    "validate_response",
    "encode_response",
    "decode_response",
    "domain_digest",
    "request_digest",
    "response_digest",
    "input_digest",
    "output_digest",
    "state_digest",
    "binding_digest",
    "budget_digest",
    "snapshot_binding_digest",
    "disposition_to_v25",
    "to_execution_result",
]
