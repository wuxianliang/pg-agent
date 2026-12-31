#!/usr/bin/env python3
"""V29 G8-A A1-start gate: local provisioning, start/snapshot DTO, replay.

Run with ``uv run --frozen python v29/tests/test_g8_local_control.py``.
Exit code 0 means every case passed.  The live half uses a disposable scratch
PostgreSQL cluster with the frozen ``g4v2`` profile, the real
``SqlSessionPort``/``SessionAPI``, the real ``CordisSqlDriver`` and the
socket-free fake provider gateway.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.cordis.sql_port_boundary import TRANSACTION_STATUS_IDLE, transaction_status
from v29.runtime.gateway import FakeProviderGateway
from v29.runtime.local_agent import (
    CLAIM_OWNER,
    MODEL_CONTRACT_VERSION,
    MODEL_SLOT,
    PROFILE,
    REQUIRED_VERSIONS,
    RUNNER_REQUIRES,
    RUN_BUDGET,
    TOOL_CODE_STRUCTURE_SLOT,
    TOOL_READ_FILE_SLOT,
    TOOLS_CONTRACT_VERSION,
    FIXTURE_TEXT,
    FakeModelScript,
    LocalAgent,
    LocalAgentError,
    build_fake_gateway,
    fake_tool_handlers,
    provision,
)
from v29.runtime.local_control import (
    CONTROL_VERSION,
    DISPOSITIONS,
    ERROR_CODES,
    SNAPSHOT_KEYS,
    START_KEYS,
    LocalControl,
)
from v29.runtime.session import derive_session_id
import v29.migrations as migrations

CASES = 0
LOCAL_MODULES = (
    "v29/runtime/local_agent.py",
    "v29/runtime/local_control.py",
    "v29/runtime/local_cli.py",
)
FORBIDDEN_IMPORT_ROOTS = frozenset({
    "socket", "ssl", "http", "urllib", "aiohttp", "requests", "httpx",
    "psycopg", "psycopg2", "pgembed", "duckdb", "sqlite3",
    "anthropic", "openai", "litellm", "subprocess",
})
TEST_IMPORT_MARKERS = ("v29.tests", "v29/tests", "cordis_b5_fixture")
AUTHORITY_WRITE_PATTERN = re.compile(
    r"(?is)\b(insert\s+into|update|delete\s+from|truncate|alter\s+table)\s+v29_"
)
START_OK_KEYS = frozenset({
    "v", "ok", "disposition", "session_id", "run_id", "generation", "status", "wake",
})
ERROR_KEYS = frozenset({"v", "ok", "disposition", "error"})
SNAPSHOT_OK_KEYS = frozenset({
    "v", "ok", "disposition", "session_id", "run_id", "generation", "status",
    "terminal", "blocked_unknown", "cancel_requested", "remaining_steps",
    "steps_settled", "effects", "result",
})
EFFECT_KEYS = frozenset({
    "total", "model", "tool", "settled", "ready", "claimed",
    "succeeded", "failed", "unknown", "cancelled",
})


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


# ---------------------------------------------------------------------------
# static surface
# ---------------------------------------------------------------------------


def _module_tree(relative: str) -> ast.Module:
    return ast.parse((ROOT / relative).read_text(encoding="utf-8"), filename=relative)


def _imported_roots(tree: ast.Module) -> set[str]:
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".", 1)[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            roots.add(node.module.split(".", 1)[0])
    return roots


def _imported_modules(tree: ast.Module) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def _static() -> None:
    check(PROFILE == "g4v2", "A1 offline profile is g4v2, never the sparse g4 chain")
    check(REQUIRED_VERSIONS == migrations.G4V2_REQUIRED_VERSIONS,
          "A1 required versions equal the frozen g4v2 chain")
    check(12 in REQUIRED_VERSIONS and 9 in REQUIRED_VERSIONS,
          "g4v2 carries advance_v2 (12) and session_refresh_run (9)")
    check(dict(RUN_BUDGET) == {"steps": 8}, "frozen run budget is exactly {'steps': 8}")
    check(RUNNER_REQUIRES == (MODEL_SLOT, TOOL_READ_FILE_SLOT, TOOL_CODE_STRUCTURE_SLOT),
          "runner requires exactly the model slot and both pinned tool slots")
    check(MODEL_SLOT == "slot:model:main", "model slot key is frozen")
    check(TOOL_READ_FILE_SLOT == "slot:tools:repo_read_file", "read_file slot key is frozen")
    check(TOOL_CODE_STRUCTURE_SLOT == "slot:tools:repo_get_code_structure",
          "get_code_structure slot key is frozen")
    check(MODEL_CONTRACT_VERSION == "g4-model-v1" and TOOLS_CONTRACT_VERSION == "g4-tools-v1",
          "A1 contribution contract versions are the frozen G4 ones")
    check(CLAIM_OWNER == "g8-local-worker", "claim owner is the frozen local worker identity")
    check(not any(ord(char) < 0x20 for char in FIXTURE_TEXT),
          "offline fixture text avoids control characters whose canonical escaping "
          "differs between the Python and SQL encoders")

    for relative in LOCAL_MODULES:
        source = (ROOT / relative).read_text(encoding="utf-8")
        tree = _module_tree(relative)
        roots = _imported_roots(tree)
        modules = _imported_modules(tree)
        check(not (roots & FORBIDDEN_IMPORT_ROOTS),
              relative + " imports no database/network/provider/process root")
        check(not any(marker in module for module in modules for marker in TEST_IMPORT_MARKERS),
              relative + " imports no test module")
        check("cordis_b5_fixture" not in source, relative + " does not reference the test fixture")
        check(AUTHORITY_WRITE_PATTERN.search(source) is None,
              relative + " issues no direct authority-table write")
        check("insert into v29_" not in source.lower(), relative + " has no literal authority insert")
        check("run_barrier=true" not in source.lower().replace(" ", ""),
              relative + " never enables the terminal barrier")

    control_source = (ROOT / "v29/runtime/local_control.py").read_text(encoding="utf-8")
    check("def start(" in control_source and "def snapshot(" in control_source,
          "local control owns start and snapshot")
    check("def drive(" not in control_source,
          "local control does not expose a drive verb")
    cli_source = (ROOT / "v29/runtime/local_cli.py").read_text(encoding="utf-8")
    check('"--offline"' in cli_source, "local CLI requires the explicit --offline flag")
    check("EXIT_PRECONDITION = 2" in cli_source, "local CLI keeps the precondition exit code 2")
    check("EXIT_OK = 0" in cli_source, "local CLI keeps the success exit code 0")

    check(START_KEYS == frozenset({"v", "principal", "client_session_key", "request_key", "text"}),
          "start DTO keys are closed to the five documented fields")
    check(SNAPSHOT_KEYS == frozenset({"v", "principal", "session_id", "run_id", "generation"}),
          "snapshot DTO keys are closed to principal/session/run/generation")
    check(DISPOSITIONS == frozenset({"committed", "replay", "conflict", "stale", "invalid", "unknown"}),
          "control dispositions reuse the frozen G4 vocabulary")
    check({"invalid_args", "request_conflict", "not_found_or_denied", "stale_generation"}
          <= ERROR_CODES, "control error codes cover the required refusals")
    check(CONTROL_VERSION == 1, "control DTO version is 1")


class _NoCluster:
    def connect(self, login: str | None = None) -> Any:
        raise AssertionError("provision must refuse the sparse g4 profile before connecting")


def _static_refusals() -> None:
    for profile in ("g4", "g1", "g2", "g4r", "g5"):
        try:
            provision(_NoCluster(), profile=profile)
        except ValueError:
            pass
        else:
            raise AssertionError(f"provision accepted unsupported profile {profile}")
    check(True, "provision refuses every non-g4v2 profile before touching the database")


# ---------------------------------------------------------------------------
# live fixture helpers
# ---------------------------------------------------------------------------


def _rows(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            rows = [] if cursor.description is None else cursor.fetchall()
    finally:
        connection.rollback()
    return [tuple(row) for row in rows]


def _one(connection: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    rows = _rows(connection, sql, params)
    if len(rows) != 1:
        raise AssertionError(f"expected one row, saw {len(rows)}")
    return rows[0]


def _run_count(admin: Any) -> int:
    return int(_one(admin, "SELECT count(*) FROM v29_cordis.runs")[0])


def _effect_rows(admin: Any, run_id: str) -> list[list[Any]]:
    return [
        list(row) for row in _rows(
            admin,
            "SELECT effect_id::text, kind, status, attempt, fence, input, outcome, settled_at "
            "FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind IN ('model_call','tool_call') "
            "ORDER BY created_at, effect_id",
            (str(run_id),),
        )
    ]


def _run_row(admin: Any, run_id: str) -> dict[str, Any]:
    row = _one(
        admin,
        "SELECT status, revision, remaining_steps, result, driving_generation "
        "FROM v29_cordis.runs WHERE run_id=%s::uuid",
        (str(run_id),),
    )
    return {
        "status": row[0], "revision": int(row[1]), "remaining_steps": int(row[2]),
        "result": row[3], "generation": int(row[4]),
    }


class RecordingModel(FakeModelScript):
    """Fake model that also records the authoritative dispatch contexts."""

    def __init__(self) -> None:
        super().__init__()
        self.contexts: list[dict[str, Any]] = []

    def __call__(self, dispatch: Any, context: Any) -> dict[str, Any]:
        self.contexts.append(dict(context))
        return super().__call__(dispatch, context)


def _start_request(principal: str, *, client_key: str, request_key: str,
                   text: str = "inspect the synthetic fixture") -> dict[str, Any]:
    return {
        "v": 1, "principal": principal, "client_session_key": client_key,
        "request_key": request_key, "text": text,
    }


def _snapshot_request(principal: str, *, session_id: str, run_id: str,
                      generation: int) -> dict[str, Any]:
    return {
        "v": 1, "principal": principal, "session_id": session_id,
        "run_id": run_id, "generation": generation,
    }


# ---------------------------------------------------------------------------
# live gate
# ---------------------------------------------------------------------------


def _live() -> None:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g8-local-control")
    agent: LocalAgent | None = None
    try:
        provisioned = provision(cluster)
        check(tuple(provisioned.applied) == migrations.G4V2_REQUIRED_VERSIONS,
              "provisioning applied the exact frozen g4v2 chain")
        check([provisioned.loader.group, provisioned.runtime.group,
               provisioned.operator.group, provisioned.observer.group]
              == ["v29_loader_admin", "v29_runtime", "v29_operator", "v29_readonly"],
              "loader/runtime/operator/readonly logins were created")
        memberships = _one(
            provisioned.admin,
            "SELECT string_agg(DISTINCT grp.rolname::text, ','), count(*) "
            "FROM pg_auth_members m "
            "JOIN pg_roles member ON member.oid=m.member "
            "JOIN pg_roles grp ON grp.oid=m.roleid "
            "WHERE member.rolname = ANY(%s::text[])",
            ([provisioned.runtime.login, provisioned.loader.login],),
        )
        check(int(memberships[1]) == 2, "each local login keeps exactly one direct membership")
        runtime_start_allowed = _one(
            provisioned.admin,
            "SELECT has_function_privilege(%s, 'v29_cordis.session_start(bytea)', 'EXECUTE')",
            (provisioned.runtime.login,),
        )[0]
        readonly_start_denied = _one(
            provisioned.admin,
            "SELECT has_function_privilege(%s, 'v29_cordis.session_start(bytea)', 'EXECUTE')",
            (provisioned.observer.login,),
        )[0]
        check(runtime_start_allowed is True, "runtime login can execute session_start")
        check(readonly_start_denied is False, "readonly observer cannot execute session_start")
        runner_owner = _one(
            provisioned.admin,
            "SELECT f.want_on, e.state FROM v29_cordis.fibers f "
            "JOIN v29_cordis.episodes e ON e.episode_id=f.current_episode_id "
            "WHERE f.fiber_id=%s::uuid",
            (provisioned.runner_fiber_id,),
        )
        check(runner_owner[0] is True and runner_owner[1] == "active",
              "runner fiber is the active owner used by the frozen catalog")

        script = RecordingModel()
        agent = LocalAgent(provisioned, gateway=build_fake_gateway(script))
        check(getattr(agent.worker, "harness_opt_in", False) is False,
              "A1 worker runs without the R2 harness opt-in")
        check(getattr(agent.worker, "effect_lanes", None) is None,
              "A1 worker runs with no effect-lane resolver")
        check(getattr(agent.worker, "settlement_projection", None) is None,
              "A1 worker runs without a settlement projection")
        check(agent.driver.claim_owner == CLAIM_OWNER, "driver claims with the local worker identity")
        check(agent.driver.connection is not agent.driver.observer,
              "driver writer and observer are distinct connections")

        principal = provisioned.runtime.login
        control = LocalControl(agent, authorized_principals=(principal,))
        check(control.authorized_principals == frozenset({principal}),
              "control authorizes exactly one local principal")

        # ---- invalid budget/catalog shapes: invalid_args, zero run/wake/egress
        runs_before = _run_count(provisioned.admin)
        widened_budget = agent.session_api.start(
            principal=principal, client_session_key="g8-bad-budget",
            request_key="g8-bad-budget-start", input={"text": "x"},
            budget={"steps": 8, "tokens": 64},
            catalog={"owner_fiber_id": provisioned.runner_fiber_id},
        )
        check(not widened_budget["ok"] and widened_budget["error"]["code"] == "invalid_args",
              "widened budget keys are rejected with invalid_args by the start authority")
        widened_catalog = agent.session_api.start(
            principal=principal, client_session_key="g8-bad-catalog",
            request_key="g8-bad-catalog-start", input={"text": "x"},
            budget={"steps": 8},
            catalog={"owner_fiber_id": provisioned.runner_fiber_id, "model": "deepseek-flash"},
        )
        check(not widened_catalog["ok"] and widened_catalog["error"]["code"] == "invalid_args",
              "catalog keys beyond owner_fiber_id are rejected with invalid_args")
        control_budget = control.start({
            "v": 1, "principal": principal, "client_session_key": "g8-bad-control-budget",
            "request_key": "g8-bad-control-budget", "text": "x",
            "budget": {"steps": 8, "tokens": 64},
        })
        check(control_budget["ok"] is False and control_budget["disposition"] == "invalid"
              and control_budget["error"]["code"] == "invalid_args",
              "control refuses a caller-supplied budget with invalid_args")
        control_catalog = control.start({
            "v": 1, "principal": principal, "client_session_key": "g8-bad-control-catalog",
            "request_key": "g8-bad-control-catalog", "text": "x",
            "catalog": {"owner_fiber_id": provisioned.runner_fiber_id},
        })
        check(control_catalog["ok"] is False and control_catalog["error"]["code"] == "invalid_args",
              "control refuses a caller-supplied catalog with invalid_args")
        check(_run_count(provisioned.admin) == runs_before,
              "invalid budget/catalog created zero runs")
        check(agent.gateway.send_count == 0 and agent.gateway.started == [],
              "invalid budget/catalog produced zero provider dispatch")
        check(control.wake_log == [] and control.pending_wakes == (),
              "invalid budget/catalog produced zero wake")
        check(agent.start_calls == 0,
              "invalid control requests never reached the agent start path")

        # ---- one legal start commits exactly one run
        client_key = "g8-client-main"
        request_key = "g8-start-main"
        request = _start_request(principal, client_key=client_key, request_key=request_key)
        start = control.start(dict(request))
        check(set(start) == START_OK_KEYS, "start DTO exposes exactly the documented fields")
        check(start["ok"] is True and start["disposition"] == "committed",
              "legal start commits")
        check(start["session_id"] == derive_session_id(principal, client_key),
              "start session id is the deterministic principal/client-key UUIDv5")
        check(start["generation"] == 1 and start["status"] == "running",
              "start reports the initial generation and running status")
        check(start["wake"] == "enqueued", "the first commit enqueues one wake hint")
        check(control.pending_wakes == (start["run_id"],), "exactly one wake per committed run")
        check(len(control.wake_log) == 1, "wake audit records one entry")
        check(_run_count(provisioned.admin) == 1, "one legal start produced exactly one run")
        run_id = start["run_id"]
        effects = _effect_rows(provisioned.admin, run_id)
        check(len(effects) == 1 and effects[0][1] == "model_call" and effects[0][2] == "ready",
              "the committed run has exactly one ready model effect")
        pins = _rows(
            provisioned.admin,
            "SELECT key FROM v29_cordis.pins WHERE consumer_run_id=%s::uuid ORDER BY key",
            (run_id,),
        )
        check([row[0] for row in pins] == sorted(RUNNER_REQUIRES),
              "the run pins exactly the model slot and both tool slots")

        # ---- GET snapshot never drives/claims/starts
        run_before = _run_row(provisioned.admin, run_id)
        effect_before = effects[0]
        snapshot = control.snapshot(_snapshot_request(
            principal, session_id=start["session_id"], run_id=run_id, generation=1))
        check(set(snapshot) == SNAPSHOT_OK_KEYS, "snapshot DTO exposes exactly the documented fields")
        check(snapshot["ok"] is True and snapshot["disposition"] == "committed",
              "authorized snapshot succeeds")
        check(snapshot["status"] == "running" and snapshot["terminal"] is False,
              "snapshot reports the authoritative running status")
        check(set(snapshot["effects"]) == EFFECT_KEYS, "snapshot effect counter keys are closed")
        check(snapshot["effects"]["total"] == 1 and snapshot["effects"]["model"] == 1
              and snapshot["effects"]["ready"] == 1 and snapshot["effects"]["settled"] == 0,
              "snapshot counts the ready model effect before any drive")
        check(snapshot["steps_settled"] == 0 and snapshot["remaining_steps"] == 8,
              "snapshot reports zero settled steps and the frozen remaining budget")
        run_after = _run_row(provisioned.admin, run_id)
        check(run_after == run_before, "snapshot did not change run status/revision/budget")
        effect_after = _effect_rows(provisioned.admin, run_id)[0]
        check(effect_after == effect_before, "snapshot did not claim or settle any effect")
        check(agent.drive_calls == 0 and control.drive_calls == 0,
              "snapshot never invoked the worker")
        check(agent.gateway.send_count == 0, "snapshot sent no provider request")
        check(control.pending_wakes == (run_id,), "snapshot consumed no wake")
        serialized = json.dumps(snapshot)
        check("inspect the synthetic fixture" not in serialized,
              "snapshot DTO carries no prompt text")

        stale = control.snapshot(_snapshot_request(
            principal, session_id=start["session_id"], run_id=run_id, generation=2))
        check(stale["ok"] is False and stale["disposition"] == "stale"
              and stale["error"]["code"] == "stale_generation",
              "a wrong generation snapshot is rejected as stale_generation")
        denied = control.snapshot(_snapshot_request(
            provisioned.operator.login, session_id=start["session_id"], run_id=run_id,
            generation=1))
        check(denied["ok"] is False and denied["disposition"] == "invalid"
              and denied["error"]["code"] == "not_found_or_denied",
              "an unauthorized principal cannot read the snapshot")
        foreign_session = control.snapshot(_snapshot_request(
            principal, session_id=derive_session_id(principal, "g8-other-client"),
            run_id=run_id, generation=1))
        check(foreign_session["ok"] is False
              and foreign_session["error"]["code"] == "not_found_or_denied",
              "a snapshot bound to another session is rejected")
        foreign_run = control.snapshot(_snapshot_request(
            principal, session_id=start["session_id"], run_id=str(uuid.uuid4()), generation=1))
        check(foreign_run["ok"] is False and foreign_run["error"]["code"] == "not_found_or_denied",
              "a snapshot naming an unknown run is rejected")
        malformed = control.snapshot({"v": 1, "principal": principal,
                                      "session_id": start["session_id"]})
        check(malformed["ok"] is False and malformed["error"]["code"] == "invalid_args",
              "a malformed snapshot request is rejected as invalid_args")
        check(_run_count(provisioned.admin) == 1,
              "every rejected snapshot left the run inventory unchanged")

        # ---- drive: two model effects around two real tool effects
        drives = control.run_pending()
        check(len(drives) == 1 and drives[0]["ok"] is True,
              "the single pending wake drove exactly one run")
        check(drives[0]["status"] == "terminal_success" and drives[0]["terminal"] is True,
              "the offline model/tool loop reaches terminal_success")
        check(drives[0]["steps"] == 4, "the loop settled four effects (model, tool, tool, model)")
        check(control.pending_wakes == (), "the wake hint was consumed exactly once")
        check(agent.drive_calls == 1, "the control invoked the worker once")
        check(agent.gateway.send_count == 4, "four provider dispatches crossed the gateway")
        check(script.calls == 2, "the fake model ran two rounds")

        final_run = _run_row(provisioned.admin, run_id)
        check(final_run["status"] == "terminal_success", "authority records terminal_success")
        check(isinstance(final_run["result"], dict) and final_run["result"].get("reason") == "final",
              "authority records the explicit final reason")
        effects = _effect_rows(provisioned.admin, run_id)
        check(len(effects) == 4, "authority records four model/tool effects")
        model_effects = [row for row in effects if row[1] == "model_call"]
        tool_effects = [row for row in effects if row[1] == "tool_call"]
        check(len(model_effects) == 2 and len(tool_effects) == 2,
              "two model effects bracket two tool effects")
        check(all(row[2] == "succeeded" for row in effects),
              "every model and tool effect settled as succeeded")
        check(all(row[7] is not None for row in effects),
              "every effect carries a persisted settlement timestamp")
        tool_keys = sorted(row[5]["key"] for row in tool_effects)
        check(tool_keys == sorted((TOOL_READ_FILE_SLOT, TOOL_CODE_STRUCTURE_SLOT)),
              "the two tool effects name the two distinct pinned slots")
        call_ids = sorted(row[5]["call_id"] for row in tool_effects)
        check(len(set(call_ids)) == 2, "the two tool effects keep two distinct model call ids")
        read_outcome = next(row[6] for row in tool_effects if row[5]["key"] == TOOL_READ_FILE_SLOT)
        check(read_outcome["body"]["result"]["status"] == "ok"
              and "FixtureState" in read_outcome["body"]["result"]["output"]["text"],
              "read_file receipt carries the fixed file content")
        structure_outcome = next(
            row[6] for row in tool_effects if row[5]["key"] == TOOL_CODE_STRUCTURE_SLOT)
        symbols = structure_outcome["body"]["result"]["output"]["symbols"]
        check([item["name"] for item in symbols] == ["FixtureState", "fixtureValue"],
              "get_code_structure receipt carries the fixed symbol list")
        final_model_outcome = next(
            row[6] for row in model_effects if row[2] == "succeeded"
            and row[6]["body"]["result"]["final"] is True)
        check("final answer" in final_model_outcome["body"]["result"]["text"],
              "the final model receipt is the second, final round")
        model_inputs = [row[5] for row in model_effects]
        check(all(item["key"] == MODEL_SLOT for item in model_inputs),
              "both model effects are pinned to slot:model:main")
        check(len(script.contexts) == 2, "the model saw two authoritative dispatch contexts")
        history = script.contexts[1].get("history", [])
        tool_history = [item for item in history if item["kind"] == "tool_call"
                        and item["status"] == "succeeded"]
        check(len(tool_history) == 2,
              "the second model request carried both committed tool receipts")
        check(all(item["outcome"]["body"]["kind"] == "tool_call" for item in tool_history),
              "the tool history entries are pinned tool receipts")

        terminal_snapshot = control.snapshot(_snapshot_request(
            principal, session_id=start["session_id"], run_id=run_id, generation=1))
        check(terminal_snapshot["ok"] is True and terminal_snapshot["status"] == "terminal_success"
              and terminal_snapshot["terminal"] is True,
              "snapshot reports the committed terminal status")
        check(terminal_snapshot["effects"]["total"] == 4
              and terminal_snapshot["effects"]["settled"] == 4
              and terminal_snapshot["effects"]["succeeded"] == 4,
              "snapshot effect counters match the authority")
        check(terminal_snapshot["steps_settled"] == 4,
              "snapshot reports four settled steps")
        check(terminal_snapshot["result"] == {"reason": "final"},
              "snapshot surfaces the authoritative terminal reason")

        # ---- replay / conflict semantics
        runs_before = _run_count(provisioned.admin)
        sends_before = agent.gateway.send_count
        replay = control.start(dict(request))
        check(set(replay) == START_OK_KEYS, "replay start DTO keeps the closed shape")
        check(replay["ok"] is True and replay["disposition"] == "replay",
              "the same request_key with identical payload returns replay")
        check(replay["run_id"] == run_id and replay["session_id"] == start["session_id"],
              "replay returns the original run and session")
        check(replay["wake"] == "none", "replay enqueues no wake")
        check(len(control.wake_log) == 1 and control.pending_wakes == (),
              "replay produces no second wake")
        check(_run_count(provisioned.admin) == runs_before, "replay produced no second run")
        check(agent.gateway.send_count == sends_before, "replay produced no provider dispatch")

        conflict = control.start(_start_request(
            principal, client_key=client_key, request_key=request_key,
            text="a different payload"))
        check(set(conflict) == ERROR_KEYS, "conflict DTO uses the closed error shape")
        check(conflict["ok"] is False and conflict["disposition"] == "conflict"
              and conflict["error"]["code"] == "request_conflict",
              "the same request_key with different payload conflicts")
        check(_run_count(provisioned.admin) == runs_before, "conflict produced no second run")
        check(len(control.wake_log) == 1 and control.pending_wakes == (),
              "conflict produced no wake")
        check(agent.gateway.send_count == sends_before, "conflict produced no provider dispatch")

        session_conflict = control.start(_start_request(
            principal, client_key=client_key, request_key="g8-start-second-key"))
        check(session_conflict["ok"] is False
              and session_conflict["disposition"] == "conflict"
              and session_conflict["error"]["code"] == "session_exists",
              "a new request key for an existing client session conflicts with session_exists")
        check(_run_count(provisioned.admin) == runs_before,
              "session_exists produced no second run")
        unauthorized_start = control.start(_start_request(
            provisioned.operator.login, client_key="g8-operator-client",
            request_key="g8-operator-start"))
        check(unauthorized_start["ok"] is False
              and unauthorized_start["error"]["code"] == "not_found_or_denied",
              "an unauthorized principal cannot start a run")
        check(_run_count(provisioned.admin) == runs_before,
              "an unauthorized start produced no run")
        check(agent.start_calls == 4,
              "exactly four authorized start attempts reached the agent "
              "(commit, replay, conflict, session_exists)")

        # ---- concurrent same-key starts collapse to one run and one wake
        concurrent_request = _start_request(
            principal, client_key="g8-client-concurrent", request_key="g8-start-concurrent")
        runs_before = _run_count(provisioned.admin)
        wakes_before = len(control.wake_log)
        sends_before = agent.gateway.send_count
        outcomes: list[dict[str, Any]] = []

        def _concurrent_start() -> None:
            outcomes.append(control.start(dict(concurrent_request)))

        threads = [threading.Thread(target=_concurrent_start) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=120)
        check(len(outcomes) == 2, "both concurrent starts returned a DTO")
        check(sorted(item["disposition"] for item in outcomes) == ["committed", "replay"],
              "concurrent same-key starts resolve to one commit and one replay")
        concurrent_run = outcomes[0]["run_id"]
        check({item["run_id"] for item in outcomes} == {concurrent_run},
              "both concurrent starts name the same run")
        check(_run_count(provisioned.admin) == runs_before + 1,
              "concurrent same-key starts produced exactly one run")
        check(len(control.wake_log) == wakes_before + 1,
              "concurrent same-key starts produced exactly one wake")
        check(control.pending_wakes == (concurrent_run,),
              "concurrent same-key starts left exactly one pending wake")
        check(agent.gateway.send_count == sends_before,
              "concurrent starts performed no provider dispatch")
        check(agent.start_calls == 6,
              "both concurrent starts reached the agent once (commit plus authority replay)")
        concurrent_drives = control.run_pending()
        check(len(concurrent_drives) == 1 and concurrent_drives[0]["ok"] is True
              and concurrent_drives[0]["status"] == "terminal_success",
              "the single concurrent wake drives its run to terminal_success")

        # ---- an uninstalled tool slot is refused, never silently faked
        dispatched: list[str] = []

        def unknown_model(dispatch: Any, context: Any) -> dict[str, Any]:
            return {
                "text": "offline fake model: requesting an unknown slot",
                "tool_calls": [{"call_id": "g8-call-unknown",
                                "key": "slot:tools:not_installed", "args": {}}],
                "interaction": None, "final": False, "usage": None,
            }

        def spy_tool(dispatch: Any, context: Any) -> dict[str, Any]:
            dispatched.append(str(dispatch.input.get("key")))
            return {"status": "ok", "output": {"value": 1}, "usage": None}

        handlers = fake_tool_handlers()
        handlers["slot:tools:not_installed"] = spy_tool
        handlers[TOOL_READ_FILE_SLOT] = spy_tool
        handlers[TOOL_CODE_STRUCTURE_SLOT] = spy_tool
        bad_gateway = FakeProviderGateway(model_handler=unknown_model, tool_handlers=handlers)
        bad_agent = LocalAgent(provisioned, gateway=bad_gateway)
        bad_start = bad_agent.start(
            principal=principal, client_session_key="g8-client-unknown-slot",
            request_key="g8-start-unknown-slot", text="ask for an uninstalled tool")
        check(bad_start["ok"] is True and bad_start["run_id"] != run_id,
              "the unknown-slot probe run starts")
        bad_run = bad_start["run_id"]
        refused = None
        try:
            bad_agent.drive(bad_run)
        except LocalAgentError as exc:
            refused = exc
        check(refused is not None and refused.code == "invalid_outcome",
              "an uninstalled tool slot is refused by the start/settle authority")
        check(dispatched == [], "no fake tool handler ran for the unknown slot or the installed slots")
        bad_effects = _effect_rows(provisioned.admin, bad_run)
        check(len(bad_effects) == 1 and bad_effects[0][1] == "model_call",
              "the refused run created no tool effect")
        check(bad_effects[0][2] == "claimed" and bad_effects[0][6] is None,
              "the refused model effect is left claimed with no settlement")
        bad_run_row = _run_row(provisioned.admin, bad_run)
        check(bad_run_row["status"] != "terminal_success",
              "the refused run is never reported as success")
        check(bad_gateway.send_count == 1,
              "the refused run performed exactly one model dispatch and no tool dispatch")

        # ---- every owned connection ends IDLE
        for name, connection in (
            ("admin", provisioned.admin),
            ("loader", provisioned.loader_connection),
            ("session", provisioned.session_connection),
            ("worker", provisioned.worker_connection),
            ("observer", provisioned.observer_connection),
            ("operator", provisioned.operator_connection),
        ):
            check(transaction_status(connection) == TRANSACTION_STATUS_IDLE,
                  f"{name} connection is IDLE at the end of the gate")
            check(getattr(connection, "closed", 0) in (0, False),
                  f"{name} connection is still open at the end of the gate")
        agent.close()
        agent = None
    finally:
        if agent is not None:
            agent.close()
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof),
          f"scratch cleanup proof is complete: {cluster.cleanup_proof}")


# ---------------------------------------------------------------------------
# CLI entrypoint
# ---------------------------------------------------------------------------


def _cli() -> None:
    from v29.runtime import local_cli

    refused = local_cli.main(["--prompt", "offline only"])
    check(refused == 2, "the CLI refuses a missing --offline flag with exit code 2")

    completed = subprocess.run(
        [sys.executable, "-m", "v29.runtime.local_cli", "--offline",
         "--prompt", "list the synthetic fixture", "--client-session-key", "g8-cli-gate",
         "--request-key", "g8-cli-gate-start"],
        cwd=str(ROOT), capture_output=True, text=True, timeout=900,
    )
    check(completed.returncode == 0,
          f"offline CLI exits 0: rc={completed.returncode} stderr={completed.stderr[-800:]!r}")
    lines = [line for line in completed.stdout.splitlines() if line.strip()]
    check(len(lines) == 1, f"the offline CLI prints exactly one JSON summary: {lines!r}")
    summary = json.loads(lines[0])
    check(summary["status"] == "terminal_success", "CLI summary reports terminal_success")
    check(summary["offline"] is True and summary["profile"] == "g4v2",
          "CLI summary names the offline g4v2 profile")
    check(isinstance(summary["run_id"], str) and len(summary["run_id"]) == 36,
          "CLI summary prints the run id")
    check(summary["effects"]["total"] == 4 and summary["effects"]["succeeded"] == 4,
          "CLI summary prints the effect counts")
    check(summary["steps"] == {"settled": 4, "remaining": 4},
          "CLI summary prints settled/remaining step counts")
    check(summary["cleanup"] == "complete", "CLI destroys its scratch cluster")
    check(summary["start_disposition"] == "committed" and summary["wake"] == "enqueued",
          "CLI reports the canonical start disposition and wake")


def main() -> int:
    _static()
    _static_refusals()
    _live()
    _cli()
    print(f"[passed] v29 g8 local control; cases={CASES}; live=true; not_run=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
