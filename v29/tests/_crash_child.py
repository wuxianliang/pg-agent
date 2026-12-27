#!/usr/bin/env python3
"""Child for the R2-07 crash harness: connect, send, os._exit at a commit."""
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

def call(conn, sql, payload):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    with conn.cursor() as c:
        c.execute(sql, (raw,)); row = c.fetchone()
    val = row[0]
    if isinstance(val, memoryview): val = val.tobytes()
    return json.loads(bytes(val).decode())

def main():
    import psycopg2
    from v29.runtime.gateway import GatewayDispatch, ProviderOwner
    from v29.runtime.harness_runtime_compose import HarnessRuntimeComposition, PerAttemptHarnessGateway
    from v29.runtime.cordis_sql_driver import CordisSqlDriver
    import v29.runtime.harness_dispatch as hd
    env = os.environ
    class P:
        def __init__(self, c, at, ev): self._c=c; self.n=0; self.at=at; self.ev=ev; self.autocommit=c.autocommit
        def cursor(self): return self._c.cursor()
        def commit(self):
            self.n += 1
            if self.n == self.at:
                if self.at == 3:
                    Path(self.ev).write_text(json.dumps({"stage":"executed_before_commit","pid":os.getpid()})); os._exit(17)
                self._c.commit()
                Path(self.ev).write_text(json.dumps({"stage":"prepared_committed","pid":os.getpid()})); os._exit(17)
            self._c.commit()
        def rollback(self): return self._c.rollback()
        def __getattr__(self, n): return getattr(self._c, n)
    c = psycopg2.connect(host=env["CRASH_SOCKET"], port=int(env["CRASH_PORT"]), dbname=env["CRASH_DB"], user=env["CRASH_USER"])
    c.autocommit = False
    proxy = P(c, int(env["CRASH_AT"]), env["CRASH_EVIDENCE"])
    def ens(run):
        v = call(proxy, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v":1,"run_id":run}); proxy.commit(); return v
    def idg(pid):
        v = call(proxy, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v":1,"pin_id":pid}); proxy.rollback(); return v
    budget = {"depth":1,"fuel":1000000000,"input_bytes":1048576,"memory_bytes":16777216,"output_bytes":1048576,"table_elements":1024}
    comp = HarnessRuntimeComposition(connection=proxy, driver=CordisSqlDriver(proxy, proxy), ensure_stream=ens, identity_get=idg,
        compose_dispatch=hd.compose_harness_dispatch,
        output_decoder=lambda k,o: {"status":"ok","output":{"value":o.decode("utf-8","replace")},"usage":None}, budget=budget)
    gw = PerAttemptHarnessGateway(comp)
    d = GatewayDispatch(effect_id=env["CRASH_EFFECT"], run_id=env["CRASH_RUN"], kind="tool_call", input={},
        context={"attempt":int(env["CRASH_ATTEMPT"]),"fence":int(env["CRASH_FENCE"]),"owner":env["CRASH_OWNER"]})
    gw.send(ProviderOwner(env["CRASH_RUN"]), d)
    os._exit(0)

if __name__ == "__main__":
    main()
