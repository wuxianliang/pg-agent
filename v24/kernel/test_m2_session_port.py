#!/usr/bin/env python3
"""M2 Python session-port gate: typed shape, private-DB contract, roles/connections."""
from __future__ import annotations

import inspect
import sys
from pathlib import Path
from uuid import uuid4

import psycopg2
from psycopg2.extras import Json

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.db import HostDB
from v24.kernel.bindings import (BindingImport, HostSessionBindingPort,
                                 SessionBindingUnavailable, snapshot_from_resolve)
from v24.kernel.commands import HostCommandAdapter
from v24.kernel.contracts import PrincipalContext, SessionRunFence
from v24.kernel.queries import HostQueryAdapter
from v24.s1.setup_db import server_helper_scope, setup_db

BUDGET = {"steps": 2, "tokens": 100, "tool_calls": 1, "wall_ms": 1000}


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


def one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def scalar(conn, sql, params=()):
    value = one(conn, sql, params)
    conn.rollback()
    return value


def count(owner, table):
    return scalar(owner, f"SELECT count(*) FROM v24.{table}")


class FakeSessionDB:
    def __init__(self):
        self.calls = []

    def session_start(self, *args):
        self.calls.append(("session_start", *args))
        return {"v": 1, "disposition": "committed", "emitted": [str(uuid4())]}

    def session_cancel(self, *args):
        self.calls.append(("session_cancel", *args))
        return {"v": 1, "disposition": "committed", "emitted": []}

    def session_steer(self, *args):
        self.calls.append(("session_steer", *args))
        return {"v": 1, "disposition": "committed", "emitted": []}

    def session_respond(self, *args):
        self.calls.append(("session_respond", *args))
        return {"v": 1, "disposition": "committed", "emitted": []}


def expect_value_error(fn, label):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError(f"{label} accepted invalid shape")


def test_shape_validation_and_deepcopy():
    db = FakeSessionDB()
    adapter = HostCommandAdapter(db)
    principal = str(uuid4())
    session_id, scope_id, run_id = str(uuid4()), str(uuid4()), str(uuid4())
    input_payload = {"nested": {"x": 1}}
    budget = dict(BUDGET)
    receipt = adapter.session_start(PrincipalContext(principal), session_id, scope_id,
                                    None, input_payload, budget, "shape-start")
    check(receipt.disposition == "committed", receipt)
    input_payload["nested"]["x"] = 99
    check(db.calls[0][5]["nested"]["x"] == 1, "session_start input was not deep-copied")
    check(db.calls[0][4] is None, "nullable owner fiber was not preserved")

    fence = SessionRunFence(session_id, run_id, 7)
    adapter.session_cancel(principal, fence, "shape-cancel")
    check(db.calls[-1] == ("session_cancel", principal, session_id, run_id, 7, "shape-cancel"),
          db.calls[-1])
    successor_input = {"prompt": {"nested": True}}
    successor_budget = dict(BUDGET)
    adapter.session_steer(principal, fence, "instruction", successor_input,
                          successor_budget, "shape-steer")
    successor_input["prompt"]["nested"] = False
    check(db.calls[-1][4]["prompt"]["nested"] is True,
          "session_steer successor input was not deep-copied")
    check(db.calls[-1][5:8] == (successor_budget, run_id, 7),
          "composite fence was not preserved in order")
    interaction_id = str(uuid4())
    adapter.session_respond(principal, fence, interaction_id, {"answer": "yes"}, "shape-respond")
    check(db.calls[-1][2:5] == (session_id, interaction_id, {"answer": "yes"}),
          "respond arguments drifted")

    before = len(db.calls)
    cases = [
        lambda: adapter.session_start("not-a-uuid", session_id, scope_id, None, {}, budget, "x"),
        lambda: adapter.session_start(principal, "bad", scope_id, None, {}, budget, "x"),
        lambda: adapter.session_start(principal, session_id, "bad", None, {}, budget, "x"),
        lambda: adapter.session_start(principal, session_id, scope_id, "bad", {}, budget, "x"),
        lambda: adapter.session_start(principal, session_id, scope_id, None, [], budget, "x"),
        lambda: adapter.session_start(principal, session_id, scope_id, None, {}, [], "x"),
        lambda: adapter.session_start(principal, session_id, scope_id, None, {}, budget, ""),
        lambda: adapter.session_cancel(principal, (session_id, run_id, 1), "x"),
        lambda: adapter.session_cancel(principal, SessionRunFence(session_id, run_id, -1), "x"),
        lambda: adapter.session_cancel(principal, SessionRunFence(session_id, run_id, True), "x"),
        lambda: adapter.session_steer(principal, fence, "", {}, budget, "x"),
        lambda: adapter.session_steer(principal, fence, "x", [], budget, "x"),
        lambda: adapter.session_steer(principal, fence, "x", {}, [], "x"),
        lambda: adapter.session_respond(principal, fence, "bad", {}, "x"),
        lambda: adapter.session_respond(principal, fence, interaction_id, [], "x"),
    ]
    for index, fn in enumerate(cases):
        expect_value_error(fn, f"case {index}")
    check(len(db.calls) == before, "invalid call reached the transport fake")

    for name in ("conn", "connection", "cursor", "service", "control"):
        check(not hasattr(adapter, name), f"command adapter exposes {name}")
        check(not hasattr(HostSessionBindingPort(object()), name),
              f"binding adapter exposes {name}")
    public = inspect.getmembers(adapter, lambda value: not inspect.isroutine(value))
    check(not any(name in ("db", "_conn", "_cursor") for name, _value in public), public)
    try:
        HostSessionBindingPort(object()).import_binding(
            principal, BindingImport(session_id, run_id, {}), "import-key")
    except SessionBindingUnavailable:
        pass
    else:
        raise AssertionError("legacy import surface exposed through the narrow port")
    print("[passed] shape_validation_and_deepcopy")


