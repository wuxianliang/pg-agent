#!/usr/bin/env python3
"""V29 G5H H2a-04 negative HarnessGateway gate (pure unit tests).

This gate uses fake invokers/decoders/recorders and never connects to
PostgreSQL, a provider, or the network.  It covers the Host-side negative
vectors that do not require real G5 execution:

* listener misrouting: ``listener_call`` is rejected with
  ``listener_not_supported_in_h2a`` and the invoker is never called;
* stale claim: dispatch attempt/fence inconsistent with the trusted claim
  (or otherwise invalid) returns ``stale_claim`` with zero invoker calls;
* projection/settlement failure: a fake attempt recorder that raises (or
  refuses) leaves the original disposition/value/error unchanged and adds
  ``residual_debt={"reason":"harness_event_append_failed"}``;
* duplicate dispatch observation: the gateway currently re-invokes the
  invoker for the same attempt/seq.  Gateway-level idempotency is
  NOT_IMPLEMENTED (owner H2a-05); the event writer's exact replay is
  evidenced separately by ``v29/tests/test_harness_crash.py``.

Run with:
    uv run --frozen python v29/tests/test_harness_negative.py
"""
from __future__ import annotations

import base64
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.runtime import harness_composition as hc  # noqa: E402
from v29.runtime import harness_gateway as hg  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.gateway import GatewayDispatch, ProviderOwner  # noqa: E402

CASES = 0
NOT_IMPLEMENTED: list[str] = []
_ABSENT = object()

ATTEMPT_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
EFFECT_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EPISODE_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
FIBER_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
RUN_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
ARTIFACT_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"
ADMISSION_ID = "11111111-1111-4111-8111-111111111111"
BUILD_ID = "12345678-1234-4234-8234-123456789abc"
DIGEST = "0123456789abcdef" * 4
OTHER_DIGEST = "fedcba9876543210" * 4
DEFAULT_BUDGET = {
    "depth": 1,
    "fuel": 1_000_000,
    "input_bytes": 1_048_576,
    "memory_bytes": 1_048_576,
    "output_bytes": 1_048_576,
    "table_elements": 64,
}
OK_OUTPUT = b'{"status":"ok","output":{"value":1}}'


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def budget(**overrides: Any) -> dict[str, Any]:
    value = dict(DEFAULT_BUDGET)
    value.update(overrides)
    return value


def context(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "attempt": 2,
        "fence": 1,
        "owner": "worker-1",
        "episode_id": EPISODE_ID,
        "fiber_id": FIBER_ID,
        "effect_id": EFFECT_ID,
        "binding_digest": DIGEST,
        "episode_epoch": 1,
        "run_id": RUN_ID,
        "generation": 0,
        "harness_attempt_id": ATTEMPT_ID,
    }
    for key, item in overrides.items():
        if item is _ABSENT:
            value.pop(key, None)
        else:
            value[key] = item
    return value


def dispatch(
    kind: str = "tool_call",
    *,
    context_value: Any = _ABSENT,
    input_value: Any = _ABSENT,
    effect_id: str = EFFECT_ID,
    run_id: str = RUN_ID,
) -> GatewayDispatch:
    ctx = context() if context_value is _ABSENT else context_value
    inp = (
        {"key": "tool.echo", "op": "echo", "input": b"payload"}
        if input_value is _ABSENT
        else input_value
    )
    return GatewayDispatch(
        effect_id=effect_id,
        run_id=run_id,
        kind=kind,
        input=inp,
        context=ctx,
    )


def encode_ok(output: bytes = OK_OUTPUT, *, usage: Mapping[str, int] | None = None) -> bytes:
    document: dict[str, Any] = {"v": 1, "disposition": "ok", "output": output}
    if usage is not None:
        document["usage"] = dict(usage)
    return hp.encode_response(document, kind="dispatch")


def encode_error(
    disposition: str = "error",
    code: str = "handler_failed",
    *,
    detail: str = "",
) -> bytes:
    return hp.encode_response(
        {
            "v": 1,
            "disposition": disposition,
            "error": {"code": code, "detail": detail},
        },
        kind="dispatch",
    )


class FakeInvoker:
    def __init__(self, *, response: bytes | None = None, handler: Any = None) -> None:
        self.response = response
        self.handler = handler
        self.calls: list[bytes] = []

    def __call__(self, request_bytes: bytes) -> bytes:
        self.calls.append(bytes(request_bytes))
        if self.handler is not None:
            return self.handler(request_bytes)
        assert self.response is not None
        return self.response


