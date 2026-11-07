#!/usr/bin/env python3
"""W8: offline hosted session UI contracts over a disposable database."""
from __future__ import annotations
import asyncio
from contextlib import contextmanager
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from v24.s1.setup_db import setup_db, server_helper_scope
from v24.ui import app
from v24.ui.env import UiEnv, acquire_lock, release_lock
from v24.ui.fake import ScriptedUiAdapter


def check(value, message):
    if not value:
        raise AssertionError(message)


@contextmanager
def ui(fixture, *, selected="1", adapter=None, directory=None):
    with tempfile.TemporaryDirectory(prefix="v24-w8-") as temporary:
        data = Path(directory or temporary).resolve()
        for name in ("workspace", "spawn", "spill"):
            (data / name).mkdir(exist_ok=True)
        env = UiEnv(ROOT, data, "w8", data, 1, fixture.role_dsn("admin"),
                    fixture.role_dsn("admin"), fixture.role_dsn("service"),
                    data / "journal.jsonl", data / "spawn", data / "workspace",
                    data / "spill", ROOT / "v24/ui/skills")
        values = {k: v for k, v in os.environ.items()
                  if not k.startswith(("V24_", "DEEPSEEK_", "OPENAI_"))}
        values.update(V24_UI_MODE="fake", V24_UI_TOOLSET="read")
        if selected is not None:
            values["V24_SESSION_API"] = selected
        events = []
        with patch.dict(os.environ, values, clear=True), patch.object(
                app, "FakeAppAdapter", return_value=adapter or ScriptedUiAdapter([
                    {"kind": "final", "text": "done"}] * 8)):
            backend = app.Backend(lambda sid, event: events.append((sid, event)),
                                  env=env, check_environment=False)
            try:
                yield backend, events, env
            finally:
                backend.close()


def pump(backend, predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        backend.tick()
        if predicate():
            return
        time.sleep(0.005)
    raise AssertionError("hosted UI did not converge")


def switch_off_is_byte_identical(fixture):
    # A fresh interpreter proves imports, not just the state of this gate's cache.
    code = '''
import sys
import v24.ui.app
assert "v24.ui.sessions" in sys.modules
assert not ({"v24.session.driver", "v24.ui.session_backend", "v24.ui.session_app"} & sys.modules.keys())
'''
    clean = {k: v for k, v in os.environ.items() if k != "V24_SESSION_API"}
    for selected in (None, "0"):
        child_env = dict(clean)
        if selected is not None:
            child_env["V24_SESSION_API"] = selected
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=child_env,
                                capture_output=True, text=True)
        check(result.returncode == 0, result.stderr)
        with ui(fixture, selected=selected) as (backend, _, _):
            check(backend.driver is None, "OFF constructed driver")
            check(not ({"v24.session.driver", "v24.ui.session_backend", "v24.ui.session_app"}
                       & sys.modules.keys()), "OFF construction imported session execution path")
            backend.new("off", threading.Event())
            with patch.object(backend.store, "bind", wraps=backend.store.bind) as bind:
                with patch.dict(os.environ, V24_SESSION_API="1"):
                    backend.command("off", "hello")
                check(bind.call_count == 1, "OFF first message bypassed legacy bind")
            state = backend.states["off"]
            pump(backend, lambda: not state.busy)


def switch_invalid_value():
    for value in ("", "true", "2", " 1"):
        with patch.dict(os.environ, V24_SESSION_API=value), patch.object(
                app, "acquire_lock", side_effect=AssertionError("invalid switch acquired lock")), patch.object(
                app, "AgentRuntime", side_effect=AssertionError("invalid switch opened runtime")):
            try:
                app.Backend(lambda *a: None)
            except RuntimeError as exc:
                check(str(exc) == "invalid_session_api", exc)
            else:
                raise AssertionError("invalid switch accepted")
    async def startup_error():
        with patch.dict(os.environ, V24_SESSION_API="bad"):
            try:
                await app._submit("new", "invalid", threading.Event())
            except RuntimeError as exc:
                check(str(exc) == "invalid_session_api", exc)
            else:
                raise AssertionError("startup error was not propagated")
            finally:
                await app.shutdown()
    asyncio.run(startup_error())


