"""V29 G8-A A1-start local control plane: ``POST start`` and ``GET snapshot``.

The control plane is the narrow, authenticated local surface in front of the
provisioned offline agent.  It owns four things and nothing else:

* the closed request/response DTOs for ``start`` and ``snapshot``;
* a local single-principal authorization stub;
* ``request_key`` replay/conflict classification plus the deduplicated
  single-worker wake;
* refusal of any widened run budget/catalog.

``GET snapshot`` is a pure read: it never starts, claims, or drives anything, and
it opens no writer transaction.  The wake is only a hint -- the run is the fact.

Local wire DTOs (version 1)::

    start request  {v, principal, client_session_key, request_key, text}
    start ok       {v, ok:true, disposition:"committed"|"replay", session_id,
                    run_id, generation, status:"running",
                    wake:"enqueued"|"deduplicated"|"none"}
    snapshot req   {v, principal, session_id, run_id, generation}
    snapshot ok    {v, ok:true, disposition:"committed", session_id, run_id,
                    generation, status, terminal, blocked_unknown,
                    cancel_requested, remaining_steps, steps_settled,
                    effects:{total,model,tool,settled,ready,claimed,succeeded,
                             failed,unknown,cancelled},
                    result:{reason}|null}
    error          {v, ok:false, disposition, error:{code, retryable}}

Refusal codes: ``invalid_args`` (closed shape, or an attempt to widen the frozen
budget/catalog), ``not_found_or_denied`` (principal, session, or run), 
``stale_generation``, ``request_conflict``, ``session_exists``, plus authority
codes that are forwarded only when they are in :data:`ERROR_CODES`.
"""
from __future__ import annotations

import threading
import uuid
from typing import Any, Mapping

from v29.contracts.envelope import SAFE_INTEGER_MAX
from v29.runtime.local_agent import LocalAgent, LocalAgentError
from v29.runtime.session import derive_session_id

CONTROL_VERSION = 1
START_KEYS = frozenset({"v", "principal", "client_session_key", "request_key", "text"})
SNAPSHOT_KEYS = frozenset({"v", "principal", "session_id", "run_id", "generation"})
ERROR_CODES = frozenset({
    "invalid_args",
    "request_conflict",
    "session_exists",
    "not_found_or_denied",
    "stale_generation",
    "config_unknown",
    "policy_mismatch",
    "invalid_state",
    "provider_unavailable",
    "unknown",
})
DISPOSITIONS = frozenset({"committed", "replay", "conflict", "stale", "invalid", "unknown"})
WAKE_STATES = frozenset({"enqueued", "deduplicated", "none"})
START_TEXT_LIMIT = 4096
REQUEST_KEY_LIMIT = 512
CLIENT_SESSION_KEY_LIMIT = 512
SNAPSHOT_EFFECT_KEYS = (
    "total", "model", "tool", "settled", "ready", "claimed",
    "succeeded", "failed", "unknown", "cancelled",
)


class _Reject(Exception):
    """Internal closed refusal carrying an exact DTO disposition/code."""

    def __init__(self, disposition: str, code: str, *, retryable: bool = False) -> None:
        if disposition not in DISPOSITIONS:
            raise ValueError("disposition")
        if code not in ERROR_CODES:
            raise ValueError("code")
        self.disposition = disposition
        self.code = code
        self.retryable = bool(retryable)
        super().__init__(f"{disposition}:{code}")


def _error_dto(reject: _Reject) -> dict[str, Any]:
    return {
        "v": CONTROL_VERSION,
        "ok": False,
        "disposition": reject.disposition,
        "error": {"code": reject.code, "retryable": reject.retryable},
    }


def _require_object(value: Any, keys: frozenset[str]) -> Mapping[str, Any]:
    if not isinstance(value, Mapping) or set(value) != keys:
        raise _Reject("invalid", "invalid_args")
    version = value["v"]
    if type(version) is not int or version != CONTROL_VERSION:
        raise _Reject("invalid", "invalid_args")
    return value


def _require_text(value: Any, limit: int) -> str:
    if type(value) is not str or not value or len(value) > limit:
        raise _Reject("invalid", "invalid_args")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise _Reject("invalid", "invalid_args") from None
    return value


def _require_uuid(value: Any) -> str:
    if type(value) is not str or not value:
        raise _Reject("invalid", "invalid_args")
    try:
        uuid.UUID(value)
    except (AttributeError, TypeError, ValueError):
        raise _Reject("invalid", "invalid_args") from None
    return value


