"""Closed parser and in-memory fixture seam surface for v29-exec-seam/v1."""

from __future__ import annotations
import json
from dataclasses import dataclass
from typing import Any

from v29.contracts.envelope import (
    canonical_json_bytes,
    encode_request_envelope,
    encode_response_envelope,
    parse_canonical_json,
    parse_request_envelope,
    parse_response_envelope,
)
from v29.contracts.errors import STALE_GENERATION, EnvelopeError
from v29.contracts.identity import derive_request_identity

LEDGER_PORT_METHODS = frozenset({
    "claim",
    "commit_boundary",
    "revalidate",
    "settle",
    "reconcile_original",
    "reread_record",
    "reread_boundary",
})

OWNER_LEDGER_PORT_METHODS = frozenset({
    "probe_visibility",
    "active_owner_incarnation",
    "reread_core_state",
    "record_outcome_receipt",
})

EXTERNAL_OBLIGATION_SERVICE_METHODS = frozenset({
    "create",
    "mark_boundary_committed",
    "mark_executing",
    "mark_evidence_ready",
    "mark_settled",
    "mark_visibility_unknown",
    "mark_unknown",
    "start_compensation",
    "mark_compensated",
    "mark_compensation_failed",
    "mark_compensation_not_sent",
    "mark_not_sent",
    "resolve",
    "classify_visibility",
    "reconcile_orphan",
    "get",
})

SEAM_METHODS = LEDGER_PORT_METHODS | OWNER_LEDGER_PORT_METHODS | EXTERNAL_OBLIGATION_SERVICE_METHODS

LEDGER_PORT_PAYLOAD_KEYS = {
    "claim": frozenset({"record", "current_auth"}),
    "commit_boundary": frozenset({"permit"}),
    "revalidate": frozenset({"current_auth", "record"}),
    "settle": frozenset({"original_identity", "current_auth", "outcome", "outcome_digest"}),
    "reconcile_original": frozenset({"original_identity", "current_auth", "evidence"}),
    "reread_record": frozenset({"execution_id", "attempt"}),
    "reread_boundary": frozenset({"execution_id", "attempt"}),
}

V25_OUTCOME_MAPPING = {
    "responded_ok": ("responded_ok", "succeeded"),
    "responded_error": ("responded_error", "failed"),
    "known_not_sent": ("known_not_sent", "not_sent"),
    "send_uncertain": ("send_uncertain", "unknown"),
}

SEAM_WRITE_ORDER = (
    "intent",
    "boundary",
    "execute",
    "evidence",
    "v25_settle",
    "cordis_settlement_projection",
)

COMPATIBILITY_TRIPLE_KEYS = frozenset({"seam_version", "v25_core_digest", "cordis_schema_versions"})
ENVELOPE_SURFACE_CHANGES = frozenset({"none", "additive_optional_field", "closed_surface"})

FIXTURE_WRITE_METHODS = frozenset({"create", "mark_executing"})


def _validate_compatibility_triple(value: Any, label: str) -> dict[str, Any]:
    if type(value) is not dict or set(value) != set(COMPATIBILITY_TRIPLE_KEYS):
        raise EnvelopeError(f"{label} compatibility triple shape invalid")
    seam_version = value["seam_version"]
    core_digest = value["v25_core_digest"]
    schema_versions = value["cordis_schema_versions"]
    if type(seam_version) is not int:
        raise EnvelopeError(f"{label} seam version is not an integer")
    if (
        type(core_digest) is not str
        or len(core_digest) != 64
        or any(char not in "0123456789abcdef" for char in core_digest)
    ):
        raise EnvelopeError(f"{label} v25 core digest is not lowercase sha256 hex")
    if type(schema_versions) not in (list, tuple) or not schema_versions:
        raise EnvelopeError(f"{label} cordis schema versions are not a nonempty array")
    normalized_versions: list[int] = []
    for version in schema_versions:
        if type(version) is not int or version < 1:
            raise EnvelopeError(f"{label} cordis schema version is not a positive integer")
        if normalized_versions and version <= normalized_versions[-1]:
            raise EnvelopeError(f"{label} cordis schema versions are not strictly ordered unique integers")
        normalized_versions.append(version)
    return {
        "seam_version": seam_version,
        "v25_core_digest": core_digest,
        "cordis_schema_versions": tuple(normalized_versions),
    }


def validate_version_compatibility(actual: Any, expected: Any) -> dict[str, Any]:
    """Fail closed unless the actual seam/core/schema triple exactly equals the approved triple."""
    actual_triple = _validate_compatibility_triple(actual, "actual")
    expected_triple = _validate_compatibility_triple(expected, "expected")
    if actual_triple["seam_version"] != 1 or expected_triple["seam_version"] != 1:
        raise EnvelopeError("unsupported seam version")
    if actual_triple["seam_version"] != expected_triple["seam_version"]:
        raise EnvelopeError("seam version mismatch")
    if actual_triple["v25_core_digest"] != expected_triple["v25_core_digest"]:
        raise EnvelopeError("v25 core digest mismatch")
    if actual_triple["cordis_schema_versions"] != expected_triple["cordis_schema_versions"]:
        raise EnvelopeError("cordis schema mismatch")
    return actual


