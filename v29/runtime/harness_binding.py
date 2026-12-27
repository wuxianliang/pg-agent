"""WP2b: runtime access to durable Harness event bindings (migration 21)."""
from __future__ import annotations

import json
from typing import Any, Callable, Mapping

BINDING_KEYS = frozenset({"v", "global_seq", "harness_attempt_id", "effect_id", "fence", "binding_digest"})
READ_KEYS = frozenset({"v", "found", "global_seq", "harness_attempt_id", "effect_id", "fence", "binding_digest"})


class HarnessBindingError(RuntimeError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _decode(raw: Any) -> Mapping[str, Any]:
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    if not isinstance(raw, (bytes, bytearray)):
        raise HarnessBindingError("invalid_response", "bytea expected")
    try:
        value = json.loads(bytes(raw).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HarnessBindingError("invalid_response", "not JSON") from exc
    if not isinstance(value, Mapping):
        raise HarnessBindingError("invalid_response", "object expected")
    return value


class HarnessBindingWriter:
    """Call the narrow ``harness_bind_event`` writer."""

    def __init__(self, call: Callable[[bytes], Any]) -> None:
        if not callable(call):
            raise ValueError("call must be callable")
        self._call = call

    def bind(self, *, global_seq: int, harness_attempt_id: str, effect_id: str,
             fence: int, binding_digest: str) -> str:
        if type(global_seq) is not int or global_seq <= 0:
            raise HarnessBindingError("invalid_request", "global_seq")
        if type(fence) is not int or fence < 0:
            raise HarnessBindingError("invalid_request", "fence")
        if not isinstance(binding_digest, str) or len(binding_digest) != 64:
            raise HarnessBindingError("invalid_request", "binding_digest")
        request = {
            "v": 1,
            "global_seq": global_seq,
            "harness_attempt_id": harness_attempt_id,
            "effect_id": effect_id,
            "fence": fence,
            "binding_digest": binding_digest,
        }
        response = _decode(self._call(json.dumps(request, sort_keys=True, separators=(",", ":")).encode()))
        if set(response) != {"v", "disposition", "binding_digest", "reason"}:
            raise HarnessBindingError("invalid_response", "closed keys")
        disposition = response.get("disposition")
        if disposition in ("committed", "replay"):
            return disposition
        raise HarnessBindingError(str(response.get("reason") or disposition), str(disposition))


class HarnessBindingReader:
    """Call the read-only ``harness_read_binding`` function."""

    def __init__(self, call: Callable[[int], Any]) -> None:
        if not callable(call):
            raise ValueError("call must be callable")
        self._call = call

    def read(self, global_seq: int) -> Mapping[str, Any] | None:
        if type(global_seq) is not int or global_seq <= 0:
            raise HarnessBindingError("invalid_request", "global_seq")
        response = _decode(self._call(global_seq))
        if response.get("found") is False:
            return None
        if response.get("found") is not True:
            raise HarnessBindingError("invalid_response", "found")
        if set(response) != READ_KEYS:
            raise HarnessBindingError("invalid_response", "closed keys")
        return response

    def require(self, global_seq: int) -> Mapping[str, Any]:
        binding = self.read(global_seq)
        if binding is None:
            raise HarnessBindingError("binding_unavailable", f"global_seq {global_seq}")
        return binding

    def inverse_event_binding(self, global_seq: int, *, origin_effect_id: str | None = None) -> Mapping[str, Any]:
        binding = self.require(global_seq)
        result = {
            "harness_attempt_id": binding["harness_attempt_id"],
            "effect_id": binding["effect_id"],
            "fence": binding["fence"],
            "binding_digest": binding["binding_digest"],
        }
        if origin_effect_id is not None:
            if origin_effect_id != binding["effect_id"]:
                raise HarnessBindingError("binding_mismatch", "origin_effect_id")
            result["origin_effect_id"] = origin_effect_id
        return result


__all__ = [
    "BINDING_KEYS", "READ_KEYS", "HarnessBindingError",
    "HarnessBindingWriter", "HarnessBindingReader",
]
