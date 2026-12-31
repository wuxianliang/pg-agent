"""Durable model-action result buffering, validation, and promotion helpers (B3-M).

The B3-M model action lane keeps the owner's guard-local exact-byte slot rules from
:mod:`v29.exec.tool_result`: one digest-addressed ``O_EXCL`` file per
execution/attempt, fsynced before any path or digest may cross the ledger handoff, and
never overwritten.  Only the payload interpretation differs — the file holds one
canonical ``v29-model-action-response/v1`` document instead of a v25 process frame, and
the promoted semantic body is the canonical model body that settlement projection reads
back as ``{"kind": "model_call", ...}``.

The public result shape of :func:`load_validated_model_result` is deliberately the same
dict :func:`v29.exec.tool_result.load_validated_tool_result` returns, so the existing
``v29_exec.tool_result_records`` insert needs no second table, schema, or migration.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from v29.exec.tool_result import (
    _strict_json_loads,
    canonical_json_bytes,
    read_exact_response_file,
    sha256_hex,
    tool_result_file_name,
    validate_metadata as _validate_tool_metadata,
)

MODEL_ACTION_RESPONSE_SCHEMA = "v29-model-action-response/v1"
MODEL_ACTION_RESPONSE_MAX_BYTES = 64 * 1024
MODEL_ACTION_STATUSES = ("responded_ok", "responded_error", "send_uncertain", "known_not_sent")
MODEL_ACTION_RESPONSE_KEYS = frozenset({
    "schema", "v", "status", "body", "error", "wire_sha256", "residual_debt",
})
MODEL_RESULT_KIND = "model_call"
_HEX_DIGITS = frozenset("0123456789abcdef")


def deterministic_model_result_id(execution_id: str, attempt: int, effect_id: str) -> str:
    """Stable record identity for one model result; mirrors the tool-result convention."""
    return str(uuid.uuid5(
        uuid.NAMESPACE_URL,
        f"v29-exec-model-result:{execution_id}:{int(attempt)}:{effect_id}",
    ))


def _require_hex64(value: Any, label: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(char not in _HEX_DIGITS for char in value):
        raise ValueError(f"{label}_digest_shape")
    return value


def validate_model_action_response(value: Any) -> dict[str, Any]:
    """Closed-set validation of one decoded ``v29-model-action-response/v1`` object.

    ``body`` is strictly ``{"kind":"model_call","result":{...}}`` for ``responded_ok`` and
    strictly ``{"kind":"model_call","error":{...}}`` for ``responded_error``; the two
    non-response statuses carry no body and may carry a diagnostic ``error`` object.
    """
    if not isinstance(value, dict) or set(value) != MODEL_ACTION_RESPONSE_KEYS:
        raise ValueError("model_response_shape")
    if value["schema"] != MODEL_ACTION_RESPONSE_SCHEMA:
        raise ValueError("model_response_schema")
    if type(value["v"]) is not int or value["v"] != 1:
        raise ValueError("model_response_version")
    status = value["status"]
    if status not in MODEL_ACTION_STATUSES:
        raise ValueError("model_response_status")
    if value["wire_sha256"] is not None:
        _require_hex64(value["wire_sha256"], "model_response_wire")
    if value["residual_debt"] is not None and not isinstance(value["residual_debt"], dict):
        raise ValueError("model_response_residual_debt")
    body = value["body"]
    error = value["error"]
    if status == "responded_ok":
        if error is not None:
            raise ValueError("model_response_body")
        if not isinstance(body, dict) or set(body) != {"kind", "result"} \
                or body["kind"] != MODEL_RESULT_KIND or not isinstance(body["result"], dict):
            raise ValueError("model_response_body")
    elif status == "responded_error":
        if error is not None:
            raise ValueError("model_response_body")
        if not isinstance(body, dict) or set(body) != {"kind", "error"} \
                or body["kind"] != MODEL_RESULT_KIND or not isinstance(body["error"], dict):
            raise ValueError("model_response_body")
    else:
        if body is not None:
            raise ValueError("model_response_body")
        if error is not None and not isinstance(error, dict):
            raise ValueError("model_response_body")
    return value


def validate_model_action_response_bytes(payload: bytes) -> dict[str, Any]:
    """Strict, canonical-only decode of the exact response bytes held in the slot.

    The document is written by the model owner in the SQL/Rust canonical domain
    (short control escapes) and this same form is what the promotion path and
    settlement projection read back, so the canonical check is the shared
    SQL-domain encoder.  ``wire_sha256`` remains the digest of the untouched
    raw provider wire and is not re-encoded here.
    """
    if not isinstance(payload, (bytes, bytearray, memoryview)):
        raise ValueError("model_response_shape")
    raw = bytes(payload)
    if not raw or len(raw) > MODEL_ACTION_RESPONSE_MAX_BYTES:
        raise ValueError("model_response_size")
    try:
        value = _strict_json_loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError("model_response_malformed") from exc
    if canonical_json_bytes(value) != raw:
        raise ValueError("model_response_not_canonical")
    return validate_model_action_response(value)


def model_body_bytes(response: dict[str, Any]) -> bytes:
    """Canonical bytes of the semantic model body (the ``response_digest`` preimage).

    This digest is reconciled with the SQL/Rust-owned settlement projection and
    is therefore encoded in the SQL canonical domain.  It is *not* the raw
    provider wire digest (``wire_sha256``), whose exact bytes are untouched.
    """
    return canonical_json_bytes(response["body"])


def validate_model_metadata(metadata: dict[str, Any], outcome: str,
                            evidence_response_digest: str | None) -> None:
    """Apply the shared tool-result metadata rules under model-result reason codes."""
    try:
        _validate_tool_metadata(metadata, outcome, evidence_response_digest)
    except ValueError as exc:
        reason = str(exc)
        if reason.startswith("tool_result_"):
            reason = "model_result_" + reason[len("tool_result_"):]
        raise ValueError(reason) from exc


def load_validated_model_result(metadata: dict[str, Any], outcome: str,
                                evidence_response_digest: str | None,
                                execution_id: str, attempt: int) -> dict[str, Any]:
    """Read exact local bytes, verify every digest, and produce the PostgreSQL projection.

    Same contract as :func:`v29.exec.tool_result.load_validated_tool_result`: the path,
    digest, ``O_EXCL`` and filename rules are reused unchanged, the payload is the
    canonical model-action response, and ``exact_response_bytes`` is the canonical model
    body (not the response envelope) so settlement projection restores the same semantic
    bytes the model effect was settled on.
    """
    validate_model_metadata(metadata, outcome, evidence_response_digest)
    expected_name = tool_result_file_name(execution_id, int(attempt), str(metadata["local_buffer_digest"]))
    if Path(str(metadata["path"])).name != expected_name:
        raise ValueError("model_result_path_key_mismatch")
    payload = read_exact_response_file(str(metadata["path"]), str(metadata["local_buffer_digest"]))
    response = validate_model_action_response_bytes(payload)
    if response["status"] != outcome:
        raise ValueError("model_result_outcome_mismatch")
    body = response["body"]
    semantic_exact = model_body_bytes(response)
    semantic_digest = sha256_hex(semantic_exact)
    if semantic_digest != metadata["response_digest"]:
        raise ValueError("model_result_response_digest_mismatch")
    return {
        "body": body,
        "effect_id": str(metadata["effect_id"]),
        "exact_response_bytes": semantic_exact,
        "local_buffer_digest": str(metadata["local_buffer_digest"]),
        "normalized_value": body if outcome == "responded_ok" else None,
        "response_digest": semantic_digest,
        "tool_result_id": deterministic_model_result_id(
            execution_id, int(attempt), str(metadata["effect_id"])),
    }


__all__ = [
    "MODEL_ACTION_RESPONSE_KEYS",
    "MODEL_ACTION_RESPONSE_MAX_BYTES",
    "MODEL_ACTION_RESPONSE_SCHEMA",
    "MODEL_ACTION_STATUSES",
    "MODEL_RESULT_KIND",
    "deterministic_model_result_id",
    "load_validated_model_result",
    "model_body_bytes",
    "validate_model_action_response",
    "validate_model_action_response_bytes",
    "validate_model_metadata",
]
