"""Typed session-binding port contract placeholder.

No SQL implementation exists in M1.  The binding authority tables and RPCs are
M2 schema work; this module only gives consumers a typed seam and fails closed
if asked to use it early.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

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
    """M2 binding authority is intentionally absent in M1."""


class SessionBindingPort(Protocol):
    def resolve_session(self, principal, session_id) -> BindingSnapshot: ...
    def import_binding(self, principal, binding: BindingImport, request_key) -> BindingSnapshot: ...
    def status(self, principal, session_id) -> BindingSnapshot: ...


class NoSessionBindingPort:
    """Fail-closed M1 placeholder; it stores no state and opens no resources."""

    def resolve_session(self, principal, session_id) -> BindingSnapshot:
        raise SessionBindingUnavailable("session bindings are M2 schema work")

    def import_binding(self, principal, binding: BindingImport, request_key) -> BindingSnapshot:
        raise SessionBindingUnavailable("session bindings are M2 schema work")

    def status(self, principal, session_id) -> BindingSnapshot:
        raise SessionBindingUnavailable("session bindings are M2 schema work")
