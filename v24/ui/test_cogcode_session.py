"""Real V24 agent session with the cogcode tool family.

This gate uses AgentRuntime + PostgreSQL + the actual PluginDispatcher and
plugin subprocess.  A scripted provider calls cogcode_skeleton and
cogcode_analyze; the test verifies pins, provider tool projection, physical
dispatch, journal pairs and durable effects.  A second scope crashes after
dispatch_started and proves lease recovery settles the tool effect as unknown
without re-running it.
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from psycopg2 import connect  # noqa: E402
from v24.host.canonical import compact_json  # noqa: E402
from v24.host.journal import EVENT_TYPES  # noqa: E402
from v24.host.tool_results import join_content  # noqa: E402
from v24.host.worker import HostCrash, HostWorker  # noqa: E402
from v24.s1 import setup_db as setup_module  # noqa: E402
from v24.ui import catalog  # noqa: E402
from v24.ui.control import AgentRuntime  # noqa: E402
from v24.ui.fake import ScriptedUiAdapter  # noqa: E402

FAILED: list[str] = []
CHECKS = 0


def check(condition, message="check failed"):
    global CHECKS
    if not condition:
        raise AssertionError(message)
    CHECKS += 1


def equal(actual, expected, message=""):
    if actual != expected:
        raise AssertionError(f"{message}: expected {expected!r}, got {actual!r}")
    check(True)


def case(name, fn):
    try:
        fn()
    except Exception as exc:  # noqa: BLE001
        import traceback
        FAILED.append(name)
        print(f"[FAIL] {name}: {type(exc).__name__}: {exc}")
        traceback.print_exc()
    else:
        print(f"[ok] {name}")


def _temp_env(db, work: Path):
    root = work.resolve()
    for name in ("workspace", "spawn", "spill", "skills"):
        (root / name).mkdir(exist_ok=True)
    return type("CogcodeSessionEnv", (), {
        "repo_root": ROOT,
        "data_dir": root,
        "db_name": db.name,
        "socket_dir": Path("/tmp"),
        "port": 0,
        "maintenance_dsn": db.maintenance_dsn,
        "admin_dsn": db.role_dsn("admin"),
        "service_dsn": db.role_dsn("service"),
        "journal_path": root / "journal.jsonl",
        "spawn_dir": root / "spawn",
        "workspace_root": root / "workspace",
        "spill_root": root / "spill",
        "skills_root": root / "skills",
    })()


def _popen_without_uv(real):
    def popen(cmd, *args, **kwargs):
        if isinstance(cmd, list) and cmd[:2] == ["uv", "run"]:
            cmd = [sys.executable, *cmd[3:]]
        return real(cmd, *args, **kwargs)
    return popen


IR = {
    "schema_version": 1,
    "skeleton_key": "session-smoke",
    "modules": [{
        "module": "task_system.priority",
        "path": "src/task_system/priority.py",
        "stub_path": "skeleton/task_system/priority.pyi",
        "symbols": [{
            "symbol_key": "task_system.priority:prioritize:function",
            "kind": "function",
            "qualname": "prioritize",
            "params": [{"name": "now", "kind": "keyword_only",
                        "annotation": "int", "default": "REQUIRED"}],
            "returns": "int",
        }],
    }],
}

SOURCE = '''"""Priority slice source for the live session."""


def prioritize(*, now: int) -> int:
    return now + 1
'''

PATCH = ("--- /dev/null\n+++ b/notes/out.txt\n@@ -0,0 +1 @@\n+patched\n")


def _families(rt, scope):
    return rt._families(scope, "cogcode")


def _effect_output(effect):
    content = (effect.get("outcome", {}).get("body", {})
               .get("result", {}).get("output", {}).get("content"))
    if not isinstance(content, list):
        return None
    return join_content(content)


def test_session(db, work) -> None:
    env = _temp_env(db, work)
    workspace = env.workspace_root
    (workspace / "src" / "task_system").mkdir(parents=True)
    (workspace / "src" / "task_system" / "priority.py").write_text(SOURCE)
    adapter = ScriptedUiAdapter([
        {"kind": "tool", "id": "call_skel", "key": "cogcode_skeleton",
         "args": {"ir": IR}},
        {"kind": "tool", "id": "call_ast", "key": "cogcode_analyze",
         "args": {"paths": ["src/task_system/priority.py"]}},
        {"kind": "final", "text": "cogcode session done"},
    ])
    adapter.body_byte_ceiling = catalog.LEGACY_UI_LIMITS.body_byte_ceiling
    rt = AgentRuntime(env, mode="fake", adapter=adapter)
    try:
        realm = "cogcode-live-" + uuid.uuid4().hex[:8]
        scope = rt.create_scope(realm)
        families = _families(rt, scope)
        equal([family.identity for family in families],
              ["v24.ui.cogcode_tools", "v24.ui.pi_tools",
               "v24.ui.rp_tools"])
        installs = rt.install_tools(scope, families)
        equal(len(installs), 3)
        owner = rt.fiber_for(scope, "v24.ui.pi_tools")
        run, _ = rt.start_run(
            scope, owner, [{"role": "user", "content": "run cogcode checks"}],
            toolset="cogcode", key="cogcode-live-" + uuid.uuid4().hex)
        pins = rt.db.host_run_pins(run, None, 64).get("items", [])
        pin_keys = {item["key"] for item in pins}
        expected_keys = set(catalog.toolset_keys("cogcode", families))
        equal(len(expected_keys), 6)
        equal(pin_keys, expected_keys)
        check("cogcode_skeleton" in pin_keys and "cogcode_analyze" in pin_keys)

        timeline = []
        report = rt.drive(scope, on_effect=timeline.append)
        if report.status != "completed":
            print("[debug] report", report, flush=True)
            print("[debug] state", json.dumps(rt.run_state(run, 0), default=str)[:4000], flush=True)
            print("[debug] effects", [(e.get("kind"), e.get("status"), json.dumps(e.get("outcome"), default=str)[:500]) for e in timeline], flush=True)
            print("[debug] journal", [(r.get("event_type"), r.get("effect_id")) for r in rt.journal.records[-12:]], flush=True)
            for e in timeline:
                if e.get("kind") == "model_call" and e.get("status") == "failed":
                    ident = str(e.get("effect_id"))
                    for r in rt.journal.records:
                        if str(r.get("effect_id")) == ident:
                            print("[debug] model journal", json.dumps(r, default=str)[:2500], flush=True)
                    print("[debug] db effect", json.dumps(rt.db.host_effect(ident), default=str)[:2500], flush=True)
        equal(report.status, "completed")
        equal(report.final_text, "cogcode session done")
        equal(len(adapter.calls), 3, "provider calls")
        bodies = [item if isinstance(item, dict) else json.loads(item)
                  for item in adapter.calls]
        for body in bodies:
            names = {tool["function"]["name"] for tool in body["tools"]}
            equal(names, pin_keys, "provider tool projection")
        equal({tool["function"]["name"] for tool in bodies[0]["tools"]},
              pin_keys)
        # Two tool effects and three model effects are durable.
        tools = [effect for effect in timeline if effect.get("kind") == "tool_call"]
        equal(len(tools), 2, "tool effects")
        equal(len(timeline), 5, "model + tool effects")
        outputs = [_effect_output(effect) for effect in tools]
        check(any(output and '"status":"pass"' in output for output in outputs),
              outputs)
        check(any(output and '"mode":"cpython_only"' in output for output in outputs),
              outputs)
        check(all(effect.get("status") == "succeeded" for effect in tools),
              [(effect.get("effect_id"), effect.get("status")) for effect in tools])
        # Host dispatch really invoked the plugin subprocess: the journal has
        # one dispatch_started and one matching dispatch_finished per tool.
        rows = [json.loads(line) for line in
                env.journal_path.read_text().splitlines()]
        equal(rows, list(rt.journal.records))
        check({row["event_type"] for row in rows} <= EVENT_TYPES,
              {row["event_type"] for row in rows})
        starts = [row for row in rows if row["event_type"] == "dispatch_started"]
        finishes = [row for row in rows if row["event_type"] == "dispatch_finished"]
        equal(len(starts), len(finishes))
        check(len(starts) >= 2)
        for start in starts:
            matches = [row for row in finishes
                       if row["effect_id"] == start["effect_id"]
                       and row["claim"] == start["claim"]]
            equal(len(matches), 1)
            check(matches[0]["seq"] > start["seq"])
        # Installed artifacts are the actual plugin family.
        installs_rows = rt.db.host_scope_installs(scope, None, 64).get("items", [])
        equal(len(installs_rows), 3)
        check(all(row.get("install_id") for row in installs_rows))
        state = rt.run_state(run, 0)["run"]
        equal(state["status"], "completed")
        equal(state["result"]["final_text"], "cogcode session done")
        print(f"[case] live session: pins={len(pin_keys)}; provider_calls={len(adapter.calls)}; "
              f"effects={len(timeline)}; tools={len(tools)}", flush=True)

        # Failure recovery on a fresh scope: crash after dispatch_started,
        # expire the lease, recover to unknown, never re-run the subprocess.
        crash_scope = rt.create_scope("cogcode-crash-" + uuid.uuid4().hex[:8])
        crash_families = _families(rt, crash_scope)
        rt.install_tools(crash_scope, crash_families)
        crash_adapter = ScriptedUiAdapter([
            {"kind": "tool", "id": "call_crash", "key": "cogcode_analyze",
             "args": {"paths": ["src/task_system/priority.py"]}},
        ])
        rt.adapter = rt.worker.adapter = crash_adapter
        crash_run, _ = rt.start_run(
            crash_scope, rt.fiber_for(crash_scope, "v24.ui.pi_tools"),
            [{"role": "user", "content": "crash recovery"}],
            toolset="cogcode",
            key="cogcode-crash-" + uuid.uuid4().hex)
        rt.worker.run_once(crash_scope)  # settle the model and emit tool claim
        crash_worker = HostWorker(
            rt.db, rt.journal, adapter=crash_adapter,
            tool_handler=rt.dispatcher.tool_handler,
            resource_handler=rt.dispatcher.resource_handler,
            default_lease_ms=1, crash_after="started")
        with patch("v24.host.line_json.run",
                   side_effect=AssertionError("crash window spawned a tool")):
            try:
                crash_worker.run_once(crash_scope)
            except HostCrash as exc:
                equal(str(exc), "scripted crash after dispatch_started")
            else:
                raise AssertionError("missing scripted crash")
        effects = rt.db.host_run_effects(crash_run, None, None, 64)["items"]
        claimed = next(effect for effect in effects
                       if effect["kind"] == "tool_call")
        ident = str(claimed["effect_id"])
        check(claimed["status"] == "claimed")
        check(rt.journal.has("dispatch_started", ident))
        check(not rt.journal.has("dispatch_finished", ident))
        deadline = time.monotonic() + 3
        while rt.db.remaining_lease_ms(claimed["lease_until"]) > 0:
            check(time.monotonic() < deadline, "one-ms crash lease did not expire")
            time.sleep(0.005)
        recovery = HostWorker(
            rt.db, rt.journal, adapter=crash_adapter,
            tool_handler=rt.dispatcher.tool_handler,
            resource_handler=rt.dispatcher.resource_handler,
            default_lease_ms=1)
        recovery.run_once(crash_scope)
        terminal = rt.db.host_effect(ident)["effect"]
        equal(terminal["status"], "unknown")
        equal(rt.run_state(crash_run, 0)["run"]["status"], "blocked_unknown")
        print("[case] failure recovery: crash after dispatch_started -> claimed; "
              "lease expiry -> unknown; tool not re-run", flush=True)
    finally:
        rt.close()
    return env


def test_data_session(db, work) -> None:
    env = _temp_env(db, work)
    (env.workspace_root / "data").mkdir()
    (env.workspace_root / "data" / "sales.csv").write_text(
        "id,amount\n1,10\n2,20\n3,30\n")
    adapter = ScriptedUiAdapter([
        {"kind": "tool", "id": "d_reg", "key": "cogcode_data_register",
         "args": {"run_id": "d1", "source": "range(5)", "view": "src"}},
        {"kind": "tool", "id": "d_q", "key": "cogcode_data_query",
         "args": {"run_id": "d1", "sql": "SELECT count(*) AS n FROM src",
                  "view": "cnt"}},
        {"kind": "tool", "id": "d_list", "key": "cogcode_data_list",
         "args": {"run_id": "d1"}},
        {"kind": "final", "text": "data done"},
    ])
    adapter.body_byte_ceiling = catalog.LEGACY_UI_LIMITS.body_byte_ceiling
    previous = os.environ.get("V24_SPILL_ROOT")
    os.environ["V24_SPILL_ROOT"] = str(env.spill_root)
    rt = AgentRuntime(env, mode="fake", adapter=adapter)
    try:
        realm = "cogcode-data-" + uuid.uuid4().hex[:8]
        scope = rt.create_scope(realm)
        families = rt._families(scope, "cogcode_data")
        equal([family.identity for family in families],
              ["v24.ui.cogcode_data_tools", "v24.ui.pi_tools",
               "v24.ui.rp_tools"])
        rt.install_tools(scope, families)
        run, _ = rt.start_run(
            scope, rt.fiber_for(scope, "v24.ui.pi_tools"),
            [{"role": "user", "content": "analyze data"}],
            toolset="cogcode_data",
            key="cogcode-data-" + uuid.uuid4().hex)
        pins = rt.db.host_run_pins(run, None, 64).get("items", [])
        expected = set(catalog.toolset_keys("cogcode_data", families))
        equal(len(expected), 6)
        equal({item["key"] for item in pins}, expected)
        timeline = []
        report = rt.drive(scope, on_effect=timeline.append)
        equal(report.status, "completed")
        equal(report.final_text, "data done")
        tools = [e for e in timeline if e.get("kind") == "tool_call"]
        equal(len(tools), 3)
        equal(len(timeline), 7)
        parsed = {}
        for effect in tools:
            key = (effect.get("request") or {}).get("key")
            output = _effect_output(effect)
            parsed[key] = json.loads(output) if output else {}
            equal(effect.get("status"), "succeeded")
        equal(parsed["cogcode_data_register"]["row_count"], 5)
        equal(parsed["cogcode_data_query"]["rows"], [[5]])
        equal(parsed["cogcode_data_query"]["view"], "wb.cnt")
        names = {row[1] for row in parsed["cogcode_data_list"]["rows"]}
        check({"src", "cnt"} <= names)
        rows = [json.loads(line) for line in
                env.journal_path.read_text().splitlines()]
        starts = [row for row in rows if row["event_type"] == "dispatch_started"]
        finishes = [row for row in rows if row["event_type"] == "dispatch_finished"]
        equal(len(starts), len(finishes))
        check(len(starts) >= 3)
        for start in starts:
            matches = [row for row in finishes
                       if row["effect_id"] == start["effect_id"]
                       and row["claim"] == start["claim"]]
            equal(len(matches), 1)
        print(f"[case] data session: pins={len(pins)}; tools={len(tools)}; "
              f"effects={len(timeline)}; register_rows="
              f"{parsed['cogcode_data_register']['row_count']}", flush=True)
    finally:
        if previous is None:
            os.environ.pop("V24_SPILL_ROOT", None)
        else:
            os.environ["V24_SPILL_ROOT"] = previous
        rt.close()


def test_context_session(db, work) -> None:
    env = _temp_env(db, work)
    (env.workspace_root / "src" / "task_system").mkdir(parents=True)
    (env.workspace_root / "src" / "task_system" / "priority.py").write_text(SOURCE)
    adapter = ScriptedUiAdapter([
        {"kind": "tool", "id": "ctx_sel", "key": "manage_selection",
         "args": {"op": "add", "paths": ["src/task_system/priority.py"],
                  "expected_revision": 1}},
        {"kind": "tool", "id": "ctx_code", "key": "get_code_structure",
         "args": {}},
        {"kind": "tool", "id": "ctx_view", "key": "workspace_context",
         "args": {"include": ["prompt", "selection", "code", "tokens"]}},
        {"kind": "final", "text": "context done"},
    ])
    adapter.body_byte_ceiling = catalog.REAL_UI_LIMITS.body_byte_ceiling
    previous = os.environ.get("V24_CONTEXT_ROOT")
    rt = AgentRuntime(env, mode="fake", adapter=adapter)
    try:
        realm = "cogcode-context-" + uuid.uuid4().hex[:8]
        scope = rt.create_scope(realm)
        context_root = env.data_dir / "context" / scope
        context_root.mkdir(mode=0o700, parents=True)
        os.environ["V24_CONTEXT_ROOT"] = str(context_root)
        families = rt._families(scope, "cogcode_context")
        equal([family.identity for family in families],
              ["v24.ui.context_tools", "v24.ui.pi_tools",
               "v24.ui.rp_tools"])
        rt.install_tools(scope, families)
        run, _ = rt.start_run(
            scope, rt.fiber_for(scope, "v24.ui.pi_tools"),
            [{"role": "user", "content": "build context"}],
            toolset="cogcode_context",
            key="cogcode-context-" + uuid.uuid4().hex)
        pins = rt.db.host_run_pins(run, None, 64).get("items", [])
        expected = set(catalog.toolset_keys("cogcode_context", families))
        equal(len(expected), 6)
        equal({item["key"] for item in pins}, expected)
        timeline = []
        report = rt.drive(scope, on_effect=timeline.append)
        equal(report.status, "completed")
        equal(report.final_text, "context done")
        tools = [e for e in timeline if e.get("kind") == "tool_call"]
        equal(len(tools), 3)
        equal(len(timeline), 7)
        parsed = {}
        for effect in tools:
            key = (effect.get("request") or {}).get("key")
            output = _effect_output(effect)
            parsed[key] = json.loads(output) if output else {}
            equal(effect.get("status"), "succeeded")
        equal(parsed["manage_selection"]["revision"], 2)
        equal(parsed["manage_selection"]["entry_count"], 1)
        check(any(item["qualname"] == "prioritize"
                  for item in parsed["get_code_structure"]["symbols"]))
        check(parsed["workspace_context"]["context_id"])
        check(parsed["workspace_context"]["token_estimate"] >= 1)
        check((context_root / "selection.json").is_file())
        check((context_root / "codemap.json").is_file())
        rows = [json.loads(line) for line in
                env.journal_path.read_text().splitlines()]
        starts = [row for row in rows if row["event_type"] == "dispatch_started"]
        finishes = [row for row in rows if row["event_type"] == "dispatch_finished"]
        equal(len(starts), len(finishes))
        for start in starts:
            matches = [row for row in finishes
                       if row["effect_id"] == start["effect_id"]
                       and row["claim"] == start["claim"]]
            equal(len(matches), 1)
        print(f"[case] context session: pins={len(pins)}; tools={len(tools)}; "
              f"effects={len(timeline)}; revision="
              f"{parsed['manage_selection']['revision']}", flush=True)
    finally:
        if previous is None:
            os.environ.pop("V24_CONTEXT_ROOT", None)
        else:
            os.environ["V24_CONTEXT_ROOT"] = previous
        rt.close()


def main() -> int:
    real_popen = setup_module.subprocess.Popen
    with patch.object(setup_module.subprocess, "Popen",
                      _popen_without_uv(real_popen)):
        with setup_module.setup_db() as db, tempfile.TemporaryDirectory(
                prefix="v24-cogcode-session-") as temp:
            work = Path(temp)
            case("live_session_and_recovery", lambda: test_session(db, work))
            data_work = work / "data-case"
            data_work.mkdir(mode=0o700)
            case("data_session", lambda: test_data_session(db, data_work))
            context_work = work / "context-case"
            context_work.mkdir(mode=0o700)
            case("context_session", lambda: test_context_session(db, context_work))
    if FAILED:
        print(f"[failed] v24 cogcode session; checks={CHECKS}; "
              f"failed={len(FAILED)}: {', '.join(FAILED)}")
        return 1
    print(f"[passed] v24 cogcode session; checks={CHECKS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
