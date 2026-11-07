#!/usr/bin/env python3
"""W4–W9 driver gate: scripted IO and disposable Unix-socket PostgreSQL.

Provider transports are scripted; Python network entry points are denied.
"""
from __future__ import annotations

import ast
import base64
import hashlib
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import copy
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.session import (AlreadyRunning, DispatchOutcome, DriverState, Observation,
                         SessionDriver, SessionService, SessionStore, StepResult,
                         acquire_lock, release_lock)
from v24.session.test_session_verbs import FakeBackend, check, wait_fixture, register_wait


def raises(code, fn):
    try:
        fn()
    except RuntimeError as exc:
        check(str(exc) == code, (str(exc), code))
    else:
        raise AssertionError(f"missing {code}")


def eventually(predicate, timeout=2):
    deadline = time.monotonic() + timeout
    while not predicate():
        check(time.monotonic() < deadline, "condition timed out")
        threading.Event().wait(0.005)


class DriverFake(FakeBackend):
    def __init__(self, *, rounds=100, barrier=None):
        super().__init__()
        self.owner = threading.get_ident()
        self.rounds = rounds
        self.barrier = barrier
        self.scopes = {}
        self.steps = []
        self.counts = {}
        self.errors = {}
        self.debt = set()
        self.maintenance_visits = 0
        self.close_calls = 0
        self.finish_calls = 0
        self.started = threading.Event()
        self.finished = threading.Event()
        self.exec_threads = []

    def check_owner(self):
        check(threading.get_ident() == self.owner, "backend left owner")

    def start(self, **kwargs):
        self.check_owner()
        result = super().start(**kwargs)
        self.scopes.setdefault(result.scope_id, []).append(result.run_id)
        return result

    def poll(self, *args, **kwargs):
        self.check_owner()
        return super().poll(*args, **kwargs)

    def wait_check(self, *args):
        self.check_owner()
        return super().wait_check(*args)

    def recover(self, *args):
        self.check_owner()
        return super().recover(*args)

    def journal_debt_scopes(self):
        self.check_owner()
        return set(self.debt)

    def observe(self, rid):
        self.check_owner()
        return Observation(copy.deepcopy(self.runs[rid]))

    def step(self, scope, *, allow_dispatch=True):
        self.check_owner()
        self.steps.append((scope, allow_dispatch))
        if self.errors.get(scope):
            raise self.errors[scope]
        if not allow_dispatch:
            self.maintenance_visits += 1
            # A transient settle failure retains debt even though this visit
            # did not make progress. Only the second visit clears the indexes.
            remaining = self.maintenance_visits < 2
            if not remaining:
                self.debt.discard(scope)
            return StepResult(idle=not remaining, pending_work=remaining,
                              recovery_has_more=False)
        self.counts[scope] = self.counts.get(scope, 0) + 1
        if self.barrier is not None:
            barrier, started, threads = self.barrier, self.started, self.exec_threads
            def dispatch():
                threads.append(threading.current_thread().name)
                started.set()
                check(barrier.wait(5), "fake dispatch barrier deadline")
                return DispatchOutcome(value="done")
            return StepResult(dispatch=dispatch, token=scope, idle=False)
        if self.counts[scope] >= self.rounds:
            for rid in self.scopes[scope]:
                self.runs[rid]["status"] = "completed"
                self.runs[rid]["revision"] += 1
        return StepResult(progress=True, idle=False, pending_work=False,
                          recovery_has_more=False)

    def complete(self, scope, token, outcome):
        self.check_owner()
        check(token == scope, "wrong token")
        check(outcome.error is None and outcome.value == "done", "wrong outcome")
        self.finish_calls += 1
        for rid in self.scopes[scope]:
            self.runs[rid]["status"] = "completed"
            self.runs[rid]["revision"] += 1
        self.finished.set()
        return StepResult(progress=True, pending_work=False, recovery_has_more=False)

    def close(self):
        self.check_owner()
        self.close_calls += 1


def hosted(directory, n=1, *, statuses=None, rounds=100, barrier=None, clock=time.monotonic):
    store = SessionStore(directory)
    backend = DriverFake(rounds=rounds, barrier=barrier)
    service = SessionService(store, backend)
    responses = [service.start({"message": f"hello {i}", "request_key": f"start:{i}"})
                 for i in range(n)]
    for response, status in zip(responses, statuses or []):
        backend.runs[response["run_id"]]["status"] = status
    driver = SessionDriver.hosted(service, clock=clock)
    return driver, service, backend, responses


def driver_advances_running_to_terminal():
    with tempfile.TemporaryDirectory() as directory:
        factory_threads = []
        def factory():
            factory_threads.append(threading.current_thread().name)
            return DriverFake(rounds=3)
        service = SessionService.open(directory, factory)
        driver = service.driver
        try:
            response = service.start({"message": "hello", "request_key": "one"})
            check(response["ok"], response)
            sid = response["session_id"]
            eventually(lambda: service.snapshot(sid)["status"] == "completed")
            check(factory_threads[0].startswith("v24-session-owner"), factory_threads)
            raises("driver_already_running", driver.start)
            # call results are detached, exceptions retain their identity/type.
            result = driver.call(lambda: {"x": [1]})
            result["x"].append(2)
            check(driver.call(lambda: {"x": [1]}) == {"x": [1]}, "copy")
            raises("sentinel", lambda: driver.call(lambda: (_ for _ in ()).throw(RuntimeError("sentinel"))))
        finally:
            driver.stop()


def driver_roster_fairness_bounded():
    with tempfile.TemporaryDirectory() as directory:
        driver, _, backend, _ = hosted(directory, 5)
        try:
            for _ in range(15):
                driver.tick()
            order = [scope for scope, _ in backend.steps]
            check(order == sorted(backend.scopes) * 3, order)
            # A persistent command stream cannot starve scheduling; canceled
            # commands count toward the bounded drain and never run.
            payload = {"x": [1]}
            futures = [driver.submit(lambda item: item, payload) for _ in range(17)]
            payload["x"].append(2)
            check(futures[0].cancel(), "cancel before execution")
            before = len(backend.steps)
            driver.tick()
            check(sum(f.done() for f in futures) == 8, "control drain is not <=8")
            check(len(backend.steps) == before + 1, "commands starved roster")
            check(futures[1].result() == {"x": [1]}, "submit retained payload alias")
            driver.tick()
            driver.tick()
            check(all(f.done() for f in futures), "commands starved")
            # call directly on owner also detaches mutable return values.
            value = {"nested": []}
            result = driver.call(lambda: value)
            result["nested"].append(1)
            check(value == {"nested": []}, "owner call alias")
        finally:
            driver.stop()


def driver_roster_excludes_waiting_terminal_blocked():
    with tempfile.TemporaryDirectory() as directory:
        driver, service, backend, responses = hosted(directory, 6, statuses=[
            "running", "waiting", "completed", "failed", "cancelled", "blocked_unknown"])
        try:
            for _ in range(8):
                driver.tick()
            running = next(scope for scope, runs in backend.scopes.items()
                           if responses[0]["run_id"] in runs)
            check(backend.steps == [(running, True)] * 8, backend.steps)
            # Maintenance is separately eligible, and cannot dispatch either
            # prepared or fresh work. A single failed visit cannot erase debt.
            waiting = next(scope for scope, runs in backend.scopes.items()
                           if responses[1]["run_id"] in runs)
            driver._debt.add(waiting)
            backend.debt.add(waiting)
            while backend.maintenance_visits < 1:
                driver.tick()
            check(waiting in driver._debt, "debt cleared by visiting")
            while backend.maintenance_visits < 2:
                driver.tick()
            check(waiting not in driver._debt, "confirmed empty debt retained")
            check((waiting, False) in backend.steps, "maintenance dispatched")
            before = len(backend.steps)
            cancelled = service.cancel({"session_id": responses[0]["session_id"],
                                        "request_key": "cancel-before-tick"})
            check(cancelled["ok"], cancelled)
            driver.tick()
            check(len(backend.steps) == before, "dirty terminal run was dispatched")
        finally:
            driver.stop()


def driver_scope_dedup():
    with tempfile.TemporaryDirectory() as directory:
        driver, service, backend, responses = hosted(directory, 2)
        try:
            scope = service.store.sessions[0]["active_binding"]["scope_id"]
            other = service.store.sessions[1]
            old_scope = other["active_binding"]["scope_id"]
            other["active_binding"]["scope_id"] = scope
            backend.scopes[scope].extend(backend.scopes.pop(old_scope))
            report = driver.tick()
            check(backend.steps == [(scope, True)], backend.steps)
            check(set(report.observed) == {r["run_id"] for r in responses}, report)
            # Duplicate run ownership must not be adopted automatically.
            other["active_run_id"] = responses[0]["run_id"]
            before = len(backend.steps)
            driver.tick()
            check(len(backend.steps) == before, "ambiguous run adopted")
            check(len(driver._frozen_sessions) == 2, "duplicate owner not frozen")
            rejected = service.cancel({"session_id": responses[0]["session_id"], "request_key": "cancel"})
            check(rejected["error"]["code"] == "session_busy", rejected)
        finally:
            driver.stop()