def validate_envelope_version_bump(base_version: Any, candidate_version: Any, surface_change: Any) -> bool:
    """Validate the v1 closed-surface version-bump rule without accepting the new envelope."""
    if type(base_version) is not int or type(candidate_version) is not int or base_version < 1 or candidate_version < 1:
        raise EnvelopeError("envelope versions are not positive integers")
    if type(surface_change) is not str or surface_change not in ENVELOPE_SURFACE_CHANGES:
        raise EnvelopeError("unknown envelope surface change kind")
    if candidate_version < base_version:
        raise EnvelopeError("envelope version regression")
    if surface_change != "none" and candidate_version == base_version:
        raise EnvelopeError("envelope surface change requires version bump")
    return True


class FixtureUnsupportedError(NotImplementedError):
    pass


@dataclass(frozen=True)
class FixtureWriteTally:
    receipt_writes: int = 0
    state_migrations: int = 0

    @property
    def total(self) -> int:
        return self.receipt_writes + self.state_migrations

    def delta_since(self, earlier: FixtureWriteTally) -> FixtureWriteTally:
        return FixtureWriteTally(
            receipt_writes=self.receipt_writes - earlier.receipt_writes,
            state_migrations=self.state_migrations - earlier.state_migrations,
        )


@dataclass(frozen=True)
class _FixtureRequestRecord:
    method: str
    payload_canonical_bytes: bytes
    receipt: dict[str, Any]


def _canonical_copy(value: Any) -> Any:
    return parse_canonical_json(canonical_json_bytes(value))


