#!/usr/bin/env python3
"""R2-05a unit gate: per-attempt composition over injected ports."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.gateway import ExecutionResult, GatewayDispatch, ProviderOwner  # noqa: E402
from v29.runtime.harness_runtime_compose import (  # noqa: E402
    HarnessRuntimeComposition,
    PerAttemptHarnessGateway,
    RuntimeCompositionError,
)

CASES = 0
FAILS = 0
D = "a" * 64
BUDGET = {"depth": 1, "fuel": 1000000, "input_bytes": 65536, "memory_bytes": 1048576, "output_bytes": 65536, "table_elements": 1024}


def check(value: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not value:
        FAILS += 1
        print(f"FAIL {name}")


class Conn:
    def __init__(self, autocommit=False):
        self.autocommit = autocommit

    def cursor(self):
        return _Cursor()

    def rollback(self):
        return None

    def get_transaction_status(self):
        return 0


class _Cursor:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        if "episode_snapshots" in sql:
            self._row = (0,)
            return
        if "last_claim_owner" in sql:
            self._row = ("claimed", context()["attempt"], context()["fence"], None)
            return
        if "status, outcome" in sql:
            self._row = ("claimed", None, context()["attempt"], context()["fence"], None)
            return
        self._row = (
            context()["fiber_id"], context()["episode_id"], context()["run_id"],
            context()["attempt"], context()["fence"], context()["owner"],
            context()["request_actor"],
            {"pin_id": context()["pin_id"], "key": "tool", "args": {}},
            context()["episode_epoch"], context()["generation"],
        )

    def fetchone(self):
        return self._row


class Driver:
    def __init__(self, conn):
        self.connection = conn


def identity():
    return {
        "found": True,
        "logical_artifact_id": "66666666-6666-4666-8666-666666666666",
        "build_id": "77777777-7777-4777-8777-777777777777",
        "approval_id": "88888888-8888-4888-8888-888888888888",
        "attestation_id": "99999999-9999-4999-8999-999999999999",
        "admission_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        "artifact_digest": D,
        "contract_digest": D,
        "descriptor_digest": D,
    }


def context(**over):
    base = {
        "effect_id": "11111111-1111-4111-8111-111111111111",
        "fiber_id": "22222222-2222-4222-8222-222222222222",
        "episode_id": "33333333-3333-4333-8333-333333333333",
        "episode_epoch": 1,
        "attempt": 1,
        "fence": 0,
        "owner": "o",
        "request_actor": "p",
        "pin_id": "44444444-4444-4444-8444-444444444444",
        "handler_key": "tool",
        "operation": "dispatch",
        "request_kind": "dispatch",
        "run_id": "55555555-5555-4555-8555-555555555555",
        "generation": 1,
    }
    base.update(over)
    return base


def dispatch(**over):
    base = {"effect_id": "11111111-1111-4111-8111-111111111111", "run_id": "55555555-5555-4555-8555-555555555555",
            "kind": "tool_call", "input": {}, "context": context()}
    base.update(over)
    return GatewayDispatch(**base)


def make(conn=None, compose_result=None, calls=None):
    conn = conn or Conn()
    calls = calls if calls is not None else []

    def ensure(run_id):
        calls.append(("ensure", run_id))
        return {"disposition": "created"}

    def ident(pin_id):
        calls.append(("identity", pin_id))
        return identity()

    def compose(**kwargs):
        calls.append(("compose", kwargs))
        class GW:
            def send(self, owner, d):
                return ExecutionResult("responded_ok", value={"ok": 1}, settlement="withheld", driver_decision="continue")
        return type("C", (), {"gateway": GW()})()

    comp = HarnessRuntimeComposition(connection=conn, driver=Driver(conn), ensure_stream=ensure,
                                     identity_get=ident, compose_dispatch=compose,
                                     output_decoder=lambda key, out: {"key": key}, budget=BUDGET)
    comp._assert_idle = lambda: None
    return PerAttemptHarnessGateway(comp), calls


def main() -> int:
    gw, calls = make()
    result = gw.send(ProviderOwner("r1"), dispatch())
    check(result.disposition == "responded_ok" and result.driver_decision == "continue", "send ok")
    check(calls[0] == ("ensure", "55555555-5555-4555-8555-555555555555"), "ensure first")
    check(calls[1][0] == "identity" and calls[1][1] == context()["pin_id"], "identity by pin")
    check(calls[2][0] == "compose", "compose called")
    kwargs = calls[2][1]
    check(kwargs["admission_id"] == identity()["admission_id"] and kwargs["build_id"] == identity()["build_id"], "compose ids from identity")
    check(kwargs["logical_artifact_id"] == identity()["logical_artifact_id"], "logical id")

    # second send rebuilds composition (one per attempt)
    gw.send(ProviderOwner("r1"), dispatch())
    check(sum(1 for c in calls if c[0] == "compose") == 2, "per-attempt rebuild")

    # non-tool rejected
    gw2, calls2 = make()
    check(gw2.send(ProviderOwner("r1"), dispatch(kind="model_call")).driver_decision == "stop_rejected", "non-tool reject")
    check(calls2 == [], "non-tool zero composition")

    # identity failure -> rejected
    conn = Conn()
    def bad_ident(pin):
        raise RuntimeCompositionError("stream_state_missing")
    comp = HarnessRuntimeComposition(connection=conn, driver=Driver(conn), ensure_stream=lambda r: {"disposition": "created"},
                                     identity_get=bad_ident, compose_dispatch=lambda **k: None,
                                     output_decoder=lambda k, o: {}, budget=BUDGET)
    gw3 = PerAttemptHarnessGateway(comp)
    check(gw3.send(ProviderOwner("r1"), dispatch()).driver_decision == "stop_rejected", "composition error rejected")

    # ensure failure -> rejected
    conn = Conn()
    comp = HarnessRuntimeComposition(connection=conn, driver=Driver(conn), ensure_stream=lambda r: {"disposition": "refused", "reason": "binding_not_found"},
                                     identity_get=lambda p: identity(), compose_dispatch=lambda **k: None,
                                     output_decoder=lambda k, o: {}, budget=BUDGET)
    gw4 = PerAttemptHarnessGateway(comp)
    check(gw4.send(ProviderOwner("r1"), dispatch()).driver_decision == "stop_rejected", "missing stream rejected")

    # autocommit / connection mismatch
    for bad_conn, reason in ((Conn(autocommit=True), "autocommit_required"),):
        try:
            HarnessRuntimeComposition(connection=bad_conn, driver=Driver(bad_conn), ensure_stream=lambda r: {},
                                      identity_get=lambda p: {}, compose_dispatch=lambda **k: None,
                                      output_decoder=lambda k, o: {}, budget=BUDGET)
        except RuntimeCompositionError as exc:
            check(exc.reason == reason, f"guard {reason}")
        else:
            check(False, f"guard {reason}")
    try:
        HarnessRuntimeComposition(connection=Conn(), driver=Driver(Conn()), ensure_stream=lambda r: {},
                                  identity_get=lambda p: {}, compose_dispatch=lambda **k: None,
                                  output_decoder=lambda k, o: {}, budget=BUDGET)
    except RuntimeCompositionError as exc:
        check(exc.reason == "connection_mismatch", "connection mismatch")
    else:
        check(False, "connection mismatch")

    closed_conn = Conn(); closed_conn.closed = 1
    try:
        HarnessRuntimeComposition(connection=closed_conn, driver=Driver(closed_conn), ensure_stream=lambda r: {},
                                  identity_get=lambda p: identity(), compose_dispatch=lambda **k: None,
                                  output_decoder=lambda k, o: {}, budget=BUDGET)
    except RuntimeCompositionError as exc:
        check(exc.reason == "connection_discarded", "closed connection rejected")
    else:
        check(False, "closed connection rejected")

    check(gw.capabilities().tool is True, "capabilities tool")
    owner = gw.start("r1", {}, {})
    gw.close(owner)
    check(owner in gw.closed, "close records owner")

    print(f"PASS: {CASES} cases" if not FAILS else f"FAIL: {FAILS}/{CASES}")
    return 0 if not FAILS else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise SystemExit(1)
