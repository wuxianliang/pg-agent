"""V29 G8-S S1/S2: closed wire contract for the model-text append entrypoint.

This module owns the *client half* of the frozen ``v29-append-model-text/v1``
contract implemented by migration step 29
(``v29_cordis.append_model_text(bytea)``).  It performs no I/O, opens no
connection and never touches the database: it only validates values and encodes
the exact canonical request bytes the SQL entrypoint demands.

Frozen facts (must match ``v29/cordis/schema_v11_model_text.sql``)
-----------------------------------------------------------------

* Request keys are the closed set
  ``{schema, v, run_id, effect_id, claim, message_id, delta_index, payload_ref}``
  with ``schema="v29-append-model-text/v1"``, ``v=1``,
  ``claim={attempt, fence, owner}``, ``payload_ref={sha256, byte_length}``.
* ``stream_id`` and the producer identity are derived, never self-reported:
  ``stream_id = model:<effect_id>`` and
  ``producer_id = model:<effect_id>:<attempt>:<fence>``.  ``message_id`` is the
  service-derived model message identity and must equal ``effect_id``; a request
  that names any other message is refused before any database traffic.
* ``delta_index`` starts at 1 and increases by exactly one per producer
  incantation; the server CAS is authoritative and this module models the same
  window locally (:mod:`v29.streams.producer`).
* The response keys are the closed set
  ``{v, disposition, event_id, global_seq, delta_index}`` with
  ``disposition ∈ {committed, replay, conflict, gap, sealed, refused}``.
  ``event_id``/``global_seq``/``delta_index`` are only non-null for
  ``committed`` and ``replay``.
* Only a reference is carried.  Exact UTF-8 text bytes are R2, live outside the
  database, and are identified by ``sha256`` plus ``byte_length`` only; this
  module rejects any attempt to smuggle text or reasoning into the request.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from dataclasses import dataclass
from typing import Any, Mapping

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.contracts.errors import CanonicalJSONError

SCHEMA = "v29-append-model-text/v1"
REQUEST_VERSION = 1
EVENT_KIND = "model_text_chunk/v1"
EVENT_SCHEMA_ID = "v29-model-text-chunk-v1"
R2_REF_PREFIX = "sha256:"
STREAM_ID_PREFIX = "model:"
PRODUCER_IDENTITY_KIND = "model_effect"
MAX_CHUNK_BYTES = 16384
MAX_REQUEST_BYTES = 16384

REQUEST_KEYS = frozenset(
    {"schema", "v", "run_id", "effect_id", "claim", "message_id", "delta_index", "payload_ref"}
)
CLAIM_KEYS = frozenset({"attempt", "fence", "owner"})
PAYLOAD_REF_KEYS = frozenset({"sha256", "byte_length"})
EVENT_PAYLOAD_KEYS = frozenset(
    {"v", "run_id", "effect_id", "attempt", "fence", "message_id", "delta_index", "payload_ref"}
)
RESPONSE_KEYS = frozenset({"v", "disposition", "event_id", "global_seq", "delta_index"})
DISPOSITIONS = frozenset({"committed", "replay", "conflict", "gap", "sealed", "refused"})
ACCEPTED_DISPOSITIONS = frozenset({"committed", "replay"})
REJECTED_DISPOSITIONS = frozenset({"conflict", "gap", "sealed", "refused"})
MAX_BIGINT = 2**63 - 1
MAX_OWNER_LENGTH = 128

_UUID_TEXT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


class ModelTextContractError(ValueError):
    """A model-text value violates the frozen append contract."""


class ModelTextRequestError(ModelTextContractError):
    """The request document or one of its fields is not contract-shaped."""


class ModelTextResponseError(ModelTextContractError):
    """The SQL response is not the canonical closed response shape."""


def _uuid_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or _UUID_TEXT.fullmatch(value) is None:
        raise ModelTextRequestError(f"{label} must be a UUID string")
    return str(uuid.UUID(value))


def _positive_bigint(value: Any, label: str) -> int:
    if type(value) is not int or value < 1 or value > MAX_BIGINT:
        raise ModelTextRequestError(f"{label} must be a positive bigint")
    return value


def _owner_text(value: Any) -> str:
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_OWNER_LENGTH:
        raise ModelTextRequestError("claim.owner must be text of length 1..128")
    if not value.strip() or any(character.isspace() for character in value):
        raise ModelTextRequestError("claim.owner must not contain whitespace")
    return value


@dataclass(frozen=True)
class ClaimToken:
    """The committed effect claim a chunk producer is bound to.

    The values are the ones returned by the Cordis claim path
    (``effects.attempt``, ``effects.fence``, ``effects.claim_owner``); the
    writer does not invent, relax or re-derive them.
    """

    attempt: int
    fence: int
    owner: str

    def __post_init__(self) -> None:
        _positive_bigint(self.attempt, "claim.attempt")
        _positive_bigint(self.fence, "claim.fence")
        _owner_text(self.owner)

    @classmethod
    def from_mapping(cls, value: Any) -> "ClaimToken":
        if not isinstance(value, Mapping) or set(value) != CLAIM_KEYS:
            raise ModelTextRequestError(f"claim must have exactly {sorted(CLAIM_KEYS)}")
        return cls(attempt=value["attempt"], fence=value["fence"], owner=value["owner"])

    def as_mapping(self) -> dict[str, Any]:
        return {"attempt": self.attempt, "fence": self.fence, "owner": self.owner}


@dataclass(frozen=True)
class PayloadRef:
    """The R2 reference: digest and exact byte length of one text chunk."""

    sha256: str
    byte_length: int

    def __post_init__(self) -> None:
        if not isinstance(self.sha256, str) or _SHA256_HEX.fullmatch(self.sha256) is None:
            raise ModelTextRequestError("payload_ref.sha256 must be 64 lowercase hex characters")
        if type(self.byte_length) is not int or not 1 <= self.byte_length <= MAX_CHUNK_BYTES:
            raise ModelTextRequestError(f"payload_ref.byte_length must be an integer in 1..{MAX_CHUNK_BYTES}")

    @classmethod
    def from_mapping(cls, value: Any) -> "PayloadRef":
        if not isinstance(value, Mapping) or set(value) != PAYLOAD_REF_KEYS:
            raise ModelTextRequestError(f"payload_ref must have exactly {sorted(PAYLOAD_REF_KEYS)}")
        return cls(sha256=value["sha256"], byte_length=value["byte_length"])

    @property
    def r2_ref(self) -> str:
        """Deterministic content-addressed R2 reference recorded in the entry."""

        return R2_REF_PREFIX + self.sha256

    def as_mapping(self) -> dict[str, Any]:
        return {"sha256": self.sha256, "byte_length": self.byte_length}


def payload_ref_for_bytes(data: bytes | bytearray) -> PayloadRef:
    """Return the R2 reference for one exact chunk byte string.

    The bytes are hashed here only to derive the reference; they are never
    stored, logged or sent through the database by this contract.
    """

    if not isinstance(data, (bytes, bytearray)):
        raise ModelTextRequestError("payload bytes must be bytes")
    raw = bytes(data)
    if not raw:
        raise ModelTextRequestError("payload bytes must not be empty")
    if len(raw) > MAX_CHUNK_BYTES:
        raise ModelTextRequestError(f"payload bytes exceed {MAX_CHUNK_BYTES}")
    return PayloadRef(sha256=hashlib.sha256(raw).hexdigest(), byte_length=len(raw))


@dataclass(frozen=True)
class ProducerIdentity:
    """Server-derived stream/producer identity for one claim incantation."""

    stream_id: str
    producer_id: str
    identity_kind: str
    identity_id: str
    message_id: str

    def as_mapping(self) -> dict[str, str]:
        return {
            "stream_id": self.stream_id,
            "producer_id": self.producer_id,
            "identity_kind": self.identity_kind,
            "identity_id": self.identity_id,
            "message_id": self.message_id,
        }


def derive_stream_id(effect_id: str) -> str:
    """Return ``model:<effect_id>`` exactly as the SQL entrypoint derives it."""

    return STREAM_ID_PREFIX + _uuid_text(effect_id, "effect_id")


def derive_message_id(effect_id: str) -> str:
    """Return the service-derived model message identity (the effect id)."""

    return _uuid_text(effect_id, "effect_id")


def derive_producer_id(effect_id: str, claim: ClaimToken) -> str:
    """Return ``model:<effect_id>:<attempt>:<fence>`` for one claim incantation."""

    return f"{derive_stream_id(effect_id)}:{claim.attempt}:{claim.fence}"


def derive_producer_identity(effect_id: str, claim: ClaimToken) -> ProducerIdentity:
    """Return the complete derived producer identity for one claim incantation."""

    effect = _uuid_text(effect_id, "effect_id")
    return ProducerIdentity(
        stream_id=STREAM_ID_PREFIX + effect,
        producer_id=f"{STREAM_ID_PREFIX}{effect}:{claim.attempt}:{claim.fence}",
        identity_kind=PRODUCER_IDENTITY_KIND,
        identity_id=effect,
        message_id=effect,
    )


def build_event_payload(
    *,
    run_id: str,
    effect_id: str,
    claim: ClaimToken,
    delta_index: int,
    payload_ref: PayloadRef,
) -> dict[str, Any]:
    """Return the closed ``model_text_chunk/v1`` event payload projection."""

    return {
        "v": 1,
        "run_id": _uuid_text(run_id, "run_id"),
        "effect_id": _uuid_text(effect_id, "effect_id"),
        "attempt": claim.attempt,
        "fence": claim.fence,
        "message_id": derive_message_id(effect_id),
        "delta_index": _positive_bigint(delta_index, "delta_index"),
        "payload_ref": payload_ref.as_mapping(),
    }


def build_request(
    *,
    run_id: str,
    effect_id: str,
    claim: ClaimToken | Mapping[str, Any],
    delta_index: int,
    payload_ref: PayloadRef | Mapping[str, Any],
    message_id: str | None = None,
) -> dict[str, Any]:
    """Return the closed request mapping for one chunk append."""

    token = claim if isinstance(claim, ClaimToken) else ClaimToken.from_mapping(claim)
    ref = payload_ref if isinstance(payload_ref, PayloadRef) else PayloadRef.from_mapping(payload_ref)
    derived_message = derive_message_id(effect_id)
    if message_id is not None and _uuid_text(message_id, "message_id") != derived_message:
        raise ModelTextRequestError("message_id must be the derived model message identity (effect_id)")
    return {
        "schema": SCHEMA,
        "v": REQUEST_VERSION,
        "run_id": _uuid_text(run_id, "run_id"),
        "effect_id": _uuid_text(effect_id, "effect_id"),
        "claim": token.as_mapping(),
        "message_id": derived_message,
        "delta_index": _positive_bigint(delta_index, "delta_index"),
        "payload_ref": ref.as_mapping(),
    }


def validate_request(request: Any) -> dict[str, Any]:
    """Validate one closed request mapping and return its normalized form.

    The check is pure: it never derives a request from the caller's values
    beyond canonicalising UUID text and re-checking that ``message_id`` is the
    service-derived model message identity.
    """

    if not isinstance(request, Mapping):
        raise ModelTextRequestError("request must be a mapping")
    if set(request) != REQUEST_KEYS:
        raise ModelTextRequestError(f"request keys must be exactly {sorted(REQUEST_KEYS)}")
    if request["schema"] != SCHEMA:
        raise ModelTextRequestError("request schema is not v29-append-model-text/v1")
    if type(request["v"]) is not int or request["v"] != REQUEST_VERSION:
        raise ModelTextRequestError("request version must be 1")
    token = ClaimToken.from_mapping(request["claim"])
    ref = PayloadRef.from_mapping(request["payload_ref"])
    effect_id = _uuid_text(request["effect_id"], "effect_id")
    message_id = _uuid_text(request["message_id"], "message_id")
    if message_id != derive_message_id(effect_id):
        raise ModelTextRequestError("message_id must be the derived model message identity (effect_id)")
    return {
        "schema": SCHEMA,
        "v": REQUEST_VERSION,
        "run_id": _uuid_text(request["run_id"], "run_id"),
        "effect_id": effect_id,
        "claim": token.as_mapping(),
        "message_id": message_id,
        "delta_index": _positive_bigint(request["delta_index"], "delta_index"),
        "payload_ref": ref.as_mapping(),
    }


def canonical_request_bytes(request: Mapping[str, Any] | bytes | bytearray) -> bytes:
    """Return the exact canonical request bytes the SQL entrypoint accepts."""

    if isinstance(request, (bytes, bytearray)):
        normalized = validate_request(parse_request_bytes(bytes(request)))
    else:
        normalized = validate_request(request)
    payload = canonical_json_bytes(normalized)
    if len(payload) > MAX_REQUEST_BYTES:
        raise ModelTextRequestError(f"canonical request exceeds {MAX_REQUEST_BYTES} bytes")
    return payload


def parse_request_bytes(raw: bytes | bytearray) -> dict[str, Any]:
    """Parse canonical request bytes, refusing non-canonical or malformed input."""

    if not isinstance(raw, (bytes, bytearray)):
        raise ModelTextRequestError("request bytes must be bytes")
    value = bytes(raw)
    if not value or len(value) > MAX_REQUEST_BYTES:
        raise ModelTextRequestError("request bytes are empty or oversized")
    try:
        document = parse_canonical_json(value)
    except CanonicalJSONError as exc:
        raise ModelTextRequestError(f"request bytes are not canonical JSON: {exc}") from exc
    if not isinstance(document, dict):
        raise ModelTextRequestError("request document must be a JSON object")
    return document


@dataclass(frozen=True)
class AppendModelTextResult:
    """One closed append response.

    ``proven`` is True only for ``committed`` (this call wrote one new event,
    entry and reference) and ``replay`` (the exact same immutable descriptor was
    already committed).  Every rejected disposition carries no new fact and
    consumes no allocator sequence.
    """

    disposition: str
    event_id: str | None = None
    global_seq: int | None = None
    delta_index: int | None = None

    def __post_init__(self) -> None:
        if self.disposition not in DISPOSITIONS:
            raise ModelTextResponseError(f"unknown disposition {self.disposition!r}")
        if self.disposition in ACCEPTED_DISPOSITIONS:
            if self.event_id is None or self.global_seq is None or self.delta_index is None:
                raise ModelTextResponseError("accepted response lacks event_id/global_seq/delta_index")
            _uuid_text(self.event_id, "event_id")
            if type(self.global_seq) is not int or self.global_seq < 1:
                raise ModelTextResponseError("global_seq must be a positive integer")
            if type(self.delta_index) is not int or self.delta_index < 1:
                raise ModelTextResponseError("delta_index must be a positive integer")
        else:
            if self.event_id is not None or self.global_seq is not None or self.delta_index is not None:
                raise ModelTextResponseError("rejected response must not carry a fact")

    @property
    def committed(self) -> bool:
        return self.disposition == "committed"

    @property
    def replay(self) -> bool:
        return self.disposition == "replay"

    @property
    def accepted(self) -> bool:
        return self.disposition in ACCEPTED_DISPOSITIONS

    @property
    def conflict(self) -> bool:
        return self.disposition == "conflict"

    @property
    def gap(self) -> bool:
        return self.disposition == "gap"

    @property
    def sealed(self) -> bool:
        return self.disposition == "sealed"

    @property
    def refused(self) -> bool:
        return self.disposition == "refused"

    def as_mapping(self) -> dict[str, Any]:
        return {
            "v": REQUEST_VERSION,
            "disposition": self.disposition,
            "event_id": self.event_id,
            "global_seq": self.global_seq,
            "delta_index": self.delta_index,
        }


def parse_response(raw: Any) -> AppendModelTextResult:
    """Parse the canonical SQL response into :class:`AppendModelTextResult`."""

    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    if isinstance(raw, bytearray):
        raw = bytes(raw)
    if not isinstance(raw, bytes):
        raise ModelTextResponseError("response must be bytes")
    try:
        document = parse_canonical_json(raw)
    except CanonicalJSONError as exc:
        raise ModelTextResponseError(f"response is not canonical JSON: {exc}") from exc
    if not isinstance(document, dict) or set(document) != RESPONSE_KEYS:
        raise ModelTextResponseError(f"response keys must be exactly {sorted(RESPONSE_KEYS)}")
    if type(document["v"]) is not int or document["v"] != REQUEST_VERSION:
        raise ModelTextResponseError("response version must be 1")
    disposition = document["disposition"]
    if not isinstance(disposition, str) or disposition not in DISPOSITIONS:
        raise ModelTextResponseError(f"response disposition is not closed: {disposition!r}")
    event_id = document["event_id"]
    global_seq = document["global_seq"]
    delta_index = document["delta_index"]
    if event_id is not None and not isinstance(event_id, str):
        raise ModelTextResponseError("event_id must be text or null")
    for name, value in (("global_seq", global_seq), ("delta_index", delta_index)):
        if value is not None and type(value) is not int:
            raise ModelTextResponseError(f"{name} must be an integer or null")
    return AppendModelTextResult(
        disposition=disposition, event_id=event_id, global_seq=global_seq, delta_index=delta_index
    )


__all__ = [
    "SCHEMA",
    "REQUEST_VERSION",
    "EVENT_KIND",
    "EVENT_SCHEMA_ID",
    "R2_REF_PREFIX",
    "STREAM_ID_PREFIX",
    "PRODUCER_IDENTITY_KIND",
    "MAX_CHUNK_BYTES",
    "MAX_REQUEST_BYTES",
    "REQUEST_KEYS",
    "CLAIM_KEYS",
    "PAYLOAD_REF_KEYS",
    "EVENT_PAYLOAD_KEYS",
    "RESPONSE_KEYS",
    "DISPOSITIONS",
    "ACCEPTED_DISPOSITIONS",
    "REJECTED_DISPOSITIONS",
    "ModelTextContractError",
    "ModelTextRequestError",
    "ModelTextResponseError",
    "ClaimToken",
    "PayloadRef",
    "ProducerIdentity",
    "AppendModelTextResult",
    "payload_ref_for_bytes",
    "derive_stream_id",
    "derive_message_id",
    "derive_producer_id",
    "derive_producer_identity",
    "build_event_payload",
    "build_request",
    "validate_request",
    "canonical_request_bytes",
    "parse_request_bytes",
    "parse_response",
]