def driver_faulted_scope_backoff():
    now = [100.0]
    with tempfile.TemporaryDirectory() as directory:
        driver, _, backend, _ = hosted(directory, 2, clock=lambda: now[0])
        try:
            bad, good = sorted(backend.scopes)
            backend.errors[bad] = RuntimeError("SECRET must never be retained")
            check(driver.tick().action == "faulted", "missing fault")
            check(driver._faulted[bad] == ("provider_unavailable", 101.0), driver._faulted)
            for _ in range(4):
                check(driver.tick().scope_id == good, "faulted scope did not back off")
            now[0] = 101.0
            driver.tick()
            check(driver._faulted[bad][1] == 103.0, driver._faulted)
            now[0] = 103.0
            driver.tick()
            driver.tick()
            check(driver._faulted[bad][1] == 107.0, driver._faulted)
            now[0] = 107.0
            backend.errors.clear()
            driver.tick()
            driver.tick()
            check(bad not in driver._faulted, "successful scope stayed faulted")
        finally:
            driver.stop()


def driver_stop_flushes_and_rejects():
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, DriverFake)
        driver = service.driver
        backend = driver.call(lambda: service.backend.close_calls)
        check(backend == 0, "premature close")
        events = []
        def instrument():
            original = service.store.flush
            def flush():
                events.append(("flush", threading.get_ident()))
                original()
            service.store.flush = flush
        driver.call(instrument)
        driver.stop()
        check(driver.state == DriverState.STOPPED and len(events) == 1, events)
        check(service.backend.close_calls == 1, "close count")
        driver.stop()
        check(service.backend.close_calls == 1, "duplicate close")
        raises("driver_stopped", lambda: driver.call(lambda: None))
        raises("driver_stopped", lambda: driver.submit(lambda: None))
        fd = acquire_lock(directory)
        release_lock(fd)


def _blocked_service(directory):
    barrier = threading.Event()
    service = SessionService.open(directory, lambda: DriverFake(barrier=barrier))
    service.start({"message": "block", "request_key": "block"})
    check(service.backend.started.wait(2), "exec never started")
    check(service.backend.exec_threads[0].startswith("v24-session-exec"), "exec thread")
    return service, barrier


def driver_stop_timeout_preserves_resources():
    with tempfile.TemporaryDirectory() as directory:
        service, barrier = _blocked_service(directory)
        driver = service.driver
        try:
            raises("driver_stop_timeout", lambda: driver.stop(0.01))
            check(driver.state == DriverState.STOPPING, driver.state)
            check(service.backend.close_calls == 0 and service.backend.finish_calls == 0, "premature cleanup")
            try:
                acquire_lock(directory)
            except AlreadyRunning:
                pass
            else:
                raise AssertionError("timeout released lock")
            raises("driver_stopped", lambda: driver.call(lambda: None))
        finally:
            barrier.set()
            driver.stop()
        check(service.backend.finish_calls == 1, "finish count")


def driver_stop_retry_succeeds():
    with tempfile.TemporaryDirectory() as directory:
        service, barrier = _blocked_service(directory)
        driver = service.driver
        try:
            raises("driver_stop_timeout", lambda: driver.stop(0.01))
            barrier.set()
            check(service.backend.finished.wait(2), "completion not drained after timeout")
            check(service.backend.close_calls == 0, "timeout silently resumed cleanup")
            driver.stop()
            check(service.backend.finish_calls == 1 and service.backend.close_calls == 1, "retry duplicated work")
            check(driver.state == DriverState.STOPPED, driver.state)
        finally:
            barrier.set()
            driver.stop()


def locking_extracted():
    from v24.session import locking
    from v24.ui import env
    check(env.acquire_lock is locking.acquire_lock, "UI uses different lock")
    check(env.release_lock is locking.release_lock, "UI release differs")
    check(env.AlreadyRunning is locking.AlreadyRunning, "lock exception differs")
    tree = ast.parse((ROOT / "v24/ui/env.py").read_text())
    check(not any(isinstance(n, ast.FunctionDef) and n.name in ("acquire_lock", "release_lock")
                  for n in tree.body), "second lock implementation")
    with tempfile.TemporaryDirectory() as directory:
        fd = acquire_lock(directory)
        try:
            check((Path(directory) / "lock").read_text() == str(os.getpid()), "lock filename/pid changed")
        finally:
            release_lock(fd)


def two_processes_one_datadir():
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, DriverFake)
        script = '''
import sys
from v24.session import SessionService
try:
    SessionService.open(sys.argv[1], lambda: (_ for _ in ()).throw(AssertionError("backend constructed")))
except RuntimeError as exc:
    assert str(exc) == "env_locked", str(exc)
    print("env_locked")
else:
    raise AssertionError("second process acquired lock")
'''
        try:
            result = subprocess.run([sys.executable, "-c", script, directory], cwd=ROOT,
                                    capture_output=True, text=True, timeout=5)
            check(result.returncode == 0 and result.stdout.strip() == "env_locked", (result.stdout, result.stderr))
        finally:
            service.driver.stop()


def chainlit_lock_reused():
    from v24.ui.env import acquire_lock as ui_acquire
    with tempfile.TemporaryDirectory() as directory:
        fd = ui_acquire(directory)
        try:
            # open with an already-held fd must not acquire another open file
            # description; shutdown must leave the UI's description locked.
            service = SessionService.open(directory, DriverFake, lock_fd=fd)
            service.driver.stop()
            os.fstat(fd)
            try:
                acquire_lock(directory)
            except AlreadyRunning:
                pass
            else:
                raise AssertionError("borrowed lock released")
            # hosted also borrows and has no owner executor or pacer thread.
            store = SessionStore(directory)
            backend = DriverFake()
            driver = SessionDriver.hosted(SessionService(store, backend), lock_fd=fd)
            check(driver._owner_executor is None, "hosted started owner")
            driver.stop()
            os.fstat(fd)
        finally:
            release_lock(fd)


def rollback_refused_while_service_running():
    from v24.session import rollback
    with tempfile.TemporaryDirectory(prefix="v24-w9-live-") as directory:
        service, barrier = _blocked_service(directory)
        root = Path(directory)
        def inventory():
            return {str(path.relative_to(root)): (path.read_bytes(), path.stat().st_mode,
                                                  path.stat().st_mtime_ns)
                    for path in root.rglob("*") if path.is_file()}
        try:
            before = inventory()
            with patch.object(rollback, "archive_v2", side_effect=AssertionError("archived before lock")):
                raises("service_running", lambda: rollback.restore_v1(root, confirm=True))
            # A fresh process must hit the same lock, too; no PID-local bypass.
            script = '''
import sys
from v24.session.rollback import RollbackError, restore_v1
try:
    restore_v1(sys.argv[1], confirm=True)
except RollbackError as exc:
    assert str(exc) == "service_running", str(exc)
else:
    raise AssertionError("rollback acquired live service lock")
'''
            result = subprocess.run([sys.executable, "-c", script, directory], cwd=ROOT,
                                    capture_output=True, text=True, timeout=3)
            check(result.returncode == 0, (result.stdout, result.stderr))
            check(inventory() == before, "refused rollback changed files")
            check(not list(root.glob("v2-archive-*")), "refused rollback made archive")
            raises("driver_stop_timeout", lambda: service.driver.stop(0.01))
            raises("service_running", lambda: rollback.restore_v1(root, confirm=True))
            check(inventory() == before, "rollback wrote after failed stop")
        finally:
            barrier.set()
            service.driver.stop()


def rollback_lock_path_matches_env():
    from v24.session import locking, rollback
    from v24.ui import env
    check(rollback.locking is locking and env.acquire_lock is locking.acquire_lock,
          "rollback/UI do not resolve the same lock helper")
    with tempfile.TemporaryDirectory(prefix="v24-w9-lock-") as directory:
        root = Path(directory)
        (root / "sessions.json").write_text('{"format_version":2}')
        (root / "sessions.json.v1.bak").write_text('{"format_version":1,"conversations":[]}')
        fd = env.acquire_lock(root)
        before = {path: path.read_bytes() for path in root.iterdir()}
        try:
            with patch.object(rollback.locking, "acquire_lock", wraps=env.acquire_lock) as acquire:
                raises("service_running", lambda: rollback.restore_v1(root, confirm=True))
                acquire.assert_called_once_with(root)
            check({path: path.read_bytes() for path in root.iterdir()} == before,
                  "UI lock refusal changed files")
            check((root / "lock").read_text() == str(os.getpid()), "UI lock path changed")
        finally:
            env.release_lock(fd)
        with patch.object(rollback.locking, "acquire_lock", wraps=env.acquire_lock) as acquire:
            result = rollback.restore_v1(root, confirm=True)
            acquire.assert_called_once_with(root)
        check(result["status"] == "rolled_back", result)
        fd = env.acquire_lock(root)
        env.release_lock(fd)


