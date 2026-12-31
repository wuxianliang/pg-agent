#!/usr/bin/env python3
"""V29 G10 N3 gate: `native_tool` lane live over real PG + the real Swift child.

    uv run --frozen python v29/tests/test_native_service_live.py

One real disposable PostgreSQL 18 cluster, the frozen `g4v2` chain (or the
registered `g8-local-agent` chain once its step-31 pin matches this file) plus
this slice's own SQL, a real `repoprompt-tool-host` child and the real N0
fixture workspace.  No network, no provider key, no model call.

What is proven:

* one run drives **mixed lanes**: `model_call` stays on the offline legacy fake
  while `tool_call` goes through `NativeToolGateway`; the worker's two native
  tool receipts are unique, the tool results reach the next model turn, and the
  V25 projection writer is never involved in the native lane;
* a crash injected with `ExecutorHooks.after_child_frame_received` produces no
  success receipt and no resend, and the revoked binding stays visible with a
  pending/unknown cleanup;
* a lost ACK is answered by re-reading the original receipt (same effect, same
  token) and never by a second settle;
* dispose refuses new calls, and an unproven cleanup keeps the binding
  `revoked/unknown` (`deferred`) instead of claiming a release;
* every native negative - wrong pin, wrong catalog, stale generation, revoked
  binding, direct `advance`/`advance_v2` on a native-pinned effect - fails with
  zero spawn and zero external call;
* every child is reaped and the scratch cluster's cleanup proof is complete.

`not_run`: code signing / protected staging, sandbox or cross-UID isolation,
runtime network denial beyond the N0 symbol evidence, and any real provider
joint call.  This gate qualifies the tool lane's plumbing, not production.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import traceback
import uuid
from pathlib import Path
from typing import Any, Mapping

os.environ.setdefault("V29_REPLAY_CONCURRENT", "1")

ROOT = Path(__file__).resolve().parents[2]
TESTS = Path(__file__).resolve().parent
for _path in (str(ROOT), str(TESTS)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import cordis_b5_fixture as fx  # noqa: E402
import test_agent_loop as agent_loop  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.native import executor as nex  # noqa: E402
from v29.native import protocol as wire  # noqa: E402
from v29.native import contracts as nc  # noqa: E402
from v29.runtime.effect_lanes import LanePins, PinnedEffectLaneResolver  # noqa: E402
from v29.runtime.gateway import ExecutionResult, FakeProviderGateway, GatewayDispatch, ProviderOwner  # noqa: E402
from v29.runtime.native_tool_gateway import (  # noqa: E402
    GET_CODE_STRUCTURE_SLOT,
    NATIVE_SLOTS,
    READ_FILE_SLOT,
    NativeGatewayError,
    NativeRunPlan,
    NativeToolGateway,
    SqlRunPlanResolver,
)
from v29.runtime.session import SessionAPI  # noqa: E402
from v29.runtime.worker import RuntimeWorker, settlement_envelope  # noqa: E402

SQL_PATH = ROOT / "v29" / "cordis" / "schema_native_service_v1.sql"
MANIFEST_PATH = ROOT / "v29" / "native" / "repoprompt_host" / "manifest.json"
ARTIFACT = ROOT / "v29" / "native" / "repoprompt_host" / "build" / "repoprompt-tool-host"
FIXTURE_ROOT = ROOT / "v29" / "tests" / "fixtures" / "g10_workspace"

CASES = 0
NOT_RUN: list[str] = []
MEASUREMENTS: dict[str, Any] = {}


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def not_run(reason: str) -> None:
    if reason not in NOT_RUN:
        NOT_RUN.append(reason)


# ---------------------------------------------------------------------------
# chain / world
# ---------------------------------------------------------------------------


def _registration() -> dict[str, Any]:
    registry = migrations._load_step_registry(profile="g8-local-agent")
    step = registry.steps.get(31)
    if step is None:  # pragma: no cover - current tree registers step 31
        return {"registered": False, "digest_matches": False}
    section = step.buffer
    actual = migrations._sha256_text(section)
    return {
        "registered": True,
        "pinned_sha256": migrations.G8S_NATIVE_SERVICE_STEP_SHA256,
        "pinned_bytes": migrations.G8S_NATIVE_SERVICE_STEP_BYTES,
        "actual_sha256": actual,
        "actual_bytes": len(section.encode("utf-8")),
        "step_digest": step.digest,
        "digest_matches": (actual == migrations.G8S_NATIVE_SERVICE_STEP_SHA256
                           and len(section.encode("utf-8")) <= migrations.G8S_NATIVE_SERVICE_STEP_BYTES),
    }


def apply_chain(cluster, connection) -> tuple[list[int], str]:
    registration = _registration()
    if registration["registered"] and registration["digest_matches"]:
        registry = migrations._load_step_registry(profile="g8-local-agent")
        # The registered chain closes over the G5 wasm steps, whose private pgrx
        # package must be staged into this disposable prefix first.
        migrations._stage_g5_executor_extension(cluster.install_dir)
        applied = migrations._apply_registered_steps(connection, registry)
        return applied, "registered:g8-local-agent"
    registry = migrations._load_step_registry(profile="g4v2")
    applied = migrations._apply_registered_steps(connection, registry)
    with connection.cursor() as cursor:
        cursor.execute(SQL_PATH.read_text(encoding="utf-8"))
    connection.commit()
    return applied, "fallback:g4v2+direct"


class World:
    def __init__(self, **kwargs: Any) -> None:
        self.__dict__.update(kwargs)


def open_world() -> World:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g10-native-live")
    bootstrap = cluster.connect()
    try:
        _version, version_num = migrations._check_server_version(bootstrap)
        check(version_num == 180004, "N3: scratch server is PostgreSQL 18.4")
        applied, chain = apply_chain(cluster, bootstrap)
        loader = fx.open_login(cluster, "v29_loader_admin")
        runtime = fx.open_login(cluster, "v29_runtime")
        operator = fx.open_login(cluster, "v29_operator")
        world = World(
            cluster=cluster, bootstrap=bootstrap, chain=chain,
            applied=tuple(applied), loader=loader.connection,
            runtime=runtime.connection, runtime_login=runtime.login,
            operator=operator.connection,
        )
        describe = nc.NativeServiceDescriptorV1.from_manifest(
            json.loads(MANIFEST_PATH.read_text(encoding="utf-8")),
            root_binding="fixture:g10_workspace")
        world.descriptor = describe
        approval = nc.NativeServiceApprovalV1(
            approval_id=str(uuid.uuid4()),
            artifact_digest=describe.artifact.digest,
            artifact_size_bytes=describe.artifact.size_bytes,
            platform=describe.artifact.platform,
            signer=describe.artifact.signer,
            protocol_digest=describe.protocol.digest,
            implemented_catalog_digest=describe.implemented_catalog_digest,
            source_catalog_digest=describe.source_catalog_digest,
        )
        _native_call(world.loader, "native_service_approve_v1", approval.payload(), "N3: approve")
        _native_call(world.loader, "native_service_qualification_v1",
                     {"v": 1, "action": "enable"}, "N3: enable")

        root = fx.install_root(world.loader, label="N3: root")
        world.root_owner = fx.activate(world.loader, world.bootstrap, root.payload["fiber_id"],
                                       max_steps=64, label="N3: root activation").owner
        model = fx.install_owned(
            world.loader, world.bootstrap, world.root_owner,
            provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                       "contract_version": "g10-n3-model-v1"}],
            label="N3: model provider")
        fx.activate(world.loader, world.bootstrap, model.payload["fiber_id"], max_steps=64,
                    label="N3: model activation")

        install_id, fiber_id = str(uuid.uuid4()), str(uuid.uuid4())
        payload = nc.NativeServiceInstallPayloadV1(
            install_id=install_id, fiber_id=fiber_id, approval_id=approval.approval_id,
            identity="g10-n3-native", version="1",
            scope={"mode": "existing", "id": str(world.root_owner.scope_id)},
            owner={"fiber_id": world.root_owner.fiber_id,
                   "episode_id": world.root_owner.episode_id},
            descriptor=describe)
        install = _native_call(world.loader, "install_native_v1", payload.payload(), "N3: install")
        check(install["disposition"] == "committed", "N3: the native install committed")
        world.install_id = install_id
        world.native_owner = fx.activate(world.loader, world.bootstrap, fiber_id, max_steps=64,
                                        label="N3: native activation").owner

        runner = fx.install_owned(
            world.loader, world.bootstrap, world.root_owner,
            requires=["slot:model:main", READ_FILE_SLOT, GET_CODE_STRUCTURE_SLOT],
            label="N3: runner")
        world.runner_fiber = runner.payload["fiber_id"]
        fx.activate(world.loader, world.bootstrap, world.runner_fiber, max_steps=96,
                    label="N3: runner activation")
        return world
    except Exception:
        bootstrap.close()
        cluster.destroy()
        raise


def close_world(world: World) -> None:
    for name in ("loader", "runtime", "operator", "bootstrap"):
        connection = getattr(world, name, None)
        if connection is not None:
            try:
                connection.close()
            except Exception:  # noqa: BLE001
                pass
    world.cluster.destroy()
    check(migrations._cleanup_proof_ok(world.cluster.cleanup_proof),
          f"N3: scratch cleanup proof is incomplete: {world.cluster.cleanup_proof}")


def _native_call(connection, function: str, payload: Mapping[str, Any],
                 label: str) -> dict[str, Any]:
    raw = wire.canonical_bytes(payload)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT v29_cordis.{function}(%s::bytea)", (raw,))
        row = cursor.fetchone()
    connection.commit()
    value = wire.parse_canonical_bytes(bytes(row[0]))
    check(isinstance(value, dict), f"{label}: response is not an object")
    return value


def _read(connection, sql: str, params: tuple[Any, ...] = ()) -> list[Any]:
    connection.rollback()
    with connection.cursor() as cursor:
        if params:
            cursor.execute(sql, params)
        else:
            cursor.execute(sql)
        return cursor.fetchall()


def _scalar(connection, sql: str, params: tuple[Any, ...] = ()) -> Any:
    rows = _read(connection, sql, params)
    return rows[0][0] if rows else None


def _start_run(world: World, *, steps: int = 8) -> str:
    api = SessionAPI(agent_loop.SqlSessionPort(world.runtime))
    started = api.start(
        principal=world.runtime_login,
        client_session_key="g10-n3-" + uuid.uuid4().hex,
        request_key="g10-n3-start-" + uuid.uuid4().hex,
        input={"text": "g10 native lane"},
        budget={"steps": steps},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(started.get("ok") is True and started.get("disposition") == "committed",
          f"N3: SessionAPI started a real run ({started})")
    return str(started["run_id"])


def _run_pins(world: World, run_id: str) -> dict[str, str]:
    rows = _read(world.bootstrap, """
        SELECT key, pin_id::text FROM v29_cordis.pins
         WHERE consumer_run_id=%s::uuid AND released_at IS NULL ORDER BY key""", (run_id,))
    return {row[0]: row[1] for row in rows}


def make_gateway(world: World, *, plan_resolver=None, descriptor=None,
                 fallback: Any = None, hooks: nex.ExecutorHooks | None = None,
                 artifact_path: str | None = None) -> NativeToolGateway:
    return NativeToolGateway(
        descriptor=descriptor or world.descriptor,
        artifact_path=artifact_path or str(ARTIFACT),
        root_path=str(FIXTURE_ROOT),
        connection=world.runtime,
        plan_resolver=plan_resolver or SqlRunPlanResolver(world.bootstrap),
        observer=world.bootstrap,
        fallback=fallback,
        hooks=hooks or nex.ExecutorHooks(),
    )


def model_handler(calls: list[int]):
    def handler(dispatch: GatewayDispatch, context: Mapping[str, Any]) -> dict[str, Any]:
        calls.append(len(calls) + 1)
        if len(calls) == 1:
            return {
                "text": "read then inspect",
                "tool_calls": [
                    {"call_id": "g10-n3-read", "key": READ_FILE_SLOT,
                     "args": {"path": "Sources/Fixture.swift", "offset": 1, "limit": 5}},
                    {"call_id": "g10-n3-structure", "key": GET_CODE_STRUCTURE_SLOT,
                     "args": {"path": "Sources/Fixture.swift"}},
                ],
                "interaction": None, "final": False, "usage": None,
            }
        return {"text": "done", "tool_calls": [], "interaction": None, "final": True,
                "usage": None}
    return handler


# ---------------------------------------------------------------------------
# live sections
# ---------------------------------------------------------------------------


def check_mixed_lanes(world: World) -> None:
    run_id = _start_run(world)
    context: list[Mapping[str, Any]] = []
    calls: list[int] = []
    fallback = FakeProviderGateway(model_handler=model_handler(calls))
    gateway = make_gateway(world, fallback=fallback)
    driver = agent_loop.SqlDriver(world.runtime, world.bootstrap)
    worker = RuntimeWorker(
        driver, gateway, max_steps=8,
        effect_lanes=PinnedEffectLaneResolver({run_id: LanePins(model="legacy",
                                                               tool="native_tool")}))
    check(worker.settlement_projection is None,
          "N3: the mixed-lane worker runs without the V25 projection writer")
    fds_before = len(os.listdir("/dev/fd"))
    requests_before = int(_scalar(world.bootstrap, "SELECT count(*) FROM v29_cordis.requests") or 0)
    result = worker.drive(run_id)
    fds_after = len(os.listdir("/dev/fd"))
    MEASUREMENTS["drive"] = {k: result[k] for k in ("status", "steps", "terminal")}

    check(result["terminal"] is True and result["status"] == "terminal_success",
          f"N3: the run reached terminal_success ({result['status']}, steps={result['steps']})")
    check(result["steps"] == 4, f"N3: model, two tools and a final model ran ({result['steps']})")
    lanes = [(item.get("kind"), item.get("lane")) for item in result["trail"]]
    check(("tool_call", "native_tool") in lanes, f"N3: the tool effects used the native lane ({lanes})")
    check(("model_call", "v25_model") not in lanes,
          "N3: the model effects never used the V25 lane")
    native_trail = [item for item in result["trail"] if item.get("lane") == "native_tool"]
    check(len(native_trail) == 2, f"N3: exactly two native tool steps ({native_trail})")
    for item in native_trail:
        check(item["settlement"] == "withheld",
              f"N3: the native result was withheld from the worker ({item})")
        check(item["driver_decision"] == "continue",
              f"N3: a committed native settle continues the loop ({item})")

    check(gateway.stats.begin_count == 2, "N3: one binding per native tool pin")
    check(gateway.stats.ready_count == 2, "N3: both generations published ready")
    check(gateway.stats.spawn_count == 2, "N3: exactly two children were spawned")
    check(gateway.stats.send_count == 2, "N3: exactly two tool dispatches were sent")
    check(gateway.stats.host_calls == 2, "N3: exactly two frames were written to a child")
    check(gateway.stats.settle_committed == 2, "N3: both native settles committed")
    check(gateway.stats.settle_refused == 0, "N3: no native settle was refused")
    check(gateway.stats.resends == 0, "N3: no native call was resent")
    check(gateway.stats.driver_settles == 0, "N3: the gateway never settled a driver effect")

    tool_effects = _read(world.bootstrap, """
        SELECT e.effect_id::text, e.status, e.input->>'key',
               e.outcome_digest, b.outcome_digest, b.settled_at IS NOT NULL
          FROM v29_cordis.effects e
          JOIN v29_cordis.native_effect_bindings b ON b.effect_id=e.effect_id
         WHERE e.run_id=%s::uuid AND e.kind='tool_call'
         ORDER BY e.input->>'key'""", (run_id,))
    check(len(tool_effects) == 2, f"N3: two bound tool effects exist ({tool_effects})")
    for effect_id, status, key, receipt_digest, bound_digest, settled in tool_effects:
        check(status == "succeeded", f"N3: {key} has a success receipt")
        check(settled is True, f"N3: {key} is settled once")
        check(receipt_digest == bound_digest,
              f"N3: {key} association digest equals the receipt digest")
        check(len(receipt_digest) == 64, f"N3: {key} receipt digest is a sha256")
    check({row[2] for row in tool_effects} == {READ_FILE_SLOT, GET_CODE_STRUCTURE_SLOT},
          "N3: both frozen tool slots were dispatched exactly once")
    check(_scalar(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_settle_permits") == 0,
          "N3: no settle permit survives the run")

    requests_after = int(_scalar(world.bootstrap, "SELECT count(*) FROM v29_cordis.requests") or 0)
    check(requests_after == requests_before,
          f"N3: the native settles wrote no second receipt authority "
          f"({requests_before}->{requests_after})")
    check(fds_after == fds_before,
          f"N3: the run leaks no file descriptor ({fds_before}->{fds_after})")

    # The second model turn received both tool receipts.
    history = _read(world.bootstrap, """
        SELECT status, outcome->'body'->'result'->>'status'
          FROM v29_cordis.effects
         WHERE run_id=%s::uuid AND kind='tool_call' ORDER BY created_at""", (run_id,))
    check(len(history) == 2 and all(row[0] == "succeeded" for row in history),
          f"N3: both tool receipts are durable for the next turn ({history})")
    check(_scalar(world.bootstrap,
                  "SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid"
                  " AND kind='tool_call' AND status='ready'", (run_id,)) == 0,
          "N3: no tool effect was left ready after the run")

    # Close is idempotent for authority: the bindings released only on a proof.
    check(gateway.stats.release_confirmed == 2,
          f"N3: both bindings released with confirmed cleanup ({gateway.stats.release_confirmed})")
    releases = _read(world.bootstrap, """
        SELECT state, cleanup_status FROM v29_cordis.native_runtime_bindings
         WHERE run_id=%s::uuid ORDER BY generation_id""", (run_id,))
    check(all(row[0] == "released" and row[1] == "confirmed" for row in releases),
          f"N3: every binding is released/confirmed ({releases})")

    # Lost ACK: re-read the original receipt, never settle twice.
    effect_id = tool_effects[0][0]
    owner = ProviderOwner(owner_key=run_id, fence={}, catalog={})
    settled_before = gateway.stats.settle_committed
    replay = gateway.reconcile(owner, effect_id, {})
    check(replay.settlement == "withheld" and replay.driver_decision == "continue",
          f"N3: reconcile continues on a durable receipt ({replay})")
    check(replay.replayed is True, "N3: reconcile reports a replayed receipt")
    check(gateway.stats.settle_committed == settled_before,
          "N3: reconcile wrote no second settle")
    check(gateway.stats.host_calls == 2, "N3: reconcile resent nothing")
    check(gateway.probe(effect_id)["status"] == "settled",
          "N3: the probe reads the same terminal receipt")

    # A closed owner cannot dispatch again.
    dispatch = GatewayDispatch(
        effect_id=effect_id, run_id=run_id, kind="tool_call",
        input={"key": READ_FILE_SLOT, "pin_id": "0" * 8, "args": {}},
        context={"attempt": 1, "fence": 1, "owner": world.runtime_login})
    after_close = gateway.send(owner, dispatch)
    check(after_close.disposition == "responded_error"
          and after_close.driver_decision == "stop_recovery",
          f"N3: a closed owner is refused ({after_close})")
    check(gateway.stats.host_calls == 2 and gateway.stats.spawn_count == 2,
          "N3: the closed-owner refusal spawned nothing and wrote no frame")
    check(after_close.error.get("detail", {}).get("reason") == "binding_missing",
          f"N3: the closed owner is refused as an unknown binding ({after_close.error})")

    MEASUREMENTS["run"] = run_id
    MEASUREMENTS["gateway"] = gateway.summary()


def check_crash(world: World) -> None:
    """Crash after the child's frame, before the gateway can trust the result.

    The hook kills the real child.  The conservative outcome is *not* a success
    receipt: the gateway records the attempt as `unknown`, the run becomes
    `blocked_unknown`, and the supervisor's reap proves the cleanup before the
    binding is released.  Nothing is resent and no second child is spawned.
    """
    run_id = _start_run(world)
    calls: list[int] = []
    state: dict[str, Any] = {"crashed": False}

    def crash(executor: nex.NativeServiceExecutor) -> None:
        # Fire on the first *tool* frame: the handshake has stats.call_count == 0.
        if state["crashed"] or executor.stats.call_count < 1:
            return
        state["crashed"] = True
        executor.kill()
        raise RuntimeError("injected_crash_after_child_frame")

    gateway = make_gateway(world,
                           fallback=FakeProviderGateway(model_handler=model_handler(calls)),
                           hooks=nex.ExecutorHooks(after_child_frame_received=crash))
    driver = agent_loop.SqlDriver(world.runtime, world.bootstrap)
    worker = RuntimeWorker(
        driver, gateway, max_steps=8,
        effect_lanes=PinnedEffectLaneResolver({run_id: LanePins(model="legacy",
                                                               tool="native_tool")}))
    result = worker.drive(run_id)
    check(state["crashed"] is True, "N3: the crash hook fired on the real child")
    check(result["terminal"] is False,
          f"N3: the crashed run is not terminal ({result['status']})")
    check(result["blocked_unknown"] is True,
          f"N3: the crash blocks the run instead of inventing a result ({result['status']})")
    trail = [item for item in result["trail"] if item.get("lane") == "native_tool"]
    check(len(trail) == 1, f"N3: exactly one native dispatch was attempted ({trail})")
    check(trail[0]["driver_decision"] == "stop_recovery",
          f"N3: the crash stops recovery instead of retrying ({trail})")
    check(gateway.stats.resends == 0, "N3: the crash was not converted into a resend")
    check(gateway.stats.spawn_count == 2, "N3: no extra child was spawned after the crash")
    check(gateway.stats.host_calls == 1,
          f"N3: exactly one frame reached a child ({gateway.stats.host_calls})")
    check(gateway.stats.settle_committed == 0,
          "N3: the crash produced no success settlement")

    receipts = _read(world.bootstrap, """
        SELECT status FROM v29_cordis.effects
         WHERE run_id=%s::uuid AND kind='tool_call' ORDER BY created_at""", (run_id,))
    check(all(row[0] in ("claimed", "unknown", "ready") for row in receipts),
          f"N3: the crashed tool effects carry no success receipt ({receipts})")
    check(_scalar(world.bootstrap, """
        SELECT count(*) FROM v29_cordis.effects
         WHERE run_id=%s::uuid AND kind='tool_call' AND status IN ('succeeded','failed')""",
        (run_id,)) == 0,
        "N3: no tool receipt claims a result after the crash")
    check(_scalar(world.bootstrap, """
        SELECT count(*) FROM v29_cordis.effects
         WHERE run_id=%s::uuid AND kind='tool_call' AND status='unknown'""",
        (run_id,)) == 1,
        "N3: the crashed attempt is recorded as unknown")

    # The worker closes the owner on `blocked_unknown`; that close must reap the
    # killed child and prove the cleanup instead of leaving a live binding.
    bindings = _read(world.bootstrap, """
        SELECT binding_id::text, state, cleanup_status
          FROM v29_cordis.native_runtime_bindings
         WHERE run_id=%s::uuid ORDER BY generation_id""", (run_id,))
    check(len(bindings) == 2, "N3: both crash bindings are visible")
    check(all(row[1] in ("released", "revoked") for row in bindings),
          f"N3: the crash left no ready binding ({bindings})")
    check(gateway.stats.release_confirmed >= 1,
          "N3: the crashed generation was released only on a proven reap")
    MEASUREMENTS["crash"] = {"run": run_id, "status": result["status"],
                             "blocked_unknown": True,
                             "settle_committed": gateway.stats.settle_committed,
                             "host_calls": gateway.stats.host_calls}


def check_unproven_release(world: World) -> None:
    run_id = _start_run(world)
    calls: list[int] = []
    gateway = make_gateway(world,
                           fallback=FakeProviderGateway(model_handler=model_handler(calls)))
    owner = gateway.start(run_id, {"run_id": run_id}, {"run_id": run_id})
    check(gateway.stats.spawn_count == 2, "N3: the unproven-release run started two children")
    stubbed: list[int] = []

    def unproven(self, **_kwargs: Any) -> nex.CleanupResult:
        stubbed.append(1)
        return nex.CleanupResult(status="unknown", reaped=False,
                                 detail="test stub: reap never proven")

    for generation in gateway._generations[run_id].values():  # noqa: SLF001 - test stub
        if generation.executor is not None:
            generation.executor.dispose = unproven.__get__(generation.executor)  # type: ignore[assignment]
    # Logical revocation without a proven release is observable on its own.
    probe_binding = gateway._generations[run_id][READ_FILE_SLOT]  # noqa: SLF001
    revoked = _native_call(world.runtime, "native_binding_revoke", {
        "v": 1, "binding_id": probe_binding.binding_id,
        "generation_id": probe_binding.generation_id, "reason": "gate_probe"},
        "N3: unproven revoke")
    check(revoked["state"] == "revoked" and revoked["cleanup_status"] == "pending",
          f"N3: revoke records cleanup pending ({revoked['state']}/{revoked['cleanup_status']})")
    observed = _native_call(world.runtime, "native_binding_get_v1",
                            {"v": 1, "binding_id": probe_binding.binding_id},
                            "N3: unproven read")
    check(observed["state"] == "revoked" and observed["cleanup_status"] == "pending",
          "N3: a revoked binding with an unproven cleanup is readable as revoked/pending")

    gateway.close(owner)
    check(len(stubbed) == 2, "N3: both supervisors were asked to dispose")
    states = _read(world.bootstrap, """
        SELECT state, cleanup_status FROM v29_cordis.native_runtime_bindings
         WHERE run_id=%s::uuid ORDER BY generation_id""", (run_id,))
    check(all(row[0] == "revoked" and row[1] == "unknown" for row in states),
          f"N3: an unproven cleanup stays revoked/unknown ({states})")
    check(gateway.stats.release_unknown == 2,
          f"N3: both deferred releases are counted ({gateway.stats.release_unknown})")
    check(gateway.stats.release_confirmed == 0,
          "N3: an unproven cleanup is never counted as a confirmed release")
    MEASUREMENTS["unproven"] = {"run": run_id, "deferred": gateway.stats.release_unknown}


def check_cached_response_after_revoke(world: World) -> None:
    """A valid cached child response released after revoke can never succeed.

    The hook pauses exactly after the child frame is received and before the
    gateway hands it to ``native_effect_settle``.  The paused frame identifies
    the generation that is actually in flight (``paused["slot"]``), and *that*
    generation is the revoke target -- never a sibling.  The frozen settle guard
    must then refuse the released response for that exact effect, leaving no
    success receipt, no committed settlement and no outcome for it.

    One run owns one native generation per tool slot, and both tool effects are
    independent by contract (``v29-g8-g10-common-contract.md``: the three effect
    lanes are chosen per effect within one run).  Every assertion below is
    therefore scoped to the revoked effect's identity, so a sibling that was
    never revoked can never be mistaken for a revoked-response success.
    """
    run_id = _start_run(world)
    calls: list[int] = []
    entered = threading.Event()
    release = threading.Event()
    paused: dict[str, Any] = {}
    settle_calls: list[dict[str, Any]] = []

    def hook(executor: Any) -> None:
        # Ignore the handshake frame: only a tool-call response is the cached
        # reply this vector releases after revoke.
        if getattr(executor, "handshake", None) is None:
            return
        # Publish the in-flight generation *before* the main thread revokes, so
        # the revoke target and the paused cached response share one identity.
        if "slot" not in paused:
            for slot, candidate in (getattr(gateway, "_generations", {}).get(run_id) or {}).items():
                if candidate.executor is executor:
                    paused.update(slot=slot, binding_id=candidate.binding_id,
                                  generation_id=candidate.generation_id,
                                  owner_epoch=candidate.owner_epoch)
                    break
        entered.set()
        if not release.wait(30.0):
            raise RuntimeError("cached-response hook timeout")

    gateway = make_gateway(
        world, fallback=FakeProviderGateway(model_handler=model_handler(calls)),
        hooks=nex.ExecutorHooks(after_child_frame_received=hook),
    )
    # Observe the frozen settle attempt itself.  A bind-stage refusal never
    # reaches this seam, so a refusal recorded here proves the settle guard ran
    # for the target effect (the gateway counter alone mixes both stages).
    original_settle = gateway._settle

    def recording_settle(generation: Any, effect_id: str, settlement_class: str,
                         attempt: int, fence: int, claim_owner: str,
                         output: Any, usage: Any) -> Any:
        committed = original_settle(generation, effect_id, settlement_class,
                                    attempt, fence, claim_owner, output, usage)
        settle_calls.append({"slot": generation.slot, "effect_id": str(effect_id),
                             "committed": committed is not None})
        return committed

    gateway._settle = recording_settle
    driver = agent_loop.SqlDriver(world.runtime, world.bootstrap)
    worker = RuntimeWorker(
        driver, gateway, max_steps=8,
        effect_lanes=PinnedEffectLaneResolver({run_id: LanePins(model="legacy",
                                                               tool="native_tool")}),
    )
    result: list[dict[str, Any]] = []
    thread = threading.Thread(target=lambda: result.append(worker.drive(run_id)))
    thread.start()
    owner = ProviderOwner(run_id)
    try:
        check(entered.wait(30.0), "N3: cached response reached the pre-settle hook")
        check("slot" in paused, "N3: the paused response maps to an in-flight native generation")
        target_slot = paused["slot"]
        generations = dict(getattr(gateway, "_generations", {}).get(run_id, {}))
        check(set(generations) == set(NATIVE_SLOTS),
              f"N3: the run owns exactly the two native generations ({sorted(generations)})")
        generation = generations[target_slot]
        check(generation.slot == target_slot
              and generation.binding_id == paused["binding_id"]
              and generation.generation_id == paused["generation_id"],
              "N3: the paused generation is the revoke target")
        binding_rows = _read(world.bootstrap, """
            SELECT count(*) FROM v29_cordis.native_effect_bindings
             WHERE binding_id=%s::uuid""", (generation.binding_id,))
        check(int(binding_rows[0][0]) == 1,
              "N3: the target binding is established before the cached response is released")
        revoked = _native_call(world.runtime, "native_binding_revoke", {
            "v": 1, "binding_id": generation.binding_id,
            "generation_id": generation.generation_id, "reason": "cached_after_revoke"},
            "N3: cached-response revoke")
        check(revoked.get("state") == "revoked",
              f"N3: the target binding is revoked before the cached response is released ({revoked})")
        release.set()
        thread.join(60.0)
        check(not thread.is_alive(), "N3: the cached-response worker terminated")
        check(bool(result), "N3: the cached-response worker reported")
        outcome = result[0]
        check(outcome.get("status") != "terminal_success",
              f"N3: a response released after revoke is not a success ({outcome.get('status')})")
        target_rows = _read(world.bootstrap, """
            SELECT effect_id::text, status, outcome_digest FROM v29_cordis.effects
             WHERE run_id=%s::uuid AND kind='tool_call' AND input->>'key'=%s""",
            (run_id, target_slot))
        check(len(target_rows) == 1,
              f"N3: the revoked slot owns exactly one tool effect ({target_rows})")
        target_effect_id, target_status, target_digest = target_rows[0]
        check(target_status != "succeeded",
              f"N3: the revoked effect never succeeded ({target_status})")
        check(target_digest is None,
              f"N3: the revoked effect keeps no published outcome digest ({target_digest})")
        target_settles = [item for item in settle_calls if item["effect_id"] == target_effect_id]
        check(bool(target_settles),
              "N3: the frozen settle guard was reached for the revoked effect")
        check(all(not item["committed"] for item in target_settles),
              f"N3: the frozen settle guard refused every released attempt ({target_settles})")
        check(int(gateway.stats.settle_refused) >= 1,
              f"N3: the gateway recorded the refusal ({gateway.stats.settle_refused})")
        check(int(gateway.stats.settle_committed) == 0,
              "N3: no native settlement committed for this run")
        receipts = _read(world.bootstrap, """
            SELECT count(*) FROM v29_cordis.native_effect_bindings b
              JOIN v29_cordis.effects e ON e.effect_id=b.effect_id
             WHERE e.run_id=%s::uuid AND e.effect_id=%s::uuid AND e.status='succeeded'""",
            (run_id, target_effect_id))
        check(int(receipts[0][0]) == 0,
              "N3: the revoked effect wrote no success receipt")
        MEASUREMENTS["cached_after_revoke"] = {
            "run": run_id,
            "paused_slot": target_slot,
            "revoked_slot": target_slot,
            "target_effect": target_effect_id,
            "target_status": target_status,
            "target_outcome_digest": target_digest,
            "target_settle_calls": len(target_settles),
            "target_settle_committed": sum(1 for item in target_settles if item["committed"]),
            "target_settle_refused": sum(1 for item in target_settles if not item["committed"]),
            "guard_reached": bool(target_settles),
            "settle_refused": gateway.stats.settle_refused,
            "settle_committed": gateway.stats.settle_committed,
            "status": outcome.get("status"),
            "revoke_committed_before_release": True,
        }
    finally:
        release.set()
        if thread.is_alive():
            thread.join(30.0)
        try:
            gateway.close(owner)
        except Exception:  # noqa: BLE001 - teardown is reported by world
            pass


def check_negatives(world: World) -> None:
    """Every refusal starts no child and writes no frame.

    Each negative gets its own run: `(run_id, pin_id)` is unique by design, so a
    refused attempt must never share a run with a legitimate one.
    """
    spawns = 0

    # 1. Wrong pin: `native_binding_begin` refuses, nothing is spawned.
    pin_run = _start_run(world)
    bad_plan = NativeRunPlan(
        run_id=pin_run, install_id=str(world.install_id),
        activation_id=str(world.native_owner.episode_id),
        pins={slot: str(uuid.uuid4()) for slot in NATIVE_SLOTS})
    bad_pin_gateway = make_gateway(world, plan_resolver=lambda _rid: bad_plan,
                                   fallback=FakeProviderGateway(model_handler=model_handler([])))
    try:
        bad_pin_gateway.start(pin_run, {"run_id": pin_run}, {"run_id": pin_run})
    except NativeGatewayError as exc:
        check(exc.code.startswith("binding_begin_"),
              f"N3: a wrong pin is refused by the narrow entry ({exc.code})")
    else:
        raise AssertionError("N3: a wrong pin started a generation")
    check(bad_pin_gateway.stats.spawn_count == 0, "N3: the wrong pin spawned no child")
    spawns += bad_pin_gateway.stats.spawn_count

    # 2. Wrong catalog/artifact: refused before spawn, and its reservation is
    #    revoked rather than left `starting`.
    catalog_run = _start_run(world)
    wrong = json.loads(json.dumps(world.descriptor.payload()))
    wrong["artifact"]["digest"] = "f" * 64
    wrong_descriptor = nc.NativeServiceDescriptorV1.from_payload(wrong)
    wrong_gateway = make_gateway(world, descriptor=wrong_descriptor,
                                 fallback=FakeProviderGateway(model_handler=model_handler([])))
    try:
        wrong_gateway.start(catalog_run, {"run_id": catalog_run}, {"run_id": catalog_run})
    except NativeGatewayError as exc:
        check(exc.code in ("descriptor_artifact_mismatch", "descriptor_catalog_mismatch"),
              f"N3: a foreign descriptor is refused before spawn ({exc.code})")
    except nex.NativeExecutorError as exc:
        check(exc.code in ("artifact_mismatch", "artifact_path_required"),
              f"N3: the wrong catalog is refused ({exc.code})")
    else:
        raise AssertionError("N3: a wrong descriptor started a generation")
    check(wrong_gateway.stats.spawn_count == 0, "N3: the wrong catalog spawned no child")
    abandoned = _read(world.bootstrap, """
        SELECT state, cleanup_status FROM v29_cordis.native_runtime_bindings
         WHERE run_id=%s::uuid ORDER BY generation_id""", (catalog_run,))
    check(abandoned == [] or all(row[0] in ("revoked", "released") for row in abandoned),
          f"N3: a refused start leaves no live reservation ({abandoned})")
    spawns += wrong_gateway.stats.spawn_count

    # 3. Stale generation, frozen-writer bypass and an unknown claim token all
    #    run against one live generation.
    live_run = _start_run(world)
    gateway = make_gateway(world,
                           fallback=FakeProviderGateway(model_handler=model_handler([])))
    owner = gateway.start(live_run, {"run_id": live_run}, {"run_id": live_run})
    generation = gateway._generations[live_run][READ_FILE_SLOT]  # noqa: SLF001
    stale = _native_call(world.runtime, "native_binding_publish_ready", {
        "v": 1, "binding_id": generation.binding_id,
        "generation_id": generation.generation_id + 5,
        "owner_epoch": generation.owner_epoch}, "N3: stale ready")
    check(stale.get("error", {}).get("code") == "stale_generation",
          f"N3: a stale generation cannot publish ready ({stale})")

    # Settle one model turn so a real `tool_call` effect exists to attack.
    driver = agent_loop.SqlDriver(world.runtime, world.bootstrap)
    step = driver.step(live_run)
    check(step is not None and step.kind == "model_call",
          "N3: the negative run claimed its model effect")
    model_result = gateway.send(owner, GatewayDispatch(
        effect_id=step.effect_id, run_id=live_run, kind=step.kind, input=dict(step.input),
        context={**dict(step.context),
                 **{name: step.token[name] for name in ("attempt", "fence", "owner")}}))
    driver.settle(live_run, step.effect_id, step.token,
                  settlement_envelope(step, model_result))
    tool_row = _read(world.bootstrap, """
        SELECT effect_id::text FROM v29_cordis.effects
         WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready'
         ORDER BY effect_id LIMIT 1""", (live_run,))
    check(len(tool_row) == 1, "N3: the negative run has one ready tool effect")
    tool_effect = tool_row[0][0]
    _raw, claim, _request = fx.advance(world.runtime, tool_effect, fx.claim(5000),
                                       label="N3: negative claim")
    forged = {"v": 1, "class": "success", "claim": claim["claim"],
              "body": {"kind": "tool_call",
                       "result": {"status": "ok", "output": {"forged": True}, "usage": None}}}
    try:
        fx.advance(world.runtime, tool_effect, forged, commit=False, label="N3: bypass")
    except migrations.psycopg2.Error as exc:
        world.runtime.rollback()
        check("native effect settlement requires native_effect_settle" in str(exc),
              f"N3: the frozen advance writer refuses an unbound native-pinned effect ({exc})")
    else:
        world.runtime.rollback()
        raise AssertionError("N3: advance settled a native-pinned effect without the lane")
    not_sent = {"v": 2, "class": "not_sent", "claim": claim["claim"],
                "body": {"kind": "tool_call", "request_key": "g10/n3/not-sent"}}
    try:
        with world.runtime.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)",
                           (tool_effect, canonical_json_bytes(not_sent)))
            cursor.fetchone()
    except migrations.psycopg2.Error as exc:
        world.runtime.rollback()
        check("native effect settlement requires native_effect_settle" in str(exc),
              f"N3: advance_v2 not_sent is refused too ({exc})")
    else:
        world.runtime.rollback()
        raise AssertionError("N3: advance_v2 settled a native-pinned effect")
    check(_scalar(world.bootstrap,
                  "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                  (tool_effect,)) == "claimed",
          "N3: both bypass attempts left the effect claimed")

    refused = gateway.send(owner, GatewayDispatch(
        effect_id=tool_effect, run_id=live_run, kind="tool_call",
        input={"key": READ_FILE_SLOT, "pin_id": generation.pin_id, "args": {}},
        context={"attempt": 9, "fence": 9, "owner": world.runtime_login}))
    check(refused.settlement == "withheld" and refused.driver_decision == "stop_recovery",
          f"N3: an unknown claim token stops recovery ({refused})")
    check(gateway.stats.host_calls == 0 and gateway.stats.settle_committed == 0,
          "N3: the refused dispatch wrote no frame and settled nothing")
    check(gateway.stats.spawn_count == 2,
          "N3: the live generation spawned exactly two children")

    gateway.close(owner)
    spawns += gateway.stats.spawn_count
    MEASUREMENTS["negatives"] = {"spawns": spawns,
                                 "host_calls_refused": 0,
                                 "bypass_refused": True}


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def check_static() -> None:
    text = (ROOT / "v29" / "runtime" / "native_tool_gateway.py").read_text(encoding="utf-8")
    for forbidden in (".settle(", "self.driver", "psycopg2", "socket", "urllib"):
        check(forbidden not in text,
              f"N3: the gateway does not reference {forbidden}")
    check("withheld" in text and "stop_recovery" in text,
          "N3: the gateway's settlement vocabulary is the worker's")
    check("native_effect_settle" in text and "native_effect_bind" in text,
          "N3: the gateway only uses the N1 narrow entries")
    check("INSERT INTO" not in text and "UPDATE v29_cordis" not in text,
          "N3: the gateway never writes a table directly")
    check(wire.canonical_bytes({"a": "x\ny"}) == b'{"a":"x\\ny"}',
          "N3: the SQL wire uses the host/SQL canonical dialect")
    check(canonical_json_bytes({"a": "x\ny"}) != wire.canonical_bytes({"a": "x\ny"}),
          "N3: the envelope dialect is provably different (so it is never used here)")


def main() -> int:
    check_static()
    static_cases = CASES
    if not ARTIFACT.is_file():
        not_run("real_swift_child: build/repoprompt-tool-host is absent")
        print(f"[not_run] v29 g10 n3 native service live; reason=artifact_absent; cases={CASES}")
        return 0
    registration = _registration()
    if registration["registered"] and not registration["digest_matches"]:
        print(f"g10_n3_registration pinned={registration['pinned_sha256']}"
              f" actual={registration['actual_sha256']}"
              f" pinned_bytes={registration['pinned_bytes']}"
              f" actual_bytes={registration['actual_bytes']} matches=false")
        not_run("step31_registration_digest_drift: registered pin predates the final SQL; "
                "the migration single-writer must re-pin")
    world = None
    try:
        world = open_world()
        check_mixed_lanes(world)
        check_crash(world)
        check_unproven_release(world)
        check_cached_response_after_revoke(world)
        check_negatives(world)
        orphans = _read(world.bootstrap, "SELECT count(*) FROM v29_cordis.native_runtime_bindings"
                                         " WHERE state IN ('starting','ready')")
        check(int(orphans[0][0]) == 0,
              f"N3: no binding is left live after the gate ({orphans})")
        print(f"g10_n3 chain={world.chain} applied={','.join(str(v) for v in world.applied)}")
        print(f"g10_n3_drive {MEASUREMENTS.get('drive')}")
        print(f"g10_n3_gateway {MEASUREMENTS.get('gateway')}")
        print(f"g10_n3_crash {MEASUREMENTS.get('crash')}")
        print(f"g10_n3_unproven {MEASUREMENTS.get('unproven')}")
        print(f"g10_n3_cached_after_revoke {json.dumps(MEASUREMENTS.get('cached_after_revoke', {}), sort_keys=True)}")
        print(f"g10_n3_negatives {MEASUREMENTS.get('negatives')}")
    finally:
        if world is not None:
            close_world(world)
    not_run("code_signing_and_protected_staging")
    not_run("sandbox_or_cross_uid_isolation")
    not_run("runtime_network_deny_beyond_static_symbols")
    not_run("real_provider_joint_call: out of scope for the offline tool lane")
    print(f"[not_run] code_signing_and_protected_staging: N2/N3 scope ({len(NOT_RUN)} notes)")
    print(f"[passed] v29 g10 n3 native service live; cases={CASES}; "
          f"static={static_cases}; live={CASES - static_cases}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover - gate failure path
        print(f"[failed] v29 g10 n3 native service live; cases={CASES}; error={exc}",
              file=sys.stderr)
        traceback.print_exc()
        raise
