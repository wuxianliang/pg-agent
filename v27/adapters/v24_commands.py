"""Narrow V27 adapter over V24's typed session command port."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v24.kernel.commands import HostCommandAdapter
from v24.kernel.contracts import PrincipalContext, SessionRunFence

from v27.session.models import (
    CancelRequest,
    RespondRequest,
    StartRequest,
    SteerRequest,
    canonical_digest,
    derive_session_id,
    thaw_json,
)


class ScopeResolutionError(RuntimeError):
    def __init__(self, code: str = "config_unknown"):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ScopeResolution:
    scope_id: str
    owner_fiber_id: str | None
    catalog_digest: str


class StaticScopeResolver:
    """Deterministic transient-config resolver for pre-provisioned N1 fixtures.

    The mapping is supplied by the composition root.  It is not authority and
    performs no provisioning or database lookup.
    """

    def __init__(self, entries: Mapping[str, ScopeResolution]):
        self._entries = dict(entries)

    def resolve(self, principal: str, endpoint: str | None, catalog: Mapping[str, Any] | None) -> ScopeResolution:
        key = endpoint or ""
        entry = self._entries.get(key)
        if entry is None:
            raise ScopeResolutionError("config_unknown")
        digest = canonical_digest(catalog or {})
        if digest != entry.catalog_digest:
            raise ScopeResolutionError("config_unknown")
        return entry


def fixed_resolution(scope_id: str, owner_fiber_id: str | None, catalog: Mapping[str, Any]) -> ScopeResolution:
    return ScopeResolution(str(scope_id), None if owner_fiber_id is None else str(owner_fiber_id), canonical_digest(catalog))


class V24SessionCommandAdapter:
    """Consume only the typed V24 command adapter; no SQL/connection surface."""

    def __init__(self, commands: HostCommandAdapter, resolver: StaticScopeResolver):
        self._commands = commands
        self._resolver = resolver

    def session_start(self, request: StartRequest):
        resolution = self._resolver.resolve(request.principal, request.endpoint, request.catalog)
        return self._commands.session_start(
            PrincipalContext(request.principal), derive_session_id(request.client_session_key),
            resolution.scope_id, resolution.owner_fiber_id,
            thaw_json(request.input), thaw_json(request.budget), request.request_key,
        )

    @staticmethod
    def _fence(request: CancelRequest | SteerRequest | RespondRequest) -> SessionRunFence:
        return SessionRunFence(request.session_id, request.expected_run_id, request.expected_generation)

    def session_cancel(self, request: CancelRequest, principal: str):
        return self._commands.session_cancel(PrincipalContext(principal), self._fence(request), request.request_key)

    def session_steer(self, request: SteerRequest, principal: str):
        return self._commands.session_steer(
            PrincipalContext(principal), self._fence(request), request.instruction,
            thaw_json(request.successor_input), thaw_json(request.successor_budget), request.request_key,
        )

    def session_respond(self, request: RespondRequest, principal: str):
        return self._commands.session_respond(
            PrincipalContext(principal), self._fence(request), request.interaction_id,
            thaw_json(request.response), request.request_key,
        )


__all__ = [
    "ScopeResolution",
    "ScopeResolutionError",
    "StaticScopeResolver",
    "V24SessionCommandAdapter",
    "fixed_resolution",
]
