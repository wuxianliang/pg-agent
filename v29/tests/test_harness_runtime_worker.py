#!/usr/bin/env python3
"""R2-04 unit gate: routing gateway + opt-in worker withheld handling."""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29.runtime.gateway import ExecutionResult, GatewayDispatch, ProviderCapabilities, ProviderOwner  # noqa: E402
from v29.runtime.harness_runtime import RoutedOwner, RoutingGateway  # noqa: E402
from v29.runtime.worker import DriverStep, RunObservation, RuntimeWorker  # noqa: E402

CASES = 0
FAILS = 0


def check(value: bool, name: str) -> None:
    global CASES, FAILS
    CASES += 1
    if not value:
        FAILS += 1
        print(f"FAIL {name}")


class FakeGateway:
    def __init__(self, result, *, caps=None):
        self.result = result
        self.sent = []
        self.closed = []
        self.caps = caps or ProviderCapabilities(model=True, tool=True, cleanup=True, status=True, reconcile=True)

    def capabilities(self):
        return self.caps

    def start(self, key, fence, catalog):
        return ProviderOwner(owner_key=key, fence=dict(fence), catalog=dict(catalog))

    def send(self, owner, dispatch):
        self.sent.append((owner, dispatch.kind))
        return self.result

    def close(self, owner):
        self.closed.append(owner)

    def status(self, owner, identity):
        return {"state": "found"}

    def reconcile(self, owner, identity, evidence):
        return ExecutionResult("send_uncertain", cleanup="unknown")

    def cleanup(self, owner):
        return {"state": "complete"}

    def interrupt(self, owner, request):
        return {"accepted": False}


class FakeDriver:
    def __init__(self, steps):
        self.steps = list(steps)
        self.settled = []
        self.observations = 0

    def refresh(self, run_id):
        return {}

    def observe(self, run_id):
        self.observations += 1
        return RunObservation(run_id=run_id, status="running", terminal=False, blocked_unknown=False)

    def step(self, run_id, allow_dispatch=True):
        return self.steps.pop(0) if self.steps else None

    def settle(self, run_id, effect_id, token, outcome):
        self.settled.append((effect_id, outcome))
        return {"disposition": "settled"}


def step(kind="tool_call", effect_id="e1"):
    return DriverStep(effect_id=effect_id, token={"attempt": 1, "fence": 0, "owner": "o"},
                      kind=kind, input={"key": "k"}, context={"run_input": {}})


def dispatch(kind="tool_call"):
    return GatewayDispatch(effect_id="e1", run_id="r1", kind=kind, input={"key": "k"}, context={})


