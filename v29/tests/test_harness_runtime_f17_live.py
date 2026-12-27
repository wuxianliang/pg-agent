#!/usr/bin/env python3
"""R2 F17: real V25 settlement, interruption, fresh opt-in Harness recovery."""
from __future__ import annotations
import os, sys, tempfile, uuid
from pathlib import Path
from types import SimpleNamespace
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(Path(__file__).resolve().parent))
CASES = 0

def check(v, label):
    global CASES
    CASES += 1
    if not v: raise AssertionError(label)

def open_g5h_world():
    import cordis_b5_fixture as fx
    import v29.migrations as migrations
    from test_settlement_projection import POLICY
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "r2-f17")
    bootstrap = cluster.connect()
    registry = migrations._load_step_registry(profile="g5h")
    applied = migrations._apply_registered_steps(bootstrap, registry)
    check(tuple(applied) == migrations.G5H_REQUIRED_VERSIONS, f"g5h applied {applied}")
    loader_handle = fx.open_login(cluster, "v29_loader_admin")
    runtime_handle = fx.open_login(cluster, "v29_runtime")
    operator_handle = fx.open_login(cluster, "v29_operator")
    loader = loader_handle.connection
    root = fx.install_root(loader, label="F17 root")
    root_owner = fx.activate(loader, bootstrap, root.payload["fiber_id"], max_steps=64, label="F17 root").owner
    def provide(key, version, label):
        node = fx.install_owned(loader, bootstrap, root_owner,
            provides=[{"key": key, "descriptor": {"capability": "tool_call" if key != "slot:model:main" else "model_call"},
                       "contract_version": version}], label=label)
        fx.activate(loader, bootstrap, node.payload["fiber_id"], max_steps=64, label=label + " activation")
    provide("slot:model:main", "f17-model-v1", "F17 model")
    provide("slot:tools:main", "f17-tools-v1", "F17 tools")
    provide("gc08.process", "f17-process-v1", "F17 process")
    runner = fx.install_owned(loader, bootstrap, root_owner,
        requires=["slot:model:main", "slot:tools:main", "gc08.process"], label="F17 runner")
    runner_owner = fx.activate(loader, bootstrap, runner.payload["fiber_id"], max_steps=64, label="F17 runner activation").owner
    with bootstrap.cursor() as cursor:
        cursor.execute("INSERT INTO v29_cordis.compensation_policies (compensation_policy_id, policy_version, template, template_canonical_bytes, unknown_safe, approval_required, created_by) VALUES (%s,'f17','{}'::jsonb,convert_to('{}','UTF8'),true,false,'f17-test')", (POLICY,))
    bootstrap.commit()
    return SimpleNamespace(cluster=cluster, bootstrap=bootstrap, loader=loader, runtime=runtime_handle.connection,
                           operator=operator_handle.connection, runtime_login=runtime_handle.login, runner_fiber=runner_owner.fiber_id)

class CountingHarness:
    def __init__(self):
        self.starts = 0; self.sends = 0
    def start(self, *a, **k):
        self.starts += 1; raise AssertionError("recovery must not start Harness")
    def send(self, *a, **k):
        self.sends += 1; raise AssertionError("recovery must not send Harness")
    def close(self, *a, **k): return None

