#!/usr/bin/env python3
"""R2-00 static preflight: wiring/identity/stream/ACL facts before R2 implementation."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = 0


def check(value: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(label)


def text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def main() -> int:
    worker = text("v29/runtime/worker.py")
    gateway = text("v29/runtime/gateway.py")
    hgate = text("v29/runtime/harness_gateway.py")
    hdisp = text("v29/runtime/harness_dispatch.py")
    driver = text("v29/runtime/cordis_sql_driver.py")
    streams = text("v29/cordis/schema_v3_streams.sql")
    v1 = text("v29/cordis/schema_v1.sql")
    exec_sql = text("v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql")
    g5sql = text("v29/wasm/pgagent_wasm/sql/schema.sql")

    # worker facts
    check("gateway if gateway is not None else FakeProviderGateway()" in worker, "worker default gateway is Fake")
    check("self.driver.settle(" in worker, "worker settles gateway results")
    check('raise ValueError("settlement_withheld")' in worker, "withheld raises today")
    check("dispatch_context = dict(step.context)" in worker and "dispatch_context[name] = token[name]" in worker, "worker forwards step.context plus claim token")
    check("withheld" in gateway and 'SETTLEMENT_STATES = frozenset({"eligible", "withheld"})' in gateway, "settlement states")

    # harness gateway is tool-only and not wired
    check('SUPPORTED_DISPATCH_KINDS = frozenset({"tool_call"})' in hgate, "harness gateway only tool_call")
    check("not wired into the worker" in hdisp, "compose is explicitly unwired")
    check("RUN_STREAM_STATE_SQL" in hdisp and "stream_state_missing" in hdisp, "T2 requires stream state")
    check('autocommit", None) is not False' in hdisp or 'getattr(self.connection, "autocommit", None) is not False' in hdisp, "T2 autocommit precondition")

    # no production stream state writer anywhere in SQL
    inserts = []
    for path in (ROOT / "v29").rglob("*.sql"):
        body = path.read_text(encoding="utf-8")
        if re.search(r"INSERT\s+INTO\s+v29_cordis\.run_stream_state", body, re.IGNORECASE):
            inserts.append(str(path.relative_to(ROOT)))
    check(all(p == "v29/cordis/schema_v8_r2.sql" for p in inserts), f"only migration 22 writes run_stream_state: {inserts}")
    check("principal_id text NOT NULL" in streams and "session_id uuid NOT NULL" in streams and "binding_generation bigint NOT NULL" in streams, "stream state identity columns")

    # runtime can read stream state but not insert it
    check("GRANT SELECT ON v29_cordis.run_stream_state TO v29_runtime" in streams, "runtime reads stream state")
    check("GRANT INSERT ON v29_cordis.run_stream_state" not in streams, "runtime cannot insert stream state")
    check("GRANT SELECT ON ALL TABLES IN SCHEMA v29_cordis TO v29_runtime" in v1, "runtime reads Cordis tables")

    # identity sources
    check("contract_digest text NOT NULL" in v1 and "frozen_descriptor jsonb NOT NULL" in v1, "pins carry contract digest + descriptor")
    check("descriptor_digest text NOT NULL" in v1 and "contract_digest text NOT NULL" in v1, "contributions carry digests")
    check("CREATE TABLE pgagent_wasm.artifact_admissions" in g5sql, "artifact admissions table exists")
    check("CREATE TABLE pgagent_wasm.artifact_build" in exec_sql, "artifact build table exists")
    check("CREATE TABLE pgagent_wasm.artifact_build_attestation" in exec_sql, "attestation table exists")
    check("CREATE TABLE v29_cordis.wasm_artifact_approvals" in g5sql, "approval table exists")
    check("CREATE TABLE v29_cordis.wasm_build_bindings" in exec_sql, "build binding table exists")

    # runtime lacks artifact metadata SELECT; execute_step grant only wasm_executor
    runtime_artifact_grants = [
        line for line in (g5sql + exec_sql).splitlines()
        if "GRANT SELECT" in line and "v29_runtime" in line and "pgagent_wasm.artifact" in line
    ]
    check(runtime_artifact_grants == [], f"runtime has no artifact metadata SELECT: {runtime_artifact_grants}")
    check("GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_wasm_executor;" in exec_sql, "execute_step owned grant")
    check("GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime" not in exec_sql, "A5-P grant absent")

    # driver connection surface and R1 builders are test constants, not production derivation
    check("self.connection = connection" in driver, "driver exposes connection")
    live = text("v29/tests/test_harness_dispatch_live.py")
    check("DIGEST_A" in live and "recorder_for(" in live, "R1 live builder uses constants")

    # HC binding object requires S1 artifact identities
    hc = text("docs/designs/v29-cordis-harness-contract-2026-12-26.md")
    for token in ("admission_id", "approval_id", "attestation_id", "artifact_digest"):
        check(token in hc, f"binding object field {token}")

    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"FAIL at case {CASES}", file=sys.stderr)
        raise
