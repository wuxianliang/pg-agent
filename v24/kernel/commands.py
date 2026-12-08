"""Typed run-level command port over HostDB's fixed RPC surface."""
from __future__ import annotations

import copy
from uuid import UUID

from v24.host.db import HostContractError, is_error

from .contracts import CommandReceipt, PrincipalContext, SessionRunFence


def _uuid(name, value):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f"{name} must be a UUID") from exc


def _key(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise ValueError("request_key must be 1..512 characters")
    return value


def _json_object(name, value):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return copy.deepcopy(value)


def _generation(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("expected_generation must be a non-negative integer")
    return value


def _principal(value):
    if isinstance(value, PrincipalContext):
        value = value.principal_id
    if not isinstance(value, str) or not value:
        raise ValueError("principal context required")
    # SQL re-derives principal_id(session_user); this context never authorizes.
    return value


def _session_principal(value):
    return _uuid("principal", _principal(value))


def _nullable_uuid(name, value):
    return None if value is None else _uuid(name, value)


def _session_fence(value):
    if not isinstance(value, SessionRunFence):
        raise ValueError("fence must be a SessionRunFence")
    return (_uuid("session_id", value.session_id),
            _uuid("expected_run_id", value.expected_run_id),
            _generation(value.expected_generation))


def receipt_for(request_key: str, response) -> CommandReceipt:
    if not isinstance(response, dict):
        raise HostContractError("command RPC did not return an envelope")
    response = copy.deepcopy(response)
    if is_error(response):
        code = str((response.get("error") or {}).get("code") or "unknown")
        if code in {"request_conflict", "receipt_conflict", "payload_conflict"}:
            disposition, durable = "conflict", True
        elif code.startswith("stale") or code in {"already_terminal", "registration_stale"}:
            disposition, durable = "stale", True
        elif code.startswith("invalid"):
            disposition, durable = "invalid", False
        else:
            disposition, durable = "unknown", False
    else:
        raw = response.get("disposition")
        if raw not in ("committed", "replay", "deferred", "rejected"):
            disposition, durable = "unknown", False
        else:
            disposition, durable = raw, True
    return CommandReceipt(request_key=request_key, disposition=disposition,
                          response=response, durable=durable)


class HostCommandAdapter:
    """M1 CommandPort: the four existing run-level writes, no raw SQL."""

    def __init__(self, db):
        self._db = db

    def submit_start(self, principal, scope_id, owner_fiber_id, input, budget, request_key):
        _principal(principal)
        scope_id, owner_fiber_id = _uuid("scope_id", scope_id), _uuid("owner_fiber_id", owner_fiber_id)
        request_key = _key(request_key)
        response = self._db.start(scope_id, owner_fiber_id, _json_object("input", input),
                                  _json_object("budget", budget), request_key)
        return receipt_for(request_key, response)

    def submit_cancel(self, principal, run_id, expected_generation, request_key):
        _principal(principal)
        run_id, expected_generation, request_key = _uuid("run_id", run_id), _generation(expected_generation), _key(request_key)
        return receipt_for(request_key, self._db.cancel(run_id, expected_generation, request_key))

    def submit_steer(self, principal, run_id, instruction, expected_generation, request_key):
        _principal(principal)
        if not isinstance(instruction, str) or not 1 <= len(instruction) <= 8192:
            raise ValueError("instruction must be 1..8192 characters")
        run_id, expected_generation, request_key = _uuid("run_id", run_id), _generation(expected_generation), _key(request_key)
        return receipt_for(request_key, self._db.steer(run_id, instruction, expected_generation, request_key))

    def submit_respond(self, principal, run_id, interaction_id, response, expected_generation, request_key):
        _principal(principal)
        run_id, interaction_id = _uuid("run_id", run_id), _uuid("interaction_id", interaction_id)
        expected_generation, request_key = _generation(expected_generation), _key(request_key)
        result = self._db.respond(run_id, interaction_id, _json_object("response", response),
                                  expected_generation, request_key)
        return receipt_for(request_key, result)

    # -- M2 session-aware command surface ---------------------------------
    # The composite fence is deliberately one typed value.  Callers cannot
    # accidentally supply a generation from one run with another run's id.
    def session_start(self, principal, session_id, scope_id, owner_fiber_id,
                      input, budget, request_key):
        principal = _session_principal(principal)
        session_id, scope_id = _uuid("session_id", session_id), _uuid("scope_id", scope_id)
        owner_fiber_id = _nullable_uuid("owner_fiber_id", owner_fiber_id)
        request_key = _key(request_key)
        result = self._db.session_start(
            principal, session_id, scope_id, owner_fiber_id,
            _json_object("input", input), _json_object("budget", budget), request_key)
        return receipt_for(request_key, result)

    def session_cancel(self, principal, fence, request_key):
        principal = _session_principal(principal)
        session_id, expected_run_id, expected_generation = _session_fence(fence)
        request_key = _key(request_key)
        result = self._db.session_cancel(
            principal, session_id, expected_run_id, expected_generation, request_key)
        return receipt_for(request_key, result)

    def session_steer(self, principal, fence, instruction,
                      successor_input, successor_budget, request_key):
        principal = _session_principal(principal)
        session_id, expected_run_id, expected_generation = _session_fence(fence)
        if not isinstance(instruction, str) or not 1 <= len(instruction) <= 8192:
            raise ValueError("instruction must be 1..8192 characters")
        request_key = _key(request_key)
        result = self._db.session_steer(
            principal, session_id, instruction,
            _json_object("successor_input", successor_input),
            _json_object("successor_budget", successor_budget),
            expected_run_id, expected_generation, request_key)
        return receipt_for(request_key, result)

    def session_respond(self, principal, fence, interaction_id, response, request_key):
        principal = _session_principal(principal)
        session_id, expected_run_id, expected_generation = _session_fence(fence)
        interaction_id, request_key = _uuid("interaction_id", interaction_id), _key(request_key)
        result = self._db.session_respond(
            principal, session_id, interaction_id, _json_object("response", response),
            expected_run_id, expected_generation, request_key)
        return receipt_for(request_key, result)
