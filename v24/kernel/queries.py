"""Closed read-only query port over HostDB whitelists."""
from __future__ import annotations

import copy
from uuid import UUID

from v24.host.db import HostDBError, is_error

from .contracts import DebtState, PrincipalContext

_EXTERNAL = {"host_prepare", "host_release", "inspect_resource", "model_call", "tool_call"}


def _uuid(name, value):
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f"{name} must be a UUID") from exc


def _session_principal(value):
    if isinstance(value, PrincipalContext):
        value = value.principal_id
    if not isinstance(value, str) or not value:
        raise ValueError("principal context required")
    return _uuid("principal", value)


class HostQueryAdapter:
    """M1 QueryPort.  Reads never write, consume wakes, or probe existence."""

    def __init__(self, db):
        self._db = db

    @staticmethod
    def _copy(value):
        if is_error(value):
            return copy.deepcopy(value)
        if not isinstance(value, dict):
            raise HostDBError({"error": {"code": "malformed_query_response"}})
        return copy.deepcopy(value)

    def snapshot(self, run_id):
        return self.poll(run_id, 0)

    def poll(self, run_id, after_revision=0):
        return self._copy(self._db.poll(run_id, after_revision))

    def wait_check(self, run_id, registration_generation, epoch_no, after_event_seq):
        return self._copy(self._db.wait_check(run_id, registration_generation, epoch_no, after_event_seq))

    def host_scope(self, scope=None, after=None, limit=64):
        return self._copy(self._db.host_scopes(scope, after, limit))

    def host_runs(self, scope, after_created_at=None, after_run_id=None, limit=64):
        return self._copy(self._db.host_runs(scope, after_created_at, after_run_id, limit))

    def host_effects(self, scope, after_created_at=None, after_effect_id=None, limit=64):
        return self._copy(self._db.host_effects(scope, after_created_at, after_effect_id, limit))

    def host_run_effects(self, run, after_created_at=None, after_effect_id=None, limit=64):
        return self._copy(self._db.host_run_effects(run, after_created_at, after_effect_id, limit))

    def host_effect(self, effect):
        return self._copy(self._db.host_effect(effect))

    def host_scope_installs(self, scope, after=None, limit=64):
        return self._copy(self._db.host_scope_installs(scope, after, limit))

    def host_install_fibers(self, install, after=None, limit=64):
        return self._copy(self._db.host_install_fibers(install, after, limit))

    def host_run_pins(self, run, after=None, limit=64):
        return self._copy(self._db.host_run_pins(run, after, limit))

    def host_request(self, request_key):
        return self._copy(self._db.host_request(request_key))

    def resolve_session(self, principal, session_id):
        principal = _session_principal(principal)
        session_id = _uuid("session_id", session_id)
        return self._copy(self._db.resolve_session(principal, session_id))

    def debt_state(self, scope_id) -> DebtState:
        """Bounded kernel-work scan; exceptions become unknown, never False."""
        pending = None
        recovery_has_more = None
        try:
            pending = False
            cursor_at = cursor_id = None
            while True:
                page = self._db.host_effects(scope_id, cursor_at, cursor_id, 64)
                if is_error(page) or not isinstance(page.get("items"), list):
                    raise HostDBError(page if isinstance(page, dict) else {"error": {"code": "malformed_page"}})
                for item in page["items"]:
                    if item.get("kind") in _EXTERNAL and item.get("status") in ("ready", "claimed"):
                        pending = True
                if not page.get("has_more"):
                    break
                cursor = page.get("next_cursor")
                if not isinstance(cursor, dict):
                    raise HostDBError({"error": {"code": "next_cursor_invalid"}})
                cursor_at, cursor_id = cursor.get("created_at"), cursor.get("effect_id")
        except Exception:
            pending = None
        try:
            rows = self._db.recoverable_effects(scope_id, 16)
            recovery_has_more = None if len(rows) == 16 else False
        except Exception:
            recovery_has_more = None
        return DebtState(pending_work=pending, recovery_has_more=recovery_has_more)