def driver_failure_and_cleanup_edges():
    class HostCrash(RuntimeError):
        pass
    with tempfile.TemporaryDirectory() as directory:
        driver, service, backend, _ = hosted(directory)
        backend.errors[next(iter(backend.scopes))] = HostCrash("crash")
        check(driver.tick().action == "faulted" and driver.state == DriverState.FAILED, "crash was retried")
        check(not driver._faulted, "crash entered backoff")
        raises("driver_failed", lambda: driver.call(lambda: None))
        driver.stop()
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, DriverFake)
        driver = service.driver
        def fail_flush_once():
            original = service.store.flush
            def flush():
                service.store.flush = original
                raise OSError("disk unavailable")
            service.store.flush = flush
        driver.call(fail_flush_once)
        raises("driver_stop_timeout", driver.stop)
        check(service.backend.close_calls == 0 and driver._owns_lock, "failed flush closed resources")
        driver.stop()
    with tempfile.TemporaryDirectory() as directory:
        driver, _, backend, _ = hosted(directory)
        calls = []
        def fail_close():
            calls.append(1)
            raise OSError("close unavailable")
        backend.close = fail_close
        raises("driver_stop_timeout", driver.stop)
        raises("driver_stop_timeout", driver.stop)
        check(calls == [1], "close retried after partial failure")
        # The intentionally failed fake close owns no actual resources; stop
        # the empty executor to keep this fault-injection test self-contained.
        driver._exec.shutdown(wait=True)

    # Service exception envelopes must not hide fatal backend supervision.
    with tempfile.TemporaryDirectory() as directory:
        driver, service, backend, _ = hosted(directory)
        def crash_start(**kwargs):
            raise HostCrash("fatal")
        backend.start = crash_start
        service.start({"message": "crash", "request_key": "crash"})
        check(driver.state == DriverState.FAILED, "service swallowed fatal start")
        driver.stop()
    # Fatal startup recovery unwinds its backend and its own lock.
    with tempfile.TemporaryDirectory() as directory:
        store, backend = SessionStore(directory), DriverFake()
        SessionService(store, backend).start({"message": "saved", "request_key": "saved"})
        made = []
        def factory():
            instance = DriverFake()
            def crash_recover(*args):
                raise HostCrash("fatal")
            instance.recover = crash_recover
            made.append(instance)
            return instance
        raises("fatal", lambda: SessionService.open(directory, factory))
        check(made[0].close_calls == 1, "startup did not close backend exactly once")
        fd = acquire_lock(directory)
        release_lock(fd)
    outcome = SessionDriver._execute(lambda: (_ for _ in ()).throw(RuntimeError("transport")))
    check(outcome.disposition == "send-uncertain" and isinstance(outcome.error, RuntimeError),
          "exec exception escaped outcome")


def driver_lifecycle_races_and_binding_fences():
    # Public owner calls must honor stopped admission too, including steer op.
    with tempfile.TemporaryDirectory() as directory:
        driver, service, backend, responses = hosted(directory)
        driver.stop()
        check(not service.start({"message": "late", "request_key": "late"})["ok"],
              "owner bypassed stopped admission")
        rejected = service.steer({"session_id": responses[0]["session_id"],
                                  "message": "late", "request_key": "late"})
        check(rejected["op"] == "steer" and not rejected["ok"], rejected)
        check(len(backend.start_calls) == 1, "stopped backend called")

    # A detached legacy row resolves the same unique run for control and tick.
    with tempfile.TemporaryDirectory() as directory:
        store, backend = SessionStore(directory), DriverFake()
        service = SessionService(store, backend)
        first = service.start({"message": "one", "request_key": "one"})
        sid, rid = first["session_id"], first["run_id"]
        row = store.sessions[0]
        second = backend.start(session_id=sid, message="history", toolset=None,
                               budget={}, run_key="history", workspace_root=None, model=None)
        backend.runs[second.run_id]["status"] = "completed"
        row["bindings"].append({"run_id": second.run_id, "scope_id": second.scope_id})
        row["active_binding"] = None
        row["active_run_id"] = None
        driver = SessionDriver.hosted(service)
        try:
            steered = service.steer({"session_id": sid, "message": "same run", "request_key": "steer"})
            check(steered["ok"] and steered["run_id"] == rid, steered)
            check(len(backend.start_calls) == 2, "legacy steer opened second active run")
            check(backend.steer_calls[-1][0] == rid, "legacy control chose historical tail")
            service.cancel({"session_id": sid, "request_key": "cancel"})
            check(backend.cancel_calls[-1][0] == rid, "legacy cancel chose historical tail")
        finally:
            driver.stop()

    # Fences exist before the FIRST tick and cover the whole shared scope.
    with tempfile.TemporaryDirectory() as directory:
        driver, service, backend, responses = hosted(directory, 3)
        try:
            a, b, healthy = service.store.sessions
            scope = a["active_binding"]["scope_id"]
            b["active_run_id"] = a["active_run_id"]
            b["active_binding"]["scope_id"] = scope
            healthy["active_binding"]["scope_id"] = scope
            rejected = service.cancel({"session_id": responses[0]["session_id"], "request_key": "fence"})
            check(rejected["error"]["code"] == "session_busy", rejected)
            driver.tick()
            check(not backend.steps, "healthy peer allowed frozen scope to dispatch")
        finally:
            driver.stop()

    # A slow flush must not close/unlock after its caller reports timeout.
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, DriverFake)
        driver = service.driver
        entered, release, returned = threading.Event(), threading.Event(), threading.Event()
        def instrument_flush():
            original = service.store.flush
            def flush():
                entered.set()
                release.wait(2)
                original()
                returned.set()
            service.store.flush = flush
        driver.call(instrument_flush)
        try:
            raises("driver_stop_timeout", lambda: driver.stop(0.02))
            check(entered.is_set(), "flush did not start")
            release.set()
            check(returned.wait(2), "flush did not finish")
            check(service.backend.close_calls == 0 and driver._owns_lock, "late cleanup crossed timeout")
            driver.stop()
        finally:
            release.set()
            driver.stop()

    # Stop during construction must never be overwritten by RUNNING.
    with tempfile.TemporaryDirectory() as directory:
        driver = SessionDriver()
        entered, release, built = threading.Event(), threading.Event(), threading.Event()
        errors = []
        def build():
            entered.set()
            release.wait(2)
            return SessionService(SessionStore(directory), DriverFake())
        def start():
            try:
                driver.start(build)
            except BaseException as exc:
                errors.append(exc)
            finally:
                built.set()
        starter = threading.Thread(target=start)
        starter.start()
        try:
            check(entered.wait(2), "construction did not start")
            raises("driver_stop_timeout", lambda: driver.stop(0.01))
            release.set()
            check(built.wait(2) and not errors, errors)
            raises("driver_stopped", lambda: driver.call(lambda: None))
            check(driver.state == DriverState.STOPPING, driver.state)
            driver.stop()
        finally:
            release.set()
            starter.join(2)
            driver.stop()

    # Stop admitted during roster reads fences the subsequent prepare.
    with tempfile.TemporaryDirectory() as directory:
        driver, _, backend, _ = hosted(directory)
        entered, timed_out = threading.Event(), threading.Event()
        errors = []
        original = driver._roster
        def roster():
            entered.set()
            check(timed_out.wait(2), "stop did not run during roster")
            return original()
        driver._roster = roster
        def stop_during_roster():
            try:
                check(entered.wait(2), "roster did not start")
                raises("driver_stop_timeout", lambda: driver.stop(0.01))
            except BaseException as exc:
                errors.append(exc)
            finally:
                timed_out.set()
        stopper = threading.Thread(target=stop_during_roster)
        stopper.start()
        try:
            driver.tick()
            stopper.join(2)
            check(not errors and not backend.steps, (errors, backend.steps))
        finally:
            driver.stop()

    # Fatal owner commands fail the driver, ordinary command errors do not.
    class JournalCorrupt(RuntimeError):
        pass
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, DriverFake)
        driver = service.driver
        try:
            raises("fatal", lambda: driver.call(lambda: (_ for _ in ()).throw(JournalCorrupt("fatal"))))
            check(driver.state == DriverState.FAILED, "fatal command was swallowed")
            raises("driver_failed", lambda: driver.call(lambda: None))
        finally:
            driver.stop()


def wait_off_owner_thread():
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, FakeBackend)
        driver = service.driver
        results, errors, ready, waits = [], [], threading.Event(), []
        response = service.start({"message": "wait", "request_key": "wait"})
        sid, rid = response["session_id"], response["run_id"]
        original = driver.register_waiter
        def register(*args, **kwargs):
            handle = original(*args, **kwargs)
            original_wait = handle.event.wait
            def wait(seconds):
                waits.append((threading.get_ident(), seconds))
                return original_wait(seconds)
            handle.event.wait = wait
            ready.set()
            return handle
        driver.register_waiter = register
        def caller():
            try:
                results.append(service.wait({"session_id": sid, "cursor": response["cursor"],
                                             "timeout_ms": 5000}))
            except BaseException as exc:
                errors.append(exc)
        thread = threading.Thread(target=caller)
        thread.start()
        try:
            check(ready.wait(2), "wait not registered")
            # Owner stays available while caller is asleep for its full budget.
            check(service.poll({"session_id": sid})["ok"], "owner blocked")
            check(service.start({"message": "other", "request_key": "other"})["ok"], "control blocked")
            def finish():
                service.backend.runs[rid]["status"] = "completed"
                service._changed(sid)
            driver.call(finish)
            thread.join(2)
            check(not thread.is_alive() and not errors, errors)
            check(results[0]["wake"]["reason"] == "terminal", results)
            check(len(waits) == 1 and waits[0][0] == thread.ident and waits[0][1] > 4,
                  ("caller did sliced/owner waiting", waits))
        finally:
            driver.stop()
            thread.join(2)


def waiter_reaped_on_timeout():
    now = [100.0]
    with wait_fixture(clock=lambda: now[0]) as (driver, service, _, responses):
        handle = register_wait(driver, service, [responses[0]["session_id"]], timeout_ms=250)
        check(handle.result is None and len(driver._waiters) == 1, "not pending")
        now[0] += 0.25
        driver.resolve_waiters()  # No caller finalization/cooperation.
        check(handle.event.is_set() and not driver._waiters, "expired waiter leaked")
        check(handle.result["wake"]["reason"] == "timeout", handle.result)
        now[0] += 0.5
        driver.resolve_waiters()
        check(not driver._completed_waiters, "completed waiter leaked")
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, FakeBackend)
        try:
            response = service.start({"message": "timeout", "request_key": "timeout"})
            result = service.wait({"session_id": response["session_id"],
                                   "cursor": response["cursor"], "timeout_ms": 20})
            check(result["wake"]["reason"] == "timeout", result)
            check(service.driver.call(lambda: len(service.driver._waiters)) == 0, "finalize leaked")
        finally:
            service.driver.stop()