def _require_int(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= SAFE_INTEGER_MAX:
        raise _Reject("invalid", "invalid_args")
    return value


class LocalControl:
    """The single authenticated local start/snapshot surface."""

    def __init__(self, agent: LocalAgent, *, authorized_principals: Any,
                 text_limit: int = START_TEXT_LIMIT) -> None:
        principals = frozenset(authorized_principals)
        if not principals or any(type(item) is not str or not item for item in principals):
            raise ValueError("authorized_principals")
        if type(text_limit) is not int or not 1 <= text_limit <= 65536:
            raise ValueError("text_limit")
        self.agent = agent
        self._authorized = principals
        self.text_limit = text_limit
        self.wake_log: list[dict[str, Any]] = []
        self._pending: list[str] = []
        self._pending_set: set[str] = set()
        # One local process, one authorized principal: the start verb serializes
        # its binding read, the authority call, and the wake so a second call
        # with the same request_key always observes the committed binding and
        # reports replay instead of racing a duplicate wake.
        self._start_lock = threading.Lock()
        self.start_calls = 0
        self.snapshot_calls = 0
        self.drive_calls = 0

    # -- authorization stub ------------------------------------------------

    @property
    def authorized_principals(self) -> frozenset[str]:
        return self._authorized

    def _authorize(self, principal: Any) -> str:
        principal = _require_text(principal, 256)
        if principal not in self._authorized:
            raise _Reject("invalid", "not_found_or_denied")
        return principal

    # -- wake -------------------------------------------------------------

    def _enqueue_wake(self, run_id: str) -> str:
        if run_id in self._pending_set:
            return "deduplicated"
        self._pending.append(run_id)
        self._pending_set.add(run_id)
        self.wake_log.append({"run_id": run_id, "reason": "start"})
        return "enqueued"

    @property
    def pending_wakes(self) -> tuple[str, ...]:
        return tuple(self._pending)

    # -- POST start --------------------------------------------------------

    def start(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """Start one run or report the authoritative replay/conflict refusal."""
        with self._start_lock:
            self.start_calls += 1
            return self._start_locked(request)

    def _start_locked(self, request: Mapping[str, Any]) -> dict[str, Any]:
        try:
            principal, client_key, request_key, text = self._start_payload(request)
        except _Reject as reject:
            return _error_dto(reject)

        session_id = derive_session_id(principal, client_key)
        binding = self.agent.read_binding(principal, session_id)
        replay_expected = (
            binding is not None and binding["current_run_request_key"] == request_key
        )
        try:
            response = self.agent.start(
                principal=principal, client_session_key=client_key,
                request_key=request_key, text=text,
            )
        except LocalAgentError:
            return _error_dto(_Reject("unknown", "unknown"))
        except Exception:  # noqa: BLE001 - the port already classifies its refusals
            return _error_dto(_Reject("unknown", "unknown"))

        if not response.get("ok"):
            code = response.get("error", {}).get("code") if isinstance(
                response.get("error"), Mapping) else None
            code = code if code in ERROR_CODES else "unknown"
            disposition = response.get("disposition")
            if disposition not in DISPOSITIONS:
                disposition = "unknown"
            retryable = bool(response.get("error", {}).get("retryable", False)) if isinstance(
                response.get("error"), Mapping) else False
            return _error_dto(_Reject(disposition, code, retryable=retryable))

        snapshot = response.get("snapshot")
        if not isinstance(snapshot, Mapping):
            return _error_dto(_Reject("unknown", "unknown"))
        run_id = response.get("run_id")
        session_id = response.get("session_id")
        if not isinstance(run_id, str) or not isinstance(session_id, str):
            return _error_dto(_Reject("unknown", "unknown"))
        if replay_expected:
            disposition = "replay"
            wake = "none"
        elif binding is not None:
            # The session already exists with another request key.  The frozen
            # start authority returns session_exists; never enqueue a wake for a
            # binding this call did not create.
            return _error_dto(_Reject("conflict", "session_exists"))
        else:
            disposition = "committed"
            wake = self._enqueue_wake(run_id)
        return {
            "v": CONTROL_VERSION,
            "ok": True,
            "disposition": disposition,
            "session_id": session_id,
            "run_id": run_id,
            "generation": int(snapshot["driving_generation"]),
            "status": str(snapshot["status"]),
            "wake": wake,
        }

    def _start_payload(self, request: Mapping[str, Any]) -> tuple[str, str, str, str]:
        value = _require_object(request, START_KEYS)
        # Only these exact request fields exist.  Anything that could widen the
        # frozen budget/catalog ("budget", "catalog", "owner_fiber_id", "model")
        # is an unknown field and therefore invalid_args, with zero side effects.
        principal = self._authorize(value["principal"])
        client_key = _require_text(value["client_session_key"], CLIENT_SESSION_KEY_LIMIT)
        request_key = _require_text(value["request_key"], REQUEST_KEY_LIMIT)
        text = _require_text(value["text"], self.text_limit)
        return principal, client_key, request_key, text

    # -- GET snapshot ------------------------------------------------------

    def snapshot(self, request: Mapping[str, Any]) -> dict[str, Any]:
        """Read the authorized run snapshot without start/claim/drive."""
        self.snapshot_calls += 1
        try:
            principal, session_id, run_id, generation = self._snapshot_payload(request)
            binding = self.agent.read_binding(principal, session_id)
            if binding is None or binding["current_run_id"] != run_id:
                raise _Reject("invalid", "not_found_or_denied")
            view = self.agent.read_run_view(run_id)
            if view is None:
                raise _Reject("invalid", "not_found_or_denied")
            if view["generation"] != generation:
                raise _Reject("stale", "stale_generation", retryable=True)
        except _Reject as reject:
            return _error_dto(reject)
        except Exception:  # noqa: BLE001 - a read failure is reported, never a write
            return _error_dto(_Reject("unknown", "unknown"))
        return {
            "v": CONTROL_VERSION,
            "ok": True,
            "disposition": "committed",
            "session_id": session_id,
            "run_id": run_id,
            "generation": generation,
            "status": view["status"],
            "terminal": view["terminal"],
            "blocked_unknown": view["blocked_unknown"],
            "cancel_requested": view["cancel_requested"],
            "remaining_steps": view["remaining_steps"],
            "steps_settled": view["steps_settled"],
            "effects": {name: int(view["effects"][name]) for name in SNAPSHOT_EFFECT_KEYS},
            "result": view["result"],
        }

    def _snapshot_payload(self, request: Mapping[str, Any]) -> tuple[str, str, str, int]:
        value = _require_object(request, SNAPSHOT_KEYS)
        principal = self._authorize(value["principal"])
        session_id = _require_uuid(value["session_id"])
        run_id = _require_uuid(value["run_id"])
        generation = _require_int(value["generation"])
        return principal, session_id, run_id, generation

    # -- single local worker ----------------------------------------------

    def run_pending(self, *, max_runs: int = 1) -> list[dict[str, Any]]:
        """Drain at most ``max_runs`` deduplicated wake hints through one worker."""
        if type(max_runs) is not int or max_runs < 1:
            raise ValueError("max_runs")
        results: list[dict[str, Any]] = []
        while self._pending and len(results) < max_runs:
            run_id = self._pending.pop(0)
            self._pending_set.discard(run_id)
            self.drive_calls += 1
            try:
                outcome = self.agent.drive(run_id)
            except Exception as exc:  # noqa: BLE001 - the worker never raises past control
                code = exc.code if isinstance(exc, LocalAgentError) else "unknown"
                results.append({
                    "ok": False, "disposition": "invalid", "run_id": run_id,
                    "status": None, "steps": 0, "terminal": False,
                    "blocked_unknown": False,
                    "error": {"code": code, "retryable": False},
                })
                continue
            results.append({
                "ok": True,
                "disposition": "committed",
                "run_id": run_id,
                "status": str(outcome["status"]),
                "steps": int(outcome["steps"]),
                "terminal": bool(outcome["terminal"]),
                "blocked_unknown": bool(outcome["blocked_unknown"]),
            })
        return results


__all__ = [
    "CONTROL_VERSION", "START_KEYS", "SNAPSHOT_KEYS", "ERROR_CODES",
    "DISPOSITIONS", "WAKE_STATES", "START_TEXT_LIMIT", "REQUEST_KEY_LIMIT",
    "CLIENT_SESSION_KEY_LIMIT", "SNAPSHOT_EFFECT_KEYS", "LocalControl",
]
