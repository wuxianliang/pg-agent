#!/usr/bin/env python3
"""Headless S0-M1 gate: v2 store, start, poll, replay, migration.

Run: uv run python v24/session/test_session_verbs.py
"""
from __future__ import annotations

import ast
import builtins
import copy
import hashlib
import json
import subprocess
import sys
import symtable
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.session import (SessionDriver, SessionService, SessionStore, StartResult,
                         StoreError, Observation, StepResult)  # noqa: E402
from v24.session import wire  # noqa: E402
from v24.session.rollback import RollbackError, restore_v1  # noqa: E402

PASS = "[passed] v24 session M1-M4 gate"


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def run_id():
    return str(uuid.uuid4())


class FakeBackend:
    def __init__(self, *, fail=None, events=3, start_calls=None):
        self.fail = fail
        self.events = events
        self.start_calls = start_calls if start_calls is not None else []
        self.runs = {}
        self.budgets = []
        self.messages = []
        self.cancel_calls = []
        self.cancel_fail = None
        self.steer_calls = []
        self.respond_calls = []
        self.respond_fail = None
        self.last_seed = None
        self.recovered = []

    def start(self, *, session_id, message, toolset, budget, run_key, workspace_root,
              model, seed=None, binding=None):
        self.start_calls.append((session_id, run_key))
        self.budgets.append(dict(budget))
        self.messages.append(message)
        self.last_seed = seed
        if self.fail is not None:
            raise self.fail
        rid = run_id()
        run = {"run_id": rid, "status": "running", "epoch_no": 1,
               "registration_generation": 1, "turn_no": 0,
               "driving_generation": 1, "revision": 1,
               "created_at": "2026-11-05T00:00:00+00:00",
               "updated_at": "2026-11-05T00:00:00+00:00",
               "interaction": None, "pending_steer": None, "result": None}
        self.runs[rid] = run
        return StartResult(run_id=rid, scope_id=str(uuid.uuid4()), realm="test",
                           binding={}, run=dict(run))

    def poll(self, rid, after_revision=0):
        run = self.runs.get(rid)
        if run is None:
            return {"v": 1, "error": {"code": "not_found_or_denied"}}
        events = [{"seq": seq, "event_kind": "run_started" if seq == 1 else "tool_call_settled",
                   "payload": {"run_id": rid}, "created_at": "2026-11-05T00:00:00+00:00"}
                  for seq in range(1, self.events + 1)]
        value = {"v": 1, "revision": run["revision"], "changed": True,
                 "run": copy.deepcopy(run), "events": events[:64]}
        if run.get("result") is not None:
            value["result"] = run["result"]
        return value

    def wait_check(self, rid, registration_generation, epoch_no, after_event_seq):
        run = self.runs.get(rid)
        if run is None:
            return {"error": {"code": "not_found_or_denied"}}
        if run["registration_generation"] != registration_generation:
            return {"stale": True, "run": copy.deepcopy(run), "events": []}
        events = [{"seq": seq, "event_kind": "tool_call_settled",
                   "payload": {"run_id": rid}, "created_at": "2026-11-05T00:00:00+00:00"}
                  for seq in range(1, self.events + 1) if seq > after_event_seq][:64]
        return {"run": copy.deepcopy(run), "events": events, "wake": "ignored"}

    def cancel(self, rid, key, *, generation):
        self.cancel_calls.append((rid, key, generation))
        if self.cancel_fail is not None:
            raise self.cancel_fail
        run = self.runs.get(rid)
        if run is None:
            return {"error": {"code": "not_found_or_denied"}}
        if run["status"] in ("completed", "failed", "cancelled", "blocked_unknown"):
            return {"error": {"code": "already_terminal"}}
        run["status"] = "cancelled"
        run["revision"] += 1
        return {"run": dict(run)}

    def steer(self, rid, message, generation, key):
        self.steer_calls.append((rid, message, generation, key))
        run = self.runs.get(rid)
        if run is None:
            return {"error": {"code": "not_found_or_denied"}}
        if run["status"] in ("completed", "failed", "cancelled", "blocked_unknown"):
            return {"error": {"code": "already_terminal"}}
        if run["status"] == "waiting":
            return {"error": {"code": "interaction_pending"}}
        run["pending_steer"] = {"message": message}
        run["epoch_no"] += 1
        run["driving_generation"] += 1
        run["revision"] += 1
        return {"queued": True, "superseded": False, "run": dict(run)}

    def respond(self, rid, interaction_id, response, generation, key):
        self.respond_calls.append((rid, interaction_id, response, generation, key))
        if self.respond_fail is not None:
            raise self.respond_fail
        run = self.runs.get(rid)
        if run is None:
            return {"error": {"code": "not_found_or_denied"}}
        if run["status"] in ("completed", "failed", "cancelled", "blocked_unknown"):
            return {"error": {"code": "already_terminal"}}
        interaction = run.get("interaction") or {}
        if run["status"] != "waiting" or interaction.get("interaction_id") != interaction_id:
            return {"error": {"code": "interaction_mismatch"}}
        run["status"] = "running"
        run["interaction"] = None
        run["revision"] += 1
        return {"run": dict(run)}

    def recover(self, session, binding):
        self.recovered.append((session.get("session_id"), binding.get("run_id")))
        return self.runs.get(binding.get("run_id"))

    def journal_debt_scopes(self):
        return set()

    def observe(self, rid):
        return Observation(copy.deepcopy(self.runs[rid]))

    def step(self, scope, *, allow_dispatch=True):
        return StepResult(idle=True)

    def close(self):
        pass

    def finish(self, rid, status):
        self.runs[rid]["status"] = status
        self.runs[rid]["revision"] += 1


def _new_store(directory):
    return SessionStore(directory)


def _service(store, **kwargs):
    return SessionService(store, FakeBackend(**kwargs))


