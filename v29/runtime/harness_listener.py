"""H2b-01: listener claim/settle driver over the frozen ``advance_v2`` writer.

The SQL writer already owns listener_call semantics (contract validation,
ordinal/join, five listener modes).  This module only builds the frozen claim
and settlement envelopes and never writes tables directly.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

LISTENER_KIND = "listener_call"


class HarnessListenerError(RuntimeError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class ListenerClaim:
    effect_id: str
    token: Mapping[str, Any]


class HarnessListenerDriver:
    """Claim and settle one ``listener_call`` effect through ``advance_v2``."""

    def __init__(self, advance_v2: Callable[[str, Mapping[str, Any]], Any], *, lease_ms: int = 30_000) -> None:
        if not callable(advance_v2):
            raise ValueError("advance_v2 must be callable")
        if type(lease_ms) is not int or lease_ms <= 0:
            raise ValueError("lease_ms must be positive")
        self._advance = advance_v2
        self.lease_ms = lease_ms

    def _call(self, effect_id: str, envelope: Mapping[str, Any]) -> Mapping[str, Any]:
        try:
            result = self._advance(effect_id, envelope)
        except Exception as exc:  # noqa: BLE001 - the writer boundary must be reported
            raise HarnessListenerError("advance_failed", type(exc).__name__) from None
        response = result[1] if isinstance(result, (tuple, list)) and len(result) >= 2 else result
        if not isinstance(response, Mapping):
            raise HarnessListenerError("invalid_response", "writer did not return an object")
        return response

    def claim(self, effect_id: str) -> ListenerClaim:
        envelope = {
            "v": 1,
            "class": "claim",
            "claim": None,
            "body": {"lease_ms": self.lease_ms},
        }
        response = self._call(effect_id, envelope)
        token = response.get("claim")
        if not isinstance(token, Mapping):
            raise HarnessListenerError("claim_missing", str(response.get("kind", "")))
        return ListenerClaim(effect_id=effect_id, token=dict(token))

    def settle(self, claim: ListenerClaim, *, disposition: str, value: Any = None,
               code: str | None = None, detail: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        if not isinstance(claim.token, Mapping):
            raise HarnessListenerError("invalid_claim", "token must be a mapping")
        if disposition == "ok":
            body = {"kind": LISTENER_KIND, "result": {"value": value}}
            klass = "success"
        elif disposition == "error":
            if type(code) is not str or not code:
                raise HarnessListenerError("invalid_error", "code is required")
            error: dict[str, Any] = {"code": code}
            if detail is not None:
                if not isinstance(detail, Mapping):
                    raise HarnessListenerError("invalid_error", "detail must be an object")
                error["detail"] = dict(detail)
            body = {"kind": LISTENER_KIND, "error": error}
            klass = "failure"
        elif disposition == "unknown":
            body = {"kind": LISTENER_KIND}
            klass = "unknown"
        else:
            raise HarnessListenerError("invalid_disposition", str(disposition))
        envelope = {"v": 1, "class": klass, "claim": dict(claim.token), "body": body}
        response = self._call(claim.effect_id, envelope)
        if response.get("ok") is False:
            raise HarnessListenerError("settle_refused", str(response.get("kind", "")))
        return response


__all__ = ["LISTENER_KIND", "HarnessListenerError", "ListenerClaim", "HarnessListenerDriver"]
