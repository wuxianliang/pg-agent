"""Request identity primitives for v29-exec-seam/v1."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .envelope import canonical_json_bytes
from .errors import IdentityError


@dataclass(frozen=True)
class RequestIdentity:
    principal: str
    request_key: str
    payload_canonical_bytes: bytes


def derive_request_identity(principal: Any, request: Any) -> RequestIdentity:
    if type(principal) is not str:
        raise IdentityError("principal is not a string")
    if type(request) is not dict:
        raise IdentityError("request is not an object")
    request_key = request.get("request_key")
    payload = request.get("payload")
    if type(request_key) is not str:
        raise IdentityError("request_key is not a string")
    if type(payload) is not dict:
        raise IdentityError("payload is not an object")
    return RequestIdentity(
        principal=principal,
        request_key=request_key,
        payload_canonical_bytes=canonical_json_bytes(payload),
    )


__all__ = ["RequestIdentity", "derive_request_identity"]
