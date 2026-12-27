"""V29 G5H H4-00: narrow cleanup debt port over migration 20.

This module is the Python adapter for the additive
``v29_cordis.harness_record_cleanup_debt(bytea)`` function.  It owns request
construction, canonical JSON encoding, response parsing and fail-closed error
mapping only; it never writes SQL and never touches a database directly.  The
caller injects an ``execute(request_bytes) -> response_bytes`` callable (for
example a cursor wrapper that runs the single literal ``SELECT`` statement).

``CleanupDebtPort`` implements the existing
``v29.runtime.harness_teardown.DebtPort`` protocol::

    port = CleanupDebtPort(execute)
    debt_id = port.record(teardown_item, reason)

``reason`` may be the closed SQL reason code (``teardown_failed`` or
``cleanup_unknown``) or one of the teardown coordinator's failure reasons
(``apply_failed`` / ``postcondition_failed``), which map to
``teardown_failed``.  Anything else is rejected with :class:`HarnessDebtError`.
A refused response, malformed response, non-UUID debt id or executor failure is
never converted into a fabricated debt id; it raises :class:`HarnessDebtError`.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Callable

from v29.contracts.envelope import (
    canonical_digest,
    canonical_json_bytes,
    parse_canonical_json,
)

# ---------------------------------------------------------------------------
# Closed vocabulary
# ---------------------------------------------------------------------------

SQL_FUNCTION = "v29_cordis.harness_record_cleanup_debt"
SQL_FUNCTION_SIGNATURE = "v29_cordis.harness_record_cleanup_debt(bytea)"
SQL_SELECT = "SELECT v29_cordis.harness_record_cleanup_debt(%s::bytea)"

REQUEST_VERSION = 1
REQUEST_KEYS = frozenset({
    "v", "episode_id", "fiber_id", "effect_id", "contribution_id",
    "contribution_seq", "reason_code", "evidence_digest",
})
RESPONSE_KEYS = frozenset({"v", "disposition", "debt_id", "reason"})
RESPONSE_DISPOSITIONS = frozenset({"created", "existing", "refused"})

REASON_TEARDOWN_FAILED = "teardown_failed"
REASON_CLEANUP_UNKNOWN = "cleanup_unknown"
SQL_REASON_CODES = frozenset({REASON_TEARDOWN_FAILED, REASON_CLEANUP_UNKNOWN})
REASON_ALIASES = {
    REASON_TEARDOWN_FAILED: REASON_TEARDOWN_FAILED,
    REASON_CLEANUP_UNKNOWN: REASON_CLEANUP_UNKNOWN,
    # Existing teardown coordinator failure reasons map to the closed SQL
    # cleanup-debt reason set; no new SQL reason codes are invented.
    "apply_failed": REASON_TEARDOWN_FAILED,
    "postcondition_failed": REASON_TEARDOWN_FAILED,
}
REFUSAL_REASONS = frozenset({
    "invalid_request",
    "episode_not_found",
    "fiber_mismatch",
    "episode_not_closing",
    "contribution_not_found",
    "contribution_mismatch",
    "effect_not_found",
    "effect_mismatch",
    "run_mismatch",
    "debt_conflict",
})

MAX_REQUEST_BYTES = 1_048_576
MAX_CONTRIBUTION_SEQ = 2_147_483_647

_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)
_DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
_MISSING = object()


# ---------------------------------------------------------------------------
# Errors and generic helpers
# ---------------------------------------------------------------------------


class HarnessDebtError(RuntimeError):
    """Fail-closed cleanup debt error with a stable machine-readable reason."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}: {detail}")


def _is_uuid(value: Any) -> bool:
    return type(value) is str and _UUID_RE.fullmatch(value) is not None


def _is_digest(value: Any) -> bool:
    return type(value) is str and _DIGEST_RE.fullmatch(value) is not None


def _is_int(value: Any, minimum: int = 0, maximum: int = MAX_CONTRIBUTION_SEQ) -> bool:
    return type(value) is int and minimum <= value <= maximum


def _field(item: Any, names: tuple[str, ...], default: Any = None) -> Any:
    if isinstance(item, Mapping):
        for name in names:
            if name in item:
                return item[name]
        return default
    for name in names:
        if hasattr(item, name):
            return getattr(item, name)
    return default


def _has_field(item: Any, name: str) -> bool:
    if isinstance(item, Mapping):
        return name in item
    return hasattr(item, name)