def waiter_cap():
    with wait_fixture(max_waiters=1) as (driver, service, _, responses):
        sid = responses[0]["session_id"]
        first = register_wait(driver, service, [sid])
        second = register_wait(driver, service, [sid])
        check(second.result["error"]["code"] == "session_busy", second.result)
        check(first.result is None and not first.event.is_set() and list(driver._waiters) == [first.seq],
              "cap evicted existing waiter")
        first.cancel()
        third = register_wait(driver, service, [sid])
        check(third.result is None and third.seq in driver._waiters, "capacity did not reopen")
    check(SessionDriver()._max_waiters == 256, "default cap")
    for cap in (0, 1025, True):
        try:
            SessionDriver(max_waiters=cap)
        except ValueError as exc:
            check(str(exc) == "invalid_max_waiters", exc)
        else:
            raise AssertionError("invalid cap admitted")


def driver_failed_resolves_waiters():
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, FakeBackend)
        driver = service.driver
        response = service.start({"message": "failure", "request_key": "failure"})
        result, ready, errors = [], threading.Event(), []
        register = driver.register_waiter
        def registering(*args, **kwargs):
            handle = register(*args, **kwargs)
            ready.set()
            return handle
        driver.register_waiter = registering
        def caller():
            try:
                result.append(service.wait({"session_id": response["session_id"],
                                            "cursor": response["cursor"], "timeout_ms": 5000}))
            except BaseException as exc:
                errors.append(exc)
        thread = threading.Thread(target=caller)
        thread.start()
        try:
            check(ready.wait(2), "wait not registered")
            started = time.monotonic()
            driver.call(driver._fail)
            thread.join(1)
            check(not thread.is_alive() and not errors and time.monotonic() - started < 1, errors)
            check(result[0]["error"]["code"] == "provider_unavailable", result)
            check(not driver._waiters, "failure retained waiter")
        finally:
            driver.stop()
            thread.join(2)
    # A stop admitted during roster reads takes tick's early-return fence;
    # that path must publish waiters before cleanup can close the owner loop.
    with wait_fixture() as (driver, service, _, responses):
        handle = register_wait(driver, service, [responses[0]["session_id"]])
        roster = driver._roster
        def stopping_roster():
            result = roster()
            driver._stop_requested.set()
            driver.state = DriverState.STOPPING
            return result
        driver._roster = stopping_roster
        driver.tick()
        check(handle.event.is_set() and handle.result["error"]["code"] == "provider_unavailable",
              "stop fence left waiter pending")
    # Deterministically simulate Event.wait's deadline race: admission closes
    # after wait returns False but before the final owner call can be admitted.
    for failure in (True, False):
        with tempfile.TemporaryDirectory() as directory:
            service = SessionService.open(directory, FakeBackend)
            driver = service.driver
            response = service.start({"message": "race", "request_key": "race"})
            original_register, original_call = driver.register_waiter, driver.call
            def registering(*args, **kwargs):
                handle = original_register(*args, **kwargs)
                handle.event.wait = lambda seconds=None: False
                return handle
            driver.register_waiter = registering
            def rejecting_final(fn, *args, **kwargs):
                if fn == driver.final_evaluate_and_unregister:
                    if failure:
                        original_call(driver._fail)
                    else:
                        driver.stop()
                    raise RuntimeError("driver_failed" if failure else "driver_stopped")
                return original_call(fn, *args, **kwargs)
            driver.call = rejecting_final
            try:
                result = service.wait({"session_id": response["session_id"],
                                       "cursor": response["cursor"], "timeout_ms": 5000})
                check(result["error"]["code"] == "provider_unavailable", result)
            finally:
                driver.stop()


def waiter_sweep_dedupes_reads():
    now = [100.0]
    with wait_fixture(2, clock=lambda: now[0]) as (driver, service, backend, responses):
        ids = [r["session_id"] for r in responses]
        for sid in ids:
            for _ in range(4):
                register_wait(driver, service, [sid])
        polls, pages = [], []
        poll, page = backend.poll, backend.wait_check
        backend.poll = lambda *a: (polls.append(a[0]) or poll(*a))
        backend.wait_check = lambda *a: (pages.append((a[0], a[1], a[3])) or page(*a))
        driver._dirty.clear()
        driver._waiter_projections.clear()
        now[0] += 0.25
        driver.resolve_waiters()
        check(sorted(polls) == sorted(r["run_id"] for r in responses), polls)
        check(len(pages) == 2 and len(set(pages)) == 2, pages)
        polls.clear()
        pages.clear()
        driver.mark_dirty(ids[0])
        driver.resolve_waiters()
        check(polls == [responses[0]["run_id"]] and len(pages) == 1, (polls, pages))
        # A post-tick resolution reuses observe's projection, with no poll.
        polls.clear()
        pages.clear()
        rid = responses[0]["run_id"]
        backend.runs[rid]["revision"] += 1
        driver._observe("unused", ((ids[0], rid),))
        driver.resolve_waiters()
        check(polls == [] and len(pages) == 1, (polls, pages))
        # No dirty work or due sweep means no speculative reads.
        pages.clear()
        driver.resolve_waiters()
        check(polls == [] and pages == [], (polls, pages))


def waiter_external_change_within_sweep():
    now = [100.0]
    with wait_fixture(clock=lambda: now[0]) as (driver, service, backend, responses):
        sid, rid = responses[0]["session_id"], responses[0]["run_id"]
        handle = register_wait(driver, service, [sid])
        driver._dirty.clear()
        # This deliberately bypasses mark_dirty/notify, like an external writer.
        backend.runs[rid]["status"] = "completed"
        now[0] += 0.249
        driver.resolve_waiters()
        check(handle.result is None, "resolution did not honor sweep interval")
        now[0] += 0.0011
        driver.resolve_waiters()
        check(handle.result["wake"]["reason"] == "terminal", handle.result)
        check(handle.event.is_set(), "external change not signalled")


def control_not_blocked_by_provider():
    barrier = threading.Event()
    with tempfile.TemporaryDirectory() as directory:
        service = SessionService.open(directory, lambda: DriverFake(barrier=barrier))
        backend = service.backend
        waiter = None
        result = []
        try:
            a = service.start({"message": "A", "request_key": "A"})
            check(backend.started.wait(2), "A never dispatched")
            def bounded(fn):
                before = time.monotonic()
                response = fn()
                check(time.monotonic() - before < 1.0, "control blocked by provider")
                check(response["ok"], response)
                return response
            b = bounded(lambda: service.start({"message": "B", "request_key": "B"}))
            bounded(lambda: service.steer({"session_id": a["session_id"],
                                          "message": "more", "request_key": "steer-A"}))
            bounded(lambda: service.poll({"session_id": a["session_id"]}))
            bounded(lambda: service.cancel({"session_id": b["session_id"], "request_key": "cancel-B"}))
            waiter = threading.Thread(target=lambda: result.append(service.wait({
                "session_id": a["session_id"], "timeout_ms": 5000})))
            waiter.start()
            eventually(lambda: service.driver.call(lambda: len(service.driver._waiters)) == 1)
            check(waiter.is_alive(), "wait did not block outside owner")
            barrier.set()
            waiter.join(2)
            check(not waiter.is_alive() and result[0]["wake"]["reason"] == "terminal", result)
        finally:
            barrier.set()
            if waiter is not None:
                waiter.join(2)
            service.driver.stop()


def waiting_steer_orderings():
    class WaitingFake(DriverFake):
        def step(self, scope, *, allow_dispatch=True):
            self.check_owner()
            for rid in self.scopes[scope]:
                run = self.runs[rid]
                run.update(status="waiting", interaction={"interaction_id": "question"},
                           revision=run["revision"] + 1)
            return StepResult(progress=True)

    for steer_first in (True, False):
        with tempfile.TemporaryDirectory() as directory:
            backend = WaitingFake()
            service = SessionService(SessionStore(directory), backend)
            started = service.start({"message": "ask", "request_key": "start"})
            sid = started["session_id"]
            driver = SessionDriver.hosted(service)
            try:
                request = {"session_id": sid, "message": "more", "request_key": "steer"}
                # Queued control precedes step; a later control sees waiting.
                if not steer_first:
                    driver.tick()
                future = driver.submit(service.steer, request)
                driver.tick()
                response = future.result()
                check(response["ok"] == steer_first, response)
                if not steer_first:
                    check(response["error"]["code"] == "interaction_pending", response)
                    check(not backend.steer_calls, "waiting steer wrote run")
                else:
                    check(len(backend.steer_calls) == 1, "running steer omitted")
                check(service.snapshot(sid)["status"] == "waiting_for_input", "step did not produce waiting")
            finally:
                driver.stop()