def test_snapshot_conversion():
    session_id, run_id = str(uuid4()), str(uuid4())
    envelope = {
        "v": 1,
        "session": {"session_id": session_id, "current_run_id": run_id,
                    "binding_generation": 2},
        "run": {"run_id": run_id, "driving_generation": 3, "nested": {"x": 1}},
        "revision_cursor": 9,
    }
    snapshot = snapshot_from_resolve(envelope)
    envelope["run"]["nested"]["x"] = 99
    check(snapshot.session_id == session_id and snapshot.current_run_id == run_id)
    check(snapshot.binding_generation == 2 and snapshot.revision == 9)
    check(snapshot.run["nested"]["x"] == 1, "binding snapshot did not deep-copy run")
    hidden = snapshot_from_resolve({"v": 1, "error": {"code": "not_found_or_denied"}})
    check(hidden is None, "non-owner/missing binding was probed or exposed")
    print("[passed] snapshot_conversion")


def assert_idle(host):
    host.assert_all_idle()


def start_session(commands, principal, session_id, scope_id, key, input_payload=None):
    return commands.session_start(PrincipalContext(principal), str(session_id), scope_id,
                                  None, input_payload or {}, dict(BUDGET), key)


def exact_replay_and_conflict(call, same_args, changed_args):
    first = call(*same_args)
    replay = call(*same_args)
    check(replay.response == first.response, "same key/payload did not exact-replay")
    conflict = call(*changed_args)
    check(conflict.disposition == "conflict", conflict)
    check(conflict.response.get("error", {}).get("code") == "request_conflict", conflict)
    return first, replay, conflict


