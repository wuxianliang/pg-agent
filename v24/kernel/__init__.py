"""V24 kernel boundary package.

M0 provides only transport-neutral types and the read-only baseline inventory;
it does not open database connections or change runtime behavior.
"""

from .contracts import (
    BackendCallSite,
    BackendMethodMatrixRow,
    CommandReceipt,
    DebtState,
    DispatchCapability,
    InventoryDocument,
    JsonObject,
    ObservationPage,
    PrincipalContext,
    PrincipalId,
    RecoveryPlan,
    RequestKey,
    RunFence,
    RunId,
    ScopeId,
    SessionId,
    SessionRunFence,
    SqlEntrypointInventory,
    SqlFileDigest,
)

__all__ = [
    "BackendCallSite",
    "BackendMethodMatrixRow",
    "CommandReceipt",
    "DebtState",
    "DispatchCapability",
    "InventoryDocument",
    "JsonObject",
    "ObservationPage",
    "PrincipalContext",
    "PrincipalId",
    "RecoveryPlan",
    "RequestKey",
    "RunFence",
    "RunId",
    "ScopeId",
    "SessionId",
    "SessionRunFence",
    "SqlEntrypointInventory",
    "SqlFileDigest",
]