@contextmanager
def db_service(fixture, outcomes, *, blocked=False):
    from v24.ui.control import AgentRuntime
    from v24.ui.fake import ScriptedUiAdapter
    from v24.ui.session_backend import AgentRuntimeBackend
    barrier, entered = threading.Event(), threading.Event()
    class BarrierAdapter(ScriptedUiAdapter):
        def send(self, prepared):
            entered.set()
            check(barrier.wait(15), "script barrier deadline")
            return super().send(prepared)
    if not blocked:
        barrier.set()
    with tempfile.TemporaryDirectory(prefix="v24-w6-db-") as directory:
        root = Path(directory)
        for name in ("workspace", "spawn", "spill"):
            (root / name).mkdir()
        env = SimpleNamespace(workspace_root=root / "workspace", data_dir=root,
                              spawn_dir=root / "spawn", spill_root=root / "spill",
                              skills_root=ROOT / "v24/ui/skills", repo_root=ROOT,
                              admin_dsn=fixture.role_dsn("admin"),
                              service_dsn=fixture.role_dsn("service"),
                              journal_path=root / "journal.jsonl")
        adapter = BarrierAdapter(outcomes)
        service = SessionService.open(root, lambda: AgentRuntimeBackend(
            AgentRuntime(env, adapter=adapter), env, mode="fake", toolset="read"))
        try:
            yield service, adapter, barrier, entered
        finally:
            barrier.set()
            service.driver.stop(timeout_s=10)


def db_start_during_inflight(fixture):
    with db_service(fixture, [{"kind": "final", "text": "done"}] * 4,
                    blocked=True) as (service, adapter, barrier, entered):
        a = service.start({"message": "A", "request_key": "A"})
        check(a["ok"] and entered.wait(5), "DB A never dispatched")
        # A watchdog releases only on failure, avoiding a permanently wedged
        # gate if synchronous setup deadlocks while the dispatch is in flight.
        timer = threading.Timer(10, barrier.set)
        timer.start()
        try:
            before = time.monotonic()
            b = service.start({"message": "B", "request_key": "B"})
            latency = time.monotonic() - before
            check(b["ok"] and not barrier.is_set(), "start(B) depended on provider release")
            print(f"[measurement] db_start_during_inflight latency_s={latency:.6f}")
            cancelled = service.cancel({"session_id": b["session_id"], "request_key": "cancel-B"})
            check(cancelled["ok"], cancelled)
        finally:
            timer.cancel()
            barrier.set()
        waited = service.wait({"session_id": a["session_id"], "timeout_ms": 5000})
        check(waited["wake"]["reason"] == "terminal", waited)
        check(len(adapter.calls) == 1, "cancelled B dispatched model")


def stale_lease_guard_skips(fixture):
    with db_service(fixture, [{"kind": "final", "text": "live result"}],
                    blocked=True) as (service, adapter, barrier, entered):
        started = service.start({"message": "expire live lease", "request_key": "stale-lease"})
        check(started["ok"] and entered.wait(5), "model never entered exec")
        runtime = service.backend.runtime
        def identity():
            pending = runtime.worker.inflight
            check(pending is not None, "no live worker dispatch")
            return pending.effect_id, pending.scope_id
        effect_id, scope = service.driver.call(identity)
        owner = fixture.connect()
        try:
            with owner.cursor() as cur:
                cur.execute("SET ROLE v24_owner")
                cur.execute("UPDATE v24.effects SET lease_until=now()-interval '1 second' "
                            "WHERE effect_id=%s RETURNING status, lease_until < now()", (effect_id,))
                check(cur.fetchone() == ("claimed", True), "lease was not forced expired")
            owner.commit()
        finally:
            owner.close()
        def probe():
            worker = runtime.worker
            pending = worker.inflight
            before = copy.deepcopy(runtime.db.host_effect(effect_id))
            journal_before = runtime.journal.path.read_bytes()
            accesses = []
            class Forbidden:
                def __getattribute__(self, name):
                    accesses.append(name)
                    raise AssertionError("guard accessed DB/journal: " + name)
            with patch.object(worker, "db", Forbidden()), patch.object(worker, "journal", Forbidden()):
                prepared = worker.prepare(scope)
                synchronous = worker.prepare(scope, allow_dispatch=False)
                stats = worker.run_once(scope)
            for result in (prepared.stats, synchronous.stats, stats):
                check(result.skipped == 1 and result.idle is False and not result.progress,
                      "same-scope expired lease was not skipped")
            check(prepared.dispatch is None and synchronous.dispatch is None, "guard dispatched")
            check(not accesses, "guard performed DB/journal work")
            check(worker.inflight is pending, "guard consumed live dispatch")
            check(runtime.db.host_effect(effect_id) == before, "guard changed expired effect")
            check(before["effect"]["status"] == "claimed", "live effect recovered to unknown")
            check(runtime.journal.path.read_bytes() == journal_before, "guard changed journal")
        service.driver.call(probe)
        check(not barrier.is_set(), "probe depended on dispatch completion")
        barrier.set()
        eventually(lambda: service.driver.call(lambda: runtime.worker.inflight is None), timeout=5)
        check(service.driver.call(lambda: runtime.db.host_effect(effect_id))["effect"]["status"]
              == "succeeded", "expired live dispatch did not settle normally")
        check(len(adapter.calls) == 1, "expired live dispatch was replayed")


def headless_six_verb_lifecycle(fixture):
    outcomes = [{"kind": "interaction"}, {"kind": "final", "text": "answered"},
                {"kind": "final", "text": "next"},
                {"kind": "final", "text": "cancelled late result"}]
    with db_service(fixture, outcomes) as (service, adapter, barrier, entered):
        started = service.start({"message": "ask", "request_key": "start"})
        check(started["ok"], started)
        sid = started["session_id"]
        waiting = service.wait({"session_id": sid, "cursor": started["cursor"], "timeout_ms": 5000})
        check(waiting["wake"]["reason"] == "interaction", waiting)
        polled = service.poll({"session_id": sid, "include_events": True})
        check(polled["ok"] and polled["snapshot"]["status"] == "waiting_for_input", polled)
        interaction = polled["snapshot"]["interaction"]["interaction_id"]
        rejected = service.steer({"session_id": sid, "message": "early", "request_key": "early"})
        check(rejected["error"]["code"] == "interaction_pending", rejected)
        answered = service.respond({"session_id": sid, "interaction_id": interaction,
                                    "response": "yes", "request_key": "answer"})
        check(answered["ok"], answered)
        terminal = service.wait({"session_id": sid, "timeout_ms": 5000})
        check(terminal["wake"]["reason"] == "terminal", terminal)
        next_run = service.steer({"session_id": sid, "message": "next", "request_key": "next"})
        check(next_run["ok"] and next_run["run_id"] != started["run_id"], next_run)
        check(service.wait({"session_id": sid, "timeout_ms": 5000})["wake"]["reason"] == "terminal",
              "new run not driven")
        # Block a new model on exec while cancel remains an owner operation.
        barrier.clear()
        entered.clear()
        cancelled_start = service.start({"message": "cancel", "request_key": "cancel-start"})
        check(entered.wait(5), "cancel run not dispatched")
        cancelled = service.cancel({"session_id": cancelled_start["session_id"], "request_key": "cancel"})
        check(cancelled["ok"] and cancelled["snapshot"]["status"] == "cancelled", cancelled)
        barrier.set()
        eventually(lambda: service.driver.call(lambda: service.driver._inflight is None), timeout=5)
        check(service.driver.state == DriverState.RUNNING, "late settlement failed")


def db_loop_fixture_observation(fixture):
    # Follow G9's S1/S4 fixture path and verify explicit run addressing against
    # real DB rows independently of AgentRuntime.start_run's convenience state.
    from v24.s4.test_g2b import loop_fixture, start
    from v24.ui.control import AgentRuntime
    from v24.ui.fake import ScriptedUiAdapter
    from v24.ui import catalog
    from v24.ui.session_backend import AgentRuntimeBackend
    from v24.host.db import HostDB
    with tempfile.TemporaryDirectory() as directory:
        owner = fixture.connect()
        host = HostDB(fixture.role_dsn("admin"), fixture.role_dsn("service"))
        try:
            with owner.cursor() as cur:
                cur.execute("SET ROLE v24_owner")
            owner.commit()
            scope, live, _ = loop_fixture(owner, host.control, realm="w6-" + uuid4().hex)
            value, _ = start(host.control, scope, live["fiber"], {"messages": [], "requires": []},
                             catalog.LEGACY_UI_LIMITS.run_budget(), "w6-loop-" + uuid4().hex)
            check(value["disposition"] == "committed", value)
            runtime = AgentRuntime.__new__(AgentRuntime)
            runtime.db, runtime.discoveries = host, {}
            runtime.limits = catalog.LEGACY_UI_LIMITS
            runtime._active_run = "unrelated"
            runtime.adapter = ScriptedUiAdapter([])
            backend = AgentRuntimeBackend(runtime, SimpleNamespace(workspace_root=Path(directory)),
                                          mode="fake", toolset="read")
            run_id = str(value["emitted"][0])
            observation = backend.observe(run_id)
            check(observation.run["run_id"] == run_id and runtime._active_run == "unrelated",
                  "observation followed active convenience run")
        finally:
            host.close()
            owner.close()