def switch_on_full_lifecycle_headless(fixture):
    adapter = ScriptedUiAdapter([{"kind": "interaction", "payload": {"prompt": "Answer?"}},
                                 {"kind": "final", "text": "answered"},
                                 {"kind": "final", "text": "second"}] * 2)
    with ui(fixture, adapter=adapter) as (backend, events, env):
        service, store, rt = backend.service, backend.service.store, backend.service.backend.runtime
        check(not hasattr(backend, "rt") and not hasattr(backend, "store"), "adapter owns runtime/store")
        check(store.read_run.__self__ is rt, "history reader is not runtime.run")
        check(service.lock_fd == backend.driver._lock_fd and not backend.driver._owns_lock, "hosted lock not borrowed")
        backend.new("on", threading.Event())
        check(not store.sessions and not rt.caches, "/new created an execution session")
        with patch.object(service, "start", wraps=service.start) as start, patch.object(
                store, "bind", side_effect=AssertionError("ON used legacy bind")):
            with patch.dict(os.environ, V24_SESSION_API="0"):
                backend.command("on", "ask")
            check(start.call_count == 1, "ON did not start through service")
            key = start.call_args.args[0]["request_key"]
            check(key.startswith("ui:on:start:"), key)
        st = backend.states["on"]
        first_run = st.run_id
        token = next(e.value.split("resume token: `")[1].split("`")[0]
                     for sid, e in events if sid == "on" and "resume token: `" in str(e.value))
        check(token not in store.path.read_text(), "plaintext token persisted")
        backend.command("on", "before seed")
        check(events[-2][1].value == "session_busy", "pre-seed steer was not retryable")
        check(rt.run(first_run)["status"] == "running", "pre-seed steer destroyed seed effect")
        pump(backend, lambda: st.status == "waiting")
        ask = next(e for _, e in events if e.kind == "ask")
        check(ask.value == "Answer?", "interaction payload missing")
        backend.command("on", "/steer forbidden")
        check(any(e.value == "interaction_pending" for _, e in events), "waiting steer accepted")
        with patch.object(service, "respond", wraps=service.respond) as respond:
            backend.answer("on", ask.run_id, ask.interaction_id, "yes")
            request = respond.call_args.args[0]
            check(request["expected_generation"] is not None and request["interaction_id"] == ask.interaction_id,
                  "answer lost original interaction generation")
        pump(backend, lambda: st.status == "completed")
        check(any(e.kind == "final" and e.value == "answered" for _, e in events), "answer final absent")
        with patch.object(service, "steer", wraps=service.steer) as steer:
            backend.command("on", "again")
            check(steer.call_count == 1 and st.run_id != first_run, "later message did not use steer")
        pump(backend, lambda: st.status == "completed")
        check("answered" in store.history_block(st.session_id), "history lost preceding final")
        before = len(store.turns)
        backend.answer("on", first_run, ask.interaction_id, "stale")
        check(len(store.turns) == before and events[-1][1].value == "interaction_mismatch", "stale answer wrote turn")
        # Closing with ready model work cancels before synchronous host cleanup:
        # no provider send can be hidden inside /close.
        backend.command("on", "third")
        calls = len(adapter.calls)
        backend.command("on", "/close")
        check(not store.sessions and st.status == "closed", "close did not dispose session")
        check(len(adapter.calls) == calls, "close dispatched a model call")
        backend.new("cancel", threading.Event())
        backend.command("cancel", "cancel me")
        backend.command("cancel", "/cancel")
        check(backend.states["cancel"].status == "cancelled", "cancel did not use service")
        # Lock still held by the UI root, including after individual session close.
        try:
            fd = acquire_lock(env.data_dir)
        except RuntimeError:
            pass
        else:
            release_lock(fd)
            raise AssertionError("hosted root released lock early")
        from v24.host.db import HostContractError
        from v24.session.driver import DriverState
        with patch.object(service.backend, "dispose_session", side_effect=HostContractError("fatal")):
            backend.command("cancel", "/close")
        check(backend.driver.state == DriverState.FAILED, "fatal disposal did not fence driver")