def main() -> int:
    # routing disabled is pass-through
    model = FakeGateway(ExecutionResult("responded_ok", value={"m": 1}))
    routing = RoutingGateway(model, enabled=False)
    owner = routing.start("r1", {}, {})
    check(not isinstance(owner, RoutedOwner), "disabled owner is model owner")
    check(routing.send(owner, dispatch("tool_call")).value == {"m": 1}, "disabled routes tool to model")
    check(len(model.sent) == 1, "disabled model called")

    # routing enabled splits by kind
    model = FakeGateway(ExecutionResult("responded_ok", value={"m": 1}))
    tool = FakeGateway(ExecutionResult("responded_ok", value={"t": 1}, settlement="withheld", driver_decision="continue"))
    routing = RoutingGateway(model, tool, enabled=True)
    owner = routing.start("r1", {}, {})
    check(isinstance(owner, RoutedOwner) and owner.tool is not None, "enabled owner has tool")
    check(routing.send(owner, dispatch("model_call")).value == {"m": 1}, "model routes to model")
    check(routing.send(owner, dispatch("tool_call")).value == {"t": 1}, "tool routes to tool")
    check(len(model.sent) == 1 and len(tool.sent) == 1, "split send counts")
    caps = routing.capabilities()
    check(caps.tool is True and caps.model is True, "capabilities merged")

    # tool gateway required when enabled
    try:
        RoutingGateway(model, enabled=True)
    except ValueError:
        check(True, "enabled requires tool")
    else:
        check(False, "enabled requires tool")

    # worker opt-in: continue -> no settle, one step
    driver = FakeDriver([step()])
    worker = RuntimeWorker(driver, RoutingGateway(FakeGateway(ExecutionResult("responded_ok")),
                                                  FakeGateway(ExecutionResult("responded_ok", settlement="withheld", driver_decision="continue")),
                                                  enabled=True), harness_opt_in=True)
    report = worker.drive("r1")
    check(report["steps"] == 1, "opt-in continue step")
    check(driver.settled == [], "opt-in never settles withheld")
    check(report["trail"][0]["driver_decision"] == "continue", "trail decision continue")

    # stop_recovery breaks without settle
    driver = FakeDriver([step()])
    worker = RuntimeWorker(driver, RoutingGateway(FakeGateway(ExecutionResult("responded_ok")),
                                                  FakeGateway(ExecutionResult("send_uncertain", settlement="withheld", driver_decision="stop_recovery")),
                                                  enabled=True), harness_opt_in=True)
    report = worker.drive("r1")
    check(driver.settled == [], "stop_recovery no settle")
    check(report["trail"][0]["driver_decision"] == "stop_recovery", "trail stop_recovery")

    # stop_rejected breaks without settle
    driver = FakeDriver([step()])
    worker = RuntimeWorker(driver, RoutingGateway(FakeGateway(ExecutionResult("responded_ok")),
                                                  FakeGateway(ExecutionResult("responded_error", settlement="withheld", driver_decision="stop_rejected")),
                                                  enabled=True), harness_opt_in=True)
    report = worker.drive("r1")
    check(driver.settled == [], "stop_rejected no settle")
    check(report["trail"][0]["driver_decision"] == "stop_rejected", "trail stop_rejected")

    # discarded writer must not be refreshed/observed
    class Disc:
        class _C: v29_discarded = True
        connection = _C()
        def step(self, run): return step()
        def refresh(self, run): raise AssertionError("refresh on discarded")
        def observe(self, run): raise AssertionError("observe on discarded")
    driver = Disc()
    report = RuntimeWorker(driver, RoutingGateway(FakeGateway(ExecutionResult("responded_ok")),
                           FakeGateway(ExecutionResult("send_uncertain", settlement="withheld", driver_decision="stop_recovery")),
                           enabled=True), harness_opt_in=True).drive("r1")
    check(report["blocked_unknown"] is True and report["terminal"] is False, "discarded writer blocks")

    # gateway exception must fail closed in opt-in mode
    class Boom:
        def start(self, *a): return object()
        def send(self, owner, dispatch): raise RuntimeError("boom")
    driver = FakeDriver([step()])
    report = RuntimeWorker(driver, RoutingGateway(FakeGateway(ExecutionResult("responded_ok")), Boom(), enabled=True),
                           harness_opt_in=True).drive("r1")
    check(driver.settled == [], "opt-in exception is not settled")
    check(report["trail"][0]["settlement"] == "withheld" and report["trail"][0]["driver_decision"] == "stop_recovery",
          "opt-in exception withheld")

    # opt-in model exception with withheld settlement must not raise or settle
    driver = FakeDriver([step(kind="model_call")])
    report = RuntimeWorker(driver, FakeGateway(ExecutionResult("send_uncertain", settlement="withheld", driver_decision=None)),
                           harness_opt_in=True).drive("r1")
    check(driver.settled == [], "opt-in model withheld is not settled")
    check(report["trail"][0]["settlement"] == "withheld", "opt-in model withheld trail")

    # eligible + stop_rejected must still not settle in opt-in mode
    driver = FakeDriver([step()])
    worker = RuntimeWorker(driver, RoutingGateway(FakeGateway(ExecutionResult("responded_ok")),
                                                  FakeGateway(ExecutionResult("responded_error", settlement="eligible", driver_decision="stop_rejected")),
                                                  enabled=True), harness_opt_in=True)
    report = worker.drive("r1")
    check(driver.settled == [], "eligible stop_rejected is not settled")
    check(report["trail"][0]["driver_decision"] == "stop_rejected", "eligible rejected trail")

    # default worker still settles eligible results
    driver = FakeDriver([step()])
    worker = RuntimeWorker(driver, FakeGateway(ExecutionResult("responded_ok", value={"x": 1})))
    report = worker.drive("r1")
    check(len(driver.settled) == 1, "default settles")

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
