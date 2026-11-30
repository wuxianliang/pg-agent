"""Error taxonomy and the two stop states from blueprint §1.2."""
from __future__ import annotations

from enum import StrEnum
from typing import Any

__all__ = [
    "DISPOSITION",
    "ErrorCode",
    "CogcodeError",
    "repair_required",
    "stopped",
]


class ErrorCode(StrEnum):
    INVALID_CANDIDATE = "invalid_candidate"
    EVIDENCE_MISSING = "evidence_missing"
    STRUCTURE_MISMATCH = "structure_mismatch"
    BEHAVIOR_FAILED = "behavior_failed"
    BASELINE_CONFLICT = "baseline_conflict"
    SOURCE_PREIMAGE_MISMATCH = "source_preimage_mismatch"
    EXTERNAL_COORDINATE_LOST = "external_coordinate_lost"
    INDEPENDENT_REVIEW_UNAVAILABLE = "independent_review_unavailable"
    SANDBOX_FAILURE = "sandbox_failure"
    RESULT_BUNDLE_INVALID = "result_bundle_invalid"
    # Deterministic protocol/transport codes used by the adapters.
    INVALID_REQUEST = "invalid_request"
    REQUEST_CONFLICT = "request_conflict"
    IDEMPOTENCY_PAYLOAD_MISMATCH = "idempotency_payload_mismatch"
    NOT_FOUND = "not_found"
    STATE_CONFLICT = "state_conflict"
    UNAUTHORIZED = "unauthorized"
    UNSUPPORTED = "unsupported"
    INVALID_PATH = "invalid_path"
    PATCH_INVALID = "patch_invalid"
    OUTPUT_TOO_LARGE = "output_too_large"
    TIMEOUT = "timeout"


#: ``repair_required`` inputs are still known; ``stopped`` inputs assume an
#: external fact that is no longer true and must not be brute-forced.
DISPOSITION: dict[ErrorCode, str] = {
    ErrorCode.INVALID_CANDIDATE: "repair_required",
    ErrorCode.EVIDENCE_MISSING: "repair_required",
    ErrorCode.STRUCTURE_MISMATCH: "repair",
    ErrorCode.BEHAVIOR_FAILED: "repair",
    ErrorCode.BASELINE_CONFLICT: "stopped",
    ErrorCode.SOURCE_PREIMAGE_MISMATCH: "stopped",
    ErrorCode.EXTERNAL_COORDINATE_LOST: "stopped",
    ErrorCode.INDEPENDENT_REVIEW_UNAVAILABLE: "stopped",
    ErrorCode.SANDBOX_FAILURE: "environment",
    ErrorCode.RESULT_BUNDLE_INVALID: "repair_required",
}


class CogcodeError(Exception):
    """A stable, field-addressable domain error.

    ``code`` is a closed enum value; ``path`` is a JSON-pointer-ish field path
    such as ``nodes[2].concept_key``.  The message is for humans and never
    contains credentials or model prompt text.
    """

    def __init__(self, code: ErrorCode, message: str, *, path: str = "$",
                 details: dict[str, Any] | None = None):
        self.code = code
        self.message = message
        self.path = path
        self.details = dict(details or {})
        super().__init__(f"{code.value}: {message}")

    @property
    def disposition(self) -> str:
        return DISPOSITION.get(self.code, "repair_required")

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code.value,
            "message": self.message,
            "path": self.path,
            "disposition": self.disposition,
            "details": self.details,
        }


def repair_required(code: ErrorCode, message: str, *, path: str = "$",
                    details: dict[str, Any] | None = None) -> CogcodeError:
    if DISPOSITION.get(code) not in {"repair_required", "repair", "environment"}:
        raise ValueError(f"{code.value} is not a repair code")
    return CogcodeError(code, message, path=path, details=details)


def stopped(code: ErrorCode, message: str, *, path: str = "$",
            details: dict[str, Any] | None = None) -> CogcodeError:
    if DISPOSITION.get(code) != "stopped":
        raise ValueError(f"{code.value} is not a stopped code")
    return CogcodeError(code, message, path=path, details=details)
