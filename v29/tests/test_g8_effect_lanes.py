#!/usr/bin/env python3
"""G8-A per-effect lane routing: worker dispatch without external IO.

Offline unit matrix for ``RuntimeWorker(effect_lanes=...)``.  It proves the
frozen legacy path is untouched when no resolver is injected, that the
``v25_model`` lane sends only after a projection miss plus a read-only probe
proving ``absent``, that it never calls ``driver.settle`` or the legacy
settlement envelope, and that the ``native_tool`` lane accepts only a
withheld+continue result.  No database, provider socket, or network access.
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.runtime.gateway import ExecutionResult, GatewayDispatch, ProviderOwner
from v29.runtime.settlement_projection import ProjectionResult
from v29.runtime.worker import DriverStep, RunObservation, RuntimeWorker

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


class FakeDriver:
    """Minimal DriverPort with scripted steps and settlement counters."""

    def __init__(self, steps: list[DriverStep]) -> None:
        self.steps = list(steps)
        self.settled: list[tuple[str, str, Mapping[str, Any], Mapping[str, Any]]] = []
        self.connection = None

    def observe(self, run_id: str) -> RunObservation:
        return RunObservation(run_id=run_id, status="running", terminal=False,
                              blocked_unknown=False, active_effects=0)

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        return self.steps.pop(0) if self.steps else None

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        self.settled.append((run_id, effect_id, dict(token), dict(outcome)))
        return {"disposition": "committed"}

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        return {}


class FakeGateway:
    def __init__(self, results: list[Any]) -> None:
        self.results = list(results)
        self.sends: list[GatewayDispatch] = []
        self.starts = 0
        self.closes = 0

    def start(self, owner_key: str, fence: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> ProviderOwner:
        self.starts += 1
        return ProviderOwner(owner_key=owner_key, fence=dict(fence), catalog=dict(catalog))

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        self.sends.append(dispatch)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    def close(self, owner: ProviderOwner) -> None:
        self.closes += 1


class FakeProjection:
    """Scripted projection writer exposing the G8-A probe."""

    def __init__(self, dispositions: list[str], probes: list[Mapping[str, Any]]) -> None:
        self.dispositions = list(dispositions)
        self.probes = list(probes)
        self.projections: list[str] = []
        self.probe_calls: list[tuple[str, str]] = []

    def project_effect(self, run_id: str, effect_id: str,
                       token: Mapping[str, Any]) -> ProjectionResult:
        self.projections.append(effect_id)
        disposition = self.dispositions.pop(0) if self.dispositions else "not_run"
        return ProjectionResult(disposition, "fake", effect_id)

    def probe(self, run_id: str, effect_id: str) -> Mapping[str, Any]:
        self.probe_calls.append((run_id, effect_id))
        return self.probes.pop(0) if self.probes else {"status": "in_doubt", "reason": "exhausted"}


class Resolver:
    def __init__(self, lanes: list[str]) -> None:
        self.lanes = list(lanes)
        self.calls: list[tuple[str, str]] = []

    def resolve(self, run_id: str, step: DriverStep) -> str:
        self.calls.append((run_id, step.effect_id))
        return self.lanes.pop(0) if self.lanes else "legacy"


class RaisingResolver:
    def resolve(self, run_id: str, step: DriverStep) -> str:
        raise RuntimeError("boom")


def step(kind: str = "model_call", effect_id: str = "effect-1") -> DriverStep:
    return DriverStep(
        effect_id=effect_id,
        token={"attempt": 1, "fence": 1, "owner": "g8-lane-worker"},
        kind=kind,
        input={"text": "hello"},
        context={},
    )


def ok_result(**overrides: Any) -> ExecutionResult:
    values = {"disposition": "responded_ok", "value": {"text": "hi", "tool_calls": [],
                                                       "interaction": None, "final": True,
                                                       "usage": None},
              "settlement": "withheld"}
    values.update(overrides)
    return ExecutionResult(**values)


def legacy_baseline() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([ok_result(settlement="eligible")])
    result = RuntimeWorker(driver, gateway, max_steps=4).drive("run-1")
    check(len(gateway.sends) == 1 and gateway.sends[0].kind == "model_call",
          "legacy path sends the claimed effect exactly once")
    check(len(driver.settled) == 1 and driver.settled[0][3]["class"] == "success",
          "legacy path settles one success envelope")
    check(result["steps"] == 1 and result["trail"][0]["disposition"] == "responded_ok",
          "legacy path keeps its historic trail shape")


def conflict_check() -> None:
    try:
        RuntimeWorker(FakeDriver([]), FakeGateway([]), effect_lanes=Resolver(["legacy"]),
                      harness_opt_in=True)
    except ValueError as exc:
        check(str(exc) == "effect_lanes_harness_opt_in_conflict",
              "effect_lanes and harness_opt_in are mutually exclusive at construction")
    else:
        raise AssertionError("effect_lanes + harness_opt_in must be rejected")


def v25_committed_projection() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([])
    projection = FakeProjection(["committed"], [])
    resolver = Resolver(["v25_model"])
    worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=projection,
                           effect_lanes=resolver)
    result = worker.drive("run-2")
    check(len(gateway.sends) == 0 and len(projection.probe_calls) == 0,
          "committed projection continues with zero send and zero probe")
    check(result["trail"] == [{"effect_id": "effect-1", "kind": "model_call",
                               "lane": "v25_model", "disposition": "projection_recovery",
                               "projection": "committed",
                               "receipt": {"disposition": "committed"}}],
          f"committed projection trail is exact: {result['trail']}")
    check(len(driver.settled) == 0, "committed projection never calls driver.settle")
    check(resolver.calls == [("run-2", "effect-1")],
          "resolver is consulted once with the durable run/effect identity")


def v25_absent_then_committed() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([ok_result()])
    projection = FakeProjection(["not_run", "committed"], [{"status": "absent", "reason": "no_obligation"}])
    worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=projection,
                           effect_lanes=Resolver(["v25_model"]))
    result = worker.drive("run-3")
    check(len(gateway.sends) == 1, "absent probe sends exactly once")
    check(len(projection.projections) == 2 and len(projection.probe_calls) == 1,
          "projection is retried once after the send and probe once before it")
    check(len(driver.settled) == 0, "v25_model lane never uses driver.settle")
    check(result["trail"][0]["disposition"] == "responded_ok"
          and result["trail"][0]["projection"] == "committed",
          f"lane trail records the post-send projection: {result['trail']}")
    check(result["steps"] == 1, "one continued step is counted")


def v25_probe_in_doubt() -> None:
    for probe in ({"status": "in_doubt", "reason": "obligation_not_settled"},
                  {"status": "committed", "reason": "committed_fact"},
                  {"status": "replay", "reason": "terminal_fact"},
                  {"status": "absent", "reason": "wrong"}):
        driver = FakeDriver([step()])
        gateway = FakeGateway([])
        projection = FakeProjection(["not_run"], [probe])
        worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=projection,
                               effect_lanes=Resolver(["v25_model"]))
        result = worker.drive("run-4")
        if probe["status"] == "absent":
            check(len(gateway.sends) == 1, "only a literal absent probe may send")
            continue
        check(len(gateway.sends) == 0, f"probe {probe['status']} stops with zero send")
        check(result["trail"][0]["disposition"] == "projection_in_doubt",
              f"probe {probe['status']} is recorded as in doubt")
        check(len(driver.settled) == 0, "in-doubt probe never settles")
    probe_missing = FakeProjection(["not_run"], [])
    probe_missing.probe = None  # type: ignore[attr-defined]
    driver = FakeDriver([step()])
    gateway = FakeGateway([])
    worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=probe_missing,
                           effect_lanes=Resolver(["v25_model"]))
    worker.drive("run-5")
    check(len(gateway.sends) == 0, "a projection writer without probe fails closed with zero send")


def v25_projection_refused() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([])
    projection = FakeProjection(["refused"], [])
    worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=projection,
                           effect_lanes=Resolver(["v25_model"]))
    result = worker.drive("run-6")
    check(len(gateway.sends) == 0 and result["trail"][0]["disposition"] == "projection_refused",
          "refused projection stops with zero send")
    check(len(driver.settled) == 0, "refused projection never settles")


def v25_send_exception() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([RuntimeError("socket")])
    projection = FakeProjection(["not_run", "not_run"],
                                [{"status": "absent", "reason": "no_obligation"}])
    worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=projection,
                           effect_lanes=Resolver(["v25_model"]))
    result = worker.drive("run-7")
    check(len(gateway.sends) == 1, "a send exception is not retried")
    check(result["trail"][0]["disposition"] == "projection_missing_after_send",
          f"an exception mid-send stays unknown and never eligible: {result['trail']}")
    check(len(projection.projections) == 2,
          "an unknown send is re-probed against committed facts, never skipped")
    check(len(driver.settled) == 0, "a send exception never settles")

    eligible = FakeGateway([ok_result(settlement="eligible")])
    driver = FakeDriver([step()])
    projection = FakeProjection(["not_run"], [{"status": "absent", "reason": "no_obligation"}])
    worker = RuntimeWorker(driver, eligible, max_steps=4, settlement_projection=projection,
                           effect_lanes=Resolver(["v25_model"]))
    outcome = worker.drive("run-7b")
    check(len(eligible.sends) == 1 and outcome["trail"][0]["disposition"] == "lane_non_withheld",
          f"a non-withheld gateway result violates the lane and stops: {outcome['trail']}")
    check(len(driver.settled) == 0, "a non-withheld result never reaches driver.settle")


def v25_missing_projection_after_send() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([ok_result()])
    projection = FakeProjection(["not_run", "not_run"], [{"status": "absent", "reason": "no_obligation"}])
    worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=projection,
                           effect_lanes=Resolver(["v25_model"]))
    result = worker.drive("run-8")
    check(len(gateway.sends) == 1, "a missing post-send projection never resends")
    check(result["trail"][0]["disposition"] == "projection_missing_after_send",
          "missing post-send projection stops recovery")
    check(len(driver.settled) == 0, "missing post-send projection never settles")


def v25_missing_writer() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([ok_result()])
    worker = RuntimeWorker(driver, gateway, max_steps=4,
                           effect_lanes=Resolver(["v25_model"]))
    result = worker.drive("run-9")
    check(len(gateway.sends) == 0 and result["trail"][0]["disposition"] == "lane_projection_missing",
          "v25_model without a projection writer stops with zero send")


def native_tool_lane() -> None:
    continue_result = ok_result(settlement="withheld", driver_decision="continue")
    driver = FakeDriver([step("tool_call", "effect-t1")])
    gateway = FakeGateway([continue_result])
    projection = FakeProjection([], [])
    worker = RuntimeWorker(driver, gateway, max_steps=4, settlement_projection=projection,
                           effect_lanes=Resolver(["native_tool"]))
    result = worker.drive("run-10")
    check(len(gateway.sends) == 1 and result["steps"] == 1,
          "native withheld+continue advances the loop")
    check(len(projection.projections) == 0,
          "native_tool never consults the V25 projection writer")
    check(len(driver.settled) == 0, "native_tool never calls driver.settle")

    for result_value, label in (
        (ok_result(settlement="withheld", driver_decision="stop_recovery"), "withheld stop"),
        (ok_result(settlement="withheld", driver_decision="stop_rejected"), "withheld rejected"),
        (ok_result(settlement="eligible"), "eligible"),
        (ExecutionResult("send_uncertain", cleanup="unknown", settlement="withheld",
                         driver_decision="stop_recovery"), "uncertain"),
    ):
        driver = FakeDriver([step("tool_call", "effect-t2")])
        gateway = FakeGateway([result_value])
        worker = RuntimeWorker(driver, gateway, max_steps=4,
                               effect_lanes=Resolver(["native_tool"]))
        outcome = worker.drive("run-11")
        check(len(gateway.sends) == 1 and outcome["steps"] == 0,
              f"native {label} stops without a second send")
        check(len(driver.settled) == 0, f"native {label} never settles")


def lane_resolution_failures() -> None:
    for resolver, label in ((RaisingResolver(), "raising resolver"),
                            (Resolver(["bogus"]), "unknown lane")):
        driver = FakeDriver([step()])
        gateway = FakeGateway([])
        worker = RuntimeWorker(driver, gateway, max_steps=4, effect_lanes=resolver)
        result = worker.drive("run-12")
        check(len(gateway.sends) == 0, f"{label} performs zero send")
        check(result["trail"][0]["disposition"] in {"lane_resolution_failed", "lane_invalid"},
              f"{label} is recorded explicitly: {result['trail']}")
        check(len(driver.settled) == 0, f"{label} never settles")


def legacy_lane_fallthrough() -> None:
    driver = FakeDriver([step()])
    gateway = FakeGateway([ok_result(settlement="eligible")])
    worker = RuntimeWorker(driver, gateway, max_steps=4,
                           effect_lanes=Resolver(["legacy"]))
    result = worker.drive("run-13")
    check(len(gateway.sends) == 1 and len(driver.settled) == 1,
          "an explicit legacy lane keeps the frozen envelope + settle path")
    check(result["trail"][0]["disposition"] == "responded_ok",
          "explicit legacy lane trail matches the frozen path")


def main() -> int:
    legacy_baseline()
    conflict_check()
    v25_committed_projection()
    v25_absent_then_committed()
    v25_probe_in_doubt()
    v25_projection_refused()
    v25_send_exception()
    v25_missing_projection_after_send()
    v25_missing_writer()
    native_tool_lane()
    lane_resolution_failures()
    legacy_lane_fallthrough()
    print(f"[passed] v29 g8 effect lanes; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
