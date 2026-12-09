"""Same-process V27 runtime worker and public session-control composition."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Mapping

from v27.adapters.v24_commands import ScopeResolutionError, V24SessionCommandAdapter
from v27.adapters.v24_driver import DriverCapabilityUnavailable, V24DriverPortAdapter
from v27.adapters.v24_queries import NotFoundOrDenied, QueryRead, RegistrationStale, V24SessionQueryAdapter
from v27.providers.base import ProviderOwner
from v27.runtime.attempt import AttemptLifecycleTracker
from v27.runtime.delivery import DeliveryCoordinator
from v27.runtime.incarnation import IncarnationRegistration, SessionIncarnationIndex, StaleIncarnation
from v27.runtime.liveness import LivenessMonitor
from v27.runtime.recovery import RecoverySanitizer
from v27.runtime.start_stop_fence import StartStopFenceCoordinator, StaleFence
from v27.runtime.terminal_barrier import TerminalCommitBarrier, TerminalBarrierResult
from v27.session.api import CursorEvidence, advance_cursor
from v27.session.models import (
    CONTRACT_VERSION,
    CancelRequest,
    Cursor,
    Error,
    PollRequest,
    RespondRequest,
    ResponseEnvelope,
    StartRequest,
    SteerRequest,
    WaitRequest,
    Wake,
    derive_session_id,
    thaw_json,
)

TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled", "blocked_unknown"})


@dataclass(frozen=True)
class ReadWindow:
    snapshot: Mapping[str, Any]
    cursor: Cursor
    events: tuple
    wake: Wake | None = None




@dataclass(frozen=True)
class PreparedGatewayDispatch:
    """Owner-thread prepared handoff; only ``owner/captured`` crosses to IO."""

    binding: object
    scope_id: str
    step: object
    captured: object
    identity: object
    fence: object
    owner: ProviderOwner
    tracker: AttemptLifecycleTracker
    generation: int


class RuntimeWorker:
    """Transient coordinator around V24 DriverPort and an injected gateway."""

    def __init__(self, driver: V24DriverPortAdapter, gateway, *,
                 incarnations: SessionIncarnationIndex | None = None,
                 delivery: DeliveryCoordinator | None = None,
                 max_steps: int = 16, reconcile_limit: int = 8,
                 backoff_ms=lambda attempt: min(100 * (2 ** attempt), 5000),
                 sleep_ms=lambda ms: None,
                 liveness_clock=None, event_publisher=None, recovery_sanitizer=None):
        self.driver = driver
        self.gateway = gateway
        self.incarnations = incarnations or SessionIncarnationIndex()
        self.delivery = delivery or DeliveryCoordinator()
        self.fences = StartStopFenceCoordinator(self.incarnations.incarnation_id)
        self.barrier = TerminalCommitBarrier()
        self.max_steps = max_steps
        self.reconcile_limit = reconcile_limit
        self.backoff_ms = backoff_ms
        self.sleep_ms = sleep_ms
        self._trackers: dict[tuple[str, str, int], AttemptLifecycleTracker] = {}
        self._owners: dict[tuple[str, str, int], ProviderOwner] = {}
        self._reconcile_debt: dict[str, dict[str, Any]] = {}
        self._config_debt: dict[tuple[str, str, int], str] = {}
        self._notifications: list = []
        self._last_step = None
        self.publisher = None
        self.event_publisher = event_publisher
        self.recovery = recovery_sanitizer or RecoverySanitizer()
        self._liveness_clock = liveness_clock
        self._liveness_lock = threading.Lock()
        self._liveness: dict[tuple[str, str, int], LivenessMonitor] = {}

    def attach(self, binding, endpoint: str = "core") -> IncarnationRegistration:
        return self.incarnations.register(
            endpoint, str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation),
        )

    def validate(self, registration: IncarnationRegistration) -> bool:
        return self.incarnations.validate(registration)

    def _tracker(self, binding) -> AttemptLifecycleTracker:
        key = (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))
        return self._trackers.setdefault(key, AttemptLifecycleTracker())

    def _liveness_key(self, binding) -> tuple[str, str, int]:
        return (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))

    def _liveness_monitor(self, binding) -> LivenessMonitor:
        key = self._liveness_key(binding)
        with self._liveness_lock:
            monitor = self._liveness.get(key)
            if monitor is None:
                monitor = LivenessMonitor(clock_ms=self._liveness_clock)
                self._liveness[key] = monitor
            return monitor

    def _liveness_progress(self, binding, evidence) -> None:
        self._liveness_monitor(binding).emit_progress(evidence)

    def record_heartbeat(self, binding):
        return self._liveness_monitor(binding).emit_heartbeat()

    def liveness_snapshot(self, binding, *, now_ms=None):
        return self._liveness_monitor(binding).snapshot(now_ms=now_ms)

    def _owner(self, binding, fence, catalog) -> ProviderOwner:
        key = (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))
        owner = self._owners.get(key)
        if owner is None:
            owner = self.gateway.start(
                f"{binding.session_id}:{binding.current_run_id}:{binding.binding_generation}",
                fence.to_mapping(), catalog,
            )
            self._owners[key] = owner
        return owner

    def _notify(self) -> None:
        for callback in list(self._notifications):
            callback()

    def add_notification_listener(self, callback) -> None:
        self._notifications.append(callback)

    def prepare_dispatch(self, binding, registration: IncarnationRegistration,
                         catalog: Mapping[str, Any] | None) -> PreparedGatewayDispatch | None:
        """Prepare at most one captured dispatch on the owner thread.

        The returned object separates DB/journal ownership from external IO:
        callers may execute ``gateway.send(owner, captured)`` on an IO worker,
        but must call ``finish_dispatch`` on the original owner thread.
        """
        self.validate(registration)
        key = (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))
        if catalog is None:
            self._config_debt[key] = "config_unknown"
            self._last_step = None
            return None
        self._config_debt.pop(key, None)
        scope_id = str((binding.run or {})["scope_id"])
        tracker = self._tracker(binding)
        step = self.driver.step(scope_id)
        debt_view = self.recovery.assess_step(step)
        if debt_view.state == "unknown":
            entry = self._reconcile_debt.setdefault(str(scope_id), {"reason": "debt_unknown", "queries": 0})
            entry.update({
                "debt_state": "unknown",
                "pending_work": debt_view.pending_work,
                "recovery_has_more": debt_view.recovery_has_more,
                "retain_debt": True,
            })
        if step.dispatch is None:
            self._last_step = step
            return None
        captured = self.driver.captured_dispatch(step)
        identity = captured.identity
        generation = int((binding.run or {}).get("driving_generation") or identity.run_id and 1)
        fence = self.fences.capture(
            str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation),
            generation, identity.driver_epoch,
        )
        tracker.capture(identity)
        self._liveness_progress(binding, {"stage": "prepared", "attempt_id": identity.attempt_id})
        self.delivery.captured(str(binding.session_id), str(binding.current_run_id))
        owner = self._owner(binding, fence, catalog)
        tracker.mark_dispatching()
        self._liveness_progress(binding, {"stage": "dispatching", "attempt_id": identity.attempt_id})
        self.fences.validate(
            fence, session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation), expected_generation=generation,
        )
        self._last_step = step
        return PreparedGatewayDispatch(
            binding, scope_id, step, captured, identity, fence, owner, tracker, generation,
        )

    def finish_dispatch(self, prepared: PreparedGatewayDispatch, result) -> None:
        """Settle one prepared dispatch on the owner thread after gateway IO."""
        binding = prepared.binding
        fence = prepared.fence
        tracker = prepared.tracker
        identity = prepared.identity
        tracker.mark_execution(result.disposition)
        self._liveness_progress(binding, {"stage": result.disposition, "attempt_id": identity.attempt_id})
        if result.disposition == "send_uncertain" or result.cleanup != "complete":
            self.delivery.uncertain(str(binding.session_id), str(binding.current_run_id))
        outcome = self.driver.outcome_from_execution(result)
        self.fences.validate(
            fence, session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation), expected_generation=prepared.generation,
        )
        try:
            self.driver.complete(prepared.scope_id, prepared.step.token, outcome)
        except Exception:
            tracker.mark_settle_pending()
            self._liveness_progress(binding, {"stage": "settle_pending", "attempt_id": identity.attempt_id})
            self._reconcile_debt[identity.attempt_id] = {
                "identity": identity.to_mapping(), "reason": "settle_pending", "queries": 0,
            }
            raise
        tracker.mark_settled()
        self._liveness_progress(binding, {"stage": "settled", "attempt_id": identity.attempt_id})
        self._notify()
        if result.disposition == "send_uncertain":
            self._reconcile_uncertain(prepared.owner, identity, result)
        if result.cleanup != "complete":
            try:
                tracker.mark_debt()
            except RuntimeError:
                pass

    def pump(self, binding, registration: IncarnationRegistration, catalog: Mapping[str, Any] | None) -> int:
        completed = 0
        for _ in range(self.max_steps):
            prepared = self.prepare_dispatch(binding, registration, catalog)
            if prepared is None:
                if not getattr(self._last_step, "progress", False):
                    break
                continue
            result = self.gateway.send(prepared.owner, prepared.captured)
            self.finish_dispatch(prepared, result)
            completed += 1
        return completed

    def _reconcile_uncertain(self, owner: ProviderOwner, identity, result) -> None:
        debt = self._reconcile_debt.setdefault(identity.attempt_id, {
            "identity": identity.to_mapping(), "reason": "send_uncertain", "queries": 0,
            "blocked": False,
        })
        for attempt in range(self.reconcile_limit):
            status = self.gateway.status(owner, identity)
            debt["queries"] = int(debt.get("queries", 0)) + 1
            if status in {"found", "known_not_sent"}:
                try:
                    self.driver.reconcile_original(identity, result)
                except (DriverCapabilityUnavailable, AttributeError):
                    debt["blocked"] = True
                    debt["reason"] = "reconcile_original_unavailable"
                    self._mark_blocked(identity)
                    return
                debt["reason"] = "reconciled"
                debt["blocked"] = False
                return
            self.sleep_ms(self.backoff_ms(attempt))
        debt["blocked"] = True
        debt["reason"] = "status_still_unknown"
        self._mark_blocked(identity)

    def _mark_blocked(self, identity) -> None:
        for tracker in self._trackers.values():
            snapshot = tracker.snapshot()
            if snapshot.identity == identity:
                try:
                    if tracker.snapshot().stage != "debt":
                        tracker.mark_debt()
                    tracker.mark_blocked_unknown()
                except RuntimeError:
                    pass

    def stop(self, binding) -> None:
        self.fences.stop(str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))

    def successor(self, old_binding) -> None:
        self.fences.successor(
            str(old_binding.session_id), str(old_binding.current_run_id), int(old_binding.binding_generation),
        )

    def reconcile_debt(self) -> dict[str, dict[str, Any]]:
        return {key: dict(value) for key, value in self._reconcile_debt.items()}

    def config_debt(self) -> dict[tuple[str, str, int], str]:
        return dict(self._config_debt)

    def run_terminal_barrier(self, binding, recheck) -> TerminalBarrierResult:
        scope_id = str((binding.run or {})["scope_id"])
        key = (str(binding.session_id), str(binding.current_run_id), int(binding.binding_generation))
        tracker = self._trackers.get(key)
        owner = self._owners.get(key)

        def drain_check():
            active = bool(tracker is not None and tracker.active)
            maintenance = self.driver.step(scope_id, allow_dispatch=False)
            residual = {}
            debt_view = self.recovery.assess_step(maintenance)
            if debt_view.state == "unknown":
                residual["debt"] = "unknown"
            elif debt_view.state == "debt":
                residual["debt"] = "present"
            return (not active, residual)

        def teardown():
            if owner is None:
                return "complete"
            return self.gateway.cleanup(owner).state

        # The barrier itself is N1-scoped; the publisher hook is injected by
        # composition and retried with the identical staged delta.
        self.barrier.publisher = self.event_publisher if self.event_publisher is not None else self.publisher
        return self.barrier.run(
            session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation),
            drain_check=drain_check, recheck=recheck, teardown=teardown,
        )

    def close(self) -> None:
        self.driver.close()


class SessionControlAPI:
    """N1 same-process six-verb facade consuming only V24 typed-port adapters."""

    def __init__(self, commands: V24SessionCommandAdapter, queries: V24SessionQueryAdapter,
                 worker: RuntimeWorker, *, endpoint: str = "core"):
        self.commands = commands
        self.queries = queries
        self.worker = worker
        self.endpoint = endpoint
        self._catalogs: dict[str, Mapping[str, Any]] = {}
        self._condition = threading.Condition()
        self._waiter_tokens: set[tuple[str, str, str]] = set()
        self.worker.add_notification_listener(self._notify_waiters)

    def _notify_waiters(self) -> None:
        with self._condition:
            self._condition.notify_all()

    @staticmethod
    def _error(disposition: str, code: str, retryable: bool, session_id: str,
               run_id: str | None = None, binding_generation: int | None = None,
               snapshot=None, cursor=None, delivery=None) -> ResponseEnvelope:
        return ResponseEnvelope(
            v=CONTRACT_VERSION, ok=False, disposition=disposition,
            session_id=session_id, run_id=run_id, binding_generation=binding_generation,
            snapshot=snapshot, cursor=cursor, delivery=delivery, error=Error(code, retryable),
        )

    @staticmethod
    def _public_snapshot(binding, projection: Mapping[str, Any]) -> dict[str, Any]:
        snapshot = dict(projection)
        status = str(snapshot.get("status"))
        if status == "running":
            state = "active"
        elif status == "waiting":
            state = "waiting"
        elif status == "blocked_unknown":
            state = "blocked_unknown"
        elif status in TERMINAL_STATUSES:
            state = "terminal"
        else:
            state = status
        snapshot["state"] = state
        snapshot["session_id"] = str(binding.session_id)
        snapshot["binding_generation"] = int(binding.binding_generation)
        interaction = snapshot.get("interaction")
        if isinstance(interaction, Mapping):
            snapshot["waiting_interaction"] = dict(interaction)
        return snapshot

    def _resolve(self, principal: str, session_id: str):
        return self.queries.resolve_session(principal, session_id)

    def _read_window(self, binding, after_event_seq: int) -> ReadWindow:
        run_id = str(binding.current_run_id)
        first = self.queries.poll(run_id, 0)  # events deliberately discarded
        registration = first.registration_generation
        epoch = first.epoch_no
        last_error = None
        read = None
        for _ in range(2):
            try:
                read = self.queries.wait_check(run_id, registration, epoch, after_event_seq)
                break
            except RegistrationStale as exc:
                last_error = exc
                refreshed = self.queries.poll(run_id, 0)
                registration = refreshed.registration_generation
                epoch = refreshed.epoch_no
        if read is None:
            raise last_error or RegistrationStale()
        snapshot = self._public_snapshot(binding, read.snapshot)
        seqs = tuple(event.seq for event in read.events)
        evidence = CursorEvidence(
            session_id=str(binding.session_id), run_id=run_id,
            binding_generation=int(binding.binding_generation),
            registration_generation=read.registration_generation,
            epoch_no=read.epoch_no, revision=read.revision, snapshot=snapshot,
        )
        cursor = advance_cursor(
            evidence, after_event_seq, seqs,
            incarnation_id=self.worker.incarnations.incarnation_id,
        )
        wake = None
        if read.wake is not None:
            wake = Wake(bool(read.wake["ready"]), str(read.wake["reason"]))
        return ReadWindow(snapshot, cursor, tuple(read.events), wake)

    def _read_envelope(self, binding, window: ReadWindow, *, wake: Wake | None = None) -> ResponseEnvelope:
        return ResponseEnvelope(
            v=CONTRACT_VERSION, ok=True, disposition="committed",
            session_id=str(binding.session_id), run_id=str(binding.current_run_id),
            binding_generation=int(binding.binding_generation), snapshot=window.snapshot,
            cursor=window.cursor, wake=wake if wake is not None else window.wake,
        )

    def _stale_read(self, binding, window: ReadWindow, code: str) -> ResponseEnvelope:
        return self._error(
            "stale", code, code in {"redirected", "cursor_stale"}, str(binding.session_id),
            str(binding.current_run_id), int(binding.binding_generation),
            snapshot=window.snapshot, cursor=window.cursor,
        )

    def _not_found(self, session_id: str) -> ResponseEnvelope:
        return self._error("invalid", "not_found_or_denied", False, session_id)

    def _receipt_error(self, receipt, session_id: str) -> ResponseEnvelope:
        response = receipt.response if isinstance(receipt.response, Mapping) else {}
        error = response.get("error") if isinstance(response.get("error"), Mapping) else {}
        code = str(error.get("code") or "unknown")
        detail = error.get("detail") if isinstance(error.get("detail"), Mapping) else {}
        if receipt.disposition == "conflict":
            code = "session_exists" if detail.get("reason") == "session_binding_exists" else "request_conflict"
            return self._error("conflict", code, False, session_id)
        if receipt.disposition == "stale":
            if code not in {"stale_generation", "already_terminal", "interaction_mismatch", "interaction_pending", "blocked_unknown"}:
                code = "stale_generation"
            return self._error("stale", code, True, session_id)
        if receipt.disposition == "invalid":
            return self._error("invalid", "invalid_args", False, session_id)
        if code not in {
            "invalid_args", "request_conflict", "session_exists", "not_found_or_denied",
            "stale_generation", "already_terminal", "interaction_pending", "interaction_mismatch",
            "blocked_unknown", "session_busy", "setup_incomplete", "successor_template_required",
            "redirected", "cursor_stale", "cursor_expired", "registration_stale", "config_unknown",
            "provider_unavailable", "teardown_uncertain", "unknown",
        }:
            code = "unknown"
        return self._error("unknown", code, True, session_id)

    def _maintenance(self, principal: str, binding, catalog, prior_binding=None, *, cancel: bool = False):
        if prior_binding is not None and (
            str(prior_binding.current_run_id) != str(binding.current_run_id)
            or int(prior_binding.binding_generation) != int(binding.binding_generation)
        ):
            self.worker.successor(prior_binding)
        if cancel:
            self.worker.stop(binding)
        registration = self.worker.attach(binding, self.endpoint)
        self.worker.pump(binding, registration, catalog)
        current = self._resolve(principal, str(binding.session_id)) or binding
        status = str((current.run or {}).get("status"))
        if status in TERMINAL_STATUSES:
            expected = (str(current.session_id), str(current.current_run_id), int(current.binding_generation), status)

            def recheck():
                again = self._resolve(principal, str(current.session_id))
                return again is not None and (
                    str(again.session_id), str(again.current_run_id), int(again.binding_generation),
                    str((again.run or {}).get("status")),
                ) == expected

            self.worker.run_terminal_barrier(current, recheck)
        return current

    def _finish_write(self, principal: str, session_id: str, receipt, *,
                      catalog=None, prior_binding=None, cancel: bool = False) -> ResponseEnvelope:
        if receipt.disposition not in {"committed", "replay"}:
            return self._receipt_error(receipt, session_id)
        binding = self._resolve(principal, session_id)
        if binding is None:
            return self._error("unknown", "unknown", True, session_id)

        def fingerprint(item):
            if item is None:
                return None
            run = item.run or {}
            return (
                str(item.current_run_id), int(item.binding_generation),
                str(run.get("status")), int(run.get("driving_generation") or 0),
                int(run.get("revision") or item.revision or 0),
            )

        # V24 exact-replays return the original committed response byte-for-byte.
        # A committed mutation cannot be a no-op, so compare authoritative
        # binding/run evidence before any V27 maintenance.  An unchanged
        # fingerprint after a committed response is therefore replay evidence,
        # not a second idempotency authority.
        disposition = receipt.disposition
        if disposition == "committed" and fingerprint(prior_binding) == fingerprint(binding):
            disposition = "replay"
        self.worker.delivery.command_committed(session_id, str(binding.current_run_id))
        current = self._maintenance(principal, binding, catalog, prior_binding, cancel=cancel)
        window = self._read_window(current, 0)
        delivery = self.worker.delivery.current(session_id, str(current.current_run_id)).state
        return ResponseEnvelope(
            v=CONTRACT_VERSION, ok=True, disposition=disposition,
            session_id=session_id, run_id=str(current.current_run_id),
            binding_generation=int(current.binding_generation), snapshot=window.snapshot,
            cursor=window.cursor, delivery=delivery,
        )

    def start(self, request: StartRequest) -> ResponseEnvelope:
        session_id = derive_session_id(request.client_session_key)
        prior = self._resolve(request.principal, session_id)
        try:
            receipt = self.commands.session_start(request)
        except ScopeResolutionError as exc:
            return self._error("invalid", exc.code, True, session_id)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, session_id)
        if receipt.disposition in {"committed", "replay"}:
            self._catalogs[session_id] = thaw_json(request.catalog or {})
        return self._finish_write(
            request.principal, session_id, receipt,
            catalog=self._catalogs.get(session_id), prior_binding=prior,
        )

    def cancel(self, principal: str, request: CancelRequest) -> ResponseEnvelope:
        prior = self._resolve(principal, request.session_id)
        try:
            receipt = self.commands.session_cancel(request, principal)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, request.session_id)
        return self._finish_write(
            principal, request.session_id, receipt,
            catalog=self._catalogs.get(request.session_id), prior_binding=prior, cancel=True,
        )

    def steer(self, principal: str, request: SteerRequest) -> ResponseEnvelope:
        prior = self._resolve(principal, request.session_id)
        if prior is not None and str(prior.current_run_id) == request.expected_run_id:
            status = str((prior.run or {}).get("status"))
            if status in TERMINAL_STATUSES:
                expected = (str(prior.session_id), str(prior.current_run_id), int(prior.binding_generation), status)

                def recheck():
                    again = self._resolve(principal, request.session_id)
                    return again is not None and (
                        str(again.session_id), str(again.current_run_id), int(again.binding_generation),
                        str((again.run or {}).get("status")),
                    ) == expected

                barrier = self.worker.run_terminal_barrier(prior, recheck)
                if not barrier.successor_allowed:
                    return self._error(
                        "unknown", "teardown_uncertain", True, request.session_id,
                        request.expected_run_id, int(prior.binding_generation),
                    )
        try:
            receipt = self.commands.session_steer(request, principal)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, request.session_id)
        return self._finish_write(
            principal, request.session_id, receipt,
            catalog=self._catalogs.get(request.session_id), prior_binding=prior,
        )

    def respond(self, principal: str, request: RespondRequest) -> ResponseEnvelope:
        prior = self._resolve(principal, request.session_id)
        try:
            receipt = self.commands.session_respond(request, principal)
        except (ValueError, TypeError):
            return self._error("invalid", "invalid_args", False, request.session_id)
        return self._finish_write(
            principal, request.session_id, receipt,
            catalog=self._catalogs.get(request.session_id), prior_binding=prior,
        )

    def _cursor_read(self, principal: str, session_id: str, cursor: Cursor | None):
        binding = self._resolve(principal, session_id)
        if binding is None:
            return None, self._not_found(session_id)
        if cursor is not None and (
            cursor.session_id != session_id
            or cursor.run_id != str(binding.current_run_id)
            or cursor.binding_generation != int(binding.binding_generation)
        ):
            window = self._read_window(binding, 0)
            return (binding, window), self._stale_read(binding, window, "redirected")
        if cursor is not None and cursor.incarnation_id != self.worker.incarnations.incarnation_id:
            window = self._read_window(binding, 0)
            return (binding, window), self._stale_read(binding, window, "cursor_stale")
        after = 0 if cursor is None else cursor.after_event_seq
        try:
            window = self._read_window(binding, after)
        except RegistrationStale:
            window = self._read_window(binding, 0)
            return (binding, window), self._stale_read(binding, window, "cursor_stale")
        if cursor is not None and (
            cursor.registration_generation != window.cursor.registration_generation
            or cursor.epoch_no != window.cursor.epoch_no
        ):
            reset = self._read_window(binding, 0)
            return (binding, reset), self._stale_read(binding, reset, "cursor_stale")
        again = self._resolve(principal, session_id)
        if again is None:
            return None, self._not_found(session_id)
        if str(again.current_run_id) != str(binding.current_run_id) or int(again.binding_generation) != int(binding.binding_generation):
            redirected = self._read_window(again, 0)
            return (again, redirected), self._stale_read(again, redirected, "redirected")
        return (binding, window), None

    def poll(self, principal: str, request: PollRequest) -> ResponseEnvelope:
        try:
            outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
        except (NotFoundOrDenied, RegistrationStale, KeyError, ValueError):
            return self._not_found(request.session_id)
        if error is not None:
            return error
        binding, window = outcome
        return self._read_envelope(binding, window)

    def wait(self, principal: str, request: WaitRequest) -> ResponseEnvelope:
        outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
        if error is not None:
            return error
        binding, window = outcome
        if window.wake is not None and window.wake.ready:
            return self._read_envelope(binding, window)
        token = (request.session_id, str(binding.current_run_id), self.worker.incarnations.incarnation_id)
        with self._condition:
            self._waiter_tokens.add(token)
            try:
                # Close the check/subscribe race with a second authoritative check.
                outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
                if error is not None:
                    return error
                binding, window = outcome
                if window.wake is not None and window.wake.ready:
                    return self._read_envelope(binding, window)
                if request.timeout_ms:
                    self._condition.wait(timeout=min(request.timeout_ms / 1000.0, 5.0))
                outcome, error = self._cursor_read(principal, request.session_id, request.cursor)
                if error is not None:
                    return error
                binding, window = outcome
                if window.wake is not None and window.wake.ready:
                    return self._read_envelope(binding, window)
                timeout_window = ReadWindow(window.snapshot, window.cursor, window.events, Wake(False, "none"))
                return self._read_envelope(binding, timeout_window, wake=Wake(False, "none"))
            finally:
                self._waiter_tokens.discard(token)

    def recover_session(self, principal: str, session_id: str, *, catalog=None, drive: bool = False):
        """Lazy composition-root reattach; never scans sessions or fabricates active work."""
        binding = self._resolve(principal, session_id)
        if binding is None:
            return None
        plan = self.worker.driver.recover({"scope_id": str((binding.run or {})["scope_id"])})
        registration = self.worker.attach(binding, self.endpoint)
        sent_before = getattr(self.worker.gateway, "send_count", 0)
        if drive:
            self.worker.pump(binding, registration, catalog if catalog is not None else self._catalogs.get(session_id))
        return {
            "binding": binding,
            "recovery": plan,
            "recovery_sanitized": self.worker.recovery.sanitize_plan(plan).to_mapping(),
            "send_before": sent_before,
            "send_after": getattr(self.worker.gateway, "send_count", 0),
            "registration": registration,
        }

    def waiter_tokens(self):
        return set(self._waiter_tokens)


__all__ = ["ReadWindow", "RuntimeWorker", "SessionControlAPI", "TERMINAL_STATUSES"]