def test_private_database_contract(fixture):
    host = HostDB(fixture.role_dsn("admin"), fixture.role_dsn("service"))
    operator_host = HostDB(fixture.role_dsn("operator"), fixture.role_dsn("service"))
    owner = fixture.connect()
    try:
        check(scalar(host.control, "SELECT current_user") == fixture.roles["admin"],
              "control connection is not the admin LOGIN")
        check(scalar(host.service, "SELECT current_user") == fixture.roles["service"],
              "service connection is not the service LOGIN")
        commands = HostCommandAdapter(host)
        queries = HostQueryAdapter(host)
        bindings = HostSessionBindingPort(queries)
        principal = str(scalar(host.control, "SELECT v24.principal_id(session_user)"))
        scope = host.scope_control("create_root", None, {}, None, "m2-port-root")
        check(scope.get("disposition") == "committed", scope)
        scope_id = scope["emitted"][0]
        assert_idle(host)

        # start/resolve, exact replay, and same-key conflict.
        sid = uuid4()
        first = start_session(commands, principal, sid, scope_id, "port-start",
                              {"messages": [{"role": "user", "content": "hi"}]})
        check(first.disposition == "committed", first.response)
        run_id = first.response["emitted"][0]
        before = {name: count(owner, name) for name in
                  ("runs", "effects", "requests", "session_bindings", "session_commands")}
        replay = start_session(commands, principal, sid, scope_id, "port-start",
                               {"messages": [{"role": "user", "content": "hi"}]})
        check(replay.response == first.response, "session_start exact replay drifted")
        conflict = start_session(commands, principal, sid, scope_id, "port-start", {"changed": True})
        check(conflict.disposition == "conflict", conflict)
        check(conflict.response["error"]["code"] == "request_conflict", conflict)
        after = {name: count(owner, name) for name in before}
        check(after == before, (before, after))
        assert_idle(host)

        snapshot = bindings.resolve_session(PrincipalContext(principal), str(sid))
        check(snapshot is not None and snapshot.current_run_id == run_id, snapshot)
        check(snapshot.binding_generation == 1 and isinstance(snapshot.run, dict), snapshot)
        generation = snapshot.run["driving_generation"]
        check(isinstance(generation, int) and generation >= 1, snapshot.run)

        # Active-path cancel stale is durable/exact-replaying; success keeps binding generation.
        stale_fence = SessionRunFence(str(sid), run_id, 0)
        stale = commands.session_cancel(principal, stale_fence, "port-cancel-stale")
        check(stale.disposition == "stale", stale)
        check(stale.response["error"]["code"] == "stale_generation", stale)
        stale_replay = commands.session_cancel(principal, stale_fence, "port-cancel-stale")
        check(stale_replay.response == stale.response, "stale cancel did not exact-replay")
        stale_conflict = commands.session_cancel(
            principal, SessionRunFence(str(sid), run_id, generation), "port-cancel-stale")
        check(stale_conflict.disposition == "conflict", stale_conflict)

        good_fence = SessionRunFence(str(sid), run_id, generation)
        cancel = commands.session_cancel(principal, good_fence, "port-cancel")
        check(cancel.disposition == "committed", cancel)
        cancel_replay = commands.session_cancel(principal, good_fence, "port-cancel")
        check(cancel_replay.response == cancel.response, "cancel success did not exact-replay")
        cancel_conflict = commands.session_cancel(
            principal, SessionRunFence(str(sid), run_id, 0), "port-cancel")
        check(cancel_conflict.disposition == "conflict", cancel_conflict)
        resolved_cancel = bindings.resolve_session(principal, str(sid))
        check(resolved_cancel.binding_generation == 1, resolved_cancel)
        check(resolved_cancel.run["status"] == "cancelled", resolved_cancel.run)

        # Terminal-path stale/run-incarnation and exact-once successor switch.
        terminal_generation = resolved_cancel.run["driving_generation"]
        wrong_run = str(uuid4())
        wrong_fence = SessionRunFence(str(sid), wrong_run, terminal_generation)
        rejection = commands.session_steer(principal, wrong_fence, "next", {}, dict(BUDGET),
                                           "port-terminal-incarnation")
        check(rejection.disposition == "stale", rejection)
        check(rejection.response["error"]["detail"]["reason"] == "run_incarnation", rejection)
        rejection_replay = commands.session_steer(principal, wrong_fence, "next", {}, dict(BUDGET),
                                                  "port-terminal-incarnation")
        check(rejection_replay.response == rejection.response,
              "terminal rejection did not exact-replay")
        correct_terminal = SessionRunFence(str(sid), run_id, terminal_generation)
        runs_before = count(owner, "runs")
        successor = commands.session_steer(principal, correct_terminal, "next",
                                           {"prompt": "successor"}, dict(BUDGET),
                                           "port-terminal-success")
        check(successor.disposition == "committed", successor)
        successor_run = successor.response["emitted"][0]
        check(successor_run != run_id and count(owner, "runs") == runs_before + 1, successor)
        switched = bindings.resolve_session(principal, str(sid))
        check(switched.current_run_id == successor_run and switched.binding_generation == 2,
              switched)
        runs_before = count(owner, "runs")
        successor_replay = commands.session_steer(principal, correct_terminal, "next",
                                                  {"prompt": "successor"}, dict(BUDGET),
                                                  "port-terminal-success")
        check(successor_replay.response == successor.response,
              "terminal successor was not branch-stable")
        successor_conflict = commands.session_steer(principal, correct_terminal, "next",
                                                    {"prompt": "changed"}, dict(BUDGET),
                                                    "port-terminal-success")
        check(successor_conflict.disposition == "conflict", successor_conflict)
        check(count(owner, "runs") == runs_before, "terminal replay/conflict created a run")

        # Active steer success on an independent session: binding is unchanged.
        active_sid = uuid4()
        active_start = start_session(commands, principal, active_sid, scope_id, "port-active-start")
        active_run = active_start.response["emitted"][0]
        active_snapshot = bindings.resolve_session(principal, str(active_sid))
        active_generation = active_snapshot.run["driving_generation"]
        active_fence = SessionRunFence(str(active_sid), active_run, active_generation)
        active = commands.session_steer(principal, active_fence, "active instruction",
                                        {"prompt": "later"}, dict(BUDGET), "port-active-steer")
        check(active.disposition == "committed", active)
        active_replay = commands.session_steer(principal, active_fence, "active instruction",
                                               {"prompt": "later"}, dict(BUDGET),
                                               "port-active-steer")
        check(active_replay.response == active.response, "active steer did not exact-replay")
        active_conflict = commands.session_steer(principal, active_fence, "changed",
                                                 {"prompt": "later"}, dict(BUDGET),
                                                 "port-active-steer")
        check(active_conflict.disposition == "conflict", active_conflict)
        active_after = bindings.resolve_session(principal, str(active_sid))
        check(active_after.current_run_id == active_run and active_after.binding_generation == 1,
              active_after)

        # Respond success on a controlled waiting fixture.
        respond_sid = uuid4()
        respond_start = start_session(commands, principal, respond_sid, scope_id,
                                      "port-respond-start")
        respond_run = respond_start.response["emitted"][0]
        respond_snapshot = bindings.resolve_session(principal, str(respond_sid))
        respond_generation = respond_snapshot.run["driving_generation"]
        origin_model = one(owner, """SELECT effect_id FROM v24.effects
            WHERE run_id=%s AND kind='model_call' ORDER BY created_at LIMIT 1""",
            (respond_run,))
        interaction = {"interaction_id": str(origin_model), "origin_effect_id": str(origin_model),
                       "generation": respond_generation}
        with owner.cursor() as cur:
            cur.execute("UPDATE v24.effects SET status='succeeded',outcome='{}',settled_at=now() WHERE effect_id=%s",
                        (origin_model,))
            check(cur.rowcount == 1, "respond fixture did not settle origin model")
            cur.execute("UPDATE v24.runs SET status='waiting',interaction=%s WHERE run_id=%s",
                        (Json(interaction), respond_run))
            check(cur.rowcount == 1, "respond fixture did not make run waiting")
        owner.commit()
        respond_fence = SessionRunFence(str(respond_sid), respond_run, respond_generation)
        response = commands.session_respond(principal, respond_fence, str(origin_model),
                                            {"answer": "yes"}, "port-respond")
        check(response.disposition == "committed", response)
        response_replay = commands.session_respond(principal, respond_fence, str(origin_model),
                                                   {"answer": "yes"}, "port-respond")
        check(response_replay.response == response.response, "respond did not exact-replay")
        response_conflict = commands.session_respond(principal, respond_fence, str(origin_model),
                                                     {"answer": "no"}, "port-respond")
        check(response_conflict.disposition == "conflict", response_conflict)
        respond_after = bindings.resolve_session(principal, str(respond_sid))
        check(respond_after.binding_generation == 1 and respond_after.current_run_id == respond_run,
              respond_after)
        check(respond_after.run["interaction"] is None
              and respond_after.run["driving_generation"] == respond_generation + 1,
              respond_after.run)
        assert_idle(host)

        # Closed read surface: operator gets one hidden envelope and no fallback probe.
        operator_queries = HostQueryAdapter(operator_host)
        operator_bindings = HostSessionBindingPort(operator_queries)
        operator_principal = str(scalar(operator_host.control,
                                        "SELECT v24.principal_id(session_user)"))
        before_log = len(operator_host.rpc_log)
        hidden = operator_bindings.resolve_session(PrincipalContext(operator_principal), str(sid))
        check(hidden is None, "operator resolved another principal's session")
        check(operator_host.rpc_log[before_log:] == ["resolve_session"], operator_host.rpc_log)
        hidden_envelope = operator_queries.resolve_session(operator_principal, str(sid))
        check(hidden_envelope["error"]["code"] == "not_found_or_denied", hidden_envelope)
        assert_idle(operator_host)

        # Service is denied before wrapper logic for every session product function.
        service = fixture.connect("service")
        try:
            service_calls = [
                ("SELECT v24.resolve_session(%s,%s)", (principal, str(sid))),
                ("SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)",
                 (principal, str(uuid4()), scope_id, Json({}), Json(BUDGET), "svc-start")),
                ("SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                 (principal, str(sid), run_id, 1, "svc-cancel")),
                ("SELECT v24.session_steer(%s,%s,%s,%s,%s,%s,%s,%s)",
                 (principal, str(sid), "x", Json({}), Json(BUDGET), run_id, 1, "svc-steer")),
                ("SELECT v24.session_respond(%s,%s,%s,%s,%s,%s,%s)",
                 (principal, str(sid), str(uuid4()), Json({}), run_id, 1, "svc-respond")),
            ]
            for sql, params in service_calls:
                try:
                    one(service, sql, params)
                except psycopg2.errors.InsufficientPrivilege:
                    service.rollback()
                else:
                    service.rollback()
                    raise AssertionError(f"service executed {sql}")
        finally:
            service.close()
        for required in ("session_start", "resolve_session", "session_cancel",
                         "session_steer", "session_respond"):
            check(required in host.rpc_log, f"{required} did not use HostDB typed transport")
        assert_idle(host)
    finally:
        owner.close()
        operator_host.close()
        host.close()
    print("[passed] private_database_contract")


def main():
    test_shape_validation_and_deepcopy()
    test_snapshot_conversion()
    with server_helper_scope(), setup_db() as fixture:
        test_private_database_contract(fixture)
    print("[passed] v24 kernel M2 Python session port")


if __name__ == "__main__":
    main()