def _optional_uuid(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if type(value) is str and value == "":
        return None
    if not _is_uuid(value):
        raise HarnessDebtError("invalid_item", f"{label} must be a lowercase UUID or null")
    return value


def _optional_seq(value: Any, label: str) -> int | None:
    if value is None:
        return None
    if not _is_int(value):
        raise HarnessDebtError("invalid_item", f"{label} must be a nonnegative int32 or null")
    return value


def _optional_text(value: Any) -> str | None:
    return value if type(value) is str else None


def _optional_digest(value: Any) -> str | None:
    return value if _is_digest(value) else None


def _normalize_reason(reason: Any) -> str:
    if type(reason) is not str or not reason:
        raise HarnessDebtError("invalid_reason", "cleanup debt reason must be nonempty text")
    mapped = REASON_ALIASES.get(reason)
    if mapped is None:
        raise HarnessDebtError("invalid_reason", f"unsupported cleanup debt reason {reason!r}")
    return mapped


def _binding_effect_id(binding: Any) -> str | None:
    if binding is None:
        return None
    if isinstance(binding, Mapping):
        value = binding.get("effect_id")
    else:
        value = getattr(binding, "effect_id", None)
    return value if _is_uuid(value) else None


def _normalize_identity(item: Any) -> dict[str, Any]:
    if item is None:
        raise HarnessDebtError("invalid_item", "teardown item is required")
    episode_id = _field(item, ("episode_id",))
    if not _is_uuid(episode_id):
        raise HarnessDebtError("invalid_item", "episode_id must be a lowercase UUID")
    fiber_id = _field(item, ("fiber_id",))
    if not _is_uuid(fiber_id):
        raise HarnessDebtError("invalid_item", "fiber_id must be a lowercase UUID")
    contribution_id = _optional_uuid(
        _field(item, ("contribution_id",)), "contribution_id",
    )
    if _has_field(item, "contribution_seq"):
        raw_seq = _field(item, ("contribution_seq",))
    elif _has_field(item, "seq"):
        raw_seq = _field(item, ("seq",))
    elif _has_field(item, "pin_seq"):
        raw_seq = _field(item, ("pin_seq",))
    else:
        raw_seq = None
    contribution_seq = _optional_seq(raw_seq, "contribution_seq")
    if _has_field(item, "effect_id"):
        raw_effect = _field(item, ("effect_id",))
    else:
        raw_effect = None
    if raw_effect is None:
        raw_effect = _field(item, ("origin_effect_id",))
    if raw_effect is None:
        raw_effect = _binding_effect_id(_field(item, ("event_binding", "teardown_event_binding")))
    effect_id = _optional_uuid(raw_effect, "effect_id")
    return {
        "episode_id": episode_id,
        "fiber_id": fiber_id,
        "effect_id": effect_id,
        "contribution_id": contribution_id,
        "contribution_seq": contribution_seq,
    }


# ---------------------------------------------------------------------------
# Request construction
# ---------------------------------------------------------------------------


def cleanup_debt_evidence_digest(item: Any, reason: Any) -> str:
    """Deterministic 64-hex evidence digest for a cleanup debt request.

    If the item carries an explicit ``evidence_digest`` it is validated and
    used verbatim.  Otherwise the digest is SHA-256 over canonical JSON of the
    normalized identity plus the frozen pin/contribution evidence fields.
    """
    reason_code = _normalize_reason(reason)
    identity = _normalize_identity(item)
    explicit = _field(item, ("evidence_digest",), None) if _has_field(item, "evidence_digest") else None
    if explicit is not None:
        if not _is_digest(explicit):
            raise HarnessDebtError("invalid_item", "evidence_digest must be lowercase sha256 hex")
        return explicit
    evidence = {
        "v": 1,
        "episode_id": identity["episode_id"],
        "fiber_id": identity["fiber_id"],
        "effect_id": identity["effect_id"],
        "contribution_id": identity["contribution_id"],
        "contribution_seq": identity["contribution_seq"],
        "reason_code": reason_code,
        "pin_id": _optional_uuid(_field(item, ("pin_id",)), "pin_id"),
        "episode_epoch": _optional_seq(_field(item, ("episode_epoch", "epoch")), "episode_epoch"),
        "contract_digest": _optional_digest(_field(item, ("contract_digest",))),
        "descriptor_digest": _optional_digest(_field(item, ("descriptor_digest",))),
        "key": _optional_text(_field(item, ("key",))),
        "origin_effect_id": _optional_uuid(_field(item, ("origin_effect_id",)), "origin_effect_id"),
    }
    try:
        return canonical_digest(evidence)
    except Exception as exc:  # noqa: BLE001 - fail closed on non-canonical item data
        raise HarnessDebtError("invalid_item", f"item is not canonical JSON: {exc}") from exc


def build_cleanup_debt_request(item: Any, reason: Any) -> bytes:
    """Build canonical request bytes for ``harness_record_cleanup_debt``."""
    reason_code = _normalize_reason(reason)
    identity = _normalize_identity(item)
    evidence_digest = cleanup_debt_evidence_digest(item, reason_code)
    payload = {
        "v": REQUEST_VERSION,
        "episode_id": identity["episode_id"],
        "fiber_id": identity["fiber_id"],
        "effect_id": identity["effect_id"],
        "contribution_id": identity["contribution_id"],
        "contribution_seq": identity["contribution_seq"],
        "reason_code": reason_code,
        "evidence_digest": evidence_digest,
    }
    if set(payload) != REQUEST_KEYS:
        raise HarnessDebtError("invalid_request", "request key set is not closed")
    try:
        data = canonical_json_bytes(payload)
    except Exception as exc:  # noqa: BLE001
        raise HarnessDebtError("invalid_request", f"request is not canonical JSON: {exc}") from exc
    if len(data) > MAX_REQUEST_BYTES:
        raise HarnessDebtError("invalid_request", "request exceeds 1 MiB")
    return data


# ---------------------------------------------------------------------------
# Response parsing
# ---------------------------------------------------------------------------


def parse_cleanup_debt_response(raw: Any) -> dict[str, Any]:
    """Parse and validate the closed migration-20 response."""
    if isinstance(raw, Mapping):
        response: Any = dict(raw)
    elif isinstance(raw, (bytes, bytearray, memoryview)):
        try:
            response = parse_canonical_json(bytes(raw))
        except Exception as exc:  # noqa: BLE001
            raise HarnessDebtError("invalid_response", f"response is not canonical JSON: {exc}") from exc
    elif type(raw) is str:
        try:
            response = parse_canonical_json(raw.encode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise HarnessDebtError("invalid_response", f"response is not canonical JSON: {exc}") from exc
    else:
        raise HarnessDebtError("invalid_response", "response must be bytes, text or a mapping")
    if not isinstance(response, dict):
        raise HarnessDebtError("invalid_response", "response is not a JSON object")
    if set(response) != RESPONSE_KEYS:
        raise HarnessDebtError("invalid_response", "response key set is not closed")
    if type(response.get("v")) is not int or response.get("v") != REQUEST_VERSION:
        raise HarnessDebtError("invalid_response", "response version is not 1")
    disposition = response.get("disposition")
    if type(disposition) is not str or disposition not in RESPONSE_DISPOSITIONS:
        raise HarnessDebtError("invalid_response", "response disposition is outside the closed set")
    debt_id = response.get("debt_id")
    reason = response.get("reason")
    if reason is not None and type(reason) is not str:
        raise HarnessDebtError("invalid_response", "response reason must be text or null")
    if disposition in ("created", "existing"):
        if not _is_uuid(debt_id):
            raise HarnessDebtError("invalid_response", "created/existing response lacks a lowercase UUID debt_id")
        if reason is not None:
            raise HarnessDebtError("invalid_response", "created/existing response must carry a null reason")
    else:
        if debt_id is not None:
            raise HarnessDebtError("invalid_response", "refused response must carry a null debt_id")
        if type(reason) is not str or reason not in REFUSAL_REASONS:
            raise HarnessDebtError("invalid_response", "refused response reason is outside the closed set")
    return dict(response)


# ---------------------------------------------------------------------------
# Port
# ---------------------------------------------------------------------------


class CleanupDebtPort:
    """Authoritative cleanup debt writer port over the migration-20 function.

    ``execute`` is a caller-supplied callable taking the canonical request bytes
    and returning the function's ``bytea`` response (``bytes``/``memoryview``).
    The port never invents a debt id and never writes SQL.
    """

    def __init__(self, execute: Callable[[bytes], Any]) -> None:
        if not callable(execute):
            raise HarnessDebtError("invalid_port", "CleanupDebtPort requires a callable execute")
        self._execute = execute

    def record(self, item: Any, reason: Any) -> str:
        request = build_cleanup_debt_request(item, reason)
        try:
            raw = self._execute(request)
        except HarnessDebtError:
            raise
        except Exception as exc:  # noqa: BLE001 - executor failure is fail-closed
            raise HarnessDebtError("execute_failed", f"{type(exc).__name__}: {exc}") from exc
        response = parse_cleanup_debt_response(raw)
        if response["disposition"] == "refused":
            raise HarnessDebtError(response["reason"], "cleanup debt writer refused the request")
        debt_id = response["debt_id"]
        if not _is_uuid(debt_id):
            raise HarnessDebtError("invalid_debt_id", "cleanup debt writer returned a non-UUID debt id")
        return debt_id


__all__ = [
    "CleanupDebtPort",
    "HarnessDebtError",
    "SQL_FUNCTION",
    "SQL_FUNCTION_SIGNATURE",
    "SQL_SELECT",
    "REQUEST_KEYS",
    "RESPONSE_KEYS",
    "RESPONSE_DISPOSITIONS",
    "SQL_REASON_CODES",
    "REASON_ALIASES",
    "REFUSAL_REASONS",
    "cleanup_debt_evidence_digest",
    "build_cleanup_debt_request",
    "parse_cleanup_debt_response",
]