class RecordingDecoder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, bytes]] = []

    def __call__(self, key: str, data: bytes) -> Mapping[str, Any]:
        self.calls.append((key, bytes(data)))
        value = json.loads(data.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("decoded output is not an object")
        return value


class RecordingRecorder:
    def __init__(self, *, result: Any = None, error: BaseException | None = None) -> None:
        self.result = result
        self.error = error
        self.calls: list[Any] = []

    def __call__(self, *args: Any) -> Any:
        self.calls.append(args)
        if self.error is not None:
            raise self.error
        return self.result


def make_gateway(
    *,
    invoker: Any = None,
    decoder: Any = None,
    recorder: Any = None,
    budget_value: Mapping[str, Any] | None = None,
) -> tuple[hg.HarnessGateway, FakeInvoker, RecordingDecoder]:
    if invoker is None:
        invoker = FakeInvoker(response=encode_ok())
    if decoder is None:
        decoder = RecordingDecoder()
    config = hg.HarnessGatewayConfig(
        budget=budget_value if budget_value is not None else budget(),
        profile=hg.S1_PROFILE,
        admission_id=ADMISSION_ID,
        build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID,
        invoker=invoker,
        output_decoder=decoder,
        attempt_recorder=recorder,
    )
    return hg.HarnessGateway(config), invoker, decoder


def start_owner(
    gateway: hg.HarnessGateway,
    key: str = "run-1",
    *,
    fence: Mapping[str, Any] | None = None,
    catalog: Mapping[str, Any] | None = None,
) -> ProviderOwner:
    return gateway.start(
        key,
        {"run_id": RUN_ID} if fence is None else fence,
        {"run_id": RUN_ID, "profile": hg.S1_PROFILE} if catalog is None else catalog,
    )


# ---------------------------------------------------------------------------
# 3. Listener misrouting: zero invoker calls
# ---------------------------------------------------------------------------


def test_listener_misrouting_zero_invoker() -> None:
    invoker = FakeInvoker(response=encode_ok())
    decoder = RecordingDecoder()
    recorder = RecordingRecorder()
    gateway, _, _ = make_gateway(invoker=invoker, decoder=decoder, recorder=recorder)
    owner = start_owner(gateway)

    for label, ctx in (
        ("valid context", context()),
        ("missing claim context", None),
        ("empty claim context", {}),
    ):
        result = gateway.send(owner, dispatch(kind="listener_call", context_value=ctx))
        check(result.disposition == "responded_error", f"listener {label} rejected as error")
        check(result.error == {"code": hg.LISTENER_NOT_SUPPORTED_IN_H2A},
              f"listener {label} reason code")
        check(result.value is None, f"listener {label} has no value")
        check(result.cleanup == "complete", f"listener {label} cleanup complete")
        check(result.residual_debt is None, f"listener {label} has no debt")
        check(gateway.status(owner, EFFECT_ID) == "unknown", f"listener {label} status unknown")

    # The listener route is rejected before any claim validation and before
    # the invoker boundary; even a would-be-successful fake invoker is never
    # reached.
    check(len(invoker.calls) == 0, "listener misrouting never invokes the invoker")
    check(len(decoder.calls) == 0, "listener misrouting never decodes output")
    check(len(recorder.calls) == 0, "listener misrouting writes no attempt event")

    # Adjacent non-tool routes stay closed with the same zero-execution rule.
    for kind in ("model_call", "barrier", ""):
        result = gateway.send(owner, dispatch(kind=kind))
        check(result.disposition == "responded_error", f"route {kind!r} rejected")
        check(result.error == {"code": hg.OPERATION_NOT_ALLOWED},
              f"route {kind!r} operation_not_allowed")
    check(len(invoker.calls) == 0, "non-tool routes never invoke the invoker")
    check(len(decoder.calls) == 0, "non-tool routes never decode")
    check(len(recorder.calls) == 0, "non-tool routes write no attempt event")


# ---------------------------------------------------------------------------
# 4. Stale claim: attempt/fence inconsistent with the trusted claim
# ---------------------------------------------------------------------------


def test_stale_claim_zero_invoker() -> None:
    # Control: matching owner claim attempt/fence accepts and invokes once.
    control_invoker = FakeInvoker(response=encode_ok())
    control_gateway, _, _ = make_gateway(invoker=control_invoker)
    control_owner = start_owner(
        control_gateway,
        "run-control",
        fence={"attempt": 2, "fence": 1, "run_id": RUN_ID},
    )
    control = control_gateway.send(control_owner, dispatch())
    check(control.disposition == "responded_ok", "matching claim attempt/fence accepted")
    check(len(control_invoker.calls) == 1, "matching claim invokes once")

    # Stale vectors: context attempt/fence disagree with the trusted claim
    # snapshot (owner fence), or the claim is internally invalid.
    invoker = FakeInvoker(response=encode_ok())
    decoder = RecordingDecoder()
    recorder = RecordingRecorder()
    gateway, _, _ = make_gateway(invoker=invoker, decoder=decoder, recorder=recorder)
    owner = start_owner(
        gateway,
        "run-stale",
        fence={"attempt": 2, "fence": 1, "run_id": RUN_ID},
    )
    stale_vectors = [
        ("context attempt differs from claim attempt", context(attempt=3)),
        ("context fence differs from claim fence", context(fence=0)),
        ("context fence exceeds context attempt", context(attempt=2, fence=3)),
        ("context attempt zero", context(attempt=0)),
        ("context fence negative", context(fence=-1)),
        ("context attempt missing", context(attempt=_ABSENT)),
        ("context fence missing", context(fence=_ABSENT)),
        ("context effect mismatch", context(effect_id=ATTEMPT_ID)),
        ("context run mismatch", context(run_id=ATTEMPT_ID)),
    ]
    for label, ctx in stale_vectors:
        result = gateway.send(owner, dispatch(context_value=ctx))
        check(result.disposition == "responded_error", f"stale {label} rejected as error")
        check(result.error == {"code": "stale_claim"}, f"stale {label} -> stale_claim")
        check(result.value is None, f"stale {label} has no value")
        check(result.cleanup == "complete", f"stale {label} cleanup complete")
        check(gateway.status(owner, EFFECT_ID) == "unknown", f"stale {label} status unknown")

    check(len(invoker.calls) == 0, "stale claim never invokes the invoker")
    check(len(decoder.calls) == 0, "stale claim never decodes output")
    check(len(recorder.calls) == 0, "stale claim writes no attempt event")

    # Owner fence disagreement (the authoritative claim snapshot) also
    # rejects before invocation.
    for label, fence in (
        ("owner attempt differs", {"attempt": 3, "fence": 1, "run_id": RUN_ID}),
        ("owner fence differs", {"attempt": 2, "fence": 0, "run_id": RUN_ID}),
        ("owner run differs", {"attempt": 2, "fence": 1, "run_id": ATTEMPT_ID}),
    ):
        other = start_owner(gateway, f"run-owner-{label}", fence=fence)
        result = gateway.send(other, dispatch())
        check(result.error == {"code": "stale_claim"}, f"{label} -> stale_claim")
    check(len(invoker.calls) == 0, "owner claim mismatch never invokes the invoker")
    check(len(decoder.calls) == 0, "owner claim mismatch never decodes")
    check(len(recorder.calls) == 0, "owner claim mismatch writes no attempt event")


# ---------------------------------------------------------------------------
# 6. Projection/settlement failure: original disposition preserved + debt
# ---------------------------------------------------------------------------


def test_recorder_failure_preserves_disposition_and_adds_debt() -> None:
    # A recording exception on a definite success keeps the success value
    # and disposition, and exposes the failed append as residual debt.
    recorder = RecordingRecorder(error=RuntimeError("append failed"))
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    result = gateway.send(owner, dispatch())
    check(result.disposition == "responded_ok", "recorder exception keeps success disposition")
    check(result.value == {"status": "ok", "output": {"value": 1}},
          "recorder exception keeps success value")
    check(result.error is None, "recorder exception keeps success without error")
    check(result.cleanup == "complete", "recorder exception keeps cleanup complete")
    check(result.residual_debt == {"reason": hg.HARNESS_EVENT_APPEND_FAILED},
          "recorder exception adds harness_event_append_failed debt")
    check(len(recorder.calls) == 1, "recorder exception still called the recorder once")
    check(len(invoker.calls) == 1, "recorder exception does not retry the invoker")

    # A recording exception on a definite failure keeps the failure (it must
    # not be turned into a fabricated success).
    recorder = RecordingRecorder(error=RuntimeError("append failed"))
    invoker = FakeInvoker(response=encode_error("error", "handler_failed"))
    gateway, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_error", "recorder exception keeps failure disposition")
    check(result.error == {"code": "handler_failed"}, "recorder exception keeps failure error")
    check(result.value is None, "recorder exception does not fabricate a value")
    check(result.cleanup == "complete", "recorder failure cleanup complete")
    check(result.residual_debt == {"reason": hg.HARNESS_EVENT_APPEND_FAILED},
          "recorder exception on failure adds append debt")

    # A recording refusal (non-exception failure) has the same debt contract.
    for label, outcome in (
        ("refused", {"disposition": "refused"}),
        ("conflict", {"disposition": "conflict"}),
        ("stale", {"disposition": "stale"}),
        ("false", False),
    ):
        recorder = RecordingRecorder(result=outcome)
        invoker = FakeInvoker(response=encode_ok())
        gateway, _, _ = make_gateway(invoker=invoker, recorder=recorder)
        result = gateway.send(start_owner(gateway), dispatch())
        check(result.disposition == "responded_ok", f"recorder {label} keeps success")
        check(result.residual_debt == {"reason": hg.HARNESS_EVENT_APPEND_FAILED},
              f"recorder {label} adds append debt")

    # Unknown outcomes keep send_uncertain; no automatic retry, no success.
    recorder = RecordingRecorder(error=RuntimeError("append failed"))
    invoker = FakeInvoker(response=encode_error("unknown", "outcome_unknown"))
    gateway, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "send_uncertain", "recorder exception keeps unknown disposition")
    check(result.cleanup == "unknown", "recorder exception keeps unknown cleanup")
    check(result.residual_debt == {"reason": hg.HARNESS_EVENT_APPEND_FAILED},
          "recorder exception on unknown adds append debt")
    check(len(invoker.calls) == 1, "unknown outcome is not automatically retried")


