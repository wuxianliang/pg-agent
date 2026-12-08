#!/usr/bin/env python3
"""M3/V27 joint hard gate: cold reattach, exact-once control, barrier order, crash windows."""
from __future__ import annotations

import importlib.util
import json
import socket
import sys
import tempfile
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope, setup_db


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


def load_vertical():
    path = ROOT / "v27/tests/test_vertical_slice.py"
    spec = importlib.util.spec_from_file_location("v27_vertical_fixture", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


V = load_vertical()


def load_ui_adapter():
    path = ROOT / "v27/tests/test_ui_adapter.py"
    spec = importlib.util.spec_from_file_location("v27_ui_adapter_fixture", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


UI = load_ui_adapter()


def count_rows(conn, table):
    with conn.cursor() as cur:
        cur.execute(f"SELECT count(*) FROM v24.{table}")
        value = cur.fetchone()[0]
    conn.rollback()
    return value


def test_v27_runtime_joint_behaviors(fixture, tmp):
    # Happy path covers start replay/conflict, terminal successor, exact replay,
    # cursor redirection, and no duplicate provider send. The M3-specific part
    # additionally pins the ordered terminal barrier state machine.
    published = []
    publication_failure = {"fail": True}

    def flaky_publish(delta):
        published.append(dict(delta))
        if publication_failure["fail"]:
            publication_failure["fail"] = False
            raise RuntimeError("scripted publication loss")

    happy = V.Harness(fixture, tmp, "m3-happy", [
        {"kind": "final", "text": "done"},
        {"kind": "final", "text": "done"},
    ], publisher=flaky_publish)
    happy.published = published
    try:
        V.test_happy_path_replay_cursor_and_terminal_successor(happy)
        states = list(happy.runtime.barrier._states.values())
        check(states and all(state.steps == ["drain", "recheck", "stage", "publish", "teardown"]
                             for state in states),
              [state.steps for state in states])
        check(len(published) >= 2 and published[0] == published[1],
              "barrier publication retry did not reuse the staged delta")
        happy.host.assert_all_idle()
    finally:
        happy.close()
    print("[passed] m3_v27_terminal_barrier_order")

    # Active steer/cancel plus waiting respond exact replay are exercised through
    # the same public six-verb facade used by the UI composition.
    active = V.Harness(fixture, tmp, "m3-active", [
        {"kind": "plain", "text": "partial"},
        {"kind": "plain", "text": "partial2"},
        {"kind": "final", "text": "unused"},
    ], max_steps=1)
    waiting = V.Harness(fixture, tmp, "m3-waiting", [
        {"kind": "interaction", "payload": {"prompt": "continue"}},
        {"kind": "final", "text": "answered"},
    ])
    try:
        V.test_active_steer_cancel_respond_and_wait_timeout(active, waiting)
        active.host.assert_all_idle()
        waiting.host.assert_all_idle()
    finally:
        active.close()
        waiting.close()
    print("[passed] m3_v27_active_cancel_waiting_exact_once")

    # Exercise the V27 N2 public compatibility facade, not the lower-level
    # run-level verb. Explicit steer while waiting must fail as
    # interaction_pending, leave the interaction intact, and perform no IO; the
    # original respond then commits exactly once and exact-replays without IO.
    facade = UI.Harness(fixture, tmp / "m3-ui-facade", "m3-ui", [
        {"kind": "interaction", "payload": {"prompt": "answer"}},
        {"kind": "final", "text": "answered"},
    ])
    try:
        started = UI.start(facade.service, "ui-waiting-start", "hello")
        check(started.get("ok"), started)
        sid, run_id = started["session_id"], started["run_id"]
        facade.pump(lambda: facade.service.snapshot(sid).get("status") == "waiting")
        presentation = facade.service.presentation(sid, run_id)
        interaction = (presentation.get("run", {}).get("interaction") or {})
        interaction_id = interaction.get("interaction_id")
        check(interaction_id, "facade waiting interaction missing")
        io_before = len(facade.adapter.calls)
        refused = facade.service.steer({
            "session_id": sid, "expected_run_id": run_id, "message": "explicit steer",
            "request_key": "ui-waiting-steer",
        }, require_history=True)
        check(not refused.get("ok") and refused.get("error", {}).get("code") == "interaction_pending",
              refused)
        check(facade.service.snapshot(sid).get("status") == "waiting",
              "waiting steer consumed or overwrote interaction")
        check(len(facade.adapter.calls) == io_before, "refused waiting steer dispatched IO")
        response = {"session_id": sid, "interaction_id": interaction_id,
                    "response": "yes", "request_key": "ui-waiting-respond"}
        answered = facade.service.respond(response)
        check(answered.get("ok") and answered.get("disposition") == "committed", answered)
        facade.pump(lambda: facade.service.snapshot(sid).get("status") == "completed")
        replay = facade.service.respond(response)
        check(replay.get("ok") and replay.get("disposition") == "replay", replay)
        check(len(facade.adapter.calls) == io_before + 1,
              "waiting respond did not perform exactly one provider dispatch")
    finally:
        facade.close()
    print("[passed] m3_v27_waiting_steer_does_not_overwrite_respond")

    # Close the process-local runtime and cold-attach a fresh runtime to the same
    # SQL scope. SQL/V24 projection is the authority: no run or terminal result is
    # lost merely because the first V27 incarnation is gone.
    cold = V.Harness(fixture, tmp, "m3-cold", [{"kind": "final", "text": "cold-done"}])
    try:
        started = cold.api.start(cold.start_request("cold"))
        session_id, run_id = started.session_id, started.run_id
        scope_id, principal = cold.scope_id, cold.principal
        check(started.snapshot["status"] == "completed", started.to_mapping())
    finally:
        cold.close()
    reattached = V.Harness(fixture, tmp, "m3-cold-reattach", [],
                           existing_scope=scope_id, principal=principal)
    try:
        binding = reattached.api.queries.resolve_session(principal, session_id)
        check(binding is not None and str(binding.current_run_id) == run_id,
              "cold start lost SQL session binding")
        check(binding.run["status"] == "completed", binding.run)
        poll = reattached.api.poll(principal, V.PollRequest(session_id=session_id))
        check(poll.ok and V.final_text(poll) == "cold-done", poll.to_mapping())
        check(reattached.gateway.send_count == 0, "cold read fabricated provider IO")
    finally:
        reattached.close()
    print("[passed] m3_v27_sql_cold_start_no_lost_projection")


def test_terminal_barrier_failure_blocks_successor(fixture, tmp):
    """A publication/teardown-incomplete barrier must not admit a successor."""
    publication_calls = []

    def fail_first_publication(delta):
        publication_calls.append(dict(delta))
        if len(publication_calls) == 1:
            raise RuntimeError("scripted publication loss during terminal steer")

    harness = V.Harness(fixture, tmp, "m3-barrier-gate", [
        {"kind": "final", "text": "successor-done"},
    ], publisher=fail_first_publication)
    owner = fixture.connect()
    try:
        session_id = str(uuid.uuid4())
        started = harness.host.session_start(
            harness.principal, session_id, harness.scope_id, None,
            {"messages": [{"role": "user", "content": "barrier"}]}, dict(V.BUDGET),
            "m3-barrier-start")
        check(started.get("disposition") == "committed", started)
        resolved = harness.host.resolve_session(harness.principal, session_id)
        run_id = resolved["session"]["current_run_id"]
        generation = int(resolved["run"]["driving_generation"])
        cancelled = harness.host.session_cancel(
            harness.principal, session_id, run_id, generation, "m3-barrier-cancel")
        check(cancelled.get("disposition") == "committed", cancelled)
        resolved = harness.host.resolve_session(harness.principal, session_id)
        generation = int(resolved["run"]["driving_generation"])
        runs_before = count_rows(owner, "runs")
        binding_generation_before = int(resolved["session"]["binding_generation"])
        request = V.SteerRequest(
            session_id=session_id, instruction="terminal successor",
            expected_run_id=run_id, expected_generation=generation,
            successor_input={"messages": [{"role": "user", "content": "successor"}]},
            successor_budget=dict(V.BUDGET), request_key="m3-barrier-terminal-steer")

        refused = harness.api.steer(harness.principal, request)
        check(not refused.ok and refused.disposition == "unknown" and
              refused.error.code == "teardown_uncertain", refused.to_mapping())
        check(count_rows(owner, "runs") == runs_before,
              "incomplete terminal barrier admitted a successor run")
        unresolved = harness.host.resolve_session(harness.principal, session_id)
        check(unresolved["session"]["current_run_id"] == run_id and
              int(unresolved["session"]["binding_generation"]) == binding_generation_before,
              "incomplete terminal barrier changed SQL binding")

        retried = harness.api.steer(harness.principal, request)
        check(retried.ok and retried.disposition == "committed", retried.to_mapping())
        check(retried.run_id != run_id and retried.binding_generation == binding_generation_before + 1,
              retried.to_mapping())
        check(count_rows(owner, "runs") == runs_before + 1,
              "terminal barrier retry did not create exactly one successor")
        replayed = harness.api.steer(harness.principal, request)
        check(replayed.ok and replayed.disposition == "replay", replayed.to_mapping())
        check(count_rows(owner, "runs") == runs_before + 1,
              "terminal barrier replay duplicated successor")
        check(len(publication_calls) >= 2 and publication_calls[0] == publication_calls[1],
              "barrier retry did not publish the identical staged delta")
        harness.host.assert_all_idle()
    finally:
        owner.close()
        harness.close()
    print("[passed] m3_v27_terminal_barrier_failure_blocks_successor")


def test_typed_sql_crash_windows_and_cross_window_replay(fixture):
    # HostDB intentionally commits each typed RPC, so crash-before-commit must
    # use the same raw admin SQL connection style as the M2 authority gate.
    # V27's adapter invokes exactly these SQL functions through HostCommandAdapter.
    from psycopg2.extras import Json

    admin = fixture.connect("admin")
    owner = fixture.connect()

    def sql_one(sql, params=()):
        with admin.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()[0]

    def resolve(principal, session_id):
        value = sql_one("SELECT v24.resolve_session(%s,%s)", (principal, session_id))
        admin.commit()
        return value

    def steer(args):
        return sql_one(
            "SELECT v24.session_steer(%s,%s,%s,%s,%s,%s,%s,%s)",
            (args[0], args[1], args[2], Json(args[3]), Json(args[4]), args[5], args[6], args[7]))

    try:
        principal = sql_one("SELECT v24.principal_id(session_user)")
        admin.commit()
        scope = sql_one("SELECT v24.scope_control('create_root',NULL,'{}',NULL,%s)",
                        ("m3-crash-scope",))
        check(scope.get("disposition") == "committed", scope)
        scope_id = scope["emitted"][0]
        session_id = str(uuid.uuid4())
        budget = dict(V.BUDGET)
        started = sql_one(
            "SELECT v24.session_start(%s,%s,%s,NULL,%s,%s,%s)",
            (principal, session_id, scope_id,
             Json({"messages": [{"role": "user", "content": "crash"}]}), Json(budget),
             "m3-crash-start"))
        check(started["disposition"] == "committed", started)
        admin.commit()

        # Active-window same-key replay is byte-stable before cancellation and
        # remains the same durable receipt after the run becomes terminal.
        binding = resolve(principal, session_id)
        run_id = binding["session"]["current_run_id"]
        generation = int(binding["run"]["driving_generation"])
        active_args = (principal, session_id, "active instruction",
                       {"messages": [{"role": "user", "content": "later"}]}, budget,
                       run_id, generation, "m3-active-replay")
        active = steer(active_args)
        check(active["disposition"] == "committed", active)
        admin.commit()
        before = steer(active_args)
        check(before == active, "active-window replay drifted")
        admin.commit()
        binding = resolve(principal, session_id)
        cancelled = sql_one("SELECT v24.session_cancel(%s,%s,%s,%s,%s)",
                            (principal, session_id, run_id,
                             int(binding["run"]["driving_generation"]), "m3-crash-cancel"))
        check(cancelled["disposition"] == "committed", cancelled)
        admin.commit()
        across_terminal = steer(active_args)
        check(across_terminal == active, "same key replay drifted across terminal window")
        admin.commit()

        # Crash before commit rolls back outer receipt, inner command, and any
        # successor atomically. Retrying the same key may then commit exactly one
        # successor. Response loss after commit exact-replays without another.
        runs_before = count_rows(owner, "runs")
        binding = resolve(principal, session_id)
        terminal_args = (principal, session_id, "terminal instruction",
                         {"messages": [{"role": "user", "content": "successor"}]}, budget,
                         run_id, int(binding["run"]["driving_generation"]), "m3-terminal-crash")
        crashed = steer(terminal_args)
        check(crashed["disposition"] == "committed", crashed)
        admin.rollback()  # crash before commit
        after_rollback = count_rows(owner, "runs")
        check(after_rollback == runs_before, ("rollback left a successor run", runs_before, after_rollback))
        committed = steer(terminal_args)
        check(committed["disposition"] == "committed", committed)
        successor = committed["emitted"][0]
        check(successor != run_id, "terminal steer did not create successor")
        admin.commit()
        after_commit = count_rows(owner, "runs")
        check(after_commit == runs_before + 1, ("crash retry created wrong run count", runs_before, after_commit))
        replayed = steer(terminal_args)
        check(replayed == committed, "post-commit response loss did not exact replay")
        admin.commit()
        after_replay = count_rows(owner, "runs")
        check(after_replay == runs_before + 1, ("exact replay duplicated successor", runs_before, after_replay))
    finally:
        owner.close()
        admin.close()
    print("[passed] m3_v27_crash_windows_cross_window_replay")

def test_static_joint_boundaries():
    worker_text = (ROOT / "v27/runtime/worker.py").read_text(encoding="utf-8")
    steer_start = worker_text.index("    def steer(")
    steer_body = worker_text[steer_start:worker_text.index("    def respond(", steer_start)]
    check(steer_body.index("run_terminal_barrier") < steer_body.index("session_steer"),
          "terminal successor command is not preceded by the barrier")
    host_worker = (ROOT / "v24/host/worker.py").read_text(encoding="utf-8")
    idle = host_worker.index("self.db.assert_all_idle()", host_worker.index("dispatch_started"))
    send = host_worker.index("partial(self.adapter.send", idle)
    check(idle < send, "external model send is not preceded by IDLE transaction proof")
    for path in (ROOT / "v27/runtime/worker.py", ROOT / "v27/ui_adapter.py",
                 ROOT / "v27/adapters/v24_commands.py", ROOT / "v27/adapters/v24_queries.py",
                 ROOT / "v27/adapters/v24_driver.py"):
        text = path.read_text(encoding="utf-8")
        check("psycopg" not in text and "SELECT " not in text and "INSERT " not in text,
              f"{path} exposes SQL authority")
    print("[passed] m3_v27_static_joint_boundaries")


def main():
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked(*args, **kwargs):
        raise RuntimeError("network blocked by M3 joint gate")

    socket.create_connection = blocked
    urllib.request.urlopen = blocked
    try:
        with server_helper_scope(), setup_db() as fixture, tempfile.TemporaryDirectory(prefix="v24-m3-v27-") as td:
            test_v27_runtime_joint_behaviors(fixture, Path(td))
            test_terminal_barrier_failure_blocks_successor(fixture, Path(td))
            test_typed_sql_crash_windows_and_cross_window_replay(fixture)
        test_static_joint_boundaries()
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print("[passed] v24 kernel M3/V27 joint contract")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
