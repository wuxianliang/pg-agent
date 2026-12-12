"""Closed parser and in-memory fixture seam surface for v29-exec-seam/v1."""
from __future__ import annotations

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

FIXTURE_WRITE_METHODS = frozenset({"create", "mark_executing"})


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
    "FIXTURE_WRITE_METHODS",
    "FixtureUnsupportedError",
    "FixtureWriteTally",
    "FixtureSeamPort",
    "parse_request",
    "encode_request",
    "parse_response",
    "encode_response",
]