def terminal_observation_drains_all_effects():
    from v24.ui.test_session_backend import observation_backend
    observer, runtime = observation_backend(200)
    delivered = []
    failures = {"state": True, "effect": True}
    def on_state(sid, run):
        if run["status"] == "completed" and failures["state"]:
            failures["state"] = False
            raise RuntimeError("state_callback_failed")
    def on_effect(sid, effect):
        if effect["effect_id"] == "e0003" and failures["effect"]:
            failures["effect"] = False
            raise RuntimeError("effect_callback_failed")
        delivered.append(effect["effect_id"])
    class ObservingFake(DriverFake):
        def observe(self, rid):
            runtime.run_state = lambda run_id: {"run": self.runs[run_id]}
            return observer.observe(rid)

        def step(self, scope, *, allow_dispatch=True):
            for effect in runtime.db.effects.values():
                effect["status"] = "succeeded"
            return super().step(scope, allow_dispatch=allow_dispatch)

    with tempfile.TemporaryDirectory() as directory:
        backend = ObservingFake(rounds=1)
        service = SessionService(SessionStore(directory), backend)
        response = service.start({"message": "many effects", "request_key": "start"})
        now = [time.monotonic()]
        driver = SessionDriver.hosted(service, on_effect=on_effect, on_state=on_state,
                                      clock=lambda: now[0])
        try:
            for _ in range(40):
                now[0] += 2  # advance the scope retry backoff after callback faults
                future = driver.submit(service.poll, {"session_id": response["session_id"]})
                before = time.monotonic()
                driver.tick()
                check(future.done() and future.result()["ok"], "large active set starved control")
                check(time.monotonic() - before < 1.0, "large active set blocked control")
            check(service.snapshot(response["session_id"])["status"] == "completed", "run not terminal")
            check(len(delivered) == len(set(delivered)) == 200, "terminal lost/duplicated final effects")
            check(not driver._pending_observations, "terminal discovery not drained")
        finally:
            driver.stop()


class RestartRig:
    """Reopen every owner/store/runtime/DB/journal object against durable files."""

    def __init__(self, fixture, directory, outcomes=None):
        from v24.ui.fake import ScriptedUiAdapter
        self.fixture = fixture
        root = Path(directory)
        for name in ("workspace", "spawn", "spill"):
            (root / name).mkdir()
        self.env = SimpleNamespace(
            workspace_root=root / "workspace", data_dir=root,
            spawn_dir=root / "spawn", spill_root=root / "spill",
            skills_root=ROOT / "v24/ui/skills", repo_root=ROOT,
            admin_dsn=fixture.role_dsn("admin"), service_dsn=fixture.role_dsn("service"),
            journal_path=root / "journal.jsonl")
        self.adapter = ScriptedUiAdapter(outcomes or [{"kind": "final", "text": "one final"}])
        self.service = None
        self.generations = []

    def open(self, *, crash=None, mutate=None):
        from v24.ui.control import AgentRuntime
        from v24.ui.session_backend import AgentRuntimeBackend
        events, rehydrated, steps, caches = [], [], [], []
        load, recover = SessionStore.load, SessionService.recover
        def loading(store):
            result = load(store)
            events.append("store")
            return result
        def recovering(service):
            check(service.driver.state == DriverState.STARTING, "recovery admitted execution")
            check(service.driver.on_owner() and service.store.owner == threading.get_ident(), "recovery owner")
            events.append("recover")
            result = recover(service)
            caches.append(dict(service.driver._observation_cache))
            return result
        def factory():
            check(events == ["store"], events)
            runtime = AgentRuntime(self.env, adapter=self.adapter)
            events.append("runtime")
            original = runtime.rehydrate
            def rehydrate(*args):
                rehydrated.append(args[0])
                return original(*args)
            runtime.rehydrate = rehydrate
            backend = AgentRuntimeBackend(runtime, self.env, mode="fake", toolset="read")
            events.append("backend")
            if crash is not None:
                start = backend.start
                def start_then_arm(**kwargs):
                    result = start(**kwargs)
                    # Setup has host effects too. Arm the hook for the run's
                    # first model boundary after synchronous setup completes.
                    runtime.worker.crash_after = crash
                    return result
                backend.start = start_then_arm
            debt, step = backend.journal_debt_scopes, backend.step
            def journal_debt():
                if "debt" not in events:
                    check(events == ["store", "runtime", "backend", "recover"], events)
                    events.append("debt")
                return debt()
            def stepping(scope, **kwargs):
                check("debt" in events, "execution enabled before startup debt")
                steps.append((scope, kwargs.get("allow_dispatch", True)))
                return step(scope, **kwargs)
            backend.journal_debt_scopes, backend.step = journal_debt, stepping
            if mutate:
                mutate(backend)
            return backend
        with patch.object(SessionStore, "load", loading), patch.object(SessionService, "recover", recovering):
            self.service = SessionService.open(self.env.data_dir, factory)
        check(events[:5] == ["store", "runtime", "backend", "recover", "debt"], events)
        runtime = self.service.backend.runtime
        generation = (self.service.driver, self.service.store, runtime, runtime.db, runtime.journal)
        for old in self.generations:
            check(all(a is not b for a, b in zip(old, generation)), "restart reused live objects")
        self.generations.append(generation)
        self.rehydrated, self.steps, self.startup_cache = rehydrated, steps, caches[0]
        return self.service

    def close(self):
        if self.service is not None:
            self.service.driver.stop(timeout_s=10)
            self.service.backend.runtime.close()  # Existing close is idempotent.
            self.service = None

    def start_paused(self, *, key="start"):
        # Stop admission in the SAME owner command as start; no step can race
        # between the local commit and the durable running-state checkpoint.
        service = self.service
        def start():
            result = service.start({"message": "recover me", "request_key": key})
            service.driver._stop_requested.set()
            return result
        result = service.driver.call(start)
        check(result["ok"], result)
        self.close()
        return result

    def expire(self, effect_id):
        owner = self.fixture.connect()
        try:
            with owner.cursor() as cur:
                cur.execute("SET ROLE v24_owner")
                cur.execute("UPDATE v24.effects SET lease_until = now() - interval '1 second' WHERE effect_id=%s", (effect_id,))
            owner.commit()
        finally:
            owner.close()

    def checkpoint_native_start(self, *, hit, deferred):
        # Use the public start path so omitted workspace/toolset metadata is
        # exactly what production writes, then interrupt at the commit seam.
        class Checkpoint(BaseException):
            pass
        service = self.service
        request = {"message": "native intent", "request_key": "native"}
        saved = []
        def checkpoint():
            start, complete = service.backend.start, service.store.complete_start
            def interrupt():
                service.driver._stop_requested.set()
                if deferred:
                    raise RuntimeError("provider_unavailable")
                raise Checkpoint()
            def backend_start(**kwargs):
                if not hit:
                    interrupt()
                result = start(**kwargs)
                saved.append(result.run_id)
                return result
            def complete_start(**kwargs):
                interrupt()
            service.backend.start, service.store.complete_start = backend_start, complete_start
            try:
                try:
                    service.start(request)
                except Checkpoint:
                    pass
                row = service.store.sessions[0]
                return row["session_id"], saved[0] if saved else None, copy.deepcopy(row["receipts"][0])
            finally:
                service.backend.start, service.store.complete_start = start, complete
        result = service.driver.call(checkpoint)
        self.close()
        return request, result

    def checkpoint_intent(self, *, hit, deferred):
        from v24.session import wire
        service = self.service
        request = {"message": "recover intent", "request_key": "intent"}
        def checkpoint():
            norm = wire.normalize_start(request)
            sid, command = str(uuid4()), str(uuid4())
            key = f"s:{sid}:start:{norm['key_hash'][:32]}"
            row, _ = service.store.begin_start(
                session_id=sid, principal_id="local", key_hash=norm["key_hash"],
                command_id=command, run_key=key, normalized_request=norm["normalized"],
                digest=norm["digest"], metadata={"toolset": "read", "workspace_root": str(self.env.workspace_root)})
            run_id = None
            if hit:
                result = service.backend.start(
                    session_id=sid, message=norm["normalized"]["message"], toolset="read",
                    budget=norm["normalized"]["budget"], run_key=key,
                    workspace_root=str(self.env.workspace_root), model=None)
                run_id = result.run_id
            if deferred:
                service._deferred(row, run_id=run_id, code="provider_unavailable", command_id=command)
            receipt = copy.deepcopy(row["receipts"][0])
            service.driver._stop_requested.set()
            return sid, run_id, receipt
        result = service.driver.call(checkpoint)
        self.close()
        return request, result


@contextmanager
def restart_rig(fixture, outcomes=None):
    with tempfile.TemporaryDirectory(prefix="v24-w7-restart-") as directory:
        rig = RestartRig(fixture, directory, outcomes)
        try:
            yield rig
        finally:
            rig.close()


def restart_running_redriven(fixture):
    with restart_rig(fixture) as rig:
        rig.open()
        started = rig.start_paused()
        check(not rig.adapter.calls, "running checkpoint already dispatched")
        service = rig.open()
        rid, sid = started["run_id"], started["session_id"]
        check(rig.startup_cache[rid][0] == "running", "recovery did not seed projection")
        eventually(lambda: service.snapshot(sid)["status"] == "completed", timeout=5)
        check(len(rig.rehydrated) == 1 and len(rig.adapter.calls) == 1, "running not redriven once")
        check(any(allow for _, allow in rig.steps), "running omitted from roster")


def restart_waiting_preserved(fixture):
    with restart_rig(fixture, [{"kind": "interaction"}]) as rig:
        service = rig.open()
        started = service.start({"message": "ask", "request_key": "ask"})
        sid, rid = started["session_id"], started["run_id"]
        eventually(lambda: service.snapshot(sid)["status"] == "waiting_for_input", timeout=5)
        interaction = service.snapshot(sid)["interaction"]
        rig.close()
        service = rig.open()
        check(rig.startup_cache[rid][0] == "waiting", "waiting cache lost")
        check(service.snapshot(sid)["interaction"] == interaction, "interaction changed on restart")
        check(len(rig.rehydrated) == 1, "waiting scope not rehydrated")
        check(service.driver.call(service.driver._roster) == {}, "waiting entered roster")
        check(not rig.steps and len(rig.adapter.calls) == 1, "waiting dispatched")


