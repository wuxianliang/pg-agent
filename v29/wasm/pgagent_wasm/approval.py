"""Approval envelope builders. The SQL writer is the authority.

These helpers only assemble the closed bytea envelopes and the uuid5
approval id. They do not open a database connection.
"""
from __future__ import annotations

import base64
import json
import uuid
from typing import Any

NAMESPACE = uuid.NAMESPACE_URL


def dumps(document: dict[str, Any]) -> bytes:
    return json.dumps(document, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode()


def approval_id(admission: str, grant_seq: int) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"v29-wasm-approval:{admission}:{grant_seq}")


def approve_envelope(admission: str, artifact: bytes, surface_digest: str) -> bytes:
    return dumps(
        {
            "admission_id": admission,
            "artifact_b64": base64.b64encode(artifact).decode("ascii"),
            "surface_digest": surface_digest,
            "v": 1,
        }
    )


def require_envelope(
    admission: str,
    *,
    artifact_digest: str,
    surface_digest: str,
    admission_context_digest: str,
    expected_contract_id: str,
    expected_wit_source_digest: str,
    abi_coordinate: str,
    section_digests: dict[str, str],
) -> bytes:
    return dumps(
        {
            "abi_coordinate": abi_coordinate,
            "admission_context_digest": admission_context_digest,
            "admission_id": admission,
            "artifact_digest": artifact_digest,
            "expected_contract_id": expected_contract_id,
            "expected_wit_source_digest": expected_wit_source_digest,
            "section_digests": section_digests,
            "surface_digest": surface_digest,
            "v": 1,
        }
    )


def revoke_envelope(approval: str) -> bytes:
    return dumps({"approval_id": approval, "v": 1})


def supersede_envelope(approval: str, successor: str) -> bytes:
    return dumps({"approval_id": approval, "superseded_by": successor, "v": 1})
