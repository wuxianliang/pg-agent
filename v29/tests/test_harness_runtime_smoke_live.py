#!/usr/bin/env python3
"""R2-05b: real C17 tool through the opt-in Harness worker."""
from __future__ import annotations
import json, os, sys, time, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "v29" / "tests"))
CASES = 0

def check(v, label):
    global CASES
    CASES += 1
    if not v: raise AssertionError(label)

def scalar(conn, sql, args=()):
    with conn.cursor() as c:
        c.execute(sql, args); return c.fetchone()[0]

def call(conn, sql, payload):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    with conn.cursor() as c:
        c.execute(sql, (raw,)); row = c.fetchone()
    val = row[0]
    if isinstance(val, memoryview): val = val.tobytes()
    return json.loads(bytes(val).decode())

def main():
    import test_harness_dispatch_live as r1
    from v29.runtime.gateway import FakeProviderGateway, GatewayDispatch, ProviderOwner
    from v29.runtime.harness_runtime import RoutingGateway
    from v29.runtime.harness_runtime_compose import HarnessRuntimeComposition, PerAttemptHarnessGateway
    from v29.runtime.cordis_sql_driver import CordisSqlDriver
    from v29.runtime.worker import RuntimeWorker, settlement_envelope
    import v29.runtime.harness_dispatch as hd

    world = r1.build_world()
    try:
        lane = os.environ.get("R2_LANE")
        ntools = int(os.environ.get("R2_TOOLS", "1"))
        expect = os.environ.get("R2_EXPECT", "ok")
        split = os.environ.get("R2_SPLIT") == "1"
        if lane:
            record = world.lanes.get(lane)
            check(record is not None and record.get("status") == "READY", f"lane {lane} READY")
            art = record["artifact"]
        else:
            HARNESS = bytes.fromhex("a3617601666f75747075744a6861726e6573732d6f6b6b646973706f736974696f6e626f6b")
            art = r1.build_artifact(world, "r2-harness", r1.fixed_response_wat(HARNESS))
        b = world.bootstrap
        run_id = r1.start_run(world, "r2-smoke")
        driver = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner="r2-model")
        model = driver.step(run_id)
        check(model is not None and model.kind == "model_call", "model claim")
        fake = FakeProviderGateway(model_handler={
            "text": "use tool",
            "tool_calls": [{"call_id": "r2-call-0", "key": r1.TOOL_KEY, "args": {"n": 0}}],
            "interaction": None, "final": False, "usage": None})
        owner = fake.start(run_id, {"run_id": run_id}, {"run_id": run_id})
        result = fake.send(owner, GatewayDispatch(effect_id=model.effect_id, run_id=run_id, kind=model.kind,
                                                  input=dict(model.input), context=dict(model.context)))
        receipt = driver.settle(run_id, model.effect_id, model.token, settlement_envelope(model, result))
        check(receipt.get("disposition") in {"committed", "replay"}, f"model settled {receipt}")
        tool = scalar(b, "SELECT effect_id FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready' ORDER BY created_at LIMIT 1", (run_id,))
        check(tool is not None, "tool effect ready")
        effect_id = str(tool)
        input_doc = json.loads(scalar(b, "SELECT input::text FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,)))
        pin_id = input_doc["pin_id"]
        provider_fiber = str(scalar(b, "SELECT provider_fiber_id FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pin_id,)))
        install = str(scalar(b, "SELECT install_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (provider_fiber,)))
        with b.cursor() as c:
            c.execute("SELECT attestation_id FROM pgagent_wasm.artifact_build_attestation WHERE build_id=%s", (art["build_id"],))
            attestation = str(c.fetchone()[0])
        with b.cursor() as _c:
            _c.execute("GRANT SELECT ON v29_cordis.episode_snapshots TO v29_runtime")
        b.commit()
        rt = world.connect_runtime()
        from v29.runtime.harness_writer import HarnessWriter
        writer = HarnessWriter(rt)
        bound = call(rt, "SELECT v29_cordis.harness_bind_install_artifact(%s::bytea)", {
            "v": 1, "install_id": install, "build_id": art["build_id"], "approval_id": art["approval_id"],
            "attestation_id": attestation, "admission_id": art["admission_id"], "artifact_digest": art["artifact_digest"]})
        check(bound["disposition"] in ("committed", "refused"), f"install bind {bound}")
        with b.cursor() as c:
            c.execute("DELETE FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid", (run_id,))
            c.execute("DELETE FROM v29_cordis.session_bindings WHERE current_run_id=%s::uuid", (run_id,))
            key = "r2-" + uuid.uuid4().hex[:6]
            c.execute("INSERT INTO v29_cordis.requests (principal, request_key, verb, request_canonical_bytes, request_digest) VALUES ('r2',%s,'run_start',%s,%s)", (key, b"{}", "a"*64))
            c.execute("INSERT INTO v29_cordis.session_bindings (session_id, principal, client_session_key, current_run_id, current_run_request_key) VALUES (%s,'r2',%s,%s,%s)",
                      (str(uuid.uuid4()), "c-"+uuid.uuid4().hex[:6], run_id, key))
        b.commit()
        def identity_get(pid):
            value = call(writer, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v": 1, "pin_id": pid})
            writer.rollback()
            return value

        def ensure_stream(run):
            value = call(writer, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v": 1, "run_id": run})
            writer.commit()
            return value
        budget = {"depth": 1, "fuel": 1000000000, "input_bytes": 1048576, "memory_bytes": 16777216, "output_bytes": 1048576, "table_elements": 1024}
        worker_driver = CordisSqlDriver(writer, writer, lease_ms=300_000, claim_owner="r2-worker")
        comp = HarnessRuntimeComposition(connection=writer, driver=worker_driver, ensure_stream=ensure_stream,
            identity_get=identity_get, compose_dispatch=hd.compose_harness_dispatch,
            output_decoder=lambda key, out: {"status": "ok", "output": {"value": out.decode("utf-8", "replace")}, "usage": None}, budget=budget)
        calls = {"n": 0}
        def worker_model(dispatch=None, context=None):
            calls["n"] += 1
            if calls["n"] == 1 and ntools > 1:
                return {"text": "use tool 2", "tool_calls": [{"call_id": "r2-call-2", "key": r1.TOOL_KEY, "args": {}}],
                        "interaction": None, "final": False, "usage": None}
            return {"text": "done", "tool_calls": [], "interaction": None, "final": True, "usage": None}
        model_gateway = FakeProviderGateway(model_handler=worker_model if ntools > 1 else {"text": "done", "tool_calls": [], "interaction": None, "final": True, "usage": None})
        gw = RoutingGateway(model_gateway,
                            PerAttemptHarnessGateway(comp), enabled=True)
        if expect == "timeout":
            with rt.cursor() as c:
                c.execute("SET statement_timeout='300ms'")
            rt.commit()
        if expect == "denied":
            with b.cursor() as c:
                c.execute("REVOKE EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) FROM v29_runtime")
                c.execute("REVOKE EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) FROM PUBLIC")
            b.commit()
            can = scalar(b, "SELECT has_function_privilege(%s, 'pgagent_wasm.execute_step(bytea)', 'EXECUTE')", (world.runtime_login,))
            check(can is False, f"execute_step privilege revoked: {can}")
        if expect == "nostream":
            with b.cursor() as c:
                c.execute("DELETE FROM v29_cordis.session_bindings WHERE current_run_id=%s::uuid", (run_id,))
                c.execute("DELETE FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid", (run_id,))
            b.commit()
        receipts0 = int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts"))
        report = RuntimeWorker(worker_driver, gw, max_steps=(1 if split else 4), harness_opt_in=True).drive(run_id)
        reports = [report]
        if split:
            check(report["steps"] == 1 and report["terminal"] is False, f"first slice one step: {report['steps']}")
            report = RuntimeWorker(CordisSqlDriver(rt, rt, lease_ms=300_000, claim_owner="r2-cont"),
                                   gw, max_steps=4, harness_opt_in=True).drive(run_id)
            reports.append(report)
            check(report["terminal"] is True, "second slice reaches terminal")
        trails = [x for r in reports for x in r["trail"] if x["kind"] == "tool_call"]
        check(len(trails) == ntools, f"tool trails {len(trails)} == {ntools}")
        want = {"ok": "responded_ok", "fail": "responded_error", "unknown": "send_uncertain", "timeout": "send_uncertain", "nostream": "responded_error", "denied": "send_uncertain"}[expect]
        want_decision = "continue" if expect in ("ok", "fail") else ("stop_rejected" if expect == "nostream" else "stop_recovery")
        for item in trails:
            check(item["disposition"] == want and item["driver_decision"] == want_decision and item["settlement"] == "withheld",
                  f"tool trail: {item} err={getattr(getattr(gw.tool_gateway, 'last_result', None), 'error', None)} debt={getattr(getattr(gw.tool_gateway, 'last_result', None), 'residual_debt', None)}")
        check(report["terminal"] is (expect in ("ok", "fail")), "run terminal expectation")
        status = scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
        check(status == {"ok": "succeeded", "fail": "failed", "unknown": "unknown", "timeout": "claimed", "nostream": "claimed", "denied": "claimed"}[expect], f"tool effect status: {status}")
        check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts0 + (0 if expect in ("timeout", "nostream", "denied") else ntools), f"{ntools} receipt(s)")
        events_n = int(scalar(b, "SELECT count(*) FROM v29_cordis.events WHERE effect_id=%s::uuid", (effect_id,)))
        check(events_n == (0 if expect == "nostream" else 1) if expect in ("timeout", "nostream", "denied") else events_n >= 2, f"events projected: {events_n}")
        if expect == "ok":
            outcome_status = scalar(b, "SELECT outcome->'body'->'result'->>'status' FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
            check(outcome_status == "ok", f"committed tool outcome is visible: {outcome_status}")
            check(int(scalar(b, "SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='model_call' AND created_at > (SELECT created_at FROM v29_cordis.effects WHERE effect_id=%s::uuid)", (run_id, effect_id))) >= 1, "history continues after committed tool")
        stream_n = int(scalar(b, "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid", (run_id,)))
        check(stream_n >= ((0 if expect == "nostream" else 1) if expect in ("timeout", "nostream", "denied") else 3 * ntools), f"stream projected: {stream_n}")
        if expect == "ok":
            dup_owner = gw.start(run_id, {}, {})
            eff_att = scalar(b, "SELECT attempt FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
            eff_fen = scalar(b, "SELECT fence FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
            dup = gw.send(dup_owner, GatewayDispatch(effect_id=effect_id, run_id=run_id, kind="tool_call", input={},
                                                     context={"attempt": int(eff_att), "fence": int(eff_fen)}))
            check(dup.replayed is False and dup.driver_decision == "stop_recovery" and dup.residual_debt == {"reason": "replay_owner_unverifiable"}, f"unverified replay stops: {dup}")
            check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts0 + ntools, "duplicate adds no receipt")
            bad = gw.send(dup_owner, GatewayDispatch(effect_id=effect_id, run_id=run_id, kind="tool_call", input={},
                                                     context={"attempt": int(eff_att) + 1, "fence": int(eff_fen)}))
            check(bad.replayed is False and bad.driver_decision == "stop_rejected", f"stale token is not replayed: {bad}")
            if os.environ.get("R2_NONIDLE") == "1":
                with rt.cursor() as c:
                    c.execute("SELECT 1")
                before_nonidle = int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts"))
                nonidle = gw.send(dup_owner, GatewayDispatch(effect_id=effect_id, run_id=run_id, kind="tool_call", input={},
                                                             context={"attempt": int(eff_att), "fence": int(eff_fen)}))
                check(nonidle.disposition == "send_uncertain" and nonidle.residual_debt == {"reason": "connection_not_idle"},
                      f"non-idle rejected: {nonidle}")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == before_nonidle, "non-idle no receipt")
                rt.rollback()

        receipts_before = int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts"))
        again = RuntimeWorker(CordisSqlDriver(rt, rt, lease_ms=300_000, claim_owner="r2-again"),
                              gw, max_steps=4, harness_opt_in=True).drive(run_id)
        check(again["steps"] == 0, f"re-drive is a no-op: {again['steps']}")
        check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts_before, "no receipt on re-drive")

        # E08: opt-in disabled keeps the legacy G4 path and writes zero Harness events.
        run2 = r1.start_run(world, "r2-legacy")
        d2 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner="r2-legacy-model")
        m2 = d2.step(run2)
        check(m2 is not None and m2.kind == "model_call", "legacy model claim")
        legacy = FakeProviderGateway(
            model_handler={"text": "use tool", "tool_calls": [{"call_id": "r2-legacy-call", "key": r1.TOOL_KEY, "args": {}}],
                           "interaction": None, "final": False, "usage": None},
            tool_handlers={r1.TOOL_KEY: {"status": "ok", "output": {"value": 2}, "usage": None}})
        own2 = legacy.start(run2, {"run_id": run2}, {"run_id": run2})
        r2m = legacy.send(own2, GatewayDispatch(effect_id=m2.effect_id, run_id=run2, kind=m2.kind,
                                                 input=dict(m2.input), context=dict(m2.context)))
        check(d2.settle(run2, m2.effect_id, m2.token, settlement_envelope(m2, r2m))["disposition"] == "committed", "legacy model settled")
        tool2 = str(scalar(b, "SELECT effect_id FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready' ORDER BY created_at LIMIT 1", (run2,)))
        legacy_worker = RuntimeWorker(CordisSqlDriver(rt, rt, lease_ms=300_000, claim_owner="r2-legacy"), legacy, max_steps=4)
        legacy_report = legacy_worker.drive(run2)
        check(scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (tool2,)) == "succeeded", "legacy tool succeeded")
        check(int(scalar(b, "SELECT count(*) FROM v29_cordis.events WHERE effect_id=%s::uuid AND entity_type='harness_attempt'", (tool2,))) == 0, "zero harness events with opt-in off")
        if os.environ.get("R2_F02") == "1":
            import threading
            nw = int(os.environ.get("R2_WORKERS", "2"))
            run4 = r1.start_run(world, "r2-f02")
            d4 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner="f02-model")
            m4 = d4.step(run4); check(m4 is not None, "f02 model claim")
            f4 = FakeProviderGateway(model_handler={"text": "tool", "tool_calls": [{"call_id": "f02-call", "key": r1.TOOL_KEY, "args": {}}],
                                                     "interaction": None, "final": False, "usage": None})
            o4 = f4.start(run4, {"run_id": run4}, {"run_id": run4})
            r4 = f4.send(o4, GatewayDispatch(effect_id=m4.effect_id, run_id=run4, kind=m4.kind, input=dict(m4.input), context=dict(m4.context)))
            check(d4.settle(run4, m4.effect_id, m4.token, settlement_envelope(m4, r4))["disposition"] == "committed", "f02 model settled")
            t4 = str(scalar(b, "SELECT effect_id FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready' ORDER BY created_at LIMIT 1", (run4,)))
            pin4 = scalar(b, "SELECT input->>'pin_id' FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t4,))
            prov4 = str(scalar(b, "SELECT provider_fiber_id FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pin4,)))
            inst4 = str(scalar(b, "SELECT install_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (prov4,)))
            with b.cursor() as c:
                c.execute("SELECT attestation_id FROM pgagent_wasm.artifact_build_attestation WHERE build_id=%s", (art["build_id"],))
                at4 = str(c.fetchone()[0])
            with b.cursor() as c:
                c.execute("DELETE FROM v29_cordis.session_bindings WHERE current_run_id=%s::uuid", (run4,))
                c.execute("DELETE FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid", (run4,))
                k4 = "f02-" + uuid.uuid4().hex[:6]
                c.execute("INSERT INTO v29_cordis.requests (principal, request_key, verb, request_canonical_bytes, request_digest) VALUES ('f02',%s,'run_start',%s,%s)", (k4, b"{}", "a"*64))
                c.execute("INSERT INTO v29_cordis.session_bindings (session_id, principal, client_session_key, current_run_id, current_run_request_key) VALUES (%s,'f02',%s,%s,%s)", (str(uuid.uuid4()), "c-"+uuid.uuid4().hex[:6], run4, k4))
            b.commit()
            claim4 = None
            if os.environ.get("R2_F03") != "1":
                claim4 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner="f02-worker").step(run4)
            def mk(conn):
                from v29.runtime.harness_writer import HarnessWriter
                conn = HarnessWriter(conn)
                def ens(run):
                    v = call(conn, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v": 1, "run_id": run}); conn.commit(); return v
                def idg(pid):
                    v = call(conn, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v": 1, "pin_id": pid}); conn.rollback(); return v
                comp2 = HarnessRuntimeComposition(connection=conn, driver=CordisSqlDriver(conn, conn), ensure_stream=ens, identity_get=idg,
                    compose_dispatch=hd.compose_harness_dispatch,
                    output_decoder=lambda k, o: {"status": "ok", "output": {"value": o.decode("utf-8", "replace")}, "usage": None}, budget=budget)
                return PerAttemptHarnessGateway(comp2)
            conns = [world.connect_runtime() for _ in range(nw)]
            gws = [mk(c) for c in conns]
            gA, gB = gws[0], gws[1]
            receipts4 = int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts"))
            bar = threading.Barrier(nw); out = {}
            def race(name, g):
                bar.wait()
                if os.environ.get("R2_F03") == "1":
                    from v29.runtime.worker import RuntimeWorker
                    try:
                        w = RuntimeWorker(g.composition.driver, RoutingGateway(
                            FakeProviderGateway(model_handler={"text": "done", "tool_calls": [], "interaction": None, "final": True, "usage": None}),
                            g, enabled=True), max_steps=2, harness_opt_in=True)
                        out[name] = w.drive(run4)
                    except Exception as exc:
                        out[name] = {"error": f"{type(exc).__name__}: {exc}"}
                    return
                out[name] = g.send(g.start(run4, {}, {}), GatewayDispatch(effect_id=t4, run_id=run4, kind="tool_call", input={},
                    context={"attempt": claim4.token["attempt"], "fence": claim4.token["fence"], "owner": claim4.token["owner"]}))
            th = [threading.Thread(target=race, args=(f"w{i}", g)) for i, g in enumerate(gws)]
            t0 = time.monotonic()
            [x.start() for x in th]; [x.join(60) for x in th]
            lock_ms = (time.monotonic() - t0) * 1000.0
            check(lock_ms > 0, f"lock baseline measured: {lock_ms}")
            print(f"LOCK_BASELINE_MS {lock_ms:.1f} workers={nw}", flush=True)
            vals = list(out.values())
            check(len(vals) == nw, f"{nw} results {vals}")
            if os.environ.get("R2_F03") == "1":
                errs = [v for v in vals if "error" in v]
                check(not errs, f"both workers returned reports: {errs}")
                tool_trails = [x for v in vals if "trail" in v for x in v["trail"] if x["kind"] == "tool_call"]
                check(len(tool_trails) == 1 and tool_trails[0]["disposition"] == "responded_ok", f"one worker executed: {tool_trails}")
                check(scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t4,)) == "succeeded", "f03 tool succeeded")
            else:
                disps = [v.disposition for v in vals]
                check(disps.count("responded_ok") >= 1 and set(disps) <= {"responded_ok", "send_uncertain"}, f"one fresh, rest pending/replay: {disps}")
            check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts4 + 1, "one f02 receipt")
            for c in conns:
                c.close()
        if os.environ.get("R2_ACK") in ("2", "3"):
            class AckProxy:
                def __init__(self, conn, fail_on):
                    self._c = conn; self.n = 0; self.fail_on = fail_on; self.autocommit = conn.autocommit
                def cursor(self): return self._c.cursor()
                def commit(self):
                    self.n += 1; self._c.commit()
                    if self.n == self.fail_on: raise RuntimeError("ack_lost")
                def rollback(self): return self._c.rollback()
                def __getattr__(self, name): return getattr(self._c, name)
            run5 = r1.start_run(world, "r2-ack")
            d5 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner="ack-model")
            m5 = d5.step(run5); check(m5 is not None, "ack model claim")
            f5 = FakeProviderGateway(model_handler={"text": "tool", "tool_calls": [{"call_id": "ack-call", "key": r1.TOOL_KEY, "args": {}}],
                                                     "interaction": None, "final": False, "usage": None})
            o5 = f5.start(run5, {"run_id": run5}, {"run_id": run5})
            r5 = f5.send(o5, GatewayDispatch(effect_id=m5.effect_id, run_id=run5, kind=m5.kind, input=dict(m5.input), context=dict(m5.context)))
            check(d5.settle(run5, m5.effect_id, m5.token, settlement_envelope(m5, r5))["disposition"] == "committed", "ack model settled")
            t5 = str(scalar(b, "SELECT effect_id FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready' ORDER BY created_at LIMIT 1", (run5,)))
            pin5 = scalar(b, "SELECT input->>'pin_id' FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t5,))
            prov5 = str(scalar(b, "SELECT provider_fiber_id FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pin5,)))
            inst5 = str(scalar(b, "SELECT install_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (prov5,)))
            with b.cursor() as c:
                c.execute("SELECT attestation_id FROM pgagent_wasm.artifact_build_attestation WHERE build_id=%s", (art["build_id"],))
                at5 = str(c.fetchone()[0])
                c.execute("DELETE FROM v29_cordis.session_bindings WHERE current_run_id=%s::uuid", (run5,))
                c.execute("DELETE FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid", (run5,))
                k5 = "ack-" + uuid.uuid4().hex[:6]
                c.execute("INSERT INTO v29_cordis.requests (principal, request_key, verb, request_canonical_bytes, request_digest) VALUES ('ack',%s,'run_start',%s,%s)", (k5, b"{}", "a"*64))
                c.execute("INSERT INTO v29_cordis.session_bindings (session_id, principal, client_session_key, current_run_id, current_run_request_key) VALUES (%s,'ack',%s,%s,%s)", (str(uuid.uuid4()), "c-"+uuid.uuid4().hex[:6], run5, k5))
            b.commit()
            claim5 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner="ack-worker").step(run5)
            ACKE = int(os.environ.get("R2_ACK"))
            proxy = AckProxy(rt, ACKE)
            def ens5(run):
                v = call(proxy, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v": 1, "run_id": run}); proxy.commit(); return v
            def idg5(pid):
                v = call(proxy, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v": 1, "pin_id": pid}); proxy.rollback(); return v
            comp5 = HarnessRuntimeComposition(connection=proxy, driver=CordisSqlDriver(proxy, proxy), ensure_stream=ens5, identity_get=idg5,
                compose_dispatch=hd.compose_harness_dispatch,
                output_decoder=lambda k, o: {"status": "ok", "output": {"value": o.decode("utf-8", "replace")}, "usage": None}, budget=budget)
            g5 = PerAttemptHarnessGateway(comp5)
            receipts5 = int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts"))
            first5 = g5.send(g5.start(run5, {}, {}), GatewayDispatch(effect_id=t5, run_id=run5, kind="tool_call", input={},
                context={"attempt": claim5.token["attempt"], "fence": claim5.token["fence"], "owner": claim5.token["owner"]}))
            check(first5.disposition == "send_uncertain" and first5.driver_decision == "stop_recovery", f"ack loss uncertain: {first5}")
            if ACKE == 3:
                check(scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t5,)) == "succeeded", "T2 ack loss still committed")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts5 + 1, "T2 ack loss one receipt")
            else:
                check(scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t5,)) == "claimed", "T1 ack loss leaves claimed")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts5, "T1 ack loss no receipt")
                check(int(scalar(b, "SELECT count(*) FROM v29_cordis.events WHERE effect_id=%s::uuid", (t5,))) >= 1, "T1 ack loss prepared event")
            try:
                rt.rollback()
            except Exception:
                pass
            replay_conn = world.connect_runtime()
            def ens6(run):
                v = call(replay_conn, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v": 1, "run_id": run}); replay_conn.commit(); return v
            def idg6(pid):
                v = call(replay_conn, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v": 1, "pin_id": pid}); replay_conn.rollback(); return v
            comp6 = HarnessRuntimeComposition(connection=replay_conn, driver=CordisSqlDriver(replay_conn, replay_conn), ensure_stream=ens6,
                identity_get=idg6, compose_dispatch=hd.compose_harness_dispatch,
                output_decoder=lambda k, o: {"status": "ok"}, budget=budget)
            replay5 = PerAttemptHarnessGateway(comp6).send(ProviderOwner(run5), GatewayDispatch(effect_id=t5, run_id=run5, kind="tool_call", input={},
                context={"attempt": claim5.token["attempt"], "fence": claim5.token["fence"], "owner": claim5.token["owner"]}))
            if ACKE == 3:
                check(replay5.disposition == "send_uncertain" and replay5.driver_decision == "stop_recovery", f"ack retry stops: {replay5}")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts5 + 1, "ack retry no receipt")
            else:
                check(replay5.disposition == "send_uncertain" and replay5.driver_decision == "stop_recovery", f"T1 retry pending: {replay5}")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts5, "T1 retry no receipt")
                with b.cursor() as c:
                    c.execute("UPDATE v29_cordis.effects SET status='claimed', attempt=attempt+1, fence=fence+1, claim_owner='f02-reclaim', lease_until=clock_timestamp()+interval '1 hour' WHERE effect_id=%s::uuid RETURNING attempt, fence", (t5,))
                    na, nf = c.fetchone()
                b.commit()
                rtR = world.connect_runtime()
                def ensR(run):
                    v = call(rtR, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v": 1, "run_id": run}); rtR.commit(); return v
                def idgR(pid):
                    v = call(rtR, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v": 1, "pin_id": pid}); rtR.rollback(); return v
                compR = HarnessRuntimeComposition(connection=rtR, driver=CordisSqlDriver(rtR, rtR), ensure_stream=ensR, identity_get=idgR,
                    compose_dispatch=hd.compose_harness_dispatch,
                    output_decoder=lambda k, o: {"status": "ok", "output": {"value": o.decode("utf-8", "replace")}, "usage": None}, budget=budget)
                got = PerAttemptHarnessGateway(compR).send(ProviderOwner(run5), GatewayDispatch(effect_id=t5, run_id=run5, kind="tool_call", input={},
                    context={"attempt": int(na), "fence": int(nf), "owner": "f02-reclaim"}))
                check(got.disposition == "responded_ok", f"re-claim executed: {got}")
                check(scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t5,)) == "succeeded", "re-claim succeeded")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == receipts5 + 1, "re-claim one receipt")
                rtR.close()
        if os.environ.get("R2_CRASH") == "1":
            import subprocess, tempfile
            for at in (2, 3):
                run7 = r1.start_run(world, f"crash{at}")
                d7 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner=f"crash{at}-model")
                m7 = d7.step(run7); check(m7 is not None, "crash model claim")
                f7 = FakeProviderGateway(model_handler={"text": "tool", "tool_calls": [{"call_id": f"crash{at}", "key": r1.TOOL_KEY, "args": {}}],
                                                        "interaction": None, "final": False, "usage": None})
                o7 = f7.start(run7, {"run_id": run7}, {"run_id": run7})
                rr7 = f7.send(o7, GatewayDispatch(effect_id=m7.effect_id, run_id=run7, kind=m7.kind, input=dict(m7.input), context=dict(m7.context)))
                check(d7.settle(run7, m7.effect_id, m7.token, settlement_envelope(m7, rr7))["disposition"] == "committed", "crash model settled")
                t7 = str(scalar(b, "SELECT effect_id FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready' ORDER BY created_at LIMIT 1", (run7,)))
                pin7 = scalar(b, "SELECT input->>'pin_id' FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t7,))
                prov7 = str(scalar(b, "SELECT provider_fiber_id FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pin7,)))
                inst7 = str(scalar(b, "SELECT install_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (prov7,)))
                with b.cursor() as c:
                    c.execute("SELECT attestation_id FROM pgagent_wasm.artifact_build_attestation WHERE build_id=%s", (art["build_id"],))
                    at7 = str(c.fetchone()[0])
                    c.execute("DELETE FROM v29_cordis.session_bindings WHERE current_run_id=%s::uuid", (run7,))
                    c.execute("DELETE FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid", (run7,))
                    k7 = f"crash{at}-" + uuid.uuid4().hex[:6]
                    c.execute("INSERT INTO v29_cordis.requests (principal, request_key, verb, request_canonical_bytes, request_digest) VALUES ('crash',%s,'run_start',%s,%s)", (k7, b"{}", "a"*64))
                    c.execute("INSERT INTO v29_cordis.session_bindings (session_id, principal, client_session_key, current_run_id, current_run_request_key) VALUES (%s,'crash',%s,%s,%s)", (str(uuid.uuid4()), "c-"+uuid.uuid4().hex[:6], run7, k7))
                b.commit()
                call(rt, "SELECT v29_cordis.harness_bind_install_artifact(%s::bytea)", {"v": 1, "install_id": inst7, "build_id": art["build_id"], "approval_id": art["approval_id"], "attestation_id": at7, "admission_id": art["admission_id"], "artifact_digest": art["artifact_digest"]}); rt.commit()
                step7 = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner=f"crash{at}-worker").step(run7)
                check(step7 is not None, "crash tool claimed")
                ev7 = Path(tempfile.gettempdir()) / f"v29-crash-{at}-{uuid.uuid4().hex[:6]}.json"
                env7 = dict(os.environ, CRASH_SOCKET=str(world.cluster.socket_dir), CRASH_PORT=str(world.cluster.port), CRASH_DB=world.cluster.database,
                            CRASH_USER=world.runtime_login, CRASH_AT=str(at), CRASH_EVIDENCE=str(ev7), CRASH_EFFECT=t7, CRASH_RUN=run7,
                            CRASH_ATTEMPT=str(int(step7.token["attempt"])), CRASH_FENCE=str(int(step7.token["fence"])), CRASH_OWNER=str(step7.token["owner"]))
                before7 = int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts"))
                proc7 = subprocess.run([sys.executable, str(Path(__file__).parent / "_crash_child.py")], env=env7, capture_output=True, text=True, timeout=180)
                check(proc7.returncode == 17, f"crash {at} exit 17: {proc7.returncode} {proc7.stderr[-200:]}")
                check(ev7.is_file() and json.loads(ev7.read_text())["stage"] == ("prepared_committed" if at == 2 else "executed_before_commit"), f"crash {at} evidence")
                check(scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t7,)) == "claimed", f"crash {at} claimed")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == before7, f"crash {at} no receipt")
                check(int(scalar(b, "SELECT count(*) FROM v29_cordis.events WHERE effect_id=%s::uuid AND entity_type='harness_attempt'", (t7,))) == 1, f"crash {at} exactly one prepared event")
                check(int(scalar(b, "SELECT count(*) FROM v29_cordis.events WHERE effect_id=%s::uuid AND event_kind='harness.settled'", (t7,))) == 0, f"crash {at} no settled event")
                check(scalar(b, "SELECT outcome IS NULL FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t7,)) is True, f"crash {at} no outcome")
                rtC = world.connect_runtime()
                def ensC(run):
                    v = call(rtC, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v":1,"run_id":run}); rtC.commit(); return v
                def idgC(pid):
                    v = call(rtC, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v":1,"pin_id":pid}); rtC.rollback(); return v
                compC = HarnessRuntimeComposition(connection=rtC, driver=CordisSqlDriver(rtC, rtC), ensure_stream=ensC, identity_get=idgC,
                    compose_dispatch=hd.compose_harness_dispatch,
                    output_decoder=lambda k,o: {"status":"ok","output":{"value":o.decode("utf-8","replace")},"usage":None}, budget=budget)
                retryC = PerAttemptHarnessGateway(compC).send(ProviderOwner(run7), GatewayDispatch(effect_id=t7, run_id=run7, kind="tool_call", input={},
                    context={"attempt": int(step7.token["attempt"]), "fence": int(step7.token["fence"]), "owner": str(step7.token["owner"])}))
                check(retryC.disposition == "send_uncertain" and retryC.driver_decision == "stop_recovery", f"crash {at} retry pending: {retryC}")
                check(int(scalar(b, "SELECT count(*) FROM pgagent_wasm.step_receipts")) == before7, f"crash {at} retry no receipt")
                check(scalar(b, "SELECT status FROM v29_cordis.effects WHERE effect_id=%s::uuid", (t7,)) == "claimed", f"crash {at} retry claimed")
                rtC.close()
        print(f"[passed] v29 g5h runtime smoke; lane={lane or 'wat'}; cases={CASES}; live=true")
        rt.close(); return 0
    finally:
        world.close()

if __name__ == "__main__":
    try: raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g5h runtime smoke; cases={CASES}", file=sys.stderr); raise
