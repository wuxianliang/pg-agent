"""Deprecated legacy session-control driving domain.

SQL session bindings/commands are authoritative.  The legacy driver remains
only for compatibility/import/freeze tests and must not gain feature surface.
Compatibility status: deprecated-control-plane.

Serial owner domain for one session store.

The v2 store is single-thread owned.  All control mutations, cursor reads and
driver finishes go through this context manager; it is not a per-run lock and
must never wrap a provider call.  Wait loops release it around sleep/backoff.
"""
from __future__ import annotations

import copy
import inspect
import queue
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum

from .locking import release_lock
from .models import DispatchOutcome


class SessionSerialDomain:
    """One short-read lock plus a waiter condition.

    The condition is notified only after a state-changing operation has
    committed; waiters re-read the backend projection after every wake, so a
    lost notification degrades to the bounded sleep rather than a lost wake.
    """

    def __init__(self, store):
        self.store = store
        self._lock = threading.RLock()
        self._changed = threading.Condition(self._lock)

    @contextmanager
    def enter(self):
        with self._lock:
            self.store._check()
            yield

    def notify(self):
        with self._changed:
            self._changed.notify_all()

    def pause(self, seconds):
        with self._changed:
            self._changed.wait(seconds)

    def assert_owner(self):
        self.store._check()


class DriverState(str, Enum):
    NEW = "NEW"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class TickReport:
    action: str = "idle"
    scope_id: str | None = None
    progress: bool = False
    dispatched: bool = False
    observed: tuple[str, ...] = ()


@dataclass(frozen=True)
class _Flight:
    seq: int
    scope_id: str
    token: object
    runs: tuple[tuple[str, str], ...]


@dataclass(eq=False)
class WaiterHandle:
    """Internal owner-to-caller handoff; Event publishes the detached result."""

    seq: int
    session_ids: tuple[str, ...]
    base_cursors: dict
    include_events: bool
    deadline: float
    rotation: int
    many: bool
    timeout_ms: int
    driver: object = field(repr=False)
    event: threading.Event = field(default_factory=threading.Event)
    result: dict | None = None
    cancelled: bool = False

    def __deepcopy__(self, memo):
        # Only this internal synchronization handle crosses call() by identity.
        return self

    def cancel(self):
        if self.result is not None:
            return copy.deepcopy(self.result)
        try:
            return self.driver.call(self.driver.cancel_waiter, self)
        except RuntimeError as exc:
            if self.result is not None:
                return copy.deepcopy(self.result)
            if str(exc) in ("driver_stopped", "driver_failed"):
                if self.driver.on_owner():
                    self.driver.resolve_waiters()
                else:
                    self.event.wait()
                return copy.deepcopy(self.result)
            raise