def construction_cleanup(fixture):
    from v24.ui import session_app, session_backend
    from v24.session.service import SessionService
    from unittest.mock import Mock
    with ui(fixture) as (backend, _, env):
        backend.close()
        runtime_type = app.AgentRuntime
        made = []
        def runtime(*args, **kwargs):
            value = runtime_type(*args, **kwargs)
            value.close = Mock(wraps=value.close)
            made.append(value)
            return value
        for target, name in ((app, "SessionStore"), (session_backend, "AgentRuntimeBackend"),
                             (SessionService, "__init__"), (SessionService, "recover"),
                             (session_app, "SessionUiBackend")):
            with patch.object(app, "AgentRuntime", side_effect=runtime), patch.object(
                    target, name, side_effect=RuntimeError("construction_failure")):
                try:
                    app.Backend(lambda *a: None, env=env, check_environment=False)
                except RuntimeError as exc:
                    check(str(exc) == "construction_failure", exc)
                else:
                    raise AssertionError("construction failure was swallowed")
            check(made[-1].close.call_count == 1, (name, "runtime not closed exactly once"))
            fd = acquire_lock(env.data_dir)
            release_lock(fd)


def detached_session_keeps_running(fixture):
    adapter = ScriptedUiAdapter([{"kind": "tool", "key": "read", "args": {"path": "README.md", "limit": 1}},
                                 {"kind": "final", "text": "done"}])
    with ui(fixture, adapter=adapter) as (backend, events, _):
        backend.new("detach", threading.Event())
        backend.command("detach", "hello")
        st = backend.states["detach"]
        store = backend.service.store
        token = next(e.value.split("resume token: `")[1].split("`")[0]
                     for _, e in events if "resume token: `" in str(e.value))
        saved = json.dumps(store.get(st.session_id), sort_keys=True)
        backend.detach("detach")
        check("detach" not in backend.states, "attachment retained")
        check(json.dumps(store.get(st.session_id), sort_keys=True) == saved, "detach changed durable binding")
        count = len(events)
        pump(backend, lambda: backend.service.snapshot(st.session_id)["status"] == "completed")
        check(len(events) == count, "detached UI received events")
        # Force multiple replay pages after the driver's deltas are consumed.
        backend.service.backend.max_refresh = 1
        backend.new("reattach", threading.Event())
        backend.command("reattach", "/resume " + st.run_id)
        check(backend.states["reattach"].run_id is None and events[-1][1].value == "not_found_or_denied",
              "fresh attachment resumed without token")
        with patch.object(backend.service, "resolve_run", return_value={"error": {"code": "provider_unavailable"}}):
            backend.command("reattach", f"/resume {st.run_id} {token}")
        check(events[-1][1].value == "not_found_or_denied", "resume consumed error envelope as binding")
        backend.command("reattach", f"/resume {st.run_id} {token}")
        check(backend.states["reattach"].status == "completed", "detached run cannot resume")
        check(any(e.kind == "final" for sid, e in events if sid == "reattach"), "resume final missing")
        finalized = {e["effect_id"] for e in backend.service.backend.runtime.discovery(st.run_id).records}
        pump(backend, lambda: finalized <= backend.states["reattach"].seen)
        check(len(finalized) >= 3, "replay fixture did not exercise tool/model steps")


def resume_legacy_run_id(fixture):
    with tempfile.TemporaryDirectory(prefix="v24-w8-legacy-") as directory:
        with ui(fixture, selected=None, directory=directory) as (legacy, events, _):
            legacy.new("old", threading.Event())
            token = next(e.value.split("resume token: `")[1].split("`")[0]
                         for _, e in events if "resume token: `" in str(e.value))
            # Keep this migration fixture within the frozen 4096-token reserve.
            with patch.object(app, "build_system_prompt", return_value="offline fixture"):
                legacy.command("old", "old run")
            state = legacy.states["old"]
            pump(legacy, lambda: not state.busy)
            run_id = state.run_id
            check(legacy.run(run_id)["status"] == "completed",
                  "legacy fixture did not complete")
            legacy.detach("old")
        with ui(fixture, directory=directory) as (backend, events, _):
            backend.new("legacy", threading.Event())
            store = backend.service.store
            check(not backend.driver._faulted and not backend.driver._frozen_sessions,
                  "startup callback faulted detached legacy binding")
            before = json.dumps(store.sessions, sort_keys=True)
            with patch.object(store, "flush", side_effect=AssertionError("resume wrote store")):
                backend.command("legacy", f"/resume {run_id} {token}")
            check(backend.states["legacy"].run_id == run_id, "legacy binding not resolved")
            check(json.dumps(store.sessions, sort_keys=True) == before, "resume changed active binding")
            check(any(e.kind == "final" for _, e in events), "legacy final missing")