def main():
    import test_settlement_projection as sp
    import test_g3_process_wire as process_wire
    from v29.exec import native, process
    from v29.runtime.cordis_sql_driver import CordisSqlDriver
    from v29.runtime.settlement_projection import SettlementProjectionWriter
    from v29.runtime.worker import RuntimeWorker
    world = sp.open_world()
    try:
        interpreter = process_wire.gc06_fd_capable_python()
        with tempfile.TemporaryDirectory() as tmp:
            trusted = str(Path(tmp, "trusted").resolve())
            os.makedirs(os.path.join(trusted, "private"), mode=0o700, exist_ok=True)
            os.makedirs(os.path.join(trusted, "evidence"), mode=0o700, exist_ok=True)
            artifact = os.path.join(trusted, "f17-tool.py")
            Path(artifact).write_text(process_wire.GC06_CHILD_SCRIPT); os.chmod(artifact, 0o600)
            artifact_bytes = Path(artifact).read_bytes()
            count_path = os.path.join(trusted, "private", "f17.count")
            args = {"input": {"case": "success", "count_path": count_path}}
            descriptor = process.make_process_descriptor(artifact_path=artifact, argv0=interpreter, cwd=trusted,
                approval_id="f17-approval", tool="gc08.process", timeout_ms=350,
                max_action_deadline_ms=500, cleanup_margin_ms=300)
            roots = process.trusted_root_entries([trusted, str(Path(interpreter).parent)])
            run_id, driver, tool_step = sp.claim_tool_step(world, args, tool_key="gc08.process")
            effect = sp.effect_row(world.bootstrap, tool_step.effect_id)
            execution_id = "exec-f17-" + uuid.uuid4().hex[:10]
            owner = "f17-owner-" + uuid.uuid4().hex[:8]; fence = "f17-fence-" + uuid.uuid4().hex[:8]
            record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
            record = process.bind_process_record(record, descriptor, artifact_bytes, args)
            envelope = native.make_obligation_create_envelope(execution_id, sp.POLICY)
            envelope["payload"].update({"effect_id": str(effect["effect_id"]), "run_id": str(effect["run_id"]),
                                        "episode_id": str(effect["episode_id"]), "fiber_id": str(effect["fiber_id"])})
            envelope = process.attach_process_invocation(envelope, process.make_process_invocation(descriptor, args))
            evidence_dir = os.path.join(trusted, "evidence", execution_id); os.mkdir(evidence_dir, 0o700)
            owner_conn = sp.open_exec_owner_login(world.cluster, owner, fence)
            try:
                execute_owner = native.NativeOwnerExecute(native.PermitAuthorityTransport(owner_conn), trusted_roots=roots)
                code, report = execute_owner.execute(record, native.make_auth(owner, fence), evidence_dir, envelope)
                check(code == 0 and report.get("stage") == "settled" and report.get("outcome") == "responded_ok", f"real V25 settle: {code} {report}")
                check(sp.effect_row(world.bootstrap, tool_step.effect_id)["status"] == "claimed", "Cordis still claimed after V25 settle")
                with owner_conn.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s AND attempt=1", (execution_id,))
                    settle_before = cursor.fetchone()[0]
                owner_conn.rollback()
                check(settle_before == 1, "one V25 settle receipt")
            finally:
                owner_conn.close()
            # fresh connection: recovery must project before any Harness start/send
            conn = world.cluster.connect(login=world.runtime_login)
            try:
                recovery = CordisSqlDriver(conn, conn, lease_ms=3000, claim_owner="f17-recovery")
                writer = SettlementProjectionWriter(recovery)
                gateway = CountingHarness()
                worker = RuntimeWorker(recovery, gateway, max_steps=1, settlement_projection=writer, harness_opt_in=True)
                result = worker.drive(run_id)
                check(gateway.starts == 0 and gateway.sends == 0, f"zero Harness start/send: {gateway.starts}/{gateway.sends}")
                check(result["steps"] == 1 and result["trail"][0]["disposition"] == "projection_recovery", f"projection recovery: {result}")
                after = sp.effect_row(world.bootstrap, tool_step.effect_id)
                check(after["status"] == "succeeded", f"terminal succeeded: {after['status']}")
                with world.bootstrap.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s AND attempt=1", (execution_id,))
                    check(cursor.fetchone()[0] == settle_before, "no second V25 settle")
                world.bootstrap.rollback()
                check(not os.path.exists(count_path) or len(Path(count_path).read_text().splitlines()) == 1, "no process respawn")
            finally:
                conn.close()
            # positive control: without the projector the same worker does reach Harness start
            run2, _api2 = sp.start_run(world)
            d2 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=3000, claim_owner="f17-control-model")
            model2 = d2.step(run2)
            gw_model = sp.FakeProviderGateway(model_handler={"text": "tool", "tool_calls": [
                {"call_id": "f17-control", "key": "gc08.process", "args": args}], "interaction": None, "final": False, "usage": None})
            own2 = gw_model.start(run2, {"run_id": run2}, {"run_id": run2})
            res2 = gw_model.send(own2, sp.GatewayDispatch(effect_id=model2.effect_id, run_id=run2, kind=model2.kind,
                                                           input=dict(model2.input), context=dict(model2.context)))
            check(d2.settle(run2, model2.effect_id, model2.token, sp.settlement_envelope(model2, res2))["disposition"] == "committed", "control model settled")
            with world.bootstrap.cursor() as cursor:
                cursor.execute("SELECT effect_id FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready'", (run2,))
                step2_effect = cursor.fetchone()[0]
            world.bootstrap.rollback()
            sp.seed_v25_settlement(world, sp.effect_row(world.bootstrap, str(step2_effect)), "responded_ok")
            conn2 = world.cluster.connect(login=world.runtime_login)
            gw2 = CountingHarness()
            try:
                try:
                    RuntimeWorker(CordisSqlDriver(conn2, conn2, lease_ms=3000, claim_owner="f17-control"),
                                  gw2, max_steps=1, harness_opt_in=True).drive(run2)
                except AssertionError:
                    pass
                check(gw2.starts >= 1, f"control path reaches Harness start: {gw2.starts}")
            finally:
                conn2.close()
        print(f"[passed] v29 v25 f17 projection recovery; cases={CASES}; live=true")
        return 0
    finally:
        world.cluster.destroy()

if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 v25 f17 projection recovery; cases={CASES}", file=sys.stderr); raise