def _fixture_response(
    *,
    ok: bool,
    disposition: str,
    error: dict[str, Any] | None,
    receipt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response: dict[str, Any] = {
        "v": 1,
        "ok": ok,
        "disposition": disposition,
        "error": error,
    }
    if receipt is not None:
        response["receipt"] = receipt
    return parse_response(encode_response(response))


class FixtureSeamPort:
    """Single-generation in-memory fixture for idempotency and CAS slices only."""

    def __init__(self) -> None:
        self._requests: dict[tuple[str, str], _FixtureRequestRecord] = {}
        self._generation = 0
        self.write_tally = FixtureWriteTally()
        self.retry_count = 0
        self.external_io_count = 0

    @property
    def generation(self) -> int:
        return self._generation

    def receipt_for(self, principal: str, request_key: str) -> dict[str, Any] | None:
        record = self._requests.get((principal, request_key))
        if record is None:
            return None
        return _canonical_copy(record.receipt)

    def state_snapshot(self) -> dict[str, Any]:
        requests = []
        for (principal, request_key), record in sorted(self._requests.items()):
            requests.append({
                "principal": principal,
                "request_key": request_key,
                "method": record.method,
                "payload_hex": record.payload_canonical_bytes.hex(),
                "receipt": record.receipt,
            })
        return _canonical_copy({
            "generation": self._generation,
            "requests": requests,
            "write_tally": {
                "receipt_writes": self.write_tally.receipt_writes,
                "state_migrations": self.write_tally.state_migrations,
            },
        })

    def submit_write(self, principal: Any, request: Any) -> dict[str, Any]:
        normalized = parse_request(encode_request(request))
        method = normalized["method"]
        if method not in FIXTURE_WRITE_METHODS:
            raise FixtureUnsupportedError("fixture port implements no production method behavior")

        identity = derive_request_identity(principal, normalized)
        request_key = identity.request_key
        record_key = (identity.principal, request_key)
        original = self._requests.get(record_key)
        if original is not None:
            if original.payload_canonical_bytes == identity.payload_canonical_bytes:
                return _fixture_response(
                    ok=True,
                    disposition="replay",
                    error=None,
                    receipt=_canonical_copy(original.receipt),
                )
            return _fixture_response(ok=False, disposition="conflict", error=None)

        if method == "mark_executing":
            expected_version = normalized.get("expected_version")
            if type(expected_version) is not int:
                raise EnvelopeError("expected_version is required by fixture CAS write")
            if expected_version != self._generation:
                return _fixture_response(
                    ok=False,
                    disposition="stale",
                    error={"code": STALE_GENERATION, "retryable": False},
                )

        next_generation = self._generation + 1
        receipt = {
            "principal": identity.principal,
            "request_key": request_key,
            "method": method,
            "payload": normalized["payload"],
            "generation": next_generation,
        }
        stored_receipt = _canonical_copy(receipt)
        self._requests[record_key] = _FixtureRequestRecord(
            method=method,
            payload_canonical_bytes=identity.payload_canonical_bytes,
            receipt=stored_receipt,
        )
        self._generation = next_generation
        self.write_tally = FixtureWriteTally(
            receipt_writes=self.write_tally.receipt_writes + 1,
            state_migrations=self.write_tally.state_migrations + 1,
        )
        return _fixture_response(
            ok=True,
            disposition="committed",
            error=None,
            receipt=_canonical_copy(stored_receipt),
        )


def parse_request(data: bytes | bytearray) -> dict[str, Any]:
    return parse_request_envelope(data, SEAM_METHODS)


def encode_request(value: object) -> bytes:
    return encode_request_envelope(value, SEAM_METHODS)


def parse_response(data: bytes | bytearray) -> dict[str, Any]:
    return parse_response_envelope(data)


def encode_response(value: object) -> bytes:
    return encode_response_envelope(value)


__all__ = [
    "LEDGER_PORT_METHODS",
    "OWNER_LEDGER_PORT_METHODS",
    "EXTERNAL_OBLIGATION_SERVICE_METHODS",
    "SEAM_METHODS",
    "LEDGER_PORT_PAYLOAD_KEYS",
    "V25_OUTCOME_MAPPING",
    "SEAM_WRITE_ORDER",
    "COMPATIBILITY_TRIPLE_KEYS",
    "ENVELOPE_SURFACE_CHANGES",
    "FIXTURE_WRITE_METHODS",
    "validate_version_compatibility",
    "validate_envelope_version_bump",
    "FixtureUnsupportedError",
    "FixtureWriteTally",
    "FixtureSeamPort",
    "parse_request",
    "encode_request",
    "parse_response",
    "encode_response",
    # G3 translator
    "SCHEMA",
    "VERSION",
    "METHODS",
    "REQUIRED",
    "SeamRefusal",
    "CoreRequest",
    "translate",
    "to_sql_call",
]

# ---------------------------------------------------------------------------
# G3 translator
# ---------------------------------------------------------------------------

SCHEMA = "v29-exec-seam/v1"
VERSION = 1

# The closed method set the seam will translate. It is derived from the frozen G1
# constant rather than restated, so the two cannot drift apart. `sorted` keeps the
# order deterministic for callers that iterate it.
METHODS = tuple(sorted(EXTERNAL_OBLIGATION_SERVICE_METHODS))

# Payload keys each method requires. A missing key is refused at the seam so the
# service never has to guess.
REQUIRED = {
    "create": ("external_execution_id", "origin_execution_id", "compensation_policy_id"),
    "get": ("obligation_id",),
}
DEFAULT_REQUIRED = ("obligation_id",)


class SeamRefusal(ValueError):
    """A refusal raised before the service is invoked."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class CoreRequest:
    """What the V25 core receives."""

    method: str
    principal: str
    request_key: str
    payload: dict
    canonical: bytes


def translate(envelope: bytes | dict, *, session_user: str) -> CoreRequest:
    """Validate an envelope and translate it.

    `session_user` is taken from the connection, never from the envelope: a client may
    declare a principal but the seam refuses to believe it.
    """
    if isinstance(envelope, (bytes, bytearray)):
        try:
            value = json.loads(bytes(envelope).decode())
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SeamRefusal("invalid_args", f"envelope is not canonical json: {exc}") from exc
    else:
        value = envelope

    if not isinstance(value, dict):
        raise SeamRefusal("invalid_args", "envelope must be an object")
    if value.get("schema") != SCHEMA:
        raise SeamRefusal("invalid_args", f"schema must be {SCHEMA}")
    if value.get("v") != VERSION:
        raise SeamRefusal("invalid_args", f"version must be {VERSION}")
    method = value.get("method")
    if method not in METHODS:
        raise SeamRefusal("invalid_args", f"method {method!r} is not in the closed set")
    request_key = value.get("request_key")
    if not isinstance(request_key, str) or not request_key.strip():
        raise SeamRefusal("invalid_args", "request_key is required")
    payload = value.get("payload")
    if not isinstance(payload, dict):
        raise SeamRefusal("invalid_args", "payload must be an object")

    required = REQUIRED.get(method, DEFAULT_REQUIRED)
    missing = [key for key in required if key not in payload]
    if missing:
        raise SeamRefusal("invalid_args", f"{method} requires {', '.join(missing)}")

    # Copy before rewriting: the caller's envelope must not be mutated.
    declared = value.get("principal")
    if declared is not None and declared != session_user:
        # A mismatch is recorded but never trusted; attribution follows session_user.
        value = dict(value, declared_principal=declared)
    else:
        value = dict(value)
    value["principal"] = session_user

    canonical = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return CoreRequest(method=method, principal=session_user, request_key=request_key,
                       payload=payload, canonical=canonical)


def to_sql_call(request: CoreRequest) -> tuple[str, bytes]:
    """The function name and argument the dispatcher expects."""
    if request.method not in METHODS:
        raise SeamRefusal("invalid_args", "untranslated method")
    return f"v29_exec.obligation_{request.method}", request.canonical
