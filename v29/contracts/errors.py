"""Error primitives for the frozen v29-exec-seam/v1 surface."""
from __future__ import annotations

INVALID_ARGS = "invalid_args"
STALE_GENERATION = "stale_generation"
INVALID_STATE = "invalid_state"


class ContractError(ValueError):
    code = INVALID_ARGS
    retryable = False

    def __init__(self, detail: str | None = None) -> None:
        super().__init__(detail or self.code)
        self.detail = detail

    def error_object(self) -> dict[str, object]:
        error: dict[str, object] = {"code": self.code, "retryable": self.retryable}
        if self.detail is not None:
            error["detail"] = self.detail
        return error


class CanonicalJSONError(ContractError):
    pass


class EnvelopeError(ContractError):
    pass


class IdentityError(ContractError):
    pass


__all__ = [
    "INVALID_ARGS",
    "STALE_GENERATION",
    "INVALID_STATE",
    "ContractError",
    "CanonicalJSONError",
    "EnvelopeError",
    "IdentityError",
]