# ---------------------------------------------------------------------------
# 5. Duplicate dispatch: gateway-level idempotency is NOT_IMPLEMENTED
# ---------------------------------------------------------------------------


def test_duplicate_dispatch_observation() -> None:
    invoker = FakeInvoker(response=encode_ok())
    recorder = RecordingRecorder(result={"disposition": "committed"})
    gateway, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    same_dispatch = dispatch()

    first = gateway.send(owner, same_dispatch)
    second = gateway.send(owner, same_dispatch)
    check(first.disposition == "responded_ok", "first dispatch succeeds")
    check(second.disposition == "responded_ok", "second dispatch succeeds")
    check(len(invoker.calls) == 2,
          "duplicate dispatch observation: gateway currently invokes the invoker twice")
    check(len(recorder.calls) == 2,
          "duplicate dispatch observation: gateway records two attempts")
    check(gateway.status(owner, EFFECT_ID) == "found", "duplicate dispatch status found")

    # The two gateway records are byte-identical at the event-append layer:
    # an event writer receiving both would see the same attempt/slot/payload
    # and must exact-replay (not append) the second one.  The gateway itself
    # does not consult that slot before invoking G5.
    event_recorder = hc.HarnessAttemptRecorder(
        contract_digest=DIGEST,
        descriptor_digest=OTHER_DIGEST,
        budget_digest=DIGEST,
        state_revision=0,
        include_prepared=False,
    )
    first_record = recorder.calls[0][0]
    second_record = recorder.calls[1][0]
    first_requests = event_recorder.requests(
        first_record, include_prepared=False, start_entity_seq=1,
    )
    second_requests = event_recorder.requests(
        second_record, include_prepared=False, start_entity_seq=1,
    )
    check(first_requests == second_requests,
          "duplicate dispatch produces identical event-append requests (exact replay input)")
    check(len(first_requests) == 2,
          "duplicate dispatch event request sequence is dispatched then settled")
    check(first_record["event_kinds"] == ("harness.dispatched", "harness.settled"),
          "duplicate dispatch record event kinds")

    NOT_IMPLEMENTED.append(
        "gateway-level duplicate dispatch idempotency: NOT_IMPLEMENTED; "
        "same attempt/seq re-invokes G5 (owner H2a-05); "
        "harness_event_append exact replay is the existing event-level evidence"
    )


def main() -> int:
    test_listener_misrouting_zero_invoker()
    test_stale_claim_zero_invoker()
    test_recorder_failure_preserves_disposition_and_adds_debt()
    test_duplicate_dispatch_observation()
    for item in NOT_IMPLEMENTED:
        print(f"[not_implemented] {item}")
    print(
        f"[passed] v29 g5h h2a negative unit; cases={CASES}; "
        f"not_implemented={len(NOT_IMPLEMENTED)}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(
            f"[failed] v29 g5h h2a negative unit; cases={CASES}; error={exc}",
            file=sys.stderr,
        )
        raise