def test_import_boundary():
    required = {"driver.py", "locking.py", "models.py", "service.py", "__init__.py"}
    check(required <= {p.name for p in (ROOT / "v24/session").glob("*.py")},
          "W4 modules missing from boundary check")
    # Fresh interpreter catches indirect imports too (not just import syntax).
    probe = subprocess.run([sys.executable, "-c",
        "import sys; import v24.session.driver, v24.session.locking, v24.session.models, v24.session.service; "
        "assert not any(m == 'chainlit' or m.startswith('chainlit.') or "
        "m == 'v24.ui' or m.startswith('v24.ui.') for m in sys.modules)"],
        cwd=ROOT, capture_output=True, text=True, timeout=10)
    check(probe.returncode == 0, probe.stderr)
    for path in sorted(p for p in (ROOT / "v24" / "session").glob("*.py") if not p.name.startswith("test_")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            modules = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            for module in modules:
                check(not module.startswith("chainlit"), (path.name, module))
                check(not module.startswith("v24.ui"), (path.name, module))
    from v24.ui import sessions
    check(sessions.VERSION == 2, "UI compatibility facade is not v2")


def _undefined_globals(source, filename):
    # Parse syntax with AST, then use Python's lexical binding rules rather
    # than pooling assignments from unrelated functions or class scopes.
    ast.parse(source, filename=filename)
    module = symtable.symtable(source, filename, "exec")
    defined = {symbol.get_name() for symbol in module.get_symbols()
               if symbol.is_assigned() or symbol.is_imported() or symbol.is_namespace()}
    allowed = defined | set(vars(builtins))
    missing = []

    def visit(scope):
        if scope.get_type() == "function":
            for symbol in scope.get_symbols():
                if (symbol.is_referenced() and symbol.is_global()
                        and symbol.get_name() not in allowed):
                    missing.append((scope.get_name(), symbol.get_name()))
        for child in scope.get_children():
            visit(child)

    visit(module)
    return sorted(missing)


def test_undefined_names():
    # A local in another function and a class attribute cannot satisfy a
    # global lookup.  Closures, imports, module bindings and builtins can.
    fixture = """
import math
module_value = 1
class Container:
    class_only = 2
    def method(self):
        return class_only

def unrelated():
    local_only = 3
    return local_only

def outer(argument):
    captured = argument
    def inner():
        return captured + module_value + math.floor(1.5) + len([])
    return inner

def broken():
    return local_only + missing_name
"""
    check(_undefined_globals(fixture, "<scope-fixture>") == [
        ("broken", "local_only"), ("broken", "missing_name"),
        ("method", "class_only")], "undefined-name guard ignores lexical scope")
    for path in sorted((ROOT / "v24" / "session").glob("*.py")):
        if not path.name.startswith("test_"):
            missing = _undefined_globals(path.read_text(encoding="utf-8"), str(path))
            check(not missing, (path.name, missing))


def test_poll_error_envelope():
    with tempfile.TemporaryDirectory(prefix="v24-session-poll-error-") as temp:
        store = _new_store(temp)
        backend = FakeBackend()
        service = SessionService(store, backend)
        started = service.start({"message": "missing run", "request_key": "poll-error"})
        sid = started["session_id"]
        # Keep the session/binding; only the backend run becomes unavailable.
        del backend.runs[started["run_id"]]
        before = store.path.read_bytes()
        response = service.poll({"session_id": sid})
        check(response["ok"] is False and response["op"] == "poll", response)
        check(response["error"]["code"] == "not_found_or_denied", response)
        many = service.poll({"session_ids": [sid]})
        check(many["sessions"][0]["error"]["code"] == "not_found_or_denied", many)
        check(store.path.read_bytes() == before, "poll error wrote the store")


def test_wait_error_envelope():
    with tempfile.TemporaryDirectory(prefix="v24-session-wait-error-") as temp:
        store = _new_store(temp)
        backend = FakeBackend()
        service = SessionService(store, backend)
        started = service.start({"message": "missing run", "request_key": "wait-error"})
        sid = started["session_id"]
        del backend.runs[started["run_id"]]
        before = store.path.read_bytes()
        for timeout_ms in (0, 100):
            response = service.wait({"session_id": sid, "cursor": started["cursor"],
                                     "timeout_ms": timeout_ms})
            check(response["ok"] is False and response["op"] == "wait", response)
            check(response["error"]["code"] == "not_found_or_denied", response)
        many = service.wait({"session_ids": [sid], "timeout_ms": 0})
        check(many["errors"] == {sid: {"code": "not_found_or_denied"}}, many)
        check(store.path.read_bytes() == before, "wait error wrote the store")


def test_steer_wait_does_not_mutate_receipt():
    with tempfile.TemporaryDirectory(prefix="v24-session-receipt-") as temp:
        store = _new_store(temp)
        backend = FakeBackend()
        service = SessionService(store, backend)

        def check_detached(response, receipt):
            original = copy.deepcopy(receipt["original_envelope"])
            check(response is not receipt["original_envelope"], "receipt envelope alias")
            response["snapshot"]["cursor"]["event_seq"] = 999
            response["snapshot"]["status"] = "caller mutation"
            response["error"] = {"code": "caller mutation"}
            check(receipt["original_envelope"] == original, "nested receipt alias")
            store.flush()
            reloaded = SessionStore(temp).get_receipt(
                response["session_id"], receipt["op"], receipt["key_hash"])
            check(reloaded["original_envelope"] == original, "flush persisted caller mutation")

        # complete_start, plus active/new-run steer completions.  The wait hook
        # observes the committed receipt before a deterministic terminal wake.
        for terminal_first in (False, True):
            started = service.start({"message": "start", "request_key": f"start-{terminal_first}"})
            sid, rid = started["session_id"], started["run_id"]
            check_detached(started, store.get(sid)["receipts"][-1])
            if terminal_first:
                backend.finish(rid, "completed")
            request = {"session_id": sid, "message": "next",
                       "request_key": f"steer-{terminal_first}",
                       "wait": True, "timeout_ms": 100}
            norm = wire.normalize_steer(request)
            committed = {}
            original_wait = service.wait

            def terminal_wait(wait_request):
                receipt = store.get_receipt(sid, "steer", norm["key_hash"])
                committed["envelope"] = copy.deepcopy(receipt["original_envelope"])
                backend.finish(wait_request["cursor"]["run_id"], "completed")
                return original_wait(wait_request)

            service.wait = terminal_wait
            try:
                response = service.steer(request)
            finally:
                service.wait = original_wait
            receipt = store.get_receipt(sid, "steer", norm["key_hash"])
            check(response["wake"]["reason"] == "terminal", response)
            check(response["snapshot"]["status"] == "completed", response)
            check(receipt["original_envelope"] == committed["envelope"], "wait mutated receipt")
            check("wake" not in receipt["original_envelope"], receipt)
            check(receipt["original_envelope"]["snapshot"]["status"] == "running", receipt)
            check_detached(response, receipt)
            # Replay without wait must preserve the original committed snapshot,
            # both in memory and after a flush/reload, without another RPC.
            replay_request = {**request, "wait": False}
            calls = (len(backend.start_calls), len(backend.steer_calls))
            for replay_service in (service, SessionService(SessionStore(temp), backend)):
                replay = replay_service.steer(replay_request)
                expected = {**committed["envelope"], "disposition": "replay"}
                check(replay == expected, replay)
            check((len(backend.start_calls), len(backend.steer_calls)) == calls, "replay called backend")

        # The other write paths also detach caller-owned nested values:
        # complete_command, freeze_command, and freeze_deferred.
        started = service.start({"message": "cancel", "request_key": "cancel-receipt"})
        sid = started["session_id"]
        cancelled = service.cancel({"session_id": sid, "request_key": "cancel-ok"})
        check_detached(cancelled, store.get(sid)["receipts"][-1])
        started = service.start({"message": "defer", "request_key": "command-defer"})
        sid = started["session_id"]
        backend.cancel_fail = RuntimeError("provider_unavailable")
        deferred = service.cancel({"session_id": sid, "request_key": "cancel-defer"})
        check_detached(deferred, store.get(sid)["receipts"][-1])
        backend.fail = RuntimeError("setup_incomplete")
        deferred = service.start({"message": "defer", "request_key": "start-defer"})
        check_detached(deferred, store.get(deferred["session_id"])["receipts"][-1])


def test_start_poll():
    with tempfile.TemporaryDirectory(prefix="v24-session-m1-") as temp:
        store = _new_store(temp)
        backend = FakeBackend(events=3)
        store.read_run = backend.poll
        service = SessionService(store, backend)
        response = service.start({"message": "read the parser", "request_key": "k-1"})
        check(response["ok"] and response["disposition"] == "committed", response)
        sid = response["session_id"]
        snapshot = response["snapshot"]
        check(snapshot["state"] == "active", snapshot)
        check(snapshot["status"] == "running", snapshot)
        check(snapshot["run_no"] == 1 and snapshot["user_turn_no"] == 1, snapshot)
        check(snapshot["cursor"]["session_revision"] >= 2, snapshot)
        check(snapshot["cursor"]["event_seq"] == 0, snapshot)
        check(len(store.sessions) == 1, store.sessions)
        row = store.get(sid)
        check(row["counter_origin"] == "native_v2", row)
        check(row["receipts"][-1]["phase"] == "completed", row["receipts"])
        check(row["pending_intent"] is None, row)
        check((Path(temp) / "sessions.json.prev").exists(), "atomic replace did not keep .prev")
        check(json.loads((Path(temp) / "sessions.json").read_text())["format_version"] == 2, "not v2")

        replay = service.start({"message": "read the parser", "request_key": "k-1"})
        check(replay["disposition"] == "replay" and replay["ok"], replay)
        check(replay["session_id"] == sid, replay)
        check(len(backend.start_calls) == 1, backend.start_calls)
        check(store.get(sid)["run_no"] == 1 and store.get(sid)["user_turn_no"] == 1, store.get(sid))

        conflict = service.start({"message": "different", "request_key": "k-1"})
        check(conflict["ok"] is False and conflict["error"]["code"] == "request_conflict", conflict)
        check(len(store.sessions) == 1, store.sessions)

        invalid = service.start({"message": "x", "request_key": "k-2", "session_id": sid})
        check(invalid["error"]["code"] == "invalid_args", invalid)
        check(len(store.sessions) == 1, store.sessions)

        poll = service.poll({"session_id": sid, "include_events": True})
        check(poll["ok"] and poll["changed"] is True, poll)
        check(len(poll["events"]) == 3, poll)
        check(poll["cursor"]["event_seq"] == 3, poll)
        poll_again = service.poll({"session_id": sid, "cursor": poll["cursor"], "include_events": True})
        check(poll_again["changed"] is False, poll_again)
        check(poll_again["cursor"]["event_seq"] == 3, poll_again)
        no_events = service.poll({"session_id": sid, "include_events": False})
        check(no_events["events"] == [], no_events)
        check(no_events["cursor"]["event_seq"] == 0, no_events)
        unknown = service.poll({"session_id": str(uuid.uuid4())})
        check(unknown["ok"] is False and unknown["error"]["code"] == "not_found_or_denied", unknown)

        # Restart: committed start is replayed from the durable envelope and
        # the backend is not called a second time.
        store2 = _new_store(temp)
        backend2 = FakeBackend()
        service2 = SessionService(store2, backend2)
        replay2 = service2.start({"message": "read the parser", "request_key": "k-1"})
        check(replay2["disposition"] == "replay" and replay2["session_id"] == sid, replay2)
        check(backend2.start_calls == [], backend2.start_calls)


def test_wait_cancel():
    with tempfile.TemporaryDirectory(prefix="v24-session-m2-") as temp:
        store = _new_store(temp)
        backend = FakeBackend(events=3)
        service = SessionService(store, backend)
        started = service.start({"message": "wait", "request_key": "wait"})
        sid, rid, cursor = started["session_id"], started["run_id"], started["cursor"]

        # timeout, then revision-only (changed but no wake), then none at timeout 0.
        timed = service.wait({"session_id": sid, "cursor": cursor, "timeout_ms": 20,
                              "include_events": False})
        check(timed["wake"] == {"ready": False, "reason": "timeout"}, timed)
        check(timed["changed"] is False, timed)
        backend.runs[rid]["revision"] += 1
        revision_only = service.wait({"session_id": sid, "cursor": cursor, "timeout_ms": 20,
                                      "include_events": False})
        check(revision_only["wake"]["reason"] == "timeout", revision_only)
        check(revision_only["changed"] is True, revision_only)
        no_wait = service.wait({"session_id": sid, "cursor": cursor, "timeout_ms": 0,
                                "include_events": False})
        check(no_wait["wake"] == {"ready": False, "reason": "none"}, no_wait)

        # event wake uses the returned prefix and advances only to its max seq.
        backend.events = 5
        event = service.wait({"session_id": sid, "cursor": cursor, "timeout_ms": 100,
                              "include_events": True})
        check(event["wake"]["reason"] == "event", event)
        check(event["cursor"]["event_seq"] == 5, event)
        check([item["seq"] for item in event["events"]] == [1, 2, 3, 4, 5], event)
        no_event = service.wait({"session_id": sid, "cursor": event["cursor"], "timeout_ms": 20,
                                 "include_events": True})
        check(no_event["wake"]["reason"] == "timeout", no_event)

        # No cursor takes the current high-water mark, so existing events do not wake.
        high = service.wait({"session_id": sid, "timeout_ms": 0, "include_events": True})
        check(high["wake"]["reason"] == "none", high)
        check(high["cursor"]["event_seq"] == 5, high)
        check(high["events"] == [], high)

        # terminal.
        backend.finish(rid, "completed")
        terminal = service.wait({"session_id": sid, "cursor": cursor, "timeout_ms": 0})
        check(terminal["wake"]["reason"] == "terminal", terminal)
        check(terminal["snapshot"]["status"] == "completed", terminal)

        # interaction (separate session) is top-level and does not need event pagination.
        interaction_start = service.start({"message": "ask", "request_key": "ask"})
        irid = interaction_start["run_id"]
        backend.runs[irid]["status"] = "waiting"
        backend.runs[irid]["interaction"] = {"interaction_id": str(uuid.uuid4())}
        backend.runs[irid]["revision"] += 1
        interaction = service.wait({"session_id": interaction_start["session_id"],
                                    "cursor": interaction_start["cursor"], "timeout_ms": 0})
        check(interaction["wake"]["reason"] == "interaction", interaction)
        check(interaction["interaction_id"] == backend.runs[irid]["interaction"]["interaction_id"],
              interaction)

        # epoch resets event_seq to 0 and is not reported as not-found.
        epoch_start = service.start({"message": "epoch", "request_key": "epoch"})
        erid = epoch_start["run_id"]
        backend.runs[erid]["epoch_no"] = 2
        backend.runs[erid]["driving_generation"] = 2
        backend.runs[erid]["revision"] += 1
        epoch = service.wait({"session_id": epoch_start["session_id"],
                              "cursor": epoch_start["cursor"], "timeout_ms": 0,
                              "include_events": True})
        check(epoch["wake"]["reason"] == "epoch", epoch)
        check(epoch["cursor"]["event_seq"] == 0, epoch)

        # registration-generation mismatch is the same epoch wake, not not-found.
        reg_start = service.start({"message": "registration", "request_key": "registration"})
        reg_rid = reg_start["run_id"]
        backend.runs[reg_rid]["registration_generation"] = 2
        backend.runs[reg_rid]["revision"] += 1
        stale_registration = service.wait({"session_id": reg_start["session_id"],
                                           "cursor": reg_start["cursor"],
                                           "timeout_ms": 0, "include_events": True})
        check(stale_registration["wake"]["reason"] == "epoch", stale_registration)
        check(stale_registration["cursor"]["event_seq"] == 0, stale_registration)

        # run_started outranks terminal on the new run.
        run_started = service.start({"message": "switch", "request_key": "switch"})
        old_cursor = run_started["cursor"]
        second = backend.start(session_id=run_started["session_id"], message="next",
                               toolset=None, budget={}, run_key="second-run",
                               workspace_root=None, model=None)
        store.bind(run_started["session_id"], second.scope_id, second.run_id,
                   realm="test", workspace_root="", toolset="", catalog_digest="",
                   mode="fake", limits_digest="")
        backend.finish(second.run_id, "completed")
        switched = service.wait({"session_id": run_started["session_id"],
                                  "cursor": old_cursor, "timeout_ms": 0})
        check(switched["wake"]["reason"] == "run_started", switched)
        check(switched["snapshot"]["current_run"]["run_id"] == second.run_id, switched)

        # Multi-session: terminal winner, pending ids, full cursor map, all_terminal.
        terminal_session = service.start({"message": "t", "request_key": "multi-t"})
        running_session = service.start({"message": "r", "request_key": "multi-r"})
        backend.finish(terminal_session["run_id"], "completed")
        terminal_sid = terminal_session["session_id"]
        running_sid = running_session["session_id"]
        multi = service.wait({"session_ids": [terminal_sid, running_sid],
                              "timeout_ms": 0, "include_events": False})
        check(multi["ok"] and multi["wake"]["reason"] == "terminal", multi)
        check(multi["winner_session_id"] in (terminal_sid, running_sid), multi)
        check(len(multi["cursors"]) == 2, multi)
        check(multi["all_terminal"] is False, multi)
        check(set(multi["pending_session_ids"]) == {terminal_sid, running_sid}
              - {multi["winner_session_id"]}, multi)
        backend.finish(running_session["run_id"], "completed")
        all_done = service.wait({"session_ids": [terminal_sid, running_sid],
                                 "timeout_ms": 0, "include_events": False})
        check(all_done["all_terminal"] is True, all_done)
        check(all_done["wake"]["reason"] == "terminal", all_done)

        # Cancel: committed, replay does not call backend twice, terminal is rejected.
        cancel_session = service.start({"message": "cancel", "request_key": "cancel"})
        crid = cancel_session["run_id"]
        cancelled = service.cancel({"session_id": cancel_session["session_id"],
                                    "expected_run_id": crid, "expected_generation": 1,
                                    "request_key": "cancel-1"})
        check(cancelled["ok"] and cancelled["already_terminal"] is False, cancelled)
        check(cancelled["snapshot"]["status"] == "cancelled", cancelled)
        check(backend.cancel_calls[-1][2] == 1, backend.cancel_calls)
        calls = len(backend.cancel_calls)
        replay = service.cancel({"session_id": cancel_session["session_id"],
                                 "expected_run_id": crid, "expected_generation": 1,
                                 "request_key": "cancel-1"})
        check(replay["disposition"] == "replay" and replay["ok"], replay)
        check(len(backend.cancel_calls) == calls, backend.cancel_calls)
        terminal_cancel = service.cancel({"session_id": cancel_session["session_id"],
                                          "request_key": "cancel-2"})
        check(terminal_cancel["ok"] is False and terminal_cancel["already_terminal"], terminal_cancel)
        conflict = service.cancel({"session_id": cancel_session["session_id"],
                                   "expected_run_id": "different", "request_key": "cancel-1"})
        check(conflict["error"]["code"] == "request_conflict", conflict)

        # Expected-generation CAS happens before the backend call.
        cas_session = service.start({"message": "cas", "request_key": "cas"})
        before = len(backend.cancel_calls)
        stale = service.cancel({"session_id": cas_session["session_id"],
                                "expected_generation": 99, "request_key": "cas-1"})
        check(stale["error"]["code"] == "stale_generation", stale)
        check(len(backend.cancel_calls) == before, backend.cancel_calls)

        # A failing cancel freezes; the same key is replayed without a second call.
        frozen_session = service.start({"message": "frozen", "request_key": "frozen"})
        backend.cancel_fail = RuntimeError("provider_unavailable")
        frozen = service.cancel({"session_id": frozen_session["session_id"],
                                 "request_key": "frozen-1"})
        check(frozen["disposition"] == "deferred" and frozen["ok"] is False, frozen)
        calls = len(backend.cancel_calls)
        frozen_replay = service.cancel({"session_id": frozen_session["session_id"],
                                        "request_key": "frozen-1"})
        check(frozen_replay["disposition"] == "deferred", frozen_replay)
        check(len(backend.cancel_calls) == calls, backend.cancel_calls)
        backend.cancel_fail = None

        # Unknown and idle sessions are rejected without touching a run.
        unknown = service.wait({"session_id": str(uuid.uuid4()), "timeout_ms": 0})
        check(unknown["error"]["code"] == "not_found_or_denied", unknown)
        unknown_many = service.wait({"session_ids": [running_sid, str(uuid.uuid4())],
                                     "timeout_ms": 0})
        check(unknown_many["ok"] is False and len(unknown_many["errors"]) == 1, unknown_many)

        # Wait is a pure read: the store bytes do not change.
        before = (Path(temp) / "sessions.json").read_bytes()
        service.wait({"session_id": running_session["session_id"], "timeout_ms": 10})
        check((Path(temp) / "sessions.json").read_bytes() == before, "wait wrote the store")

    with tempfile.TemporaryDirectory(prefix="v24-session-m2-starting-") as temp:
        store = _new_store(temp)
        service = SessionService(store, FakeBackend(fail=RuntimeError("setup_incomplete")))
        deferred = service.start({"message": "start", "request_key": "starting"})
        sid = deferred["session_id"]
        closed = service.cancel({"session_id": sid, "request_key": "start-cancel"})
        check(closed["ok"] and closed["snapshot"]["state"] == "closed", closed)
        check(store.get(sid)["state"] == "closed", store.get(sid))
        again = service.cancel({"session_id": sid, "request_key": "start-cancel-2"})
        check(again["error"]["code"] == "session_closed", again)


def test_event_prefix_and_multi_session():
    with tempfile.TemporaryDirectory(prefix="v24-session-m1-events-") as temp:
        store = _new_store(temp)
        backend = FakeBackend(events=70)
        service = SessionService(store, backend)
        first = service.start({"message": "a", "request_key": "a"})
        second = service.start({"message": "b", "request_key": "b"})
        page = service.poll({"session_id": first["session_id"], "include_events": True})
        check(len(page["events"]) == 64, len(page["events"]))
        check(page["cursor"]["event_seq"] == 64, page["cursor"])
        check([e["seq"] for e in page["events"]] == list(range(1, 65)), "poll did not return earliest prefix")

        many = service.poll({"session_ids": [first["session_id"], second["session_id"], str(uuid.uuid4())],
                              "include_events": False})
        check(many["ok"] and len(many["sessions"]) == 3, many)
        check(many["sessions"][0]["ok"] and many["sessions"][1]["ok"], many)
        check(many["sessions"][2]["ok"] is False, many)
        check(many["sessions"][2]["error"]["code"] == "not_found_or_denied", many)

        # A cursor from another session is ignored for change detection.
        wrong = service.poll({"session_id": first["session_id"], "cursor": second["cursor"]})
        check(wrong["changed"] is True, wrong)
        check(wrong["cursor"]["event_seq"] == 0, wrong)


def test_steer_respond():
    with tempfile.TemporaryDirectory(prefix="v24-session-m3-") as temp:
        store = _new_store(temp)
        backend = FakeBackend(events=3)
        store.read_run = backend.poll
        service = SessionService(store, backend)

        # Active steer stays on the same run and increments user_turn_no once.
        active = service.start({"message": "start", "request_key": "active"})
        sid, rid = active["session_id"], active["run_id"]
        steered = service.steer({"session_id": sid, "message": "more",
                                  "expected_run_id": rid, "expected_generation": 1,
                                  "request_key": "steer-1"})
        check(steered["ok"] and steered["started"] is False and steered["queued"], steered)
        check(steered["run_id"] == rid, steered)
        check(steered["snapshot"]["user_turn_no"] == 2, steered)
        check(steered["snapshot"]["current_run"]["epoch_no"] == 2, steered)
        check(steered["snapshot"]["pending_steer"]["message"] == "more", steered)
        waited = service.steer({"session_id": sid, "message": "wait-zero",
                                "request_key": "steer-wait-zero", "wait": True,
                                "timeout_ms": 0})
        check(waited["ok"] and waited["wake"]["reason"] == "none", waited)
        check(store.get(sid)["run_no"] == 1, store.get(sid))
        calls = len(backend.steer_calls)
        replay = service.steer({"session_id": sid, "message": "more",
                                "expected_run_id": rid, "expected_generation": 1,
                                "request_key": "steer-1"})
        check(replay["disposition"] == "replay" and replay["snapshot"]["user_turn_no"] == 2, replay)
        check(len(backend.steer_calls) == calls, backend.steer_calls)
        conflict = service.steer({"session_id": sid, "message": "different",
                                  "request_key": "steer-1"})
        check(conflict["error"]["code"] == "request_conflict", conflict)

        # Terminal steer starts a new run in the same session, seeded by the host.
        backend.runs[rid]["result"] = {"final_text": "done"}
        backend.finish(rid, "completed")
        terminal = service.steer({"session_id": sid, "message": "next",
                                   "expected_run_id": rid, "request_key": "steer-2"})
        check(isinstance(backend.last_seed, list) and backend.last_seed[-1]["content"] == "next",
              backend.last_seed)
        check("assistant: done" in backend.last_seed[0]["content"], backend.last_seed)
        check(terminal["ok"] and terminal["started"] and not terminal["queued"], terminal)
        check(terminal["run_id"] != rid, terminal)
        check(terminal["snapshot"]["run_no"] == 2, terminal)
        check(terminal["snapshot"]["user_turn_no"] == 4, terminal)
        check(store.get(sid)["run_no"] == 2, store.get(sid))
        calls = len(backend.start_calls)
        terminal_replay = service.steer({"session_id": sid, "message": "next",
                                         "expected_run_id": rid, "request_key": "steer-2"})
        check(terminal_replay["disposition"] == "replay"
              and terminal_replay["run_id"] == terminal["run_id"], terminal_replay)
        check(len(backend.start_calls) == calls, backend.start_calls)
        restarted_store = SessionStore(temp, read_run=backend.poll)
        restarted = SessionService(restarted_store, backend)
        restart_replay = restarted.steer({"session_id": sid, "message": "next",
                                          "expected_run_id": rid, "request_key": "steer-2"})
        check(restart_replay["disposition"] == "replay"
              and restart_replay["run_id"] == terminal["run_id"], restart_replay)
        check(restarted_store.get(sid)["run_no"] == 2, restarted_store.get(sid))

        # Waiting rejects with interaction_pending and zero run/counter writes.
        waiting = service.start({"message": "wait", "request_key": "waiting"})
        wrid = waiting["run_id"]
        backend.runs[wrid]["status"] = "waiting"
        backend.runs[wrid]["interaction"] = {"interaction_id": str(uuid.uuid4())}
        backend.runs[wrid]["revision"] += 1
        before = (store.get(waiting["session_id"])["run_no"],
                  store.get(waiting["session_id"])["user_turn_no"])
        rejected = service.steer({"session_id": waiting["session_id"],
                                  "message": "too early", "request_key": "steer-wait"})
        check(rejected["error"]["code"] == "interaction_pending", rejected)
        check((store.get(waiting["session_id"])["run_no"],
               store.get(waiting["session_id"])["user_turn_no"]) == before,
              "waiting steer changed counters")
        check(backend.steer_calls[-1][0] != wrid, backend.steer_calls)
        rejected_replay = service.steer({"session_id": waiting["session_id"],
                                         "message": "too early", "request_key": "steer-wait"})
        check(rejected_replay["disposition"] == "replay"
              and rejected_replay["error"]["code"] == "interaction_pending", rejected_replay)

        # blocked_unknown is a hard rejection with zero run writes.
        blocked = service.start({"message": "blocked", "request_key": "blocked"})
        brid = blocked["run_id"]
        backend.runs[brid]["status"] = "blocked_unknown"
        backend.runs[brid]["revision"] += 1
        blocked_steer = service.steer({"session_id": blocked["session_id"],
                                       "message": "go", "request_key": "steer-blocked"})
        check(blocked_steer["error"]["code"] == "blocked_unknown", blocked_steer)
        check(store.get(blocked["session_id"])["run_no"] == 1, store.get(blocked["session_id"]))

        # Respond consumes only the exact interaction, does not add a user turn.
        respond_start = service.start({"message": "ask", "request_key": "respond"})
        rsid, rrid = respond_start["session_id"], respond_start["run_id"]
        interaction_id = str(uuid.uuid4())
        backend.runs[rrid]["status"] = "waiting"
        backend.runs[rrid]["interaction"] = {"interaction_id": interaction_id}
        backend.runs[rrid]["revision"] += 1
        wrong = service.respond({"session_id": rsid, "interaction_id": str(uuid.uuid4()),
                                 "response": "accept", "request_key": "respond-wrong"})
        check(wrong["error"]["code"] == "interaction_mismatch", wrong)
        stale = service.respond({"session_id": rsid, "interaction_id": interaction_id,
                                 "response": "accept", "expected_generation": 99,
                                 "request_key": "respond-stale"})
        check(stale["error"]["code"] == "stale_generation", stale)
        before_turns = store.get(rsid)["user_turn_no"]
        answered = service.respond({"session_id": rsid, "interaction_id": interaction_id,
                                    "response": "accept", "request_key": "respond-1"})
        check(answered["ok"] and answered["consumed_interaction_id"] == interaction_id, answered)
        check(answered["snapshot"]["status"] == "running", answered)
        check(store.get(rsid)["user_turn_no"] == before_turns, "respond changed user_turn_no")
        calls = len(backend.respond_calls)
        respond_replay = service.respond({"session_id": rsid, "interaction_id": interaction_id,
                                          "response": "accept", "request_key": "respond-1"})
        check(respond_replay["disposition"] == "replay", respond_replay)
        check(len(backend.respond_calls) == calls, backend.respond_calls)
        restarted = SessionService(SessionStore(temp, read_run=backend.poll), backend)
        restart_respond = restarted.respond({"session_id": rsid,
                                             "interaction_id": interaction_id,
                                             "response": "accept",
                                             "request_key": "respond-1"})
        check(restart_respond["disposition"] == "replay"
              and restart_respond["ok"], restart_respond)
        not_waiting = service.respond({"session_id": rsid, "interaction_id": interaction_id,
                                       "response": "accept", "request_key": "respond-2"})
        check(not_waiting["error"]["code"] == "not_waiting", not_waiting)

        # Structured answer normalization and terminal rejection.
        structured = service.start({"message": "struct", "request_key": "struct"})
        srid = structured["run_id"]
        backend.runs[srid]["status"] = "waiting"
        backend.runs[srid]["interaction"] = {"interaction_id": "i-1"}
        backend.runs[srid]["revision"] += 1
        answered2 = service.respond({"session_id": structured["session_id"],
                                     "interaction_id": "i-1",
                                     "answers": {"q": "yes"}, "request_key": "respond-3"})
        check(answered2["ok"], answered2)
        check(backend.respond_calls[-1][2] == {"answers": {"q": "yes"}},
              backend.respond_calls[-1])
        backend.finish(structured["run_id"], "completed")
        terminal_respond = service.respond({"session_id": structured["session_id"],
                                            "interaction_id": "i-1", "response": "accept",
                                            "request_key": "respond-4"})
        check(terminal_respond["error"]["code"] == "already_terminal", terminal_respond)

        # Real-mode respond is fixed waiting_unsupported and leaves the run waiting.
        unsupported = service.start({"message": "unsupported", "request_key": "unsupported"})
        urid = unsupported["run_id"]
        backend.runs[urid]["status"] = "waiting"
        backend.runs[urid]["interaction"] = {"interaction_id": "u-1"}
        backend.runs[urid]["revision"] += 1
        backend.respond_fail = RuntimeError("waiting_unsupported")
        blocked_respond = service.respond({"session_id": unsupported["session_id"],
                                           "interaction_id": "u-1", "response": "accept",
                                           "request_key": "respond-unsupported"})
        check(blocked_respond["error"]["code"] == "waiting_unsupported", blocked_respond)
        check(backend.runs[urid]["status"] == "waiting", backend.runs[urid])
        replay_unsupported = service.respond({"session_id": unsupported["session_id"],
                                              "interaction_id": "u-1", "response": "accept",
                                              "request_key": "respond-unsupported"})
        check(replay_unsupported["disposition"] == "replay", replay_unsupported)
        backend.respond_fail = None

        # Receipt window is bounded per session.
        cap = service.start({"message": "cap", "request_key": "cap"})
        for index in range(260):
            result = service.steer({"session_id": cap["session_id"],
                                    "message": f"m{index}",
                                    "request_key": f"cap-{index}"})
            check(result["ok"], (index, result))
        receipts = [item for item in store.get(cap["session_id"])["receipts"]
                    if item.get("phase") in ("completed", "rejected")]
        check(len(receipts) == 256, len(receipts))


def test_recovery():
    with tempfile.TemporaryDirectory(prefix="v24-session-recover-") as temp:
        store = _new_store(temp)
        backend = FakeBackend(events=1)
        service = SessionService(store, backend)
        active = service.start({"message": "live", "request_key": "live"})
        counts = service.recover()
        check(counts["recovered"] == 1, counts)
        check(backend.recovered[-1][0] == active["session_id"], backend.recovered)
        backend.finish(active["run_id"], "completed")
        counts = service.recover()
        check(counts["terminal"] == 1 and counts["recovered"] == 0, counts)
        check(backend.runs[active["run_id"]]["status"] == "completed", backend.runs)

        # An intent without a committed run is frozen, never restarted.
        sid = str(uuid.uuid4())
        store.begin_start(session_id=sid, principal_id="local", key_hash="b" * 64,
                          command_id=str(uuid.uuid4()), run_key="orphan",
                          normalized_request={"session_id": sid},
                          digest="c" * 64)
        counts = service.recover()
        check(counts["deferred"] == 1, counts)
        row = store.get(sid)
        check(row["pending_intent"]["phase"] == "deferred", row)
        polled = service.poll({"session_id": sid})
        check(polled["snapshot"]["status"] == "starting", polled)


def test_budget_and_deferred():
    with tempfile.TemporaryDirectory(prefix="v24-session-m1-budget-") as temp:
        store = _new_store(temp)
        backend = FakeBackend()
        service = SessionService(store, backend)
        response = service.start({"message": "x", "request_key": "budget",
                                  "budget": {"steps": 1, "tool_calls": 0, "wall_ms": 1}})
        check(response["ok"], response)
        check(backend.budgets[-1] == {"steps": 1, "tool_calls": 0, "wall_ms": 1}, backend.budgets)
        null_token = service.start({"message": "x", "request_key": "null-token",
                                    "budget": {"steps": 1, "tool_calls": 0, "tokens": None, "wall_ms": 1}})
        check(null_token["error"]["code"] == "invalid_args", null_token)
        extra = service.start({"message": "x", "request_key": "extra",
                               "budget": {"steps": 1, "tool_calls": 0, "tokens": 1, "wall_ms": 1, "x": 1}})
        check(extra["error"]["code"] == "invalid_args", extra)

    with tempfile.TemporaryDirectory(prefix="v24-session-m1-deferred-") as temp:
        store = _new_store(temp)
        failing = FakeBackend(fail=RuntimeError("setup_incomplete"))
        service = SessionService(store, failing)
        first = service.start({"message": "x", "request_key": "deferred"})
        check(first["ok"] is False and first["disposition"] == "deferred", first)
        check(first["error"]["code"] == "setup_incomplete", first)
        check(len(store.sessions) == 1, store.sessions)
        sid = first["session_id"]
        row = store.get(sid)
        check(row["pending_intent"]["phase"] == "deferred", row)
        check(row["receipts"][-1]["frozen_deferred"] is True, row["receipts"])
        retry = service.start({"message": "x", "request_key": "deferred"})
        check(retry["disposition"] == "deferred" and retry["session_id"] == sid, retry)
        check(retry == first, "deferred response was not frozen byte-for-byte")
        check(len(store.sessions) == 1 and len(failing.start_calls) == 1, failing.start_calls)
        deferred_poll = service.poll({"session_id": sid})
        check(deferred_poll["snapshot"]["status"] == "starting", deferred_poll)


def test_rollback():
    from unittest.mock import patch
    from v24.session import locking, rollback

    with tempfile.TemporaryDirectory(prefix="v24-session-rollback-") as temp, \
         tempfile.TemporaryDirectory(prefix="v24-session-evidence-") as evidence_temp:
        root, evidence = Path(temp), Path(evidence_temp)
        sid, scope_id, rid = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        v1 = {"format_version": 1, "active_conversation_id": sid,
              "conversations": [{
                  "conversation_id": sid, "name": "legacy", "state": "active",
                  "resume_token_hash": "a" * 64,
                  "created_at": "2026-01-01T00:00:00+00:00",
                  "updated_at": "2026-01-01T00:00:00+00:00",
                  "bindings": [{"scope_id": scope_id, "run_id": rid,
                                "realm": "legacy", "workspace_root": "",
                                "toolset": "read"}],
                  "active_binding": {"scope_id": scope_id, "run_id": rid},
              }]}
        (root / "sessions.json").write_text(json.dumps(v1))
        (root / "turns.jsonl").write_text(json.dumps({
            "conversation_id": sid, "run_id": rid, "seq": 1,
            "user_text": "legacy turn"}) + "\n")
        store = SessionStore(root)
        check(store.get(sid) is not None, store.warnings)
        check((root / "sessions.json.v1.bak").exists(), "missing v1 backup")
        row, _ = store.new_conversation(scope_id=str(uuid.uuid4()), realm="new")
        new_sid = row["session_id"]
        store.append_turn(conversation_id=new_sid, run_id=str(uuid.uuid4()), seq=1,
                          user_text="v2 only")
        v2_hash = hashlib.sha256((root / "sessions.json").read_bytes()).hexdigest()
        # Named files only, including an external transcript with the same
        # basename. Unconfigured siblings must never enter the archive.
        (root / "journal.jsonl").write_bytes(b"journal\n" * 160000)
        (root / "transcript.jsonl").write_bytes(b"transcript\n" * 160000)
        (evidence / "transcript.jsonl").write_bytes(b"external transcript\n")
        (evidence / "unconfigured.jsonl").write_bytes(b"not configured\n")
        transcript_paths = ["transcript.jsonl", evidence / "transcript.jsonl"]
        expected_sources = {name: root / name for name in (
            "sessions.json", "turns.jsonl", "sessions.json.prev", "turns.jsonl.prev",
            "journal.jsonl")}
        expected_sources.update({"transcripts/0000-transcript.jsonl": root / "transcript.jsonl",
                                 "transcripts/0001-transcript.jsonl": transcript_paths[1]})
        expected = {name: {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                           "bytes": path.stat().st_size}
                    for name, path in expected_sources.items()}
        unchanged = {path: path.read_bytes() for path in expected_sources.values()}
        try:
            restore_v1(root)
        except RollbackError as exc:
            check(str(exc) == "confirmation_required", exc)
        else:
            raise AssertionError("rollback ran without confirmation")
        # Copy failures, corrupted archive members, and restore write errors
        # must never publish rolled_back or alter live files on these paths.
        archive_v2 = rollback.archive_v2
        for member in expected:
            def corrupt(*args, **kwargs):
                archive = archive_v2(*args, **kwargs)
                with (archive / member).open("ab") as stream:
                    stream.write(b"corrupt")
                return archive
            with patch.object(rollback, "archive_v2", corrupt):
                try:
                    restore_v1(root, confirm=True, transcript_paths=transcript_paths)
                except RollbackError as exc:
                    check(str(exc) == "archive_hash_mismatch", exc)
                else:
                    raise AssertionError("corrupt archive restored")
        for configured in (root / "missing.jsonl", evidence):
            try:
                restore_v1(root, confirm=True, transcript_paths=[configured])
            except OSError:
                pass
            else:
                raise AssertionError("unreadable transcript ignored")
        with patch.object(rollback, "atomic_bytes", side_effect=OSError("write failed")):
            try:
                restore_v1(root, confirm=True)
            except RollbackError as exc:
                check(str(exc) == "rollback_write_failed", exc)
            else:
                raise AssertionError("failed restore reported success")
        check(all(path.read_bytes() == raw for path, raw in unchanged.items()),
              "failed rollback changed live files")
        fd = locking.acquire_lock(root)
        locking.release_lock(fd)
        validations = []
        validate_v1 = rollback._validate_v1
        def validate_locked(raw, turns):
            try:
                fd = locking.acquire_lock(root)
            except locking.AlreadyRunning:
                pass
            else:
                locking.release_lock(fd)
                raise AssertionError("v1 validation outside lock")
            validations.append(True)
            return validate_v1(raw, turns)
        read_bytes = Path.read_bytes
        def no_bulk_evidence_read(path):
            check(path not in [expected_sources[name] for name in expected_sources
                               if name.startswith(("journal", "transcripts/"))],
                  "bulk evidence read")
            return read_bytes(path)
        with patch.object(rollback, "_validate_v1", validate_locked), \
             patch.object(Path, "read_bytes", no_bulk_evidence_read):
            result = restore_v1(root, confirm=True, transcript_paths=transcript_paths)
        check(len(validations) == 2, "restored pair was not validated under lock")
        check(result["status"] == "rolled_back", result)
        restored = json.loads((root / "sessions.json").read_text())
        check(restored["format_version"] == 1, restored)
        check([item["conversation_id"] for item in restored["conversations"]] == [sid],
              restored)
        turns = [json.loads(line) for line in (root / "turns.jsonl").read_text().splitlines()]
        check(len(turns) == 1 and turns[0]["user_text"] == "legacy turn", turns)
        archive = Path(result["archive"])
        manifest = json.loads((archive / "manifest.json").read_text())
        check(manifest["files"]["sessions.json"]["sha256"] == v2_hash, manifest)
        check(manifest["files"] == expected, manifest)
        check({str(path.relative_to(archive)) for path in archive.rglob("*") if path.is_file()}
              == set(expected) | {"manifest.json"}, "unexpected archive member")
        check(all((archive / name).read_bytes() == unchanged[source]
                  for name, source in expected_sources.items()), "archive bytes changed")
        check(all(path.stat().st_mode & 0o777 == (0o700 if path.is_dir() else 0o600)
                  for path in [archive, *archive.rglob("*")]), "archive permissions")
        preserved = {path: path.read_bytes() for path in archive.rglob("*") if path.is_file()}
        check((root / "sessions.json.prev").exists(), "v2 prev was not preserved")
        v1_hash = hashlib.sha256((root / "sessions.json").read_bytes()).hexdigest()
        second = restore_v1(root, confirm=True)
        check(second["archive"] != result["archive"], second)
        check(json.loads((Path(second["archive"]) / "manifest.json").read_text())
              ["files"]["sessions.json"]["sha256"] == v1_hash, "archive overwritten")
        check(all(path.read_bytes() == raw for path, raw in preserved.items()),
              "second rollback changed the first archive")
        # An explicitly configured journal outside data_dir is copied as the
        # journal member, rather than falling back to the default journal.
        configured = restore_v1(root, confirm=True,
                                journal_path=evidence / "transcript.jsonl")
        configured_archive = Path(configured["archive"])
        check((configured_archive / "journal.jsonl").read_bytes()
              == transcript_paths[1].read_bytes(), "configured journal ignored")


def test_migration_and_fail_closed():
    with tempfile.TemporaryDirectory(prefix="v24-session-m1-migrate-") as temp:
        directory = Path(temp)
        sid = str(uuid.uuid4())
        scope = str(uuid.uuid4())
        runs = [str(uuid.uuid4()), str(uuid.uuid4())]
        v1 = {
            "format_version": 1,
            "active_conversation_id": sid,
            "conversations": [{
                "conversation_id": sid,
                "resume_token_hash": "a" * 64,
                "created_at": "2026-11-05T00:00:00+00:00",
                "updated_at": "2026-11-05T00:00:00+00:00",
                "bindings": [{"scope_id": scope, "run_id": rid} for rid in runs],
                "active_binding": {"scope_id": scope, "run_id": runs[-1]},
            }],
        }
        (directory / "sessions.json").write_text(json.dumps(v1), encoding="utf-8")
        (directory / "turns.jsonl").write_text(
            "".join(json.dumps({"conversation_id": sid, "run_id": rid, "seq": seq,
                                "user_text": f"u{seq}", "created_at": "t"}) + "\n"
                    for seq, rid in enumerate(runs, 1)), encoding="utf-8")
        store = _new_store(directory)
        row = store.get(sid)
        check(row is not None and row["run_no"] == 2 and row["user_turn_no"] == 2, row)
        check(row["counter_origin"] == "legacy_approx", row)
        check((directory / "sessions.json.v1.bak").exists(), "missing sessions .v1.bak")
        check((directory / "turns.jsonl.v1.bak").exists(), "missing turns .v1.bak")
        v2 = json.loads((directory / "sessions.json").read_text())
        check(v2["format_version"] == 2 and v2["conversations"][0]["session_id"] == sid, v2)
        check(len(store.history(sid)) == 2, store.history(sid))
        check(store.get(sid) is not None, "conversation_id alias lookup failed")

    with tempfile.TemporaryDirectory(prefix="v24-session-m1-corrupt-") as temp:
        directory = Path(temp)
        original = b"{not-json\n"
        (directory / "sessions.json").write_bytes(original)
        store = _new_store(directory)
        check(store.failed == "session_store_corrupt", store.failed)
        check((directory / "sessions.json").read_bytes() == original, "corrupt store was overwritten")
        try:
            store.flush()
        except StoreError as exc:
            check(str(exc) == "session_store_corrupt", exc)
        else:
            raise AssertionError("corrupt store was writable")


@contextmanager
def wait_fixture(n=1, *, events=3, **driver_options):
    with tempfile.TemporaryDirectory() as directory:
        store, backend = SessionStore(directory), FakeBackend(events=events)
        service = SessionService(store, backend)
        responses = [service.start({"message": f"wait {i}", "request_key": f"wait:{i}"})
                     for i in range(n)]
        driver = SessionDriver.hosted(service, **driver_options)
        try:
            yield driver, service, backend, responses
        finally:
            driver.stop()


def register_wait(driver, service, ids, *, cursors=None, include_events=False, timeout_ms=5000):
    cursors = cursors if cursors is not None else {
        sid: service.poll({"session_id": sid})["cursor"] for sid in ids}
    return driver.call(driver.register_waiter, ids, cursors, include_events,
                       driver._clock() + timeout_ms / 1000,
                       many=len(ids) > 1, timeout_ms=timeout_ms)


def _pumped_wait(driver, service, request):
    result, errors, done = [], [], threading.Event()
    def caller():
        try:
            result.append(service.wait(request))
        except BaseException as exc:
            errors.append(exc)
        finally:
            done.set()
    thread = threading.Thread(target=caller)
    thread.start()
    deadline = time.monotonic() + 2
    while not done.is_set() and time.monotonic() < deadline:
        driver.tick()
        done.wait(0.002)
    thread.join(0.1)
    check(done.is_set() and not errors, errors or "wait did not return")
    return result[0]


def wait_on_owner_rejected():
    with wait_fixture() as (driver, service, _, responses):
        sid = responses[0]["session_id"]
        try:
            driver.call(service.wait, {"session_id": sid, "timeout_ms": 1})
        except RuntimeError as exc:
            check(str(exc) == "wait_on_owner", exc)
        else:
            raise AssertionError("positive wait admitted on owner")
        check(service.wait({"session_id": sid, "timeout_ms": 0})["wake"]["reason"] == "none",
              "zero wait on owner rejected")


def wait_all_seven_reasons_driver_mode():
    for expected in ("run_started", "terminal", "interaction", "epoch", "event", "timeout", "none"):
        with wait_fixture() as (driver, service, backend, responses):
            sid, rid = responses[0]["session_id"], responses[0]["run_id"]
            cursor = service.wait({"session_id": sid, "timeout_ms": 0})["cursor"]
            run = backend.runs[rid]
            if expected == "run_started":
                cursor["run_id"] = str(uuid.uuid4())
                cursor["registration_generation"] = 99
                run["status"] = "completed"  # run_started beats terminal
            elif expected == "terminal":
                run["status"] = "completed"
                run["driving_generation"] += 1
            elif expected == "interaction":
                run["status"] = "waiting"
                run["interaction"] = {"interaction_id": "question", "choices": ["a"]}
                run["driving_generation"] += 1
            elif expected == "epoch":
                run["driving_generation"] += 1
                backend.events += 1
            elif expected == "event":
                backend.events += 1
            elif expected == "timeout":
                run["revision"] += 1  # latest revision, but no predicate wake
            request = {"session_id": sid, "cursor": cursor, "include_events": True,
                       "timeout_ms": 20 if expected == "timeout" else 0}
            result = _pumped_wait(driver, service, request)
            check(result["wake"]["reason"] == expected, (expected, result))
            if expected == "timeout":
                check(result["changed"] and result["snapshot"]["current_run"]["revision"] == 2,
                      "timeout lost latest revision")


def wait_many_driver_mode():
    with wait_fixture(2) as (driver, service, backend, responses):
        ids = [r["session_id"] for r in responses]
        base = {sid: service.poll({"session_id": sid})["cursor"] for sid in ids}
        backend.events = 5
        request = {"session_ids": ids, "cursors": {**base, "ignored": {}},
                   "timeout_ms": 0, "include_events": True}
        first = service.wait(request)
        second = service.wait(request)
        check(first["winner_session_id"] != second["winner_session_id"], "winner did not rotate")
        for result in (first, second):
            winner = result["winner_session_id"]
            loser = next(sid for sid in ids if sid != winner)
            check(result["cursors"][loser] == base[loser], "loser advanced")
            check(result["cursors"][winner]["event_seq"] == 5 and not result["all_terminal"], result)
            check(set(result["cursors"]) == set(ids), "extra cursor retained")
        # Missing entries establish high-water, without returning history.
        result = service.wait({"session_ids": ids, "timeout_ms": 0, "include_events": True})
        check(result["events"] == [] and result["wake"]["reason"] == "none", result)
        for run in backend.runs.values():
            run["status"] = "completed"
        result = service.wait({"session_ids": ids, "cursors": base, "timeout_ms": 0})
        check(result["all_terminal"], result)


def wait_more_than_64_events():
    with wait_fixture(events=150) as (_, service, _, responses):
        sid = responses[0]["session_id"]
        cursor = responses[0]["cursor"]
        seen = []
        for high, length in ((64, 64), (128, 64), (150, 22)):
            result = service.wait({"session_id": sid, "cursor": cursor,
                                   "include_events": True, "timeout_ms": 0})
            check(result["cursor"]["event_seq"] == high and len(result["events"]) == length, result)
            seen.extend(e["seq"] for e in result["events"])
            cursor = result["cursor"]
        check(seen == list(range(1, 151)), seen)
        check(service.wait({"session_id": sid, "cursor": cursor, "include_events": True,
                            "timeout_ms": 0})["wake"]["reason"] == "none", "cursor stuck")
        prefix = service.poll({"session_id": sid, "include_events": True})
        check(prefix["cursor"]["event_seq"] == 64 and len(prefix["events"]) == 64, "poll paginated")


def wait_missing_cursor_high_water():
    with wait_fixture(events=150) as (driver, service, backend, responses):
        sid, rid = responses[0]["session_id"], responses[0]["run_id"]
        calls, original = [], backend.wait_check
        controls = []
        def page(*args):
            calls.append(args)
            # Already queued controls must run between baseline page jobs.
            if len(calls) == 1:
                driver.submit(lambda: controls.append("between"))
            return original(*args)
        backend.wait_check = page
        result = _pumped_wait(driver, service, {"session_id": sid, "timeout_ms": 0,
                                                "include_events": True})
        check(result["cursor"]["event_seq"] == 150 and result["events"] == [], result)
        check([a[3] for a in calls[:3]] == [0, 64, 128] and controls == ["between"], calls)
        # Registration changes between pages restart the entire baseline.
        calls.clear()
        def changing(*args):
            calls.append(args)
            value = original(*args)
            if len(calls) == 1:
                backend.runs[rid]["registration_generation"] += 1
            return value
        backend.wait_check = changing
        result = _pumped_wait(driver, service, {"session_id": sid, "timeout_ms": 0,
                                                "include_events": True})
        check(result["cursor"]["registration_generation"] == 2
              and result["cursor"]["event_seq"] == 150 and result["events"] == [], result)
        check(any(a[1] == 2 and a[3] == 0 for a in calls), calls)
        # A run switch during initialization also discards the old high-water.
        calls.clear()
        switched = []
        def switching(*args):
            calls.append(args)
            value = original(*args)
            if not switched:
                new = backend.start(session_id=sid, message="replacement", toolset=None,
                                    budget={}, run_key="replacement", workspace_root=None, model=None)
                backend.runs[new.run_id]["registration_generation"] = 9
                row = service.store.get(sid)
                binding = {"run_id": new.run_id, "scope_id": new.scope_id}
                row.update(active_run_id=new.run_id, active_binding=binding)
                row["bindings"].append(binding)
                switched.append(new.run_id)
            return value
        backend.wait_check = switching
        result = _pumped_wait(driver, service, {"session_id": sid, "timeout_ms": 0,
                                                "include_events": True})
        check(result["run_id"] == switched[0] and result["cursor"]["event_seq"] == 150
              and result["events"] == [] and result["wake"]["reason"] == "none", result)
        check(any(a[0] == switched[0] and a[1] == 9 and a[3] == 0 for a in calls), calls)
        # Identity can change after the final short page, before registration.
        calls.clear()
        changed = []
        def last_page_change(*args):
            calls.append(args)
            value = original(*args)
            if args[3] == 128 and not changed:
                backend.runs[switched[0]]["registration_generation"] += 1
                changed.append(True)
            return value
        backend.wait_check = last_page_change
        result = _pumped_wait(driver, service, {"session_id": sid, "timeout_ms": 0,
                                                "include_events": True})
        check(result["cursor"]["registration_generation"] == 10
              and result["cursor"]["event_seq"] == 150 and result["events"] == []
              and result["wake"]["reason"] == "none", result)
        check(any(a[1] == 10 and a[3] == 0 for a in calls), calls)


def wait_epoch_preserves_cursor():
    with wait_fixture(events=100) as (_, service, backend, responses):
        sid, rid = responses[0]["session_id"], responses[0]["run_id"]
        cursor = service.wait({"session_id": sid, "timeout_ms": 0})["cursor"]
        backend.runs[rid]["driving_generation"] += 1
        backend.runs[rid]["epoch_no"] += 1
        def sparse(*args):
            return {"run": backend.runs[rid], "wake": "terminal", "events": [
                {"seq": seq, "payload": {"nested": []}} for seq in (111, 164) if seq > args[3]]}
        backend.wait_check = sparse
        result = service.wait({"session_id": sid, "cursor": cursor, "include_events": True,
                               "timeout_ms": 0})
        check(result["wake"]["reason"] == "epoch" and result["cursor"]["event_seq"] == 164, result)
        result = service.wait({"session_id": sid, "cursor": cursor, "include_events": False,
                               "timeout_ms": 0})
        check(result["cursor"]["event_seq"] == 100 and result["events"] == [], result)
        backend.runs[rid]["registration_generation"] += 1
        # Real stale behavior resets ONLY registration, even without events.
        backend.wait_check = FakeBackend.wait_check.__get__(backend)
        result = service.wait({"session_id": sid, "cursor": cursor, "include_events": True,
                               "timeout_ms": 0})
        check(result["wake"]["reason"] == "epoch" and result["cursor"]["event_seq"] == 0
              and result["events"] == [], result)


def snapshot_is_immutable():
    with wait_fixture() as (_, service, backend, responses):
        sid, rid = responses[0]["session_id"], responses[0]["run_id"]
        run = backend.runs[rid]
        run.update(status="waiting", interaction={"interaction_id": "q", "choices": [[1]]},
                   pending_steer={"parts": [[2]]}, close_intent={"parts": [[3]]})
        source = {"run": run, "events": [{"seq": 1, "payload": {"parts": [[4]]}}]}
        backend.poll = lambda *a: source
        snap = service.snapshot(sid)
        polled = service.poll({"session_id": sid, "include_events": True})
        state = service._read_state(sid, None, False)
        check("session" not in state and "receipts" not in repr(state), "live/private session escaped")
        run["interaction"]["choices"][0].append(9)
        run["pending_steer"]["parts"][0].append(9)
        run["close_intent"]["parts"][0].append(9)
        source["events"][0]["payload"]["parts"][0].append(9)
        check(snap["interaction"]["choices"] == [[1]], snap)
        check(snap["pending_steer"]["parts"] == [[2]], snap)
        check(snap["current_run"]["close_intent"]["parts"] == [[3]], snap)
        check(polled["events"][0]["payload"]["parts"] == [[4]], polled)
        snap["interaction"]["choices"][0].append(7)
        polled["events"][0]["payload"]["parts"][0].append(7)
        check(run["interaction"]["choices"] == [[1, 9]], "response mutated backend interaction")
        check(source["events"][0]["payload"]["parts"] == [[4, 9]], "response mutated backend event")
        run.update(status="completed", result={"parts": [[5]]})
        terminal = service.snapshot(sid)
        run["result"]["parts"][0].append(9)
        check(terminal["current_run"]["result"]["parts"] == [[5]], terminal)
        # Snapshot work must never traverse the session's private receipts.
        class NoCopy:
            def __deepcopy__(self, memo):
                raise AssertionError("private state copied")
        row = service.store.get(sid)
        row["receipts"].append(NoCopy())
        try:
            service._read_state(sid, None, False)
        finally:
            row["receipts"].pop()


def wait_two_cursors_one_run():
    now = [100.0]
    with wait_fixture(events=128, clock=lambda: now[0]) as (driver, service, backend, responses):
        sid, rid = responses[0]["session_id"], responses[0]["run_id"]
        base = responses[0]["cursor"]
        # Register without events, then turn on events for a single shared sweep.
        first = register_wait(driver, service, [sid], cursors={sid: base})
        second_base = {**base, "event_seq": 64}
        second = register_wait(driver, service, [sid], cursors={sid: second_base})
        first.include_events = second.include_events = True
        calls, original = [], backend.wait_check
        backend.wait_check = lambda *a: (calls.append(a) or original(*a))
        now[0] += 0.25
        driver.resolve_waiters()
        check([e["seq"] for e in first.result["events"]] == list(range(1, 65)), first.result)
        check([e["seq"] for e in second.result["events"]] == list(range(65, 129)), second.result)
        check(set((a[0], a[1], a[3]) for a in calls) == {(rid, 1, 0), (rid, 1, 64)}, calls)


def wait_run_switch_with_generation_change():
    with wait_fixture(events=90) as (_, service, backend, responses):
        sid, old = responses[0]["session_id"], responses[0]["run_id"]
        cursor = service.wait({"session_id": sid, "timeout_ms": 0})["cursor"]
        backend.runs[old]["status"] = "completed"
        next_run = service.steer({"session_id": sid, "message": "next", "request_key": "next"})
        rid = next_run["run_id"]
        backend.runs[rid]["registration_generation"] = 7
        calls, original = [], backend.wait_check
        backend.wait_check = lambda *a: (calls.append(a) or original(*a))
        result = service.wait({"session_id": sid, "cursor": cursor,
                               "include_events": True, "timeout_ms": 0})
        check(result["wake"]["reason"] == "run_started" and result["run_id"] == rid, result)
        check(result["cursor"]["event_seq"] == 64 and calls == [(rid, 7, 1, 0)], calls)


def wait_idle_terminal():
    with wait_fixture() as (driver, service, _, responses):
        sid = responses[0]["session_id"]
        row = service.store.get(sid)
        row.update(active_run_id=None, active_binding=None, bindings=[])
        driver.mark_dirty(sid)
        result = service.wait({"session_id": sid, "timeout_ms": 0})
        check(result["wake"]["reason"] == "terminal" and result["snapshot"]["status"] == "idle"
              and result["snapshot"]["terminal"], result)


def wait_closed_terminal():
    with wait_fixture() as (driver, service, _, responses):
        sid = responses[0]["session_id"]
        for method in (service.store.complete_command, service.store.freeze_command):
            row = service.store.get(sid)
            row["state"] = "active"
            handle = register_wait(driver, service, [sid])
            command_id = row["receipts"][-1]["command_id"]
            driver.call(method, sid, command_id, {}, state="closed")
            check(handle.result["wake"]["reason"] == "terminal", handle.result)
            check(handle.result["snapshot"]["status"] == "closed", handle.result)
        result = service.wait({"session_id": sid, "timeout_ms": 0})
        check(result["wake"]["reason"] == "terminal", result)


def wait_removed_error():
    with wait_fixture(2) as (driver, service, _, responses):
        ids = [r["session_id"] for r in responses]
        single = register_wait(driver, service, [ids[0]])
        many = register_wait(driver, service, ids)
        driver.call(service.store.remove, ids[0])
        check(single.result["error"]["code"] == "not_found_or_denied", single.result)
        check(many.result["errors"] == {ids[0]: {"code": "not_found_or_denied"}}, many.result)
        result = service.wait({"session_id": ids[0], "timeout_ms": 0})
        check(result["error"]["code"] == "not_found_or_denied", result)


def waiter_finalize_idempotent():
    now = [100.0]
    with wait_fixture(clock=lambda: now[0]) as (driver, service, backend, responses):
        sid, rid = responses[0]["session_id"], responses[0]["run_id"]
        handle = register_wait(driver, service, [sid])
        backend.runs[rid]["status"] = "completed"
        driver.mark_dirty(sid)
        driver.resolve_waiters()
        published = copy.deepcopy(handle.result)
        now[0] += 0.49
        driver.resolve_waiters()
        check(handle.seq in driver._completed_waiters, "grace ended early")
        now[0] += 0.02
        driver.resolve_waiters()
        check(handle.seq not in driver._completed_waiters, "grace retained forever")
        check(driver.call(driver.final_evaluate_and_unregister, handle) == published, "finalize overwrote")
        check(handle.cancel() == published and handle.cancel() == published, "cancel not idempotent")
        driver.stop()
        check(handle.cancel() == published, "stopped finalize lost result")


def waiter_sweep_deadline_race():
    now = [100.0]
    with wait_fixture(clock=lambda: now[0]) as (driver, service, backend, responses):
        sid, rid = responses[0]["session_id"], responses[0]["run_id"]
        handle = register_wait(driver, service, [sid], timeout_ms=250)
        publications, original = [], handle.event.set
        def signal():
            check(handle.result is not None, "Event signalled before result")
            publications.append(copy.deepcopy(handle.result))
            original()
        handle.event.set = signal
        now[0] += 0.25
        backend.runs[rid]["status"] = "completed"  # external write at the deadline
        driver.resolve_waiters()
        final = driver.final_evaluate_and_unregister(handle)
        check(final["wake"]["reason"] == "terminal", final)
        now[0] += 1
        check(driver.final_evaluate_and_unregister(handle) == final and len(publications) == 1,
              "deadline overwrote published completion")
        # Reverse the ordering: deadline publishes first, later terminal sweep
        # must retain that exact timeout envelope and never signal a second time.
        backend.runs[rid]["status"] = "running"
        other = register_wait(driver, service, [sid], timeout_ms=250)
        other_signals, other_set = [], other.event.set
        def other_signal():
            check(other.result is not None, "deadline signalled before result")
            other_signals.append(1)
            other_set()
        other.event.set = other_signal
        now[0] += 0.25
        timeout = copy.deepcopy(driver.final_evaluate_and_unregister(other))
        backend.runs[rid]["status"] = "completed"
        driver.mark_dirty(sid)
        driver.resolve_waiters()
        check(timeout["wake"]["reason"] == "timeout" and other.result == timeout
              and other_signals == [1], "sweep overwrote published timeout")


def main():
    for name, case in (
            ("undefined_names", test_undefined_names),
            ("poll_error_envelope", test_poll_error_envelope),
            ("wait_error_envelope", test_wait_error_envelope),
            ("steer_wait_does_not_mutate_receipt", test_steer_wait_does_not_mutate_receipt)):
        case()
        print(f"[passed] {name}", flush=True)
    test_import_boundary()
    test_start_poll()
    test_event_prefix_and_multi_session()
    test_wait_cancel()
    test_steer_respond()
    test_recovery()
    test_budget_and_deferred()
    test_migration_and_fail_closed()
    test_rollback()
    for case in (wait_on_owner_rejected, wait_all_seven_reasons_driver_mode,
                 wait_many_driver_mode, wait_more_than_64_events, wait_missing_cursor_high_water,
                 wait_epoch_preserves_cursor, snapshot_is_immutable, wait_two_cursors_one_run,
                 wait_run_switch_with_generation_change, wait_idle_terminal, wait_closed_terminal,
                 wait_removed_error, waiter_finalize_idempotent, waiter_sweep_deadline_race):
        case()
        print(f"[passed] {case.__name__}", flush=True)
    print(PASS, flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v24 session M1-M4 gate; {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
