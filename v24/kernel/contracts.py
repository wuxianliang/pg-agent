"""Transport-neutral kernel boundary types.

This module intentionally contains only type declarations.  It does not import
or expose a database connection, cursor, SQL string, adapter, provider object,
or live dispatch closure.  M1+ ports narrow these values; SQL remains the
authority for canonicalization, permissions, replay and run/effect semantics.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal, NewType, TypeAlias, TypedDict

JsonObject: TypeAlias = dict[str, Any]
PrincipalId = NewType("PrincipalId", str)
RequestKey = NewType("RequestKey", str)
RunId = NewType("RunId", str)
SessionId = NewType("SessionId", str)
ScopeId = NewType("ScopeId", str)

Disposition: TypeAlias = Literal[
    "committed", "replay", "deferred", "rejected", "conflict",
    "stale", "invalid", "unknown"
]


@dataclass(frozen=True, slots=True)
class PrincipalContext:
    """Caller context supplied to a port; SQL re-derives it from session_user."""

    principal_id: PrincipalId


@dataclass(frozen=True, slots=True)
class RunFence:
    run_id: RunId
    driving_generation: int


@dataclass(frozen=True, slots=True)
class SessionRunFence:
    session_id: SessionId
    expected_run_id: RunId
    expected_generation: int


@dataclass(frozen=True, slots=True)
class CommandReceipt:
    request_key: RequestKey
    disposition: Disposition
    response: JsonObject
    durable: bool


@dataclass(frozen=True, slots=True)
class DebtState:
    # None means unknown; it is never evidence that debt has cleared.
    pending_work: bool | None
    recovery_has_more: bool | None


@dataclass(frozen=True, slots=True)
class RecoveryPlan:
    scope_id: ScopeId
    candidates: tuple[JsonObject, ...]
    has_more: bool | None
    unknown: bool = False


@dataclass(frozen=True, slots=True)
class DispatchCapability:
    """Same-process-only dispatch capability; never a wire protocol token."""

    scope_id: ScopeId
    effect_id: str
    run_id: RunId
    driver_epoch: int
    kind: str
    digest: str
    token: object
    same_process_only: Literal[True] = True
    serializable: Literal[False] = False


@dataclass(frozen=True, slots=True)
class ObservationPage:
    run: JsonObject
    effects: tuple[JsonObject, ...]
    pending: bool


@dataclass(frozen=True)
class StepResult:
    progress: bool = False
    dispatch: Callable[[], Any] | None = None
    token: Any = None
    idle: bool = True
    # None means unknown, never "debt cleared". Both False are an explicit
    # backend assertion that its authoritative journal indexes are empty.
    pending_work: bool | None = None
    recovery_has_more: bool | None = None


@dataclass(frozen=True)
class Observation:
    run: JsonObject
    effects: tuple[JsonObject, ...] = ()
    # Continue bounded discovery/refresh after the run leaves the step roster.
    pending: bool = False


@dataclass(frozen=True)
class StartResult:
    run_id: str
    scope_id: str | None = None
    realm: str | None = None
    binding: dict[str, Any] = field(default_factory=dict)
    run: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class RecoveryEffectPage:
    scope_id: ScopeId
    effects: tuple[JsonObject, ...]
    limit: int
    # The current SQL surface is bounded but has no keyset cursor.  A full
    # page therefore cannot prove whether more rows exist; that is M2 work.
    has_more: bool | None


class SqlFileDigest(TypedDict):
    path: str
    sha256: str
    bytes: int


class SqlEntrypointInventory(TypedDict):
    name: str
    signature: list[str]
    grant_roles: list[str]
    security: str
    volatility: str
    definition_file: str
    definition_line: int
    grant_file: str
    grant_line: int


class BackendMethodMatrixRow(TypedDict):
    method: str
    implemented: bool
    implementation_line: int | None
    in_driver_protocol: bool
    in_session_protocol: bool
    classification: str


class BackendCallSite(TypedDict):
    path: str
    line: int
    enclosing: str
    method: str
    access: str
    expression: str


class InventoryDocument(TypedDict):
    format: str
    git: dict[str, Any]
    sources: dict[str, Any]
    sql_public_entrypoints: list[SqlEntrypointInventory]
    hostdb: dict[str, Any]
    backend_method_matrix: list[BackendMethodMatrixRow]
    backend_call_sites: list[BackendCallSite]
    legacy_ui_runtime_call_sites: list[dict[str, Any]]
    sessions_json_active_binding: dict[str, Any]
    frozen_baseline_positions: list[dict[str, Any]]
