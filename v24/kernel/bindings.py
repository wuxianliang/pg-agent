"""Typed session-binding port over the closed M2 read surface.

SQL remains the sole binding authority.  This module only validates and copies
the closed ``resolve_session`` envelope; it exposes no connection, cursor, raw
SQL, session enumeration, or legacy import mutation surface.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from v24.host.db import HostContractError, HostDBError, error_code, is_error

from .contracts import JsonObject, RunId, SessionId


@dataclass(frozen=True, slots=True)
class BindingSnapshot:
    session_id: SessionId
    current_run_id: RunId
    binding_generation: int
    run: JsonObject | None = None
    revision: int | None = None


@dataclass(frozen=True, slots=True)
class BindingImport:
    session_id: SessionId
    current_run_id: RunId
    provenance: JsonObject


class SessionBindingUnavailable(RuntimeError):
    """The requested binding surface is outside the narrow Python port."""


class SessionBindingPort(Protocol):
    def resolve_session(self, principal, session_id) -> BindingSnapshot | None: ...
    def import_binding(self, principal, binding: BindingImport, request_key) -> BindingSnapshot: ...
    def status(self, principal, session_id) -> BindingSnapshot | None: ...


def _uuid(name, value):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f"{name} must be a UUID") from exc


def _generation(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise HostContractError("malformed binding generation")
    return value


def snapshot_from_resolve(response) -> BindingSnapshot | None:
    """Convert one closed SQL read envelope without probing a second source."""
    if not isinstance(response, dict):
        raise HostContractError("resolve_session did not return an envelope")
    response = copy.deepcopy(response)
    if is_error(response):
        if error_code(response) == "not_found_or_denied":
            return None
        raise HostDBError(response)
    session = response.get("session")
    run = response.get("run")
    revision = response.get("revision_cursor")
    if not isinstance(session, dict) or not isinstance(run, dict):
        raise HostContractError("malformed resolve_session envelope")
    try:
        session_id = _uuid("session_id", session.get("session_id"))
        current_run_id = _uuid("current_run_id", session.get("current_run_id"))
        generation = _generation(session.get("binding_generation"))
    except (TypeError, ValueError) as exc:
        raise HostContractError("malformed resolve_session binding") from exc
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise HostContractError("malformed resolve_session revision")
    return BindingSnapshot(session_id=SessionId(session_id),
                           current_run_id=RunId(current_run_id),
                           binding_generation=generation,
                           run=copy.deepcopy(run), revision=revision)


class HostSessionBindingPort:
    """Read-only binding port backed by a closed QueryPort implementation."""

    def __init__(self, queries):
        self._queries = queries

    def resolve_session(self, principal, session_id) -> BindingSnapshot | None:
        return snapshot_from_resolve(self._queries.resolve_session(principal, session_id))

    def status(self, principal, session_id) -> BindingSnapshot | None:
        return self.resolve_session(principal, session_id)

    def import_binding(self, principal, binding: BindingImport, request_key) -> BindingSnapshot:
        raise SessionBindingUnavailable(
            "session_import_binding is an admin-only migration surface outside this port")


class NoSessionBindingPort:
    """Fail-closed placeholder; it stores no state and opens no resources."""

    def resolve_session(self, principal, session_id) -> BindingSnapshot | None:
        raise SessionBindingUnavailable("session binding port is not configured")

    def import_binding(self, principal, binding: BindingImport, request_key) -> BindingSnapshot:
        raise SessionBindingUnavailable("session bindings are an admin migration surface")

    def status(self, principal, session_id) -> BindingSnapshot | None:
        raise SessionBindingUnavailable("session binding port is not configured")