def close_during_inflight_is_nonblocking(fixture):
    entered, release = threading.Event(), threading.Event()
    class Blocked(ScriptedUiAdapter):
        def send(self, prepared):
            entered.set()
            check(release.wait(10), "barrier expired")
            return super().send(prepared)
    adapter = Blocked([{"kind": "final", "text": "done"}])
    with ui(fixture, adapter=adapter) as (backend, events, _):
        try:
            backend.new("busy", threading.Event())
            backend.command("busy", "hello")
            pump(backend, entered.is_set)
            store = backend.service.store
            before = json.dumps(store.sessions, sort_keys=True)
            started = time.monotonic()
            with patch.object(backend.service, "close_session", wraps=backend.service.close_session) as close:
                backend.command("busy", "/close")
                check(time.monotonic() - started < 1, "close blocked behind dispatch")
            check(any(e.value == "session_busy" for _, e in events), "busy close did not reject")
            direct = backend.service.close_session(backend.states["busy"].session_id, "busy-close")
            check(direct["error"].get("retryable") is True, "busy close not retryable")
            check(json.dumps(store.sessions, sort_keys=True) == before, "busy close mutated session")
        finally:
            release.set()
        pump(backend, lambda: backend.states["busy"].status == "completed")
        backend.command("busy", "/close")
        check(not store.sessions, "close retry failed")


def hub_bounded_before_tick():
    async def run():
        order = []
        class Backend:
            driver = object()
            def __init__(self, emit): pass
            def command(self, number): order.append(number)
            def tick(self): order.append("tick")
            def close(self): pass
        with patch.object(app, "Backend", Backend):
            await app._ensure_hub()
            loop = asyncio.get_running_loop()
            done = [loop.create_future() for _ in range(25)]
            for i, future in enumerate(done):
                app._DISPATCH.put_nowait(("command", (i,), future))
            try:
                await asyncio.wait_for(asyncio.gather(*done), 5)
                check(order[:9] == list(range(8)) + ["tick"], order)
                check(order[9:18] == list(range(8, 16)) + ["tick"], order)
            finally:
                await app.shutdown()
    asyncio.run(run())
    async def retry_shutdown():
        attempts = []
        class SlowClose:
            driver = object()
            def __init__(self, emit): pass
            def command(self): pass
            def tick(self): pass
            def close(self):
                attempts.append(threading.get_ident())
                if len(attempts) == 1:
                    raise RuntimeError("driver_stop_timeout")
        with patch.object(app, "Backend", SlowClose):
            await app._submit("command")
            await app.shutdown()
        check(len(attempts) == 2 and len(set(attempts)) == 1,
              "shutdown did not retry close on retained owner")
        check(app._BACKEND is None and app._EXECUTOR is None, "shutdown retained cleaned root")
    asyncio.run(retry_shutdown())


def main():
    switch_invalid_value()
    print("[case] switch_invalid_value")
    hub_bounded_before_tick()
    print("[case] hub_bounded_before_tick")
    with patch.object(socket, "socket", side_effect=AssertionError("network forbidden")):
        with server_helper_scope(), setup_db() as fixture:
            for case in (switch_off_is_byte_identical, switch_on_full_lifecycle_headless,
                         detached_session_keeps_running, resume_legacy_run_id,
                         close_during_inflight_is_nonblocking, construction_cleanup):
                case(fixture)
                print("[case] " + case.__name__, flush=True)
    print("[passed] v24 session UI API gate")


if __name__ == "__main__":
    main()