class SessionDriver:
    """Single owner loop, one detached external execution slot.

    headless(build) runs build() on a new owner. A composition root may also
    accept the driver as its sole build argument, to install ownership before
    construction/recovery. No already-live object moves between threads.
    hosted(service) must run on the service's existing owner; its host supplies
    ticks. The headless loop's Event wait is its pacer: the executor carries
    exactly ONE long-lived loop, never one task per call/tick.
    """

    def __init__(self, *, tick_interval_s=0.05, on_state=None, on_effect=None,
                 clock=time.monotonic, max_waiters=256, waiter_sweep_s=0.25):
        if type(max_waiters) is not int or not 1 <= max_waiters <= 1024:
            raise ValueError("invalid_max_waiters")
        if not 0 < waiter_sweep_s <= 0.25:
            raise ValueError("invalid_waiter_sweep")
        if tick_interval_s <= 0:
            raise ValueError("invalid_tick_interval")
        self.state = DriverState.NEW
        self.service = None
        self._owner_id = None
        self._owner_executor = None
        self._exec = None
        self._commands = queue.Queue()
        self._state_lock = threading.RLock()
        self._stop_mutex = threading.Lock()
        self._slot_lock = threading.Lock()
        self._wake = threading.Event()
        self._stopped = threading.Event()
        self._stop_requested = threading.Event()
        self._stop_deadline = None
        self._stop_attempt = threading.Event()
        self._cleanup_allowed = False
        self._close_called = False
        self._close_error = None
        self._lock_fd = None
        self._owns_lock = False
        self._completed = None
        self._inflight = None
        self._flight_seq = 0
        self._rr_cursor = None
        self._observation_cache = {}
        self._pending_observations = {}
        self._undelivered_observations = {}
        self._observation_cursor = None
        self._faulted = {}
        self._fault_counts = {}
        self._debt = set()
        self._dirty = set()
        self._waiters = {}
        self._completed_waiters = {}
        self._waiter_seq = 0
        self._max_waiters = max_waiters
        self._waiter_sweep_s = waiter_sweep_s
        self._last_waiter_sweep = clock()
        self._waiter_projections = {}
        self._refresh = set()
        self._frozen_sessions = {}
        self._resolved_bindings = {}
        self._unsafe_scopes = set()
        self._tick_interval_s = tick_interval_s
        self._on_state = on_state
        self._on_effect = on_effect
        self._clock = clock
        self._hosted = False

    @classmethod
    def headless(cls, build, **kwargs):
        driver = cls(**kwargs)
        driver.start(build)
        return driver

    @classmethod
    def hosted(cls, service, *, lock_fd=None, **kwargs):
        if service.store.owner != threading.get_ident():
            raise RuntimeError("session_thread_mismatch")
        driver = cls(**kwargs)
        driver._hosted = True
        driver._lock_fd = lock_fd  # borrowed: never unlock/close
        driver._initialize(lambda: service)
        return driver

    def start(self, build=None):
        with self._state_lock:
            if self.state in (DriverState.STARTING, DriverState.RUNNING):
                raise RuntimeError("driver_already_running")
            if self.state != DriverState.NEW:
                raise RuntimeError("driver_failed" if self.state == DriverState.FAILED
                                   else "driver_stopped")
            if build is None:
                raise RuntimeError("driver_build_required")
            self.state = DriverState.STARTING
            self._owner_executor = ThreadPoolExecutor(
                max_workers=1, thread_name_prefix="v24-session-owner")
        ready = Future()
        self._owner_executor.submit(self._loop, build, ready)
        ready.result()
        return self

    def _initialize(self, build):
        with self._state_lock:
            if self.state == DriverState.NEW:
                self.state = DriverState.STARTING
        self._owner_id = threading.get_ident()
        self._exec = ThreadPoolExecutor(max_workers=1, thread_name_prefix="v24-session-exec")
        try:
            # Test binding before invoking: a TypeError inside build must never
            # cause a second construction attempt.
            try:
                inspect.signature(build).bind()
            except TypeError:
                service = build(self)
            else:
                service = build()
            if service.store.owner != self._owner_id:
                raise RuntimeError("session_thread_mismatch")
            if service.driver not in (None, self):
                raise RuntimeError("driver_already_running")
            self.service = service
            service.driver = self
            # Recovery and journal seeding complete while STARTING; no tick
            # can prepare work before both sources of durable state are read.
            service.recover()
            self._debt = set(service.backend.journal_debt_scopes())
            # Validate detached/duplicate bindings before publishing admission.
            self._resolve_bindings()
            with self._state_lock:
                self.state = (DriverState.STOPPING if self._stop_requested.is_set()
                              else DriverState.RUNNING)
        except BaseException:
            self.state = DriverState.FAILED
            # Construction is quiescent. Unwind only resources we own.
            try:
                if self.service is not None:
                    self._close_called = True
                    self.service.backend.close()
            finally:
                if self._owns_lock:
                    fd, self._lock_fd = self._lock_fd, None
                    self._owns_lock = False
                    release_lock(fd)
                self._exec.shutdown(wait=False)
            raise

    def _loop(self, build, ready):
        try:
            self._initialize(build)
        except BaseException as exc:
            ready.set_exception(exc)
            self._owner_executor.shutdown(wait=False)
            return
        ready.set_result(None)
        while self.state != DriverState.STOPPED:
            # Clear BEFORE work, so a command/completion arriving during the
            # phase cannot lose its wake between the phase and the wait.
            self._wake.clear()
            try:
                report = self.tick()
                self._try_quiesce()
            except BaseException:
                self._fail()
                report = TickReport("faulted")
            if self.state == DriverState.STOPPED:
                break
            delay = 0 if report.progress or not self._commands.empty() else self._tick_interval_s
            until_sweep = max(0, self._last_waiter_sweep + self._waiter_sweep_s - self._clock())
            self._wake.wait(min(delay, until_sweep))

    def on_owner(self):
        return threading.get_ident() == self._owner_id

    def _assert_owner(self):
        if not self.on_owner():
            raise RuntimeError("session_thread_mismatch")

    def _admission(self):
        if self.state == DriverState.FAILED:
            raise RuntimeError("driver_failed")
        if self.state != DriverState.RUNNING or self._stop_requested.is_set():
            raise RuntimeError("driver_stopped")

    def submit(self, fn, *args, **kwargs):
        # Copy before admitting: the caller retains no mutable payload aliases.
        args, kwargs = copy.deepcopy((args, kwargs))
        future = Future()
        with self._state_lock:
            self._admission()
            self._commands.put((fn, args, kwargs, future))
            self._wake.set()
        return future

    def call(self, fn, *args, **kwargs):
        with self._state_lock:
            self._admission()
        if self.on_owner():
            try:
                result = fn(*args, **kwargs)
                self.resolve_waiters()
                return copy.deepcopy(result)
            except BaseException as exc:
                if self._fatal(exc):
                    self._fail()
                raise
        return self.submit(fn, *args, **kwargs).result()

    def mark_dirty(self, session_id):
        self._assert_owner()
        self._dirty.add(session_id)
        self._refresh.add(session_id)
        # A control commit invalidates any earlier observe in this tick.
        session = self.service.store.get(session_id)
        if session is not None:
            self._waiter_projections.pop(self.service._current_run_id(session), None)
        self._wake.set()

    def seed_observation(self, run):
        """Recovery already read this projection; do not read it again."""
        self._assert_owner()
        rid = run.get("run_id")
        if rid:
            self._observation_cache[rid] = (run.get("status"), run.get("revision", 0))

    def _publish_waiter(self, handle, result):
        self._assert_owner()
        if handle.result is None:
            handle.result = copy.deepcopy(result)
            self._waiters.pop(handle.seq, None)
            self._completed_waiters[handle.seq] = (handle, self._clock() + 0.5)
            handle.event.set()  # publish only AFTER the complete detached value
        return handle.result

    def _evaluate_waiter(self, handle, *, final=False):
        if handle.result is not None:
            return handle.result
        owns_cache = self.service._wait_read_cache is None
        if owns_cache:
            self.service._wait_read_cache = ({}, {})
        try:
            evaluation = self.service._evaluate(handle.session_ids, handle.base_cursors,
                                                handle.include_events, rotation=handle.rotation)
        finally:
            if owns_cache:
                self.service._wait_read_cache = None
        if not isinstance(evaluation, dict):
            for sid, state in evaluation[2].items():
                handle.base_cursors.setdefault(sid, state["snapshot"]["cursor"])
        expired = self._clock() >= handle.deadline
        response = self.service._evaluation_response(
            handle, evaluation, fallback=("none" if handle.timeout_ms == 0 else "timeout")
            if final or expired or handle.timeout_ms == 0 else None)
        if response is not None:
            return self._publish_waiter(handle, response)
        return None

    def register_waiter(self, session_ids, base_cursors, include_events, deadline,
                        *, many=False, timeout_ms=0):
        self._assert_owner()
        self._waiter_seq += 1
        rotation = self.service._wait_rotation
        self.service._wait_rotation = (rotation + 1) % len(session_ids)
        handle = WaiterHandle(self._waiter_seq, tuple(session_ids), copy.deepcopy(base_cursors),
                              include_events, deadline, rotation, many, timeout_ms, self)
        if len(self._waiters) >= self._max_waiters:
            self._publish_waiter(handle, self.service._wait_error(handle, "session_busy"))
            return handle
        # Insertion and the first fresh evaluation are ONE owner operation.
        self._waiters[handle.seq] = handle
        try:
            self._evaluate_waiter(handle)
        except BaseException:
            self._waiters.pop(handle.seq, None)
            if handle.result is None:
                raise
            # A fatal first read can publish failure before the handoff.
        return handle

    def final_evaluate_and_unregister(self, handle):
        self._assert_owner()
        # Handle identity retains publication even after the grace table reaps.
        if handle.result is not None:
            return handle.result
        return self._evaluate_waiter(handle, final=True)

    def cancel_waiter(self, handle):
        self._assert_owner()
        handle.cancelled = True
        return self.final_evaluate_and_unregister(handle)

    def resolve_waiters(self):
        self._assert_owner()
        now = self._clock()
        for seq, (_, until) in list(self._completed_waiters.items()):
            if now >= until:
                del self._completed_waiters[seq]
        sweep = now - self._last_waiter_sweep >= self._waiter_sweep_s
        if sweep:
            self._last_waiter_sweep = now
        stopped = (self._stop_requested.is_set() or self.state in (
            DriverState.STOPPING, DriverState.STOPPED, DriverState.FAILED))
        # Each resolution batch shares projections by run and pages by cursor.
        # Sweep deliberately ignores observe/status caches to see external writes.
        self.service._wait_read_cache = ({} if sweep else dict(self._waiter_projections), {})
        try:
            for handle in list(self._waiters.values()):
                if stopped:
                    self._publish_waiter(handle, self.service._wait_error(handle, "provider_unavailable"))
                elif (sweep or now >= handle.deadline
                      or self._dirty.intersection(handle.session_ids)):
                    self._evaluate_waiter(handle)
        finally:
            self.service._wait_read_cache = None
            self._dirty.clear()
            self._waiter_projections.clear()

    def _drain_commands(self):
        for _ in range(8):
            try:
                fn, args, kwargs, future = self._commands.get_nowait()
            except queue.Empty:
                break
            if not future.set_running_or_notify_cancel():
                continue
            try:
                self._admission()
                result = copy.deepcopy(fn(*args, **kwargs))
                self.resolve_waiters()
            except BaseException as exc:
                if self._fatal(exc):
                    self._fail()
                future.set_exception(exc)
            else:
                future.set_result(result)

    def _reject_commands(self):
        while True:
            try:
                _, _, _, future = self._commands.get_nowait()
            except queue.Empty:
                return
            if future.set_running_or_notify_cancel():
                future.set_exception(RuntimeError("driver_failed" if self.state == DriverState.FAILED
                                                  else "driver_stopped"))

    def _fail(self):
        with self._state_lock:
            self.state = DriverState.FAILED
            self._cleanup_allowed = False
            self._reject_commands()
        self.resolve_waiters()
        self._wake.set()

    @staticmethod
    def _fatal(exc):
        return bool({c.__name__ for c in type(exc).__mro__} &
                    {"HostCrash", "JournalCorrupt", "HostContractError"})

    def _fault(self, scope):
        count = self._fault_counts.get(scope, 0) + 1
        self._fault_counts[scope] = count
        # Never store exception text, which may contain provider inputs.
        self._faulted[scope] = ("provider_unavailable",
                                self._clock() + min(30, 2 ** min(count - 1, 5)))

    def _observe(self, scope, pairs):
        observed = []
        for sid, rid in pairs:
            # Retain a retry even if advance/poll fails after discovering a
            # final record. Terminal runs still need their remaining pages.
            self._pending_observations[rid] = (scope, sid)
            delivery = self._undelivered_observations.get(rid)
            if delivery is None:
                observation = self.service.backend.observe(rid)
                # Backend deltas are consumed on return; keep the batch until
                # every callback succeeds, including when on_state raises.
                delivery = [observation, 0]
                self._undelivered_observations[rid] = delivery
            observation = delivery[0]
            run = copy.deepcopy(observation.run)
            self._waiter_projections[rid] = {"run": run}
            key = (run.get("status"), run.get("revision", 0))
            if key != self._observation_cache.get(rid):
                self._dirty.add(sid)
                if self._on_state is not None:
                    self._on_state(sid, copy.deepcopy(run))
                self._observation_cache[rid] = key
            if self._on_effect is not None:
                while delivery[1] < len(observation.effects):
                    effect = observation.effects[delivery[1]]
                    self._on_effect(sid, copy.deepcopy(effect))
                    delivery[1] += 1
            self._undelivered_observations.pop(rid, None)
            if not observation.pending:
                self._pending_observations.pop(rid, None)
            observed.append(rid)
        return tuple(observed)

    def _drain_observations(self, skipped=()):
        candidates = sorted(rid for rid, (scope, sid) in self._pending_observations.items()
                            if rid not in skipped and sid not in self._frozen_sessions
                            and scope not in self._unsafe_scopes
                            and self._faulted.get(scope, (None, 0))[1] <= self._clock())
        if not candidates:
            return ()
        rid = next((r for r in candidates if self._observation_cursor is None
                    or r > self._observation_cursor), candidates[0])
        self._observation_cursor = rid
        scope, sid = self._pending_observations[rid]
        try:
            return self._observe(scope, ((sid, rid),))
        except Exception as exc:
            if self._fatal(exc):
                self._fail()
            else:
                self._fault(scope)
            return ()

    def _resolve_bindings(self):
        """UUID-text sorted scopes, including debt without active bindings.

        Legacy detached rows are inspected (at most 200 bindings) rather than
        silently choosing their last run. Ambiguous ownership freezes control.
        """
        entries = {}
        owners = {}
        self._frozen_sessions.clear()
        self._resolved_bindings.clear()
        self._unsafe_scopes.clear()
        refresh = set(self._refresh)
        for session in self.service.store.sessions:
            sid = session["session_id"]
            for retained in (session.get("bindings") or [])[-200:]:
                if retained.get("run_id"):
                    owners.setdefault(retained["run_id"], set()).add(sid)
            sql_controlled = getattr(self.service, "_sql_controlled", None)
            if callable(sql_controlled) and sql_controlled(sid):
                self._frozen_sessions[sid] = "sql_binding_authority"
                binding = session.get("active_binding") or {}
                if binding.get("scope_id"):
                    self._unsafe_scopes.add(binding["scope_id"])
                continue
            if session.get("state") != "active":
                continue
            binding = session.get("active_binding") or {}
            rid = session.get("active_run_id")
            candidates = []
            if rid and binding.get("scope_id"):
                candidates = [(binding["scope_id"], rid)]
            elif not rid:
                unresolved = False
                for old in (session.get("bindings") or [])[-200:]:
                    old_rid, scope = old.get("run_id"), old.get("scope_id")
                    if not old_rid or not scope:
                        continue
                    if scope in self._faulted and self._faulted[scope][1] > self._clock():
                        unresolved = True
                        self._unsafe_scopes.add(scope)
                        continue
                    if old_rid not in self._observation_cache or sid in refresh:
                        try:
                            self._observe(scope, ((sid, old_rid),))
                        except Exception as exc:
                            if self._fatal(exc):
                                raise
                            self._fault(scope)
                            unresolved = True
                            self._unsafe_scopes.add(scope)
                            continue
                    if self._observation_cache.get(old_rid, (None,))[0] in ("running", "waiting"):
                        candidates.append((scope, old_rid))
                candidates = list(dict.fromkeys(candidates))
                if len(candidates) > 1 or unresolved:
                    self._frozen_sessions[sid] = ("binding_observation_unavailable" if unresolved
                                                   else "multiple_active_runs")
                    self._unsafe_scopes.update(scope for scope, _ in candidates)
                    # Keep all candidates for duplicate-owner/scope diagnosis;
                    # no candidate is silently selected for control.
                elif candidates:
                    scope, active_rid = candidates[0]
                    resolved = next(b for b in session["bindings"]
                                    if b.get("scope_id") == scope and b.get("run_id") == active_rid)
                    self._resolved_bindings[sid] = resolved
                if not unresolved:
                    self._refresh.discard(sid)
            for scope, rid in candidates:
                owners.setdefault(rid, set()).add(sid)
                entries.setdefault(scope, []).append((sid, rid))
        for rid, sessions in owners.items():
            if len(sessions) > 1:
                for sid in sessions:
                    self._frozen_sessions[sid] = "run_bound_multiple_sessions"
        for scope, pairs in entries.items():
            if any(sid in self._frozen_sessions for sid, _ in pairs):
                self._unsafe_scopes.add(scope)
        return entries, refresh

    def _roster(self):
        entries, refresh = self._resolve_bindings()
        roster = {}
        for scope in sorted(set(entries) | self._debt):
            if scope in self._faulted and self._faulted[scope][1] > self._clock():
                continue
            pairs = tuple(p for p in entries.get(scope, ()) if p[0] not in self._frozen_sessions)
            # A startup DB blip must not strand a bound running session for
            # this process's lifetime. Retry rehydrate on the existing backoff;
            # profile mismatches stay replay-only until an explicit recovery.
            try:
                for sid, _ in pairs:
                    if self.service._recovery_errors.get(sid) != "provider_unavailable":
                        continue
                    session = self.service.store.get(sid)
                    run = self.service.backend.recover(session, self.service._current_binding(session))
                    if isinstance(run, dict):
                        self.seed_observation(run)
                    self.service._recovery_errors.pop(sid, None)
            except Exception as exc:
                if self._fatal(exc):
                    raise
                if str(exc) in ("catalog_changed", "workspace_mismatch"):
                    self.service._recovery_errors[sid] = "catalog_changed"
                else:
                    self._fault(scope)
                    continue
            if (scope in self._unsafe_scopes
                    or any(sid in self.service._recovery_errors for sid, _ in pairs)):
                # scope-only step cannot isolate healthy and frozen runs.
                if scope in self._debt:
                    roster[scope] = (pairs, False)
                continue
            try:
                for sid, rid in pairs:
                    if rid not in self._observation_cache or sid in refresh:
                        self._observe(scope, ((sid, rid),))
                        self._refresh.discard(sid)
            except Exception as exc:
                if self._fatal(exc):
                    raise
                self._fault(scope)
                continue
            running = any(self._observation_cache.get(rid, (None,))[0] == "running"
                          for _, rid in pairs)
            if running or scope in self._debt:
                roster[scope] = (pairs, running)
        return roster

    def _record_debt(self, scope, result):
        if result.pending_work is True or result.recovery_has_more is True:
            self._debt.add(scope)
        elif result.pending_work is False and result.recovery_has_more is False:
            self._debt.discard(scope)
        # Merely visiting, idle, or making progress does NOT clear journal debt.

    @staticmethod
    def _execute(dispatch):
        started = time.monotonic()
        try:
            return dispatch()
        except BaseException as exc:
            return DispatchOutcome(error=exc, wall_ms=int((time.monotonic() - started) * 1000),
                                   disposition="send-uncertain")

    def _dispatch_done(self, flight, future):
        outcome = future.result()  # _execute catches even BaseException
        with self._slot_lock:
            # Slot identity fences duplicate/stale completion notifications.
            if self._inflight is not flight or self._completed is not None:
                return
            self._completed = (flight, outcome)
        self._wake.set()

    def _finish(self):
        with self._slot_lock:
            completed, self._completed = self._completed, None
        if completed is None:
            return None
        flight, outcome = completed
        if self._inflight is not flight:
            return None
        # Consume exactly once, even when complete raises a fatal crash hook.
        self._inflight = None
        try:
            result = self.service.backend.complete(flight.scope_id, flight.token, outcome)
            self._record_debt(flight.scope_id, result)
        except BaseException:
            self._fail()
            return TickReport("faulted", flight.scope_id)
        try:
            observed = self._observe(flight.scope_id, flight.runs)
        except Exception as exc:
            if self._fatal(exc):
                self._fail()
            else:
                self._fault(flight.scope_id)
            return TickReport("faulted", flight.scope_id)
        return TickReport("finish", flight.scope_id, result.progress, False, observed)

    def tick(self):
        self._assert_owner()
        if self.state == DriverState.STOPPED:
            return TickReport()
        # ONE round: completions -> <=8 commands -> ONE scheduling phase.
        finished = self._finish()
        if self._stop_requested.is_set() and self.state != DriverState.FAILED:
            self.state = DriverState.STOPPING
        self._drain_commands()  # each mutating service command validates bindings

        report = finished or TickReport()
        if (finished is None and self.state == DriverState.RUNNING
                and self._inflight is None):
            scope = None
            try:
                roster = self._roster()
                if roster:
                    scopes = sorted(roster)
                    scope = next((s for s in scopes if self._rr_cursor is None or s > self._rr_cursor), scopes[0])
                    self._rr_cursor = scope
                    pairs, allow_dispatch = roster[scope]
                    # Only maintenance needs the extra safety flag. Ordinary
                    # step(scope) retains the protocol's simplest call shape.
                    with self._state_lock:
                        if self.state != DriverState.RUNNING or self._stop_requested.is_set():
                            self.resolve_waiters()
                            return TickReport()
                        result = (self.service.backend.step(scope) if allow_dispatch else
                                  self.service.backend.step(scope, allow_dispatch=False))
                    self._record_debt(scope, result)
                    dispatched = result.dispatch is not None
                    if dispatched:
                        if not allow_dispatch:
                            raise RuntimeError("maintenance_dispatched")
                        self._flight_seq += 1
                        flight = _Flight(self._flight_seq, scope, result.token, pairs)
                        self._inflight = flight
                        future = self._exec.submit(self._execute, result.dispatch)
                        future.add_done_callback(lambda f, item=flight: self._dispatch_done(item, f))
                    observed = self._observe(scope, pairs)
                    self._faulted.pop(scope, None)
                    self._fault_counts.pop(scope, None)
                    report = TickReport("step", scope, result.progress, dispatched, observed)
            except Exception as exc:
                if self._fatal(exc) or str(exc) == "maintenance_dispatched":
                    self._fail()
                elif scope is not None:
                    self._fault(scope)
                else:
                    self._fail()
                report = TickReport("faulted", scope)
        if self.state == DriverState.RUNNING:
            extra = self._drain_observations(report.observed)
            if extra:
                report = TickReport(report.action, report.scope_id, report.progress,
                                    report.dispatched, report.observed + extra)
        self.resolve_waiters()
        if self._hosted:
            self._try_quiesce()
        return report

    def _try_quiesce(self):
        self._assert_owner()
        if not self._cleanup_allowed or self._inflight is not None:
            return
        try:
            # Flush may block. Timeout is allowed to revoke cleanup while it
            # runs; recheck under the lifecycle lock BEFORE close/unlock.
            self.service.store.flush()
            with self._state_lock:
                if (not self._cleanup_allowed or
                        time.monotonic() >= self._stop_deadline):
                    self._cleanup_allowed = False
                    self._stop_attempt.set()
                    return
                if self._close_error is not None:
                    raise self._close_error
                # Cleanup commits under this lock. A concurrent stop cannot
                # report retained resources after close/unlock has committed.
                if not self._close_called:
                    self._close_called = True
                    try:
                        self.service.backend.close()
                    except BaseException as exc:
                        self._close_error = exc
                        raise
                if self._owns_lock:
                    fd, self._lock_fd = self._lock_fd, None
                    self._owns_lock = False
                    release_lock(fd)
                self._exec.shutdown(wait=False)
                if self._owner_executor is not None:
                    self._owner_executor.shutdown(wait=False)
                self.state = DriverState.STOPPED
                self._cleanup_allowed = False
                self._stopped.set()
                self._stop_attempt.set()
        except BaseException:
            with self._state_lock:
                self._cleanup_allowed = False
                self._stop_attempt.set()

    def stop(self, timeout_s=5.0):
        if timeout_s < 0:
            raise ValueError("invalid_stop_timeout")
        deadline = time.monotonic() + timeout_s
        # Close admission immediately even if an already-admitted short phase
        # currently holds the state lock. It may finish, never admit another.
        self._stop_requested.set()
        self._wake.set()
        with self._stop_mutex:
            acquired = self._state_lock.acquire(timeout=max(0, deadline - time.monotonic()))
            if not acquired:
                raise RuntimeError("driver_stop_timeout")
            try:
                if self.state == DriverState.STOPPED:
                    return
                if self.state == DriverState.NEW:
                    self.state = DriverState.STOPPED
                    return
                if self.state != DriverState.FAILED:
                    self.state = DriverState.STOPPING
                self._reject_commands()
                self._stop_attempt.clear()
                self._stop_deadline = deadline
                self._cleanup_allowed = True
                self._wake.set()
            finally:
                self._state_lock.release()
            if self.on_owner():
                # Hosted stop pumps ONLY completion/cleanup, never prepare.
                while not self._stop_attempt.is_set():
                    self._wake.clear()
                    self._finish()
                    self.resolve_waiters()
                    self._try_quiesce()
                    remaining = deadline - time.monotonic()
                    if self._stop_attempt.is_set() or remaining <= 0:
                        break
                    self._wake.wait(remaining)
            else:
                self._stop_attempt.wait(max(0, deadline - time.monotonic()))
            with self._state_lock:
                if self.state == DriverState.STOPPED:
                    return
                self._cleanup_allowed = False
            raise RuntimeError("driver_stop_timeout")