def restart_terminal_not_reopened(fixture):
    # Completion and cancellation both go through the real driver owner.
    for outcome, status in (({"kind": "final", "text": "one final"}, "completed"),
                            ({"kind": "final", "text": "unused"}, "cancelled")):
        with restart_rig(fixture, [outcome]) as rig:
            service = rig.open()
            def start():
                started = service.start({"message": "finish", "request_key": "finish"})
                if status == "cancelled":
                    check(service.cancel({"session_id": started["session_id"], "request_key": "cancel"})["ok"],
                          "driver cancellation failed")
                return started
            started = service.driver.call(start)
            sid, rid = started["session_id"], started["run_id"]
            eventually(lambda: service.snapshot(sid)["status"] == status, timeout=5)
            calls = len(rig.adapter.calls)
            rig.close()
            service = rig.open()
            check(rig.startup_cache[rid][0] == status, "terminal cache lost")
            check(not rig.rehydrated, "terminal rehydrated for driving")
            check(service.driver.call(service.driver._roster) == {}, "terminal roster")
            check(not rig.steps and len(rig.adapter.calls) == calls, "terminal reopened")


def restart_finished_unsettled_no_duplicate_final(fixture):
    with restart_rig(fixture) as rig:
        service = rig.open(crash="finished")
        started = service.start({"message": "finish once", "request_key": "finish"})
        rid, sid = started["run_id"], started["session_id"]
        eventually(lambda: service.driver.state == DriverState.FAILED, timeout=5)
        runtime = service.backend.runtime
        debt = runtime.journal.pending_settlements()
        check(len(debt) == 1 and len(rig.adapter.calls) == 1, "finished crash checkpoint")
        effect_id = debt[0]
        check(runtime.journal.last("dispatch_finished", effect_id), "missing finished record")
        rig.close()
        service = rig.open()
        eventually(lambda: service.snapshot(sid)["status"] == "completed", timeout=5)
        def evidence():
            runtime = service.backend.runtime
            records = runtime.journal.records_for(effect_id)
            projection = runtime.run_state(rid)
            effects = runtime.db.host_run_effects(rid)["items"]
            return records, projection, effects
        records, projection, effects = service.driver.call(evidence)
        check(len(rig.adapter.calls) == 1, "reconciliation resent final request")
        check(sum(r["event_type"] == "settlement_committed" for r in records) == 1, "duplicate settlement")
        check(sum(e.get("outcome", {}).get("body", {}).get("result", {}).get("final") is not None
                  for e in effects) == 1, "duplicate final outcome")
        check(sum(e["event_kind"] == "run_completed" for e in projection["events"]) == 1,
              "duplicate final completion")
        check(projection["run"]["result"]["final_text"] == "one final", "wrong final")
        check(records[-1]["payload"].get("reconciled") is True, "first step did not reconcile")


def _restart_intent(fixture, *, hit, deferred, native=False):
    with restart_rig(fixture) as rig:
        rig.open()
        checkpoint = rig.checkpoint_native_start if native else rig.checkpoint_intent
        request, (sid, rid, receipt) = checkpoint(hit=hit, deferred=deferred)
        frozen_bytes = json.dumps(receipt["original_envelope"], ensure_ascii=False, separators=(",", ":"))
        lookups = []
        def forbid_start(backend):
            read = backend.runtime.db.host_request
            def lookup(key):
                lookups.append(key)
                return read(key)
            backend.runtime.db.host_request = lookup
            backend.start = lambda **kw: (_ for _ in ()).throw(AssertionError("recovery resent v24.start"))
        service = rig.open(mutate=forbid_start)
        check(lookups == [receipt["run_request_key"]], "recovery did not first resolve recorded key")
        row = service.driver.call(service.store.get, sid)
        check(row["active_run_id"] == rid, "wrong recovered binding")
        replay = service.start(request)
        if hit and not deferred:
            check(replay["ok"] and replay["disposition"] == "replay" and replay["run_id"] == rid,
                  "intent hit did not publish committed replay")
        if hit:
            check(row["state"] == "active" and row["pending_intent"] is None, "hit did not commit")
            check(row["run_no"] == row["user_turn_no"] == 1, "hit duplicated counters")
            check(len(service.driver.call(lambda: service.store.turns)) == 1, "hit duplicated turn")
            eventually(lambda: service.snapshot(sid)["status"] == "completed", timeout=5)
        else:
            check(row["state"] == "starting" and row["pending_intent"]["phase"] == "deferred", "miss not frozen")
            check(not rig.adapter.calls and not rig.steps, "miss drove a run")
            if not deferred:
                check(replay["error"]["code"] == "recovery_pending", replay)
        if deferred:
            check(json.dumps(replay, ensure_ascii=False, separators=(",", ":")) == frozen_bytes,
                  "deferred public replay bytes rewritten")
            check(row["receipts"][0]["original_envelope"] == receipt["original_envelope"], "frozen receipt rewritten")
        # A second full restart is idempotent, including frozen deferred hits.
        rig.close()
        service = rig.open(mutate=forbid_start)
        again = service.driver.call(service.store.get, sid)
        check(again["run_no"] == row["run_no"] and again["user_turn_no"] == row["user_turn_no"], "recovery recounted")
        check(service.start(request) == replay, "replay changed on second rebuild")


def restart_intent_recovery_pending(fixture):
    _restart_intent(fixture, hit=False, deferred=False, native=True)


def restart_intent_hit(fixture):
    _restart_intent(fixture, hit=True, deferred=False)


def restart_intent_miss(fixture):
    _restart_intent(fixture, hit=False, deferred=False)


def restart_deferred_hit(fixture):
    _restart_intent(fixture, hit=True, deferred=True)


def restart_deferred_miss(fixture):
    _restart_intent(fixture, hit=False, deferred=True)


def restart_prepared_not_resent(fixture):
    for expired in (False, True):
        with restart_rig(fixture) as rig:
            service = rig.open(crash="prepared")
            started = service.start({"message": "prepared", "request_key": "prepared"})
            sid = started["session_id"]
            eventually(lambda: service.driver.state == DriverState.FAILED, timeout=5)
            journal = service.backend.runtime.journal
            ids = journal.prepared_without_dispatch()
            check(len(ids) == 1 and not rig.adapter.calls, "prepared window already sent")
            effect_id = ids[0]
            original_claim = journal.last("effect_prepared", effect_id)["claim"]
            rig.close()
            if expired:
                rig.expire(effect_id)
            service = rig.open()
            expected = "blocked_unknown" if expired else "completed"
            eventually(lambda: service.snapshot(sid)["status"] == expected, timeout=5)
            records = service.driver.call(lambda: service.backend.runtime.journal.records_for(effect_id))
            starts = [r for r in records if r["event_type"] == "dispatch_started"]
            check(len(starts) == (0 if expired else 1), "prepared dispatched more than once")
            check(len(rig.adapter.calls) == (0 if expired else 1), "prepared eligibility ignored")
            if starts:
                check(starts[0]["claim"] == original_claim, "prepared recovery replaced token")
            check(rig.steps, "prepared scope omitted from startup roster")


def restart_started_unfinished_not_replayed(fixture):
    with restart_rig(fixture) as rig:
        service = rig.open(crash="started")
        started = service.start({"message": "started", "request_key": "started"})
        sid = started["session_id"]
        eventually(lambda: service.driver.state == DriverState.FAILED, timeout=5)
        ids = service.backend.runtime.journal.unfinished_dispatches()
        check(len(ids) == 1 and not rig.adapter.calls, "started hook misplaced")
        effect_id = ids[0]
        rig.close()
        service = rig.open()
        eventually(lambda: len(rig.steps) >= 2, timeout=5)
        scope = service.driver.call(lambda: service.store.get(sid)["active_binding"]["scope_id"])
        check(service.snapshot(sid)["status"] == "running", "live lease orphaned")
        check(service.driver.call(lambda: scope in service.driver._debt), "leased orphan lost roster debt")
        check(not rig.adapter.calls, "leased dispatch replayed")
        rig.expire(effect_id)
        eventually(lambda: service.snapshot(sid)["status"] == "blocked_unknown", timeout=5)
        effect = service.driver.call(lambda: service.backend.runtime.db.host_effect(effect_id)["effect"])
        check(effect["status"] == "unknown" and not rig.adapter.calls, "expired dispatch replayed")
        records = service.driver.call(lambda: service.backend.runtime.journal.records_for(effect_id))
        check(sum(r["event_type"] == "dispatch_started" for r in records) == 1, "started twice")
        rig.close()
        service = rig.open()
        check(not rig.rehydrated, "blocked_unknown rehydrated for execution")
        check(not rig.adapter.calls, "blocked_unknown restarted")


def restart_native_start_hits(fixture):
    for deferred in (False, True):
        _restart_intent(fixture, hit=True, deferred=deferred, native=True)


