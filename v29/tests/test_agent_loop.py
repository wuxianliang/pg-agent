#!/usr/bin/env python3
"""V29 G4 agent-loop gate: six verbs, model/tool loop, unknown/blocked matrix."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json
from v29.runtime.gateway import ExecutionResult, FakeProviderGateway
from v29.runtime.session import SessionAPI, derive_session_id, validate_response_envelope
from v29.runtime.worker import DriverStep, RunObservation, RuntimeWorker
import cordis_b5_fixture as fx
import v29.migrations as migrations

CASES = 0
REQUIRED_METHODS = ("start", "poll", "wait", "cancel", "steer", "respond")
EVENT_MODES = ("emit", "parallel", "serial", "bail", "waterfall")


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


class SqlSessionPort:
    """Canonical session command port over an already-open connection."""

    def __init__(self, connection: Any) -> None:
        self.connection = connection

    def send(self, request_canonical: bytes) -> bytes:
        request = parse_canonical_json(request_canonical)
        method = request["method"]
        with self.connection.cursor() as cursor:
            cursor.execute(f"SELECT v29_cordis.session_{method}(%s::bytea)", (request_canonical,))
            raw = bytes(cursor.fetchone()[0])
        self.connection.commit()
        return raw


class SqlDriver:
    """Test-only SQL adapter for the G4 DriverPort; runtime stays DB-free."""

    def __init__(self, connection: Any, observer: Any) -> None:
        self.connection = connection
        self.observer = observer

    def _run_row(self, run_id: str) -> dict[str, Any]:
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT status, ended_at IS NOT NULL, interaction, cancel_intent, "
                " (SELECT count(*) FROM v29_cordis.effects e WHERE e.run_id=r.run_id "
                "   AND e.kind<>'barrier' AND e.status IN ('ready','claimed')) AS active "
                "FROM v29_cordis.runs r WHERE r.run_id=%s::uuid",
                (run_id,),
            )
            row = cursor.fetchone()
        self.observer.rollback()
        if row is None:
            raise AssertionError("run disappeared")
        interaction = row[2] if isinstance(row[2], Mapping) else None
        return {
            "status": row[0], "ended": bool(row[1]), "interaction": interaction,
            "cancel": row[3], "active": int(row[4]),
        }

    def observe(self, run_id: str) -> RunObservation:
        row = self._run_row(run_id)
        status = str(row["status"])
        return RunObservation(
            run_id=run_id, status=status,
            terminal=status in {"terminal_success", "terminal_failure",
                                "terminal_cancelled", "terminal_blocked"},
            blocked_unknown=status == "blocked_unknown",
            cancel_requested=row["cancel"] is not None,
            active_effects=row["active"],
            waiting_interaction_id=(row["interaction"] or {}).get("interaction_id"),
        )

    def _context(self, run_id: str, current_effect: str) -> dict[str, Any]:
        with self.observer.cursor() as cursor:
            cursor.execute("SELECT input, pending_steer FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))
            row = cursor.fetchone()
            cursor.execute(
                "SELECT effect_id::text, kind, status, input, outcome "
                "FROM v29_cordis.effects WHERE run_id=%s::uuid AND effect_id<>%s::uuid "
                "AND kind IN ('model_call','tool_call') ORDER BY created_at, effect_id",
                (run_id, current_effect),
            )
            history = [
                {"effect_id": r[0], "kind": r[1], "status": r[2], "input": r[3], "outcome": r[4]}
                for r in cursor.fetchall()
            ]
        self.observer.rollback()
        return {"run_input": row[0] if row else {}, "pending_steer": row[1] if row else None,
                "history": history}

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        if not allow_dispatch:
            return None
        with self.observer.cursor() as cursor:
            cursor.execute(
                "SELECT effect_id::text, kind, input FROM v29_cordis.effects "
                "WHERE run_id=%s::uuid AND kind IN ('model_call','tool_call') "
                "AND status='ready' ORDER BY created_at, effect_id LIMIT 1",
                (run_id,),
            )
            row = cursor.fetchone()
        self.observer.rollback()
        if row is None:
            return None
        effect_id, kind, effect_input = row[0], row[1], row[2]
        _raw, response, _request = fx.advance(
            self.connection, effect_id, fx.claim(5000), label=f"g4 claim {kind}",
        )
        if not isinstance(response.get("claim"), Mapping):
            raise AssertionError(f"claim did not return a token: {response}")
        context = self._context(run_id, effect_id)
        return DriverStep(effect_id=effect_id, token=dict(response["claim"]),
                          kind=kind, input=effect_input, context=context)

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        if outcome.get("claim") != token:
            raise AssertionError("settlement token drift")
        _raw, response, _request = fx.advance(
            self.connection, effect_id, dict(outcome), label=f"g4 settle {outcome.get('class')}",
        )
        if response.get("disposition") not in {"committed", "replay"}:
            raise AssertionError(f"settlement did not commit: {response} effect={effect_id} outcome={outcome}")
        return response

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.session_refresh_run(%s::uuid)", (run_id,))
            value = cursor.fetchone()[0]
        self.connection.commit()
        return value if isinstance(value, Mapping) else {}

    def barrier_stage(self, run_id: str, stage: str) -> bytes:
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.barrier_stage(%s::uuid, %s)", (run_id, stage))
            raw = bytes(cursor.fetchone()[0])
        self.connection.commit()
        return raw


class World:
    """One G4 scratch chain with model/tool providers and a runner owner."""

    def __init__(self, cluster: Any, bootstrap: Any, loader: Any, runtime: Any,
                 operator: Any, runner_fiber: str, runtime_login: str) -> None:
        self.cluster = cluster
        self.bootstrap = bootstrap
        self.loader = loader
        self.runtime = runtime
        self.operator = operator
        self.runner_fiber = runner_fiber
        self.runtime_login = runtime_login

    def close(self) -> None:
        for connection in (self.loader, self.runtime, self.operator, self.bootstrap):
            if connection is not None:
                connection.close()
        self.cluster.destroy()
        if not migrations._cleanup_proof_ok(self.cluster.cleanup_proof):
            raise AssertionError(f"scratch cleanup proof incomplete: {self.cluster.cleanup_proof}")


def _open_world() -> World:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g4-agent-loop")
    bootstrap = cluster.connect()
    registry = migrations._load_step_registry(profile="g4")
    applied = migrations._apply_registered_steps(bootstrap, registry)
    check(tuple(applied) == migrations.G4_REQUIRED_VERSIONS,
          f"G4 chain applied {applied}")
    loader_handle = fx.open_login(cluster, "v29_loader_admin")
    runtime_handle = fx.open_login(cluster, "v29_runtime")
    operator_handle = fx.open_login(cluster, "v29_operator")
    loader = loader_handle.connection
    root = fx.install_root(loader, label="G4 agent-loop root")
    root_owner = fx.activate(loader, bootstrap, root.payload["fiber_id"], max_steps=64,
                             label="G4 agent-loop root activation").owner
    model = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                   "contract_version": "g4-model-v1"}],
        label="G4 model provider",
    )
    fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=64,
                label="G4 model activation")
    tools = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:tools:main", "descriptor": {"capability": "tool_call"},
                   "contract_version": "g4-tools-v1"}],
        label="G4 tool provider",
    )
    fx.activate(loader, bootstrap, tools.payload["fiber_id"], max_steps=64,
                label="G4 tool activation")
    tools2 = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:tools:second", "descriptor": {"capability": "tool_call"},
                   "contract_version": "g4-tools-v2"}],
        label="G4 second tool provider",
    )
    fx.activate(loader, bootstrap, tools2.payload["fiber_id"], max_steps=64,
                label="G4 second tool activation")
    runner = fx.install_owned(
        loader, bootstrap, root_owner,
        requires=["slot:model:main", "slot:tools:main", "slot:tools:second"],
        label="G4 runner",
    )
    runner_owner = fx.activate(loader, bootstrap, runner.payload["fiber_id"], max_steps=64,
                               label="G4 runner activation").owner
    return World(cluster, bootstrap, loader, runtime_handle.connection,
                 operator_handle.connection, runner_owner.fiber_id,
                 runtime_handle.login)


def _start(api: SessionAPI, login: str, fiber: str, *, steps: int = 6,
           client_key: str | None = None, request_key: str | None = None) -> dict[str, Any]:
    return api.start(
        principal=login, client_session_key=client_key or f"g4-client-{uuid.uuid4().hex}",
        request_key=request_key or f"g4-start-{uuid.uuid4().hex}",
        input={"text": "hello g4"}, budget={"steps": steps},
        catalog={"owner_fiber_id": fiber},
    )


def _operator_resolve_debt(world: World, debt_id: str, resolution_ref: str) -> Mapping[str, Any]:
    request = canonical_json_bytes({
        "schema": "v29-cordis-command-request/v1", "v": 1,
        "principal": "operator", "request_key": "g4-" + resolution_ref,
        "method": "debt_resolve",
        "payload": {"debt_id": debt_id, "resolution_kind": "accepted_unknown",
                    "resolution_ref": resolution_ref, "evidence_ref": "g4-evidence"},
    })
    with world.operator.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        response = json.loads(bytes(cursor.fetchone()[0]).decode())
    world.operator.commit()
    return response


def _one_debt(observer: Any, run_id: str) -> str | None:
    with observer.cursor() as cursor:
        cursor.execute("SELECT debt_id::text FROM v29_cordis.debts WHERE run_id=%s::uuid "
                       "ORDER BY created_at LIMIT 1", (run_id,))
        row = cursor.fetchone()
    observer.rollback()
    return None if row is None else row[0]


def _static() -> None:
    registry = migrations._load_step_registry(profile="g4")
    check(tuple(sorted(registry.steps)) == migrations.G4_REQUIRED_VERSIONS,
          "G4 registry profile has the sparse 1..9 chain")
    check(6 not in registry.steps, "reserved wasm hole remains unmarked in G4")
    check(tuple(sorted(migrations._load_step_registry(profile="g1").steps)) == (1, 2, 3, 4, 5),
          "G1 profile is unchanged")
    step = registry.steps[9]
    manifest = migrations._load_g4_guarded_ddl_manifest()
    check(manifest["step_sha256"] == step.digest, "G4 manifest binds the exact step bytes")
    observed = sorted(migrations._scan_guarded_step_functions(step.buffer))
    expected = sorted((entry["name"].lower(), entry["signature"].lower())
                      for entry in manifest["functions"])
    check(observed == expected, "G4 function inventory equals the guarded manifest")
    session = (ROOT / "v29/runtime/session.py").read_text()
    check("derive_session_id" in session and "class SessionAPI" in session,
          "session module implements the V27-derived facade")
    for method in REQUIRED_METHODS:
        check(f"def {method}(" in session, f"session API exposes {method}")
    gateway = (ROOT / "v29/runtime/gateway.py").read_text()
    check("V25_OUTCOME_MAPPING" in gateway, "gateway reuses the V25 outcome mapping")
    for module, relative in (("session", "v29/runtime/session.py"),
                             ("worker", "v29/runtime/worker.py"),
                             ("gateway", "v29/runtime/gateway.py")):
        tree = ast.parse((ROOT / relative).read_text())
        imports = {node.names[0].name.split(".")[0] for node in ast.walk(tree)
                   if isinstance(node, ast.Import)}
        imports |= {node.module.split(".")[0] for node in ast.walk(tree)
                    if isinstance(node, ast.ImportFrom) and node.module}
        check("psycopg2" not in imports, f"{module} imports no psycopg2")
        check("v27" not in imports and "v24" not in imports,
              f"{module} does not import the old runtimes")
    modes = {name: None for name in EVENT_MODES}
    schema = (ROOT / "v29/cordis/schema_v2.sql").read_text()
    check(all(f"'{mode}'" in schema for mode in EVENT_MODES),
          "all five Cordis event modes remain in the frozen G2 kernel")
    check(not (set(EVENT_MODES) & {"drain", "recheck", "assemble", "publish",
                                   "teardown", "ready_for_successor"}),
          "event modes and G4 barrier stages are disjoint")


def _catalog_checks(world: World) -> None:
    manifest = migrations._load_g4_guarded_ddl_manifest()
    expected = {(entry["name"].lower(), entry["signature"].lower())
                for entry in manifest["functions"]}
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT n.nspname || '.' || p.proname, p.proname, "
            "       pg_get_function_identity_arguments(p.oid), "
            "       r.rolname, p.prosecdef, p.proconfig "
            "  FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "  JOIN pg_roles r ON r.oid=p.proowner "
            " WHERE n.nspname='v29_cordis' AND p.proname LIKE 'g4_%' "
            "    OR n.nspname='v29_cordis' AND p.proname LIKE 'session_%' "
            "    OR n.nspname='v29_cordis' AND p.proname='barrier_stage'"
        )
        rows = cursor.fetchall()
        observed = set()
        for name, proname, raw_args, owner, definer, config in rows:
            type_only = ", ".join(
                part.strip().split()[-1] for part in str(raw_args).split(",") if part.strip()
            )
            observed.add((str(name).lower(),
                          (str(proname) + "(" + type_only + ")").lower().replace("integer", "int")))
        for name, _proname, _raw_args, owner, definer, config in rows:
            check(owner == "v29_cordis_executor", f"{name} is owned by the Cordis executor")
            if name.endswith(("session_start", "session_poll", "session_wait",
                              "session_cancel", "session_steer", "session_respond",
                              "session_refresh_run", "barrier_stage")):
                check(definer is True, f"{name} is SECURITY DEFINER")
                search = ",".join(config or ())
                check("search_path=v29_cordis, pg_catalog" in search,
                      f"{name} keeps the fixed search path")
        check(observed == expected,
              "live G4 function inventory equals the guarded manifest: "
              f"missing={sorted(expected-observed)[:4]} extra={sorted(observed-expected)[:4]}")
        cursor.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname='v29_cordis'"
        )
        check(cursor.fetchone()[0] == 18,
              "G4 adds no new business table to v29_cordis")
        cursor.execute(
            "SELECT column_name FROM information_schema.columns "
            " WHERE table_schema='v29_cordis' AND table_name='runs'"
        )
        columns = {row[0] for row in cursor.fetchall()}
        check({"input", "epoch_no", "registration_generation", "revision",
               "interaction", "pending_steer"} <= columns,
              "G4 V24-compatible additive run columns exist")
        cursor.execute(
            "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
            " JOIN pg_namespace n ON n.oid=c.relnamespace "
            " WHERE n.nspname='v29_cordis' AND t.tgname='runs_g4_runtime'"
        )
        check(cursor.fetchone()[0] == 1, "the G4 run revision/terminal guard is attached")
        cursor.execute(
            "SELECT has_function_privilege('v29_runtime', "
            " 'v29_cordis.session_start(bytea)', 'EXECUTE')"
        )
        check(cursor.fetchone()[0] is True, "runtime can execute session_start")
        cursor.execute(
            "SELECT has_function_privilege('v29_readonly', "
            " 'v29_cordis.session_start(bytea)', 'EXECUTE')"
        )
        check(cursor.fetchone()[0] is False, "readonly cannot execute session_start")
    world.bootstrap.rollback()


def _live() -> None:
    world = _open_world()
    try:
        _catalog_checks(world)
        runtime = world.runtime
        api = SessionAPI(SqlSessionPort(runtime), incarnation_id="g4-incarnation")
        driver = SqlDriver(runtime, world.bootstrap)

        # 1. vertical model -> tool batch -> model -> terminal_success
        seen_contexts: list[Mapping[str, Any]] = []

        def model(dispatch, context):
            seen_contexts.append(context)
            if len(seen_contexts) == 1:
                return {
                    "text": "use tools",
                    "tool_calls": [
                        {"call_id": "call-a", "key": "slot:tools:main", "args": {"n": 1}},
                        {"call_id": "call-b", "key": "slot:tools:second", "args": {"n": 2}},
                    ],
                    "interaction": None, "final": False, "usage": None,
                }
            return {"text": "finished", "tool_calls": [], "interaction": None,
                    "final": True, "usage": None}

        def tool(dispatch, context):
            return {"status": "ok", "output": {"value": dispatch.input["args"]["n"]},
                    "usage": None}

        gateway = FakeProviderGateway(model_handler=model,
                                      tool_handlers={"slot:tools:main": tool,
                                                     "slot:tools:second": tool})
        first_client = "g4-loop-client"
        first_key = "g4-loop-start"
        start = _start(api, world.runtime_login, world.runner_fiber,
                       client_key=first_client, request_key=first_key)
        validate_response_envelope(start)
        check(start["ok"] and start["disposition"] == "committed",
              "session start commits")
        check(start["session_id"] == derive_session_id(world.runtime_login, first_client),
              "session id is the deterministic principal/client-key UUIDv5")
        run_id = start["run_id"]
        started = RuntimeWorker(driver, gateway, max_steps=8).drive(run_id)
        check(started["terminal"] and started["status"] == "terminal_success",
              f"vertical loop terminal_success, saw {started}")
        check(started["steps"] == 4, f"two models and two tools ran, saw {started['steps']}")
        check(len(seen_contexts) == 2, "two model dispatches")
        history = seen_contexts[1].get("history", [])
        tool_results = [item for item in history if item["kind"] == "tool_call"
                        and item["status"] == "succeeded"]
        check(len(tool_results) == 2, "the second model receives both tool results")
        check(all(item["outcome"]["body"]["kind"] == "tool_call"
                  for item in tool_results), "tool results are pinned tool receipts")
        check(gateway.send_count == 4, "gateway sent exactly model/tool/model/tool/model? count")

        # 2. replay/conflict and client-session uniqueness
        client_key = "g4-replay-client"
        request_key = "g4-replay-start"
        first = _start(api, world.runtime_login, world.runner_fiber, client_key=client_key,
                       request_key=request_key)
        second = _start(api, world.runtime_login, world.runner_fiber, client_key=client_key,
                        request_key=request_key)
        check(first["disposition"] == "committed" and second["disposition"] == "replay",
              "start exact replay returns replay")
        check(first["run_id"] == second["run_id"], "replay returns the same run")
        conflict = api.start(
            principal=world.runtime_login, client_session_key=client_key, request_key=request_key,
            input={"text": "changed"}, budget={"steps": 2},
            catalog={"owner_fiber_id": world.runner_fiber},
        )
        check(not conflict["ok"] and conflict["disposition"] == "conflict"
              and conflict["error"]["code"] == "request_conflict",
              "same key with different payload conflicts")
        exists = _start(api, world.runtime_login, world.runner_fiber, client_key=client_key,
                        request_key="g4-replay-new-key")
        check(not exists["ok"] and exists["disposition"] == "conflict"
              and exists["error"]["code"] == "session_exists",
              "new key for an existing client session conflicts")

        # 3. poll/wait cursor validation and stale cursor
        polled = api.poll(start["session_id"])
        check(polled["ok"] and "cursor" in polled and "events" in polled,
              "poll returns cursor and event window")
        cursor = dict(polled["cursor"])
        stale = dict(cursor)
        stale["epoch_no"] = int(stale["epoch_no"]) + 1
        stale_response = api.poll(start["session_id"], stale)
        check(not stale_response["ok"] and stale_response["disposition"] == "stale"
              and stale_response["error"]["code"] == "cursor_stale",
              "wrong epoch cursor returns stale cursor_stale")
        empty = api.poll(start["session_id"], cursor)
        check(empty["ok"] and empty["events"] == [],
              "second poll at the watermark returns an empty page")
        check(empty["cursor"]["after_event_seq"] >= cursor["after_event_seq"],
              "empty page advances to the inspected watermark")
        waited_terminal = api.wait(start["session_id"], cursor, 0)
        check(waited_terminal["ok"] and waited_terminal["wake"]["ready"]
              and waited_terminal["wake"]["reason"] == "terminal",
              "wait on a terminal run wakes with reason=terminal")
        wait_start = _start(api, world.runtime_login, world.runner_fiber, steps=1)
        wait_cursor = api.poll(wait_start["session_id"])["cursor"]
        timed_out = api.wait(wait_start["session_id"], wait_cursor, 0)
        check(timed_out["ok"] and not timed_out["wake"]["ready"]
              and timed_out["wake"]["reason"] == "none",
              "wait timeout is an authoritative no-wake response, not an error")

        # 4. model failure terminal
        class ModelFailureGateway(FakeProviderGateway):
            def send(self, owner, dispatch):
                if dispatch.kind == "model_call":
                    return ExecutionResult("responded_error",
                                           error={"code": "provider_unavailable"},
                                           cleanup="complete")
                return super().send(owner, dispatch)

        fail_start = _start(api, world.runtime_login, world.runner_fiber, steps=2)
        failed = RuntimeWorker(driver, ModelFailureGateway(), max_steps=2).drive(fail_start["run_id"])
        check(failed["status"] == "terminal_failure", "model failure reaches terminal_failure")
        with world.bootstrap.cursor() as cursor_db:
            cursor_db.execute("SELECT result->>'reason' FROM v29_cordis.runs WHERE run_id=%s::uuid",
                              (fail_start["run_id"],))
            reason = cursor_db.fetchone()[0]
        world.bootstrap.rollback()
        check(reason == "model_failed", "model failure records the explicit reason")

        # 5. budget exhaustion terminal
        def budget_model(dispatch, context):
            return {"text": "too much", "final": False, "interaction": None, "usage": None,
                    "tool_calls": [{"call_id": "budget-call", "key": "slot:tools:main", "args": {}}]}

        budget_start = _start(api, world.runtime_login, world.runner_fiber, steps=1)
        budgeted = RuntimeWorker(driver, FakeProviderGateway(model_handler=budget_model),
                                 max_steps=1).drive(budget_start["run_id"])
        check(budgeted["status"] == "terminal_failure", "budget exhaustion reaches terminal_failure")
        with world.bootstrap.cursor() as cursor_db:
            cursor_db.execute("SELECT result->>'reason' FROM v29_cordis.runs WHERE run_id=%s::uuid",
                              (budget_start["run_id"],))
            reason = cursor_db.fetchone()[0]
        world.bootstrap.rollback()
        check(reason == "budget_exhausted", "budget exhaustion records the reason")

        # 6. unknown tool -> blocked_unknown -> explicit terminal_blocked
        def unknown_model(dispatch, context):
            return {"text": "use unknown tool", "final": False, "interaction": None,
                    "usage": None,
                    "tool_calls": [{"call_id": "unknown-call", "key": "slot:tools:main",
                                    "args": {}}]}

        def unknown_tool(dispatch, context):
            raise RuntimeError("scripted transport uncertainty")

        unknown_start = _start(api, world.runtime_login, world.runner_fiber, steps=3)
        unknown_gateway = FakeProviderGateway(model_handler=unknown_model,
                                               tool_handlers={"slot:tools:main": unknown_tool,
                                                              "slot:tools:second": unknown_tool})
        unknown_result = RuntimeWorker(driver, unknown_gateway, max_steps=4).drive(
            unknown_start["run_id"])
        check(unknown_result["blocked_unknown"]
              and unknown_result["status"] == "blocked_unknown",
              "unknown tool stops the run at blocked_unknown")
        check(unknown_result["steps"] == 2, "unknown stops before a second model")
        debt_id = _one_debt(world.bootstrap, unknown_start["run_id"])
        check(debt_id is not None, "unknown tool created a debt")
        resolved = _operator_resolve_debt(world, debt_id, f"g4-resolve-{uuid.uuid4().hex[:8]}")
        check(resolved["disposition"] == "committed", "operator debt_resolve commits")
        driver.refresh(unknown_start["run_id"])
        blocked_state = driver.observe(unknown_start["run_id"])
        check(blocked_state.terminal and blocked_state.status == "terminal_blocked",
              "resolved unknown debt permits terminal_blocked")

        # 7. cancel accepted is recorded and reaches terminal_cancelled
        cancel_start = _start(api, world.runtime_login, world.runner_fiber, steps=2)
        cancel = api.cancel(
            session_id=cancel_start["session_id"], expected_run_id=cancel_start["run_id"],
            expected_generation=cancel_start["snapshot"]["driving_generation"],
            request_key="g4-cancel-" + uuid.uuid4().hex,
        )
        check(cancel["ok"] and cancel["control"]["cancel_requested"]
              and cancel["control"]["cancel_accepted"], "cancel records an accepted intent")
        driver.refresh(cancel_start["run_id"])
        cancelled = driver.observe(cancel_start["run_id"])
        check(cancelled.terminal and cancelled.status == "terminal_cancelled",
              "cancel with no claimed child reaches terminal_cancelled")

        # 8. respond matches only the authoritative waiting interaction.
        interaction_id = str(uuid.uuid4())
        respond_start = _start(api, world.runtime_login, world.runner_fiber, steps=2)
        with world.bootstrap.cursor() as cursor_db:
            cursor_db.execute("SET ROLE v29_cordis_executor")
            cursor_db.execute(
                "UPDATE v29_cordis.effects SET status='cancelled', settled_at=clock_timestamp() "
                "WHERE run_id=%s::uuid AND kind='model_call' AND status='ready'",
                (respond_start["run_id"],),
            )
            cursor_db.execute(
                "UPDATE v29_cordis.runs SET status='waiting_interaction', interaction=%s::jsonb "
                "WHERE run_id=%s::uuid",
                (json.dumps({"interaction_id": interaction_id,
                             "origin_effect_id": interaction_id, "generation": 1}),
                 respond_start["run_id"]),
            )
            cursor_db.execute("RESET ROLE")
        world.bootstrap.commit()
        responded = api.respond(
            session_id=respond_start["session_id"], interaction_id=interaction_id,
            response={"answer": "yes"}, expected_run_id=respond_start["run_id"],
            expected_generation=respond_start["snapshot"]["driving_generation"],
            request_key="g4-respond-" + uuid.uuid4().hex,
        )
        check(responded["ok"] and responded["disposition"] == "committed"
              and responded["snapshot"]["status"] == "running"
              and responded["snapshot"]["waiting_interaction_id"] is None,
              "respond clears the exact waiting interaction and returns to running")
        with world.bootstrap.cursor() as cursor_db:
            cursor_db.execute(
                "SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid "
                "AND kind='model_call' AND status='ready'", (respond_start["run_id"],),
            )
            check(cursor_db.fetchone()[0] == 1,
                  "respond publishes exactly one model continuation")
        world.bootstrap.rollback()
        late = api.respond(
            session_id=respond_start["session_id"], interaction_id=interaction_id,
            response={"answer": "no"}, expected_run_id=respond_start["run_id"],
            expected_generation=responded["snapshot"]["driving_generation"],
            request_key="g4-respond-late-" + uuid.uuid4().hex,
        )
        check(not late["ok"] and late["disposition"] == "stale"
              and late["error"]["code"] == "interaction_mismatch",
              "respond rejects a non-waiting run with interaction_mismatch")
    finally:
        world.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    _static()
    if args.live:
        _live()
    print(f"[passed] v29 g4 agent loop; cases={CASES}; live={'true' if args.live else 'false'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