def restart_transient_recovery_retried(fixture):
    from v24.host.db import HostDBError
    with restart_rig(fixture) as rig:
        rig.open()
        started = rig.start_paused()
        attempts = []
        def failing(backend):
            recover = backend.recover
            def retry(*args):
                attempts.append(1)
                if len(attempts) < 3:
                    raise HostDBError({"error": {"code": "temporary"}})
                return recover(*args)
            backend.recover = retry
        service = rig.open(mutate=failing)
        eventually(lambda: service.snapshot(started["session_id"])["status"] == "completed", timeout=7)
        check(len(attempts) == 3 and len(rig.adapter.calls) == 1, "startup blip stranded run")
        check(service.driver.call(lambda: not service._recovery_errors), "recovery error stuck")
    with restart_rig(fixture) as rig:
        rig.open()
        request, (sid, rid, receipt) = rig.checkpoint_native_start(hit=True, deferred=False)
        def failing_lookup(backend):
            backend.runtime.db.host_request = lambda key: (_ for _ in ()).throw(
                HostDBError({"error": {"code": "temporary"}}))
        service = rig.open(mutate=failing_lookup)
        row = service.driver.call(service.store.get, sid)
        check(row["receipts"][0] == receipt and row["pending_intent"]["phase"] == "intent",
              "lookup failure froze an unpublished intent")
        rig.close()
        service = rig.open()
        eventually(lambda: service.snapshot(sid)["status"] == "completed", timeout=5)
        check(service.start(request)["run_id"] == rid, "lookup retry lost committed run")


def restart_unbound_profile_mismatch_replay_only(fixture):
    for deferred in (False, True):
        for changed in ("workspace", "toolset"):
            with restart_rig(fixture) as rig:
                rig.open()
                request, (sid, _, receipt) = rig.checkpoint_intent(hit=True, deferred=deferred)
                if changed == "workspace":
                    rig.env.workspace_root = rig.env.data_dir / "other"
                    rig.env.workspace_root.mkdir()
                service = rig.open(mutate=(lambda backend: setattr(backend, "toolset", "write"))
                                   if changed == "toolset" else None)
                for op, extra in (("cancel", {}), ("steer", {"message": "new"}),
                                  ("respond", {"interaction_id": str(uuid4()), "response": "yes"})):
                    response = getattr(service, op)({"session_id": sid, "request_key": op, **extra})
                    check(response["error"]["code"] == "catalog_changed", response)
                row = service.driver.call(service.store.get, sid)
                check(row["state"] == "starting" and not rig.adapter.calls and not rig.steps,
                      "profile mismatch closed or drove unbound run")
                if deferred:
                    check(service.start(request) == receipt["original_envelope"], "profile changed frozen replay")


def restart_local_commit_failure_aborts(fixture):
    with restart_rig(fixture) as rig:
        rig.open()
        _, (sid, _, _) = rig.checkpoint_native_start(hit=True, deferred=False)
        before = (rig.env.data_dir / "sessions.json").read_bytes()
        with patch.object(SessionStore, "_write_turns", side_effect=OSError("local commit failed")):
            raises("recovery_commit_failed", rig.open)
        check((rig.env.data_dir / "sessions.json").read_bytes() == before, "partial row flushed by recovery freeze")
        service = rig.open()
        row = service.driver.call(service.store.get, sid)
        check(row["run_no"] == row["user_turn_no"] == 1, "failed startup counted twice")


def restart_identity_mismatch_fails_closed(fixture):
    # Corrupt only the read response at the boundary; the underlying DB and
    # files remain a real committed start with an unbound local intent.
    from v24.host.canonical import pg_jsonb_text
    for field in ("request_key", "request_digest_hex", "effect_id", "run_id", "input", "budget"):
        with restart_rig(fixture) as rig:
            rig.open()
            request, (sid, _, _) = rig.checkpoint_intent(hit=True, deferred=False)
            def corrupt(backend):
                read = backend.runtime.db.host_request
                def lookup(key):
                    value = copy.deepcopy(read(key))
                    item = value["request"]
                    if field == "run_id":
                        item["response"]["emitted"][0] = str(uuid4())
                    elif field in ("input", "budget"):
                        payload = json.loads(base64.b64decode(item["request_bytes_base64"]))
                        if field == "input":
                            payload["input"]["messages"][0]["content"] = "different request"
                        else:
                            payload["budget"]["steps"] += 1
                        raw = pg_jsonb_text(payload).encode()
                        item["request_bytes_base64"] = base64.b64encode(raw).decode()
                        item["request_digest_hex"] = hashlib.sha256(raw).hexdigest()
                    else:
                        item[field] = "0" * 64 if field == "request_digest_hex" else str(uuid4())
                    return value
                backend.runtime.db.host_request = lookup
                backend.start = lambda **kw: (_ for _ in ()).throw(AssertionError("invalid hit resent start"))
            service = rig.open(mutate=corrupt)
            row = service.driver.call(service.store.get, sid)
            check(row["active_run_id"] is None and row["state"] == "starting", "invalid identity adopted")
            check(service.start(request)["error"]["code"] == "recovery_pending", "invalid hit not frozen")
            check(not rig.adapter.calls and not rig.steps, "invalid identity drove run")


def restart_profile_mismatch_replay_only(fixture):
    with restart_rig(fixture) as rig:
        rig.open()
        started = rig.start_paused()
        # A different composition-root workspace is a real profile mismatch;
        # never repair the durable binding to fit it.
        saved_workspace = rig.env.workspace_root
        rig.env.workspace_root = rig.env.data_dir / "other-workspace"
        rig.env.workspace_root.mkdir()
        service = rig.open()
        sid = started["session_id"]
        check(not rig.rehydrated and not rig.steps, "profile mismatch drove run")
        check(service.driver.call(service.driver._roster) == {}, "profile mismatch entered roster")
        for op, extra in (("cancel", {}), ("steer", {"message": "new"}),
                          ("respond", {"interaction_id": str(uuid4()), "response": "yes"})):
            response = getattr(service, op)({"session_id": sid, "request_key": op, **extra})
            check(response["error"]["code"] == "catalog_changed", response)
        replay = service.start({"message": "recover me", "request_key": "start"})
        check(replay["disposition"] == "replay" and replay["run_id"] == started["run_id"], "profile replay denied")
        row = service.driver.call(service.store.get, sid)
        check(row["active_binding"]["workspace_root"] == str(saved_workspace), "profile silently rewritten")


def restart_terminal_debt_reconciled(fixture):
    with restart_rig(fixture) as rig:
        entered, release = threading.Event(), threading.Event()
        send = rig.adapter.send
        def blocked(prepared):
            entered.set()
            check(release.wait(5), "terminal debt barrier")
            return send(prepared)
        rig.adapter.send = blocked
        service = rig.open(crash="finished")
        try:
            started = service.start({"message": "cancel late", "request_key": "late"})
            check(entered.wait(5), "late dispatch missing")
            sid = started["session_id"]
            check(service.cancel({"session_id": sid, "request_key": "cancel"})["ok"], "cancel failed")
        finally:
            release.set()
        eventually(lambda: service.driver.state == DriverState.FAILED, timeout=5)
        ids = service.backend.runtime.journal.pending_settlements()
        check(len(ids) == 1, "terminal debt missing")
        rig.close()
        service = rig.open()
        eventually(lambda: service.driver.call(lambda: not service.backend.runtime.journal.pending_settlements()), timeout=5)
        check(service.snapshot(sid)["status"] == "cancelled", "reconcile reopened terminal")
        check(not rig.rehydrated and len(rig.adapter.calls) == 1, "terminal debt redispatched")
        check(rig.steps and all(not allow for _, allow in rig.steps), "terminal debt not maintenance-only")
        records = service.driver.call(lambda: service.backend.runtime.journal.records_for(ids[0]))
        check(sum(r["event_type"] == "settlement_committed" for r in records) == 1, "terminal debt settled twice")


def run_db_cases():
    from v24.s1.setup_db import server_helper_scope, setup_db
    from v24.s10.test_g9 import install_no_network, restore_no_network
    install_no_network()
    try:
        with server_helper_scope(), setup_db() as fixture:
            for case in (db_loop_fixture_observation, headless_six_verb_lifecycle,
                         db_start_during_inflight, stale_lease_guard_skips, restart_running_redriven,
                         restart_waiting_preserved, restart_terminal_not_reopened,
                         restart_finished_unsettled_no_duplicate_final,
                         restart_intent_recovery_pending, restart_intent_hit, restart_intent_miss,
                         restart_deferred_hit, restart_deferred_miss, restart_prepared_not_resent,
                         restart_started_unfinished_not_replayed,
                         restart_identity_mismatch_fails_closed, restart_profile_mismatch_replay_only,
                         restart_terminal_debt_reconciled, restart_native_start_hits,
                         restart_transient_recovery_retried, restart_unbound_profile_mismatch_replay_only,
                         restart_local_commit_failure_aborts):
                case(fixture)
                print("[passed] " + case.__name__)
    finally:
        restore_no_network()


def main():
    cases = [driver_advances_running_to_terminal, driver_roster_fairness_bounded,
             driver_roster_excludes_waiting_terminal_blocked, driver_scope_dedup,
             driver_faulted_scope_backoff, driver_stop_flushes_and_rejects,
             driver_stop_timeout_preserves_resources, driver_stop_retry_succeeds,
             locking_extracted, two_processes_one_datadir, chainlit_lock_reused,
             rollback_refused_while_service_running, rollback_lock_path_matches_env,
             driver_failure_and_cleanup_edges, driver_lifecycle_races_and_binding_fences,
             wait_off_owner_thread, waiter_reaped_on_timeout, waiter_cap,
             driver_failed_resolves_waiters, waiter_sweep_dedupes_reads,
             waiter_external_change_within_sweep, control_not_blocked_by_provider,
             waiting_steer_orderings, terminal_observation_drains_all_effects]
    for case in cases:
        case()
        print(f"[passed] {case.__name__}")
    run_db_cases()
    print("[passed] v24 session W4-W9 driver gate")


if __name__ == "__main__":
    main()
