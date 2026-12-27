#!/usr/bin/env python3
"""V29 G5H H2a-04b gate: gateway-level duplicate dispatch idempotency.

Pure-Python standalone gate.  It uses fake invokers/decoders/recorders and an
in-memory slot table; it never connects to PostgreSQL, a provider, or the
network.  Run with:

    uv run --frozen python v29/tests/test_harness_idempotency.py
"""
from __future__ import annotations

import json
import sys
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.runtime import harness_attempts as ha  # noqa: E402
from v29.runtime import harness_composition as hc  # noqa: E402
from v29.runtime import harness_gateway as hg  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.gateway import (  # noqa: E402
    ExecutionResult,
    GatewayDispatch,
    ProviderOwner,
)

CASES = 0
_ABSENT = object()
_UNSET = object()

ATTEMPT_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
OTHER_ATTEMPT_ID = "99999999-9999-4999-8999-999999999999"
EFFECT_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EPISODE_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
FIBER_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
RUN_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
ARTIFACT_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"
ADMISSION_ID = "11111111-1111-4111-8111-111111111111"
BUILD_ID = "12345678-1234-4234-8234-123456789abc"
STEP_ID = "22222222-2222-4222-8222-222222222222"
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


def same_replay(replayed: Any, first: Any) -> bool:
    """Compare a deprecated slot replay with the original result.

    Slot replays are test-legacy and are deliberately stamped ``withheld`` /
    ``replayed`` (they never authorize execution and must not be settled), so
    full dataclass equality no longer holds.
    """
    return (
        replayed.disposition == first.disposition
        and replayed.value == first.value
        and replayed.error == first.error
        and replayed.cleanup == first.cleanup
        and replayed.wall_ms == first.wall_ms
        and replayed.residual_debt == first.residual_debt
        and replayed.settlement == "withheld"
        and replayed.replayed is True
    )


def expect_raises(exc_type: type[BaseException], fn: Any, label: str) -> None:
    global CASES
    CASES += 1
    try:
        fn()
    except exc_type:
        return
    except Exception as exc:  # noqa: BLE001 - the gate reports the wrong exception type
        raise AssertionError(
            f"{label}: expected {exc_type.__name__}, got {type(exc).__name__}: {exc}"
        ) from exc
    raise AssertionError(f"{label}: expected {exc_type.__name__}, no error was raised")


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


def encode_ok(
    output: bytes = OK_OUTPUT,
    *,
    usage: Mapping[str, int] | None = None,
) -> bytes:
    document: dict[str, Any] = {"v": 1, "disposition": "ok", "output": output}
    if usage is not None:
        document["usage"] = dict(usage)
    return hp.encode_response(document, kind="dispatch")


def encode_error(
    disposition: str = "error",
    code: str = "handler_failed",
    *,
    usage: Mapping[str, int] | None = None,
) -> bytes:
    document: dict[str, Any] = {
        "v": 1,
        "disposition": disposition,
        "error": {"code": code, "detail": ""},
    }
    if usage is not None:
        document["usage"] = dict(usage)
    return hp.encode_response(document, kind="dispatch")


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
    def __init__(self, handler: Any = None) -> None:
        self.handler = handler or self._default
        self.calls: list[tuple[str, bytes]] = []

    @staticmethod
    def _default(key: str, data: bytes) -> Mapping[str, Any]:
        value = json.loads(data.decode("utf-8"))
        if not isinstance(value, dict):
            raise ValueError("decoded output is not an object")
        return value

    def __call__(self, key: str, data: bytes) -> Mapping[str, Any]:
        self.calls.append((key, bytes(data)))
        return self.handler(key, data)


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


class SlotTable:
    """In-memory stand-in for the injected event-layer slot hooks."""

    def __init__(self) -> None:
        self.records: dict[tuple[str, int], dict[str, Any]] = {}
        self.lookup_calls: list[tuple[str, int]] = []
        self.store_calls: list[tuple[str, int, dict[str, Any]]] = []
        self.lookup_error: BaseException | None = None
        self.store_error: BaseException | None = None
        self.lookup_value: Any = _UNSET

    def lookup(self, attempt_id: str, expected_entity_seq: int) -> Any:
        self.lookup_calls.append((attempt_id, expected_entity_seq))
        if self.lookup_error is not None:
            raise self.lookup_error
        if self.lookup_value is not _UNSET:
            return self.lookup_value
        record = self.records.get((attempt_id, expected_entity_seq))
        return dict(record) if record is not None else None

    def store(self, attempt_id: str, expected_entity_seq: int, record: Mapping[str, Any]) -> None:
        self.store_calls.append((attempt_id, expected_entity_seq, dict(record)))
        if self.store_error is not None:
            raise self.store_error
        self.records[(attempt_id, expected_entity_seq)] = dict(record)


class ReplayRecorder:
    def __init__(self, *, handler: Any = None, error: BaseException | None = None) -> None:
        self.handler = handler
        self.error = error
        self.calls: list[Mapping[str, Any]] = []

    def __call__(self, record: Mapping[str, Any]) -> Any:
        self.calls.append(record)
        if self.error is not None:
            raise self.error
        if self.handler is not None:
            return self.handler(record)
        return ExecutionResult("responded_ok", value={"replayed": True}, cleanup="complete")


MATERIAL_PREPARED = {
    "contract_digest": DIGEST,
    "descriptor_digest": OTHER_DIGEST,
    "budget_digest": DIGEST,
    "state_revision": 0,
}
MATERIAL_DEFAULTS = {
    "profile": hg.S1_PROFILE,
    "build_id": BUILD_ID,
    "logical_artifact_id": ARTIFACT_ID,
    "abi_version": hp.S1_ABI_VERSION,
    "execution_lane": "g5",
}


class MaterialRecorder:
    """Test recorder with prepared identity material plus delegation."""

    def __init__(self, inner: Any = None) -> None:
        self.inner = inner
        self._prepared = dict(MATERIAL_PREPARED)
        self._defaults = dict(MATERIAL_DEFAULTS)
        self._builder = hc.HarnessAttemptRecorder(
            contract_digest=self._prepared["contract_digest"],
            descriptor_digest=self._prepared["descriptor_digest"],
            budget_digest=self._prepared["budget_digest"],
            state_revision=self._prepared["state_revision"],
            **self._defaults,
        )
        if callable(inner):
            self.__wrapped__ = inner

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        if self.inner is None:
            return None
        return self.inner(*args, **kwargs)

    def prepared_request(self, record: Mapping[str, Any], *,
                         expected_entity_seq: int = 0) -> bytes:
        return self._builder.prepared_request(record, expected_entity_seq=expected_entity_seq)

    def request_for_event(self, event_kind: str, record: Mapping[str, Any], *,
                          expected_entity_seq: int) -> bytes:
        return self._builder.request_for_event(
            event_kind, record, expected_entity_seq=expected_entity_seq,
        )


class FakeAdmission:
    """Admission double whose decision can be scripted per call."""

    def __init__(self, decisions: Any = ("fresh",)) -> None:
        self.decisions = list(decisions) if not isinstance(decisions, str) else [decisions]
        self.calls: list[dict[str, Any]] = []

    def admit(self, record: Mapping[str, Any], prepared_request: Any, *,
              claim_owner: str | None = None) -> Any:
        self.calls.append({
            "record": record,
            "prepared_request": prepared_request,
            "claim_owner": claim_owner,
        })
        index = min(len(self.calls) - 1, len(self.decisions) - 1)
        decision = self.decisions[index]
        return ha.AdmissionResult(
            decision=ha.AttemptDecision(decision),
            reason=None if decision == "fresh" else "attempt_pending",
            attempt_id=record.get("harness_attempt_id"),
            disposition="committed" if decision == "fresh" else "replay",
        )


def make_config(
    *,
    invoker: Any = None,
    decoder: Any = None,
    recorder: Any = None,
    slot_lookup: Any = None,
    slot_store: Any = None,
    replay_result: Any = None,
    budget_value: Mapping[str, Any] | None = None,
    profile: str = hg.S1_PROFILE,
    admission_id: str = ADMISSION_ID,
    build_id: str = BUILD_ID,
    logical_artifact_id: str = ARTIFACT_ID,
    admission: Any = None,
    execution: Any = None,
) -> hg.HarnessGatewayConfig:
    if invoker is None:
        invoker = FakeInvoker(response=encode_ok())
    if decoder is None:
        decoder = RecordingDecoder()
    return hg.HarnessGatewayConfig(
        budget=budget_value if budget_value is not None else budget(),
        profile=profile,
        admission_id=admission_id,
        build_id=build_id,
        logical_artifact_id=logical_artifact_id,
        invoker=invoker,
        output_decoder=decoder,
        attempt_recorder=recorder,
        slot_lookup=slot_lookup,
        slot_store=slot_store,
        replay_result=replay_result,
        admission=admission,
        execution=execution,
    )


def make_gateway(**kwargs: Any) -> tuple[hg.HarnessGateway, Any, Any, hg.HarnessGatewayConfig]:
    kwargs["recorder"] = MaterialRecorder(kwargs.get("recorder"))
    if kwargs.get("admission") is None:
        kwargs["admission"] = FakeAdmission()
    config = make_config(**kwargs)
    if config.execution is None:
        config = replace(config, execution=hg.SingleShotExecution(config.invoker))
    return hg.HarnessGateway(config), config.invoker, config.output_decoder, config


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


def idem_context(**overrides: Any) -> dict[str, Any]:
    return context(harness_attempt_id=ATTEMPT_ID, **overrides)


def raise_error(exc: BaseException) -> Any:
    raise exc


def raise_decoder(key: str, data: bytes) -> Mapping[str, Any]:
    raise ValueError("decoder boom")


# ---------------------------------------------------------------------------
# Surface, configuration and legacy compatibility
# ---------------------------------------------------------------------------


def test_config_and_surface() -> None:
    check(hg.EVENT_CONFLICT == "event_conflict", "event_conflict constant")
    check(hg.SLOT_LOOKUP_FAILED == "slot_lookup_failed", "slot_lookup_failed constant")
    check(hg.SLOT_STORE_FAILED == "slot_store_failed", "slot_store_failed constant")
    check(hg.SLOT_REPLAY_FAILED == "slot_replay_failed", "slot_replay_failed constant")
    check(hg.DEFAULT_EXPECTED_ENTITY_SEQ == 1, "default expected entity seq")
    for name in (
        "EVENT_CONFLICT", "SLOT_LOOKUP_FAILED", "SLOT_STORE_FAILED",
        "SLOT_REPLAY_FAILED", "DEFAULT_EXPECTED_ENTITY_SEQ",
    ):
        check(name in hg.__all__, f"{name} exported")

    config = make_config()
    check(config.slot_lookup is None, "slot_lookup defaults to None")
    check(config.slot_store is None, "slot_store defaults to None")
    check(config.replay_result is None, "replay_result defaults to None")

    table = SlotTable()
    replay = ReplayRecorder()
    config2 = make_config(
        slot_lookup=table.lookup,
        slot_store=table.store,
        replay_result=replay,
    )
    check(callable(config2.slot_lookup), "callable slot_lookup accepted")
    check(callable(config2.slot_store), "callable slot_store accepted")
    check(callable(config2.replay_result), "callable replay_result accepted")
    expect_raises(
        FrozenInstanceError,
        lambda: setattr(config2, "slot_lookup", None),
        "config remains frozen",
    )
    for field_name in ("slot_lookup", "slot_store", "replay_result"):
        expect_raises(
            ValueError,
            lambda f=field_name: make_config(**{f: object()}),
            f"config rejects non-callable {field_name}",
        )

    # Positional construction of the pre-idempotency fields remains valid.
    positional = hg.HarnessGatewayConfig(
        budget(),
        hg.S1_PROFILE,
        ADMISSION_ID,
        BUILD_ID,
        ARTIFACT_ID,
        FakeInvoker(response=encode_ok()),
        RecordingDecoder(),
        None,
    )
    check(positional.attempt_recorder is None, "positional attempt_recorder")
    check(positional.slot_lookup is None, "positional slot_lookup default")
    check(positional.slot_store is None, "positional slot_store default")
    check(positional.replay_result is None, "positional replay_result default")

    source = Path(hg.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "import psycopg", "from psycopg", "import socket", "import requests",
        "v29.runtime.worker", "INSERT INTO", "UPDATE ", "DELETE FROM",
    ):
        check(forbidden not in source, f"gateway source has no forbidden dependency {forbidden!r}")
    check("slot_lookup" in source and "slot_store" in source, "gateway source contains slot hooks")
    check("event_conflict" in source, "gateway source contains event_conflict")


def test_admission_gated_default_behavior() -> None:
    # 1. A gateway without admission/execution fails closed, even when the
    #    deprecated slot hooks are fully configured: slot hooks never authorize
    #    an execution by themselves.
    table = SlotTable()
    invoker = FakeInvoker(response=encode_ok())
    recorder = RecordingRecorder(result={"disposition": "committed"})
    config = make_config(
        invoker=invoker,
        recorder=recorder,
        slot_lookup=table.lookup,
        slot_store=table.store,
    )
    check(config.admission is None and config.execution is None,
          "plain config has no executable ports")
    gateway = hg.HarnessGateway(config)
    owner = start_owner(gateway)
    item = dispatch()
    first = gateway.send(owner, item)
    second = gateway.send(owner, item)
    for label, result in (("first", first), ("second", second)):
        check(result.disposition == "send_uncertain", f"no admission {label} uncertain")
        check(result.error is None and result.value is None,
              f"no admission {label} has no value/error")
        check(result.residual_debt == {"reason": hg.ADMISSION_UNAVAILABLE},
              f"no admission {label} reason")
        check(result.settlement == "withheld", f"no admission {label} withheld")
    check(len(invoker.calls) == 0, "no admission never invokes the invoker")
    check(len(recorder.calls) == 0, "no admission never records an attempt")
    check(table.lookup_calls == [] and table.store_calls == [],
          "slot hooks cannot authorize execution without admission")
    check(gateway.status(owner, EFFECT_ID) == "unknown", "no admission records no status")

    # 2. Admission without an execution port is withheld with dispatch_unavailable.
    invoker2 = FakeInvoker(response=encode_ok())
    config2 = make_config(
        invoker=invoker2,
        recorder=MaterialRecorder(RecordingRecorder()),
        admission=FakeAdmission(),
    )
    gateway2 = hg.HarnessGateway(config2)
    result2 = gateway2.send(start_owner(gateway2), dispatch())
    check(result2.residual_debt == {"reason": hg.DISPATCH_UNAVAILABLE},
          "missing execution is dispatch_unavailable")
    check(result2.settlement == "withheld", "missing execution is withheld")
    check(len(invoker2.calls) == 0, "missing execution never invokes")

    # 3. A recorder that cannot build prepared bytes fails closed.
    invoker3 = FakeInvoker(response=encode_ok())
    config3 = make_config(
        invoker=invoker3,
        recorder=RecordingRecorder(),
        admission=FakeAdmission(),
        execution=hg.SingleShotExecution(invoker3),
    )
    gateway3 = hg.HarnessGateway(config3)
    result3 = gateway3.send(start_owner(gateway3), dispatch())
    check(result3.residual_debt == {"reason": hg.RECORDER_UNAVAILABLE},
          "recorder without prepared_request is recorder_unavailable")
    check(result3.settlement == "withheld", "missing recorder withholds")
    check(len(invoker3.calls) == 0, "missing recorder never invokes")

    # 4. Fresh admission executes once; a later non-fresh decision ends before G5.
    invoker4 = FakeInvoker(response=encode_ok())
    admission4 = FakeAdmission(decisions=("fresh", "pending"))
    gateway4, _, _, config4 = make_gateway(invoker=invoker4, admission=admission4)
    owner4 = start_owner(gateway4)
    item4 = dispatch()
    first4 = gateway4.send(owner4, item4)
    check(first4.disposition == "responded_ok", "fresh admission executes")
    check(first4.settlement == "eligible", "legacy single-shot result is eligible")
    check(first4.replayed is False, "fresh result is not a replay")
    check(len(invoker4.calls) == 1, "fresh admission invokes once")
    check(len(admission4.calls) == 1, "admission consulted for the first send")
    call = admission4.calls[0]
    check(call["claim_owner"] == "worker-1", "claim token owner passed to admission")
    prepared = json.loads(call["prepared_request"].decode("utf-8"))
    check(prepared["event_kind"] == "harness.prepared",
          "admission receives the prepared event request")
    check(prepared["expected_entity_seq"] == 0, "prepared request starts at seq 0")
    check(prepared["payload"]["harness_attempt_id"]
          == call["record"]["harness_attempt_id"],
          "prepared payload matches the admission record identity")
    request = hp.decode_request(invoker4.calls[0])
    check(set(request) == hp.REQUEST_REQUIRED_KEYS, "request top-level keys unchanged")
    check("expected_entity_seq" not in request, "expected_entity_seq not in request")
    check("expected_entity_seq" not in request["assoc"],
          "expected_entity_seq not in request assoc")

    second4 = gateway4.send(owner4, item4)
    check(second4.disposition == "send_uncertain", "non-fresh decision is uncertain")
    check(second4.residual_debt == {"reason": hg.ATTEMPT_PENDING},
          "pending decision reason")
    check(second4.settlement == "withheld", "non-fresh decision is withheld")
    check(len(invoker4.calls) == 1, "non-fresh decision never executes")
    check(len(admission4.calls) == 2, "admission consulted for the second send")
    check(gateway4.status(owner4, EFFECT_ID) == "found", "fresh status found")

    # 5. expected_entity_seq is accepted without slot hooks.
    invoker5 = FakeInvoker(response=encode_ok())
    gateway5, _, _, _ = make_gateway(invoker=invoker5)
    result5 = gateway5.send(
        start_owner(gateway5),
        dispatch(context_value=context(expected_entity_seq=7)),
    )
    check(result5.disposition == "responded_ok",
          "expected_entity_seq accepted without slot hooks")
    request5 = hp.decode_request(invoker5.calls[0])
    check("expected_entity_seq" not in request5,
          "expected_entity_seq still absent from request")
    check("expected_entity_seq" not in request5["assoc"],
          "expected_entity_seq still absent from request assoc")


# ---------------------------------------------------------------------------
# First call, store and replay
# ---------------------------------------------------------------------------


def test_first_call_store_and_replay() -> None:
    table = SlotTable()
    recorder = RecordingRecorder(result={"disposition": "committed"})
    invoker = FakeInvoker(response=encode_ok(usage={"fuel_consumed": 5, "wall_ms": 17}))
    decoder = RecordingDecoder()
    gateway, _, _, _ = make_gateway(
        invoker=invoker,
        decoder=decoder,
        recorder=recorder,
        slot_lookup=table.lookup,
        slot_store=table.store,
    )
    owner = start_owner(gateway)
    item = dispatch(context_value=idem_context())
    first = gateway.send(owner, item)
    check(first.disposition == "responded_ok", "first dispatch succeeds")
    check(first.value == {"status": "ok", "output": {"value": 1}},
          "first dispatch decoded value")
    check(first.error is None and first.cleanup == "complete" and first.residual_debt is None,
          "first dispatch shape")
    check(first.wall_ms == 17, "first dispatch wall_ms")
    check(len(invoker.calls) == 1, "first dispatch invokes once")
    check(len(decoder.calls) == 1, "first dispatch decodes once")
    check(len(recorder.calls) == 1, "first dispatch records once")
    check(table.lookup_calls == [(ATTEMPT_ID, 1)], "lookup called with attempt id and seq")
    check(len(table.store_calls) == 1, "store called once")
    check(table.store_calls[0][:2] == (ATTEMPT_ID, 1), "store key uses attempt id and seq")
    record = table.store_calls[0][2]
    expected_digest = hp.request_digest(invoker.calls[0])
    check(record["request_digest"] == expected_digest, "stored request digest")
    check(record["event_kind"] == "harness.settled", "stored terminal event kind")
    check(record["disposition"] == "responded_ok", "stored disposition")
    check(record["result"] == first.value, "stored decoded result")
    check(record["value"] == first.value, "stored value")
    check(record["error"] is None, "stored error")
    check(record["cleanup"] == "complete", "stored cleanup")
    check(record["wall_ms"] == 17, "stored wall_ms")
    check(gateway.status(owner, EFFECT_ID) == "found", "status found after first dispatch")

    second = gateway.send(owner, item)
    check(same_replay(second, first), "default replay returns the same result")
    check(second.disposition == "responded_ok", "replay disposition")
    check(second.value == first.value, "replay value")
    check(second.error is None and second.cleanup == "complete"
          and second.residual_debt is None, "replay shape")
    check(second.wall_ms == 17, "replay preserves stored wall_ms")
    check(len(invoker.calls) == 1, "replay does not invoke")
    check(len(decoder.calls) == 1, "replay does not decode")
    check(len(recorder.calls) == 1, "replay does not record")
    check(len(table.store_calls) == 1, "replay does not store")
    check(table.lookup_calls == [(ATTEMPT_ID, 1), (ATTEMPT_ID, 1)],
          "replay consults lookup again")
    check(gateway.status(owner, EFFECT_ID) == "found", "status found after replay")

    first.value["mutated"] = True
    check("mutated" not in table.records[(ATTEMPT_ID, 1)]["value"],
          "stored record value is an independent copy")


def test_slot_key_dimensions() -> None:
    table = SlotTable()
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(
        invoker=invoker, slot_lookup=table.lookup, slot_store=table.store,
    )
    owner = start_owner(gateway)
    first = gateway.send(owner, dispatch())
    check(first.disposition == "responded_ok", "derived attempt id dispatch succeeds")
    check(len(table.store_calls) == 1, "derived attempt id stored once")
    derived_id = hp.decode_request(invoker.calls[0])["assoc"]["harness_attempt_id"]
    check(table.store_calls[0][:2] == (derived_id, 1),
          "derived attempt id and default seq form the key")
    second = gateway.send(owner, dispatch())
    check(same_replay(second, first), "derived attempt id replay")
    check(len(invoker.calls) == 1, "derived attempt id replay does not invoke")

    third = gateway.send(owner, dispatch(context_value=context(expected_entity_seq=5)))
    check(third.disposition == "responded_ok", "explicit expected seq dispatch succeeds")
    check(len(invoker.calls) == 2, "new expected seq invokes")
    check(table.store_calls[1][:2] == (derived_id, 5), "explicit expected seq stored")
    fourth = gateway.send(owner, dispatch(context_value=context(expected_entity_seq=5)))
    check(same_replay(fourth, third), "explicit expected seq replay")
    check(len(invoker.calls) == 2, "explicit expected seq replay does not invoke")

    fifth = gateway.send(owner, dispatch(context_value=idem_context()))
    check(fifth.disposition == "responded_ok", "explicit attempt id dispatch succeeds")
    check(len(invoker.calls) == 3, "different attempt id invokes")
    check(table.store_calls[2][:2] == (ATTEMPT_ID, 1), "explicit attempt id stored")

    sixth = gateway.send(owner, dispatch(context_value=idem_context(expected_entity_seq=0)))
    check(sixth.disposition == "responded_ok", "zero expected seq accepted")
    check(len(invoker.calls) == 4, "zero expected seq is a distinct slot")
    check(table.store_calls[3][:2] == (ATTEMPT_ID, 0), "zero expected seq stored")

    seventh = gateway.send(owner, dispatch(context_value=idem_context(
        expected_entity_seq=hp.UINT53_MAX,
    )))
    check(seventh.disposition == "responded_ok", "max expected seq accepted")
    check(len(invoker.calls) == 5, "max expected seq is a distinct slot")
    check(table.store_calls[4][:2] == (ATTEMPT_ID, hp.UINT53_MAX),
          "max expected seq stored")


def test_conflict_same_slot_different_request() -> None:
    table = SlotTable()
    invoker = FakeInvoker(response=encode_ok())
    decoder = RecordingDecoder()
    recorder = RecordingRecorder(result={"disposition": "committed"})
    gateway, _, _, _ = make_gateway(
        invoker=invoker,
        decoder=decoder,
        recorder=recorder,
        slot_lookup=table.lookup,
        slot_store=table.store,
    )
    owner = start_owner(gateway)
    ctx = idem_context()
    first = gateway.send(owner, dispatch(context_value=ctx))
    check(first.disposition == "responded_ok", "conflict baseline succeeds")
    check(len(invoker.calls) == 1 and len(table.store_calls) == 1,
          "conflict baseline invoked and stored once")

    second = gateway.send(owner, dispatch(
        context_value=ctx,
        input_value={"key": "tool.echo", "op": "echo", "input": b"other"},
    ))
    check(second.disposition == "responded_error", "different input is an error")
    check(second.error == {"code": "event_conflict"}, "different input conflict code")
    check(second.value is None and second.cleanup == "complete"
          and second.residual_debt is None, "conflict shape")
    check(len(invoker.calls) == 1, "conflict does not invoke")
    check(len(decoder.calls) == 1, "conflict does not decode")
    check(len(recorder.calls) == 1, "conflict does not record")
    check(len(table.store_calls) == 1, "conflict does not store")
    check(len(table.lookup_calls) == 2, "conflict consults lookup")

    third = gateway.send(owner, dispatch(
        context_value=ctx,
        input_value={"key": "tool.other", "op": "echo", "input": b"payload"},
    ))
    check(third.error == {"code": "event_conflict"}, "different key conflict code")
    check(len(invoker.calls) == 1, "different key conflict does not invoke")

    fourth = gateway.send(owner, dispatch(
        context_value=ctx,
        input_value={"key": "tool.echo", "op": "other", "input": b"payload"},
    ))
    check(fourth.error == {"code": "event_conflict"}, "different op conflict code")
    check(len(invoker.calls) == 1, "different op conflict does not invoke")

    table2 = SlotTable()
    table2.records[(ATTEMPT_ID, 1)] = {
        "request_digest": "different-digest",
        "event_kind": "harness.settled",
        "disposition": "responded_ok",
        "value": {"old": True},
    }
    invoker2 = FakeInvoker(response=encode_ok())
    recorder2 = RecordingRecorder()
    gateway2, _, _, _ = make_gateway(
        invoker=invoker2,
        recorder=recorder2,
        slot_lookup=table2.lookup,
        slot_store=table2.store,
    )
    owner2 = start_owner(gateway2)
    conflict = gateway2.send(owner2, dispatch(context_value=ctx))
    check(conflict.disposition == "responded_error"
          and conflict.error == {"code": "event_conflict"},
          "pre-seeded different digest conflicts")
    check(len(invoker2.calls) == 0, "pre-seeded conflict invokes zero times")
    check(len(recorder2.calls) == 0, "pre-seeded conflict records zero times")
    check(len(table2.store_calls) == 0, "pre-seeded conflict stores zero times")
    check(gateway2.status(owner2, EFFECT_ID) == "unknown",
          "conflict leaves status unknown")

    table3 = SlotTable()
    invoker3 = FakeInvoker(response=encode_ok())
    gateway3, _, _, _ = make_gateway(
        invoker=invoker3, slot_lookup=table3.lookup, slot_store=table3.store,
    )
    owner3 = start_owner(gateway3)
    base = gateway3.send(owner3, dispatch(context_value=ctx))
    table3.records[(ATTEMPT_ID, 1)]["event_kind"] = "harness.unknown"
    replay = gateway3.send(owner3, dispatch(context_value=ctx))
    check(replay.disposition == "responded_ok", "same digest replays despite event kind")
    check(replay.value == base.value, "same digest replay value")
    check(len(invoker3.calls) == 1, "same digest replay does not invoke")


# ---------------------------------------------------------------------------
# replay_result default and custom
# ---------------------------------------------------------------------------


def test_replay_result_default_and_custom() -> None:
    table = SlotTable()
    invoker = FakeInvoker(response=encode_ok(usage={"fuel_consumed": 1, "wall_ms": 23}))
    gateway, _, _, _ = make_gateway(
        invoker=invoker, slot_lookup=table.lookup, slot_store=table.store,
    )
    owner = start_owner(gateway)
    item = dispatch(context_value=idem_context())
    first = gateway.send(owner, item)
    check(first.wall_ms == 23, "default replay baseline wall_ms")
    replay = gateway.send(owner, item)
    check(replay.disposition == "responded_ok", "default replay disposition")
    check(replay.value == first.value, "default replay value")
    check(replay.wall_ms == 23, "default replay preserves wall_ms")
    check(replay.cleanup == "complete" and replay.error is None
          and replay.residual_debt is None, "default replay shape")
    check(len(invoker.calls) == 1, "default replay does not invoke")

    table.records[(ATTEMPT_ID, 1)].pop("value", None)
    table.records[(ATTEMPT_ID, 1)].pop("wall_ms", None)
    replay_none = gateway.send(owner, item)
    check(replay_none.disposition == "responded_ok", "default replay without value")
    check(replay_none.value is None, "default replay missing value is None")
    check(replay_none.wall_ms == 0, "default replay missing wall_ms is zero")
    check(len(invoker.calls) == 1, "missing value replay does not invoke")

    custom_calls: list[Mapping[str, Any]] = []

    def custom(record: Mapping[str, Any]) -> ExecutionResult:
        custom_calls.append(record)
        return ExecutionResult(
            "responded_error",
            error={"code": "replayed_error"},
            cleanup="complete",
            wall_ms=5,
        )

    table2 = SlotTable()
    invoker2 = FakeInvoker(response=encode_ok())
    gateway2, _, _, _ = make_gateway(
        invoker=invoker2,
        slot_lookup=table2.lookup,
        slot_store=table2.store,
        replay_result=custom,
    )
    owner2 = start_owner(gateway2)
    first2 = gateway2.send(owner2, dispatch(context_value=idem_context()))
    check(first2.disposition == "responded_ok", "custom replay baseline succeeds")
    replay2 = gateway2.send(owner2, dispatch(context_value=idem_context()))
    check(replay2.disposition == "responded_error", "custom replay disposition")
    check(replay2.error == {"code": "replayed_error"}, "custom replay error")
    check(replay2.wall_ms == 5 and replay2.cleanup == "complete",
          "custom replay shape")
    check(len(custom_calls) == 1, "custom replay_result called once")
    check(custom_calls[0]["request_digest"] == hp.request_digest(invoker2.calls[0]),
          "custom replay_result receives stored digest")
    check(custom_calls[0]["disposition"] == "responded_ok",
          "custom replay_result receives stored disposition")
    check(len(invoker2.calls) == 1, "custom replay does not invoke")
    check(gateway2.status(owner2, EFFECT_ID) == "found",
          "custom error replay marks found")

    table3 = SlotTable()
    invoker3 = FakeInvoker(response=encode_ok())

    def custom_uncertain(record: Mapping[str, Any]) -> ExecutionResult:
        return ExecutionResult(
            "send_uncertain",
            cleanup="unknown",
            residual_debt={"reason": "replayed_unknown"},
        )

    gateway3, _, _, _ = make_gateway(
        invoker=invoker3,
        slot_lookup=table3.lookup,
        slot_store=table3.store,
        replay_result=custom_uncertain,
    )
    owner3 = start_owner(gateway3)
    gateway3.send(owner3, dispatch(context_value=idem_context()))
    owner3b = gateway3.start("run-1", {"run_id": RUN_ID}, {"run_id": RUN_ID})
    check(gateway3.status(owner3b, EFFECT_ID) == "unknown", "restart clears status")
    replay3 = gateway3.send(owner3b, dispatch(context_value=idem_context()))
    check(replay3.disposition == "send_uncertain", "custom uncertain replay disposition")
    check(replay3.cleanup == "unknown", "custom uncertain replay cleanup")
    check(replay3.residual_debt == {"reason": "replayed_unknown"},
          "custom uncertain replay debt")
    check(gateway3.status(owner3b, EFFECT_ID) == "unknown",
          "uncertain replay does not mark found")
    check(len(invoker3.calls) == 1, "custom uncertain replay does not invoke")

    def raising_replay(record: Mapping[str, Any]) -> ExecutionResult:
        raise RuntimeError("replay boom")

    table4 = SlotTable()
    invoker4 = FakeInvoker(response=encode_ok())
    gateway4, _, _, _ = make_gateway(
        invoker=invoker4,
        slot_lookup=table4.lookup,
        slot_store=table4.store,
        replay_result=raising_replay,
    )
    owner4 = start_owner(gateway4)
    first4 = gateway4.send(owner4, dispatch(context_value=idem_context()))
    check(first4.disposition == "responded_ok", "raising replay baseline succeeds")
    replay4 = gateway4.send(owner4, dispatch(context_value=idem_context()))
    check(replay4.disposition == "send_uncertain", "raising replay fails closed")
    check(replay4.cleanup == "unknown", "raising replay cleanup")
    check(replay4.value is None and replay4.error is None, "raising replay shape")
    check(replay4.residual_debt == {"reason": hg.SLOT_REPLAY_FAILED},
          "raising replay debt")
    check(len(invoker4.calls) == 1, "raising replay does not invoke")
    check(len(table4.store_calls) == 1, "raising replay does not store")

    for label, bad in (
        ("none", None),
        ("mapping", {"disposition": "responded_ok"}),
        ("string", "ok"),
        ("integer", 1),
    ):
        table5 = SlotTable()
        invoker5 = FakeInvoker(response=encode_ok())
        gateway5, _, _, _ = make_gateway(
            invoker=invoker5,
            slot_lookup=table5.lookup,
            slot_store=table5.store,
            replay_result=lambda record, value=bad: value,
        )
        owner5 = start_owner(gateway5)
        first5 = gateway5.send(owner5, dispatch(context_value=idem_context()))
        check(first5.disposition == "responded_ok", f"bad replay {label} baseline")
        replay5 = gateway5.send(owner5, dispatch(context_value=idem_context()))
        check(replay5.disposition == "send_uncertain",
              f"bad replay {label} fails closed")
        check(replay5.residual_debt == {"reason": hg.SLOT_REPLAY_FAILED},
              f"bad replay {label} debt")
        check(len(invoker5.calls) == 1, f"bad replay {label} does not invoke")
        check(len(table5.store_calls) == 1, f"bad replay {label} does not store")


# ---------------------------------------------------------------------------
# Authorization and protocol validation precede idempotency
# ---------------------------------------------------------------------------


def test_authorization_precedes_idempotency() -> None:
    table = SlotTable()
    invoker = FakeInvoker(response=encode_ok())
    decoder = RecordingDecoder()
    recorder = RecordingRecorder(result={"disposition": "committed"})
    gateway, _, _, _ = make_gateway(
        invoker=invoker,
        decoder=decoder,
        recorder=recorder,
        slot_lookup=table.lookup,
        slot_store=table.store,
    )
    owner = start_owner(gateway)
    table.records[(ATTEMPT_ID, 1)] = {
        "request_digest": "whatever",
        "event_kind": "harness.settled",
        "disposition": "responded_ok",
        "value": {"old": 1},
    }
    ctx = idem_context()

    listener = gateway.send(owner, dispatch(kind="listener_call", context_value=ctx))
    check(listener.disposition == "responded_error", "listener rejected")
    check(listener.error == {"code": hg.LISTENER_NOT_SUPPORTED_IN_H2A},
          "listener rejection code")
    check(len(table.lookup_calls) == 0, "listener never consults slot")
    check(len(invoker.calls) == 0 and len(decoder.calls) == 0
          and len(recorder.calls) == 0, "listener zero invoker/decoder/recorder")
    check(len(table.store_calls) == 0, "listener never stores")
    check(gateway.status(owner, EFFECT_ID) == "unknown", "listener leaves status unknown")

    for label, kind in (
        ("model", "model_call"),
        ("barrier", "barrier"),
        ("empty", ""),
        ("none", None),
        ("integer", 7),
    ):
        result = gateway.send(owner, dispatch(kind=kind, context_value=ctx))
        check(result.error == {"code": hg.OPERATION_NOT_ALLOWED},
              f"{label} route rejected")
    check(len(table.lookup_calls) == 0, "rejected routes never consult slot")
    check(len(invoker.calls) == 0, "rejected routes never invoke")

    stale_contexts = [
        ("attempt zero", context(attempt=0, harness_attempt_id=ATTEMPT_ID)),
        ("fence over attempt", context(fence=3, attempt=2, harness_attempt_id=ATTEMPT_ID)),
        ("owner empty", context(owner="", harness_attempt_id=ATTEMPT_ID)),
        ("effect mismatch", context(effect_id=ATTEMPT_ID, harness_attempt_id=ATTEMPT_ID)),
        ("binding short", context(binding_digest="abcd", harness_attempt_id=ATTEMPT_ID)),
        ("seq negative", context(harness_attempt_id=ATTEMPT_ID, expected_entity_seq=-1)),
        ("seq bool", context(harness_attempt_id=ATTEMPT_ID, expected_entity_seq=True)),
        ("seq string", context(harness_attempt_id=ATTEMPT_ID, expected_entity_seq="1")),
        ("seq float", context(harness_attempt_id=ATTEMPT_ID, expected_entity_seq=2.0)),
        ("seq too large", context(
            harness_attempt_id=ATTEMPT_ID, expected_entity_seq=hp.UINT53_MAX + 1,
        )),
    ]
    for label, bad_ctx in stale_contexts:
        result = gateway.send(owner, dispatch(context_value=bad_ctx))
        check(result.disposition == "responded_error", f"stale {label} disposition")
        check(result.error == {"code": "stale_claim"}, f"stale {label} code")
    for field_name in hg.CLAIM_CONTEXT_FIELDS:
        bad_ctx = context(harness_attempt_id=ATTEMPT_ID, **{field_name: _ABSENT})
        result = gateway.send(owner, dispatch(context_value=bad_ctx))
        check(result.error == {"code": "stale_claim"}, f"missing {field_name} stale")
    check(len(table.lookup_calls) == 0, "stale claims never consult slot")
    check(len(invoker.calls) == 0, "stale claims never invoke")
    check(len(table.store_calls) == 0, "stale claims never store")

    pre = gateway.send(owner, dispatch(context_value=idem_context(
        pre_boundary_not_sent=True,
    )))
    check(pre.disposition == "known_not_sent", "pre-boundary not sent")
    check(pre.error is None and pre.value is None and pre.cleanup == "complete",
          "pre-boundary shape")
    check(len(table.lookup_calls) == 0, "pre-boundary never consults slot")
    check(len(invoker.calls) == 0 and len(table.store_calls) == 0,
          "pre-boundary never invokes or stores")
    check(gateway.status(owner, EFFECT_ID) == "known_not_sent",
          "pre-boundary status recorded")

    bad_inputs = [
        ("not mapping", b"bytes", "invalid_input"),
        ("missing key", {"op": "echo", "input": b"x"}, "invalid_type"),
        ("missing op", {"key": "tool.echo", "input": b"x"}, "invalid_type"),
        ("missing input", {"key": "tool.echo", "op": "echo"}, "invalid_type"),
        ("key empty", {"key": "", "op": "echo", "input": b"x"}, "invalid_value"),
        ("key whitespace", {"key": " tool.echo", "op": "echo", "input": b"x"},
         "invalid_value"),
        ("key too long", {"key": "k" * 257, "op": "echo", "input": b"x"},
         "invalid_value"),
        ("op empty", {"key": "tool.echo", "op": "", "input": b"x"}, "invalid_value"),
        ("input str", {"key": "tool.echo", "op": "echo", "input": "text"},
         "invalid_type"),
        ("input none", {"key": "tool.echo", "op": "echo", "input": None},
         "invalid_type"),
    ]
    for label, bad_input, expected_code in bad_inputs:
        result = gateway.send(owner, dispatch(context_value=ctx, input_value=bad_input))
        check(result.disposition == "responded_error", f"bad input {label} disposition")
        check(result.error == {"code": expected_code}, f"bad input {label} code")
    check(len(table.lookup_calls) == 0, "invalid requests never consult slot")
    check(len(invoker.calls) == 0, "invalid requests never invoke")
    check(len(table.store_calls) == 0, "invalid requests never store")

    table_small = SlotTable()
    gateway_small, invoker_small, _, _ = make_gateway(
        budget_value=budget(input_bytes=32),
        slot_lookup=table_small.lookup,
        slot_store=table_small.store,
    )
    owner_small = start_owner(gateway_small)
    oversized = gateway_small.send(owner_small, dispatch(
        context_value=ctx,
        input_value={"key": "tool.echo", "op": "echo", "input": b"x" * 64},
    ))
    check(oversized.error == {"code": "input_too_large"}, "oversized input rejected")
    check(len(table_small.lookup_calls) == 0, "oversized input never consults slot")
    check(len(invoker_small.calls) == 0 and len(table_small.store_calls) == 0,
          "oversized input never invokes or stores")


# ---------------------------------------------------------------------------
# slot_lookup failure: fail closed
# ---------------------------------------------------------------------------


def test_slot_lookup_failure_fail_closed() -> None:
    ctx = idem_context()
    for label, exc in (
        ("runtime", RuntimeError("lookup boom")),
        ("value", ValueError("bad lookup")),
        ("key", KeyError("missing slot")),
    ):
        table = SlotTable()
        table.lookup_error = exc
        invoker = FakeInvoker(response=encode_ok())
        decoder = RecordingDecoder()
        recorder = RecordingRecorder()
        gateway, _, _, _ = make_gateway(
            invoker=invoker,
            decoder=decoder,
            recorder=recorder,
            slot_lookup=table.lookup,
            slot_store=table.store,
        )
        owner = start_owner(gateway)
        result = gateway.send(owner, dispatch(context_value=ctx))
        check(result.disposition == "send_uncertain", f"lookup {label} fails closed")
        check(result.cleanup == "unknown", f"lookup {label} cleanup")
        check(result.value is None and result.error is None, f"lookup {label} shape")
        check(result.residual_debt == {"reason": hg.SLOT_LOOKUP_FAILED},
              f"lookup {label} debt")
        check(len(invoker.calls) == 0, f"lookup {label} no invoker")
        check(len(decoder.calls) == 0 and len(recorder.calls) == 0,
              f"lookup {label} no decoder/recorder")
        check(len(table.store_calls) == 0, f"lookup {label} no store")
        check(len(table.lookup_calls) == 1, f"lookup {label} called once")
        check(gateway.status(owner, EFFECT_ID) == "unknown",
              f"lookup {label} status unknown")

    malformed = [
        ("list", []),
        ("string", "record"),
        ("int", 7),
        ("object", object()),
        ("empty dict", {}),
        ("missing digest", {"event_kind": "harness.settled", "value": {"x": 1}}),
        ("none digest", {"request_digest": None}),
        ("int digest", {"request_digest": 7}),
        ("empty digest", {"request_digest": ""}),
    ]
    for label, value in malformed:
        table = SlotTable()
        table.lookup_value = value
        invoker = FakeInvoker(response=encode_ok())
        recorder = RecordingRecorder()
        gateway, _, _, _ = make_gateway(
            invoker=invoker,
            recorder=recorder,
            slot_lookup=table.lookup,
            slot_store=table.store,
        )
        owner = start_owner(gateway)
        result = gateway.send(owner, dispatch(context_value=ctx))
        check(result.disposition == "send_uncertain",
              f"malformed lookup {label} disposition")
        check(result.residual_debt == {"reason": hg.SLOT_LOOKUP_FAILED},
              f"malformed lookup {label} debt")
        check(len(invoker.calls) == 0 and len(table.store_calls) == 0
              and len(recorder.calls) == 0,
              f"malformed lookup {label} zero side effects")
        check(gateway.status(owner, EFFECT_ID) == "unknown",
              f"malformed lookup {label} status")


# ---------------------------------------------------------------------------
# slot_store failure preserves the result and adds debt
# ---------------------------------------------------------------------------


def test_slot_store_failure_preserves_result() -> None:
    ctx = idem_context()
    table = SlotTable()
    table.store_error = RuntimeError("store boom")
    invoker = FakeInvoker(response=encode_ok(usage={"fuel_consumed": 2, "wall_ms": 9}))
    decoder = RecordingDecoder()
    recorder = RecordingRecorder(result={"disposition": "committed"})
    gateway, _, _, _ = make_gateway(
        invoker=invoker,
        decoder=decoder,
        recorder=recorder,
        slot_lookup=table.lookup,
        slot_store=table.store,
    )
    owner = start_owner(gateway)
    result = gateway.send(owner, dispatch(context_value=ctx))
    check(result.disposition == "responded_ok", "store failure keeps disposition")
    check(result.value == {"status": "ok", "output": {"value": 1}},
          "store failure keeps value")
    check(result.error is None and result.cleanup == "complete",
          "store failure keeps error/cleanup")
    check(result.wall_ms == 9, "store failure keeps wall_ms")
    check(result.residual_debt == {"reason": hg.SLOT_STORE_FAILED},
          "store failure adds debt")
    check(len(invoker.calls) == 1 and len(decoder.calls) == 1
          and len(recorder.calls) == 1, "store failure does not retry")
    check(len(table.store_calls) == 1, "store failure called store once")
    check(gateway.status(owner, EFFECT_ID) == "found", "store failure status found")

    table_e = SlotTable()
    table_e.store_error = ValueError("store fail")
    invoker_e = FakeInvoker(response=encode_error("error", "handler_failed",
                                                  usage={"fuel_consumed": 1, "wall_ms": 4}))
    gateway_e, _, _, _ = make_gateway(
        invoker=invoker_e,
        slot_lookup=table_e.lookup,
        slot_store=table_e.store,
    )
    owner_e = start_owner(gateway_e)
    result_e = gateway_e.send(owner_e, dispatch(context_value=ctx))
    check(result_e.disposition == "responded_error", "error store failure disposition")
    check(result_e.error == {"code": "handler_failed"}, "error store failure keeps error")
    check(result_e.value is None and result_e.cleanup == "complete"
          and result_e.wall_ms == 4, "error store failure keeps shape")
    check(result_e.residual_debt == {"reason": hg.SLOT_STORE_FAILED},
          "error store failure adds debt")
    check(len(invoker_e.calls) == 1 and len(table_e.store_calls) == 1,
          "error store failure invokes and stores once")
    check(gateway_e.status(owner_e, EFFECT_ID) == "found",
          "error store failure status found")

    table_u = SlotTable()
    table_u.store_error = RuntimeError("store fail")
    invoker_u = FakeInvoker(response=encode_error("unknown", "outcome_unknown"))
    gateway_u, _, _, _ = make_gateway(
        invoker=invoker_u,
        slot_lookup=table_u.lookup,
        slot_store=table_u.store,
    )
    owner_u = start_owner(gateway_u)
    result_u = gateway_u.send(owner_u, dispatch(context_value=ctx))
    check(result_u.disposition == "send_uncertain", "unknown store failure disposition")
    check(result_u.cleanup == "unknown", "unknown store failure cleanup")
    check(result_u.residual_debt == {"reason": hg.SLOT_STORE_FAILED},
          "unknown store failure adds slot debt")
    check(len(invoker_u.calls) == 1, "unknown store failure does not retry")
    check(gateway_u.status(owner_u, EFFECT_ID) == "unknown",
          "unknown store failure status unknown")

    table_r = SlotTable()
    table_r.store_error = RuntimeError("store fail")
    invoker_r = FakeInvoker(response=encode_ok())
    recorder_r = RecordingRecorder(error=RuntimeError("append fail"))
    gateway_r, _, _, _ = make_gateway(
        invoker=invoker_r,
        recorder=recorder_r,
        slot_lookup=table_r.lookup,
        slot_store=table_r.store,
    )
    owner_r = start_owner(gateway_r)
    result_r = gateway_r.send(owner_r, dispatch(context_value=ctx))
    check(result_r.disposition == "responded_ok", "recorder+store failure disposition")
    check(result_r.value is not None, "recorder+store failure keeps value")
    check(result_r.residual_debt == {"reason": hg.SLOT_STORE_FAILED},
          "store failure debt follows recorder failure")
    check(len(recorder_r.calls) == 1 and len(table_r.store_calls) == 1,
          "recorder and store called once")

    table_n = SlotTable()
    invoker_n = FakeInvoker(response=encode_ok())
    gateway_n, _, _, _ = make_gateway(
        invoker=invoker_n, slot_lookup=table_n.lookup, slot_store=table_n.store,
    )
    owner_n = start_owner(gateway_n)
    first_n = gateway_n.send(owner_n, dispatch(context_value=ctx))
    check(first_n.disposition == "responded_ok", "store no-call baseline")
    check(len(table_n.store_calls) == 1, "store no-call baseline stored once")
    second_n = gateway_n.send(owner_n, dispatch(context_value=ctx))
    check(second_n.disposition == "responded_ok", "store no-call replay")
    check(len(table_n.store_calls) == 1, "replay does not store")
    conflict_n = gateway_n.send(owner_n, dispatch(
        context_value=ctx,
        input_value={"key": "tool.echo", "op": "echo", "input": b"different"},
    ))
    check(conflict_n.error == {"code": "event_conflict"}, "store no-call conflict")
    check(len(table_n.store_calls) == 1, "conflict does not store")

    table_fail = SlotTable()
    table_fail.lookup_error = RuntimeError("lookup fail")
    invoker_fail = FakeInvoker(response=encode_ok())
    gateway_fail, _, _, _ = make_gateway(
        invoker=invoker_fail,
        slot_lookup=table_fail.lookup,
        slot_store=table_fail.store,
    )
    gateway_fail.send(start_owner(gateway_fail), dispatch(context_value=ctx))
    check(len(table_fail.store_calls) == 0, "lookup failure does not store")


# ---------------------------------------------------------------------------
# Stored records for every outcome class
# ---------------------------------------------------------------------------


def test_store_records_for_outcomes() -> None:
    ctx = idem_context()

    table = SlotTable()
    invoker = FakeInvoker(response=encode_error(
        "error", "handler_failed", usage={"fuel_consumed": 1, "wall_ms": 3},
    ))
    gateway, _, _, _ = make_gateway(
        invoker=invoker, slot_lookup=table.lookup, slot_store=table.store,
    )
    owner = start_owner(gateway)
    first = gateway.send(owner, dispatch(context_value=ctx))
    check(first.disposition == "responded_error", "error outcome")
    record = table.store_calls[0][2]
    check(record["event_kind"] == "harness.settled", "error stored event kind")
    check(record["disposition"] == "responded_error", "error stored disposition")
    check(record["result"] == {"code": "handler_failed"}, "error stored result")
    check(record["value"] is None and record["error"] == {"code": "handler_failed"},
          "error stored value/error")
    check(record["cleanup"] == "complete" and record["wall_ms"] == 3,
          "error stored cleanup/wall_ms")
    check(record["request_digest"] == hp.request_digest(invoker.calls[0]),
          "error stored request digest")

    table2 = SlotTable()
    invoker2 = FakeInvoker(response=encode_error("error", "handler_failed"))

    def replay_error(record: Mapping[str, Any]) -> ExecutionResult:
        return ExecutionResult(
            "responded_error", error={"code": "handler_failed"}, cleanup="complete",
        )

    gateway2, _, _, _ = make_gateway(
        invoker=invoker2,
        slot_lookup=table2.lookup,
        slot_store=table2.store,
        replay_result=replay_error,
    )
    owner2 = start_owner(gateway2)
    first2 = gateway2.send(owner2, dispatch(context_value=ctx))
    second2 = gateway2.send(owner2, dispatch(context_value=ctx))
    check(first2.disposition == "responded_error", "error custom replay baseline")
    check(second2.disposition == "responded_error", "error custom replay disposition")
    check(second2.error == {"code": "handler_failed"}, "error custom replay error")
    check(len(invoker2.calls) == 1, "error custom replay does not invoke")
    check(len(table2.store_calls) == 1, "error custom replay does not store")

    table3 = SlotTable()
    invoker3 = FakeInvoker(response=encode_error("refused", "unsupported_operation"))
    gateway3, _, _, _ = make_gateway(
        invoker=invoker3, slot_lookup=table3.lookup, slot_store=table3.store,
    )
    gateway3.send(start_owner(gateway3), dispatch(context_value=ctx))
    record3 = table3.store_calls[0][2]
    check(record3["event_kind"] == "harness.settled", "refused stored event kind")
    check(record3["disposition"] == "responded_error", "refused stored disposition")
    check(record3["result"] == {"code": "unsupported_operation"},
          "refused stored result")

    table4 = SlotTable()
    invoker4 = FakeInvoker(response=encode_error(
        "unknown", "outcome_unknown", usage={"fuel_consumed": 2, "wall_ms": 11},
    ))
    gateway4, _, _, _ = make_gateway(
        invoker=invoker4, slot_lookup=table4.lookup, slot_store=table4.store,
    )
    owner4 = start_owner(gateway4)
    first4 = gateway4.send(owner4, dispatch(context_value=ctx))
    check(first4.disposition == "send_uncertain", "unknown outcome")
    record4 = table4.store_calls[0][2]
    check(record4["event_kind"] == "harness.unknown", "unknown stored event kind")
    check(record4["disposition"] == "send_uncertain", "unknown stored disposition")
    check(record4["result"] is None and record4["value"] is None
          and record4["error"] is None, "unknown stored empty result")
    check(record4["cleanup"] == "unknown" and record4["wall_ms"] == 11,
          "unknown stored cleanup/wall_ms")
    replay_default = gateway4.send(owner4, dispatch(context_value=ctx))
    check(replay_default.disposition == "responded_ok",
          "default replay of unknown slot is responded_ok")
    check(replay_default.value is None, "default replay of unknown slot has no value")
    check(len(invoker4.calls) == 1, "unknown default replay does not invoke")

    table5 = SlotTable()
    invoker5 = FakeInvoker(response=encode_error("unknown", "outcome_unknown"))

    def replay_unknown(record: Mapping[str, Any]) -> ExecutionResult:
        return ExecutionResult(
            "send_uncertain",
            cleanup="unknown",
            residual_debt={"reason": "harness_unknown"},
        )

    gateway5, _, _, _ = make_gateway(
        invoker=invoker5,
        slot_lookup=table5.lookup,
        slot_store=table5.store,
        replay_result=replay_unknown,
    )
    owner5 = start_owner(gateway5)
    gateway5.send(owner5, dispatch(context_value=ctx))
    replay5 = gateway5.send(owner5, dispatch(context_value=ctx))
    check(replay5.disposition == "send_uncertain", "unknown custom replay disposition")
    check(replay5.cleanup == "unknown", "unknown custom replay cleanup")
    check(len(invoker5.calls) == 1, "unknown custom replay does not invoke")

    table6 = SlotTable()
    invoker6 = FakeInvoker(handler=lambda raw: raise_error(
        hg.G5NativeRefusal(reason_code="catalog_conflict"),
    ))
    gateway6, _, _, _ = make_gateway(
        invoker=invoker6, slot_lookup=table6.lookup, slot_store=table6.store,
    )
    gateway6.send(start_owner(gateway6), dispatch(context_value=ctx))
    record6 = table6.store_calls[0][2]
    check(record6["event_kind"] == "harness.settled", "native refusal stored event kind")
    check(record6["disposition"] == "responded_error",
          "native refusal stored disposition")
    check(record6["result"] == {"code": "executor_unwired"},
          "native refusal stored result")
    check(record6["error"] == {"code": "executor_unwired"},
          "native refusal stored error")

    table7 = SlotTable()
    invoker7 = FakeInvoker(handler=lambda raw: raise_error(
        hg.G5ExecutionFailure(
            "guest_trap", reason_code="trap", outcome="trap", entered=1,
        ),
    ))
    gateway7, _, _, _ = make_gateway(
        invoker=invoker7, slot_lookup=table7.lookup, slot_store=table7.store,
    )
    gateway7.send(start_owner(gateway7), dispatch(context_value=ctx))
    record7 = table7.store_calls[0][2]
    check(record7["event_kind"] == "harness.settled", "execution failure event kind")
    check(record7["disposition"] == "responded_error", "execution failure disposition")
    check(record7["result"] == {"code": "guest_trap"}, "execution failure result")

    table8 = SlotTable()
    invoker8 = FakeInvoker(handler=lambda raw: raise_error(
        hg.G5InvocationError("invalid_response", deterministic=True),
    ))
    gateway8, _, _, _ = make_gateway(
        invoker=invoker8, slot_lookup=table8.lookup, slot_store=table8.store,
    )
    gateway8.send(start_owner(gateway8), dispatch(context_value=ctx))
    record8 = table8.store_calls[0][2]
    check(record8["event_kind"] == "harness.settled", "deterministic error event kind")
    check(record8["disposition"] == "responded_error", "deterministic error disposition")
    check(record8["result"] == {"code": "invalid_response"},
          "deterministic error result")

    table9 = SlotTable()
    invoker9 = FakeInvoker(handler=lambda raw: raise_error(
        hg.G5InvocationError("internal_error", reason_code="invalid_public_json"),
    ))
    gateway9, _, _, _ = make_gateway(
        invoker=invoker9, slot_lookup=table9.lookup, slot_store=table9.store,
    )
    gateway9.send(start_owner(gateway9), dispatch(context_value=ctx))
    record9 = table9.store_calls[0][2]
    check(record9["event_kind"] == "harness.unknown", "non-deterministic error event kind")
    check(record9["disposition"] == "send_uncertain",
          "non-deterministic error disposition")
    check(record9["result"] is None and record9["error"] is None,
          "non-deterministic error empty result")

    table10 = SlotTable()
    invoker10 = FakeInvoker(handler=lambda raw: raise_error(RuntimeError("boom")))
    gateway10, _, _, _ = make_gateway(
        invoker=invoker10, slot_lookup=table10.lookup, slot_store=table10.store,
    )
    gateway10.send(start_owner(gateway10), dispatch(context_value=ctx))
    record10 = table10.store_calls[0][2]
    check(record10["event_kind"] == "harness.unknown", "exception event kind")
    check(record10["disposition"] == "send_uncertain", "exception disposition")
    check(record10["result"] is None and record10["error"] is None,
          "exception empty result")

    table11 = SlotTable()
    invoker11 = FakeInvoker(response=b"\x00")
    gateway11, _, _, _ = make_gateway(
        invoker=invoker11, slot_lookup=table11.lookup, slot_store=table11.store,
    )
    gateway11.send(start_owner(gateway11), dispatch(context_value=ctx))
    record11 = table11.store_calls[0][2]
    check(record11["event_kind"] == "harness.settled", "invalid response event kind")
    check(record11["disposition"] == "responded_error",
          "invalid response disposition")
    check(record11["result"] == {"code": "invalid_response"},
          "invalid response result")

    table12 = SlotTable()
    invoker12 = FakeInvoker(response=encode_ok())
    decoder12 = RecordingDecoder(raise_decoder)
    gateway12, _, _, _ = make_gateway(
        invoker=invoker12,
        decoder=decoder12,
        slot_lookup=table12.lookup,
        slot_store=table12.store,
    )
    gateway12.send(start_owner(gateway12), dispatch(context_value=ctx))
    record12 = table12.store_calls[0][2]
    check(record12["event_kind"] == "harness.settled", "decoder failure event kind")
    check(record12["disposition"] == "responded_error", "decoder failure disposition")
    check(record12["result"] == {"code": "output_schema_mismatch"},
          "decoder failure result")

    table13 = SlotTable()
    invoker13 = FakeInvoker(handler=lambda raw: raise_error(
        hg.G5KnownNotSent(reason_code="pre_boundary"),
    ))
    recorder13 = RecordingRecorder()
    gateway13, _, _, _ = make_gateway(
        invoker=invoker13,
        recorder=recorder13,
        slot_lookup=table13.lookup,
        slot_store=table13.store,
    )
    owner13 = start_owner(gateway13)
    first13 = gateway13.send(owner13, dispatch(context_value=ctx))
    check(first13.disposition == "known_not_sent", "known_not_sent outcome")
    check(len(table13.store_calls) == 0, "known_not_sent does not store")
    check(len(recorder13.calls) == 0, "known_not_sent records no event")
    second13 = gateway13.send(owner13, dispatch(context_value=ctx))
    check(second13.disposition == "known_not_sent", "known_not_sent repeat outcome")
    check(len(invoker13.calls) == 2, "known_not_sent is not slot-stored")

    table14 = SlotTable()
    invoker14 = FakeInvoker(handler=lambda raw: raise_error(
        hg.G5InvocationError("known_not_sent", deterministic=True),
    ))
    recorder14 = RecordingRecorder()
    gateway14, _, _, _ = make_gateway(
        invoker=invoker14,
        recorder=recorder14,
        slot_lookup=table14.lookup,
        slot_store=table14.store,
    )
    owner14 = start_owner(gateway14)
    first14 = gateway14.send(owner14, dispatch(context_value=ctx))
    check(first14.disposition == "known_not_sent", "typed known_not_sent outcome")
    check(len(table14.store_calls) == 0, "typed known_not_sent does not store")
    check(len(recorder14.calls) == 0, "typed known_not_sent records no event")
    gateway14.send(owner14, dispatch(context_value=ctx))
    check(len(invoker14.calls) == 2, "typed known_not_sent is not slot-stored")


# ---------------------------------------------------------------------------
# Partial hooks and call ordering
# ---------------------------------------------------------------------------


def test_partial_hooks_and_call_order() -> None:
    table = SlotTable()
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker, slot_lookup=table.lookup)
    owner = start_owner(gateway)
    first = gateway.send(owner, dispatch(context_value=idem_context()))
    second = gateway.send(owner, dispatch(context_value=idem_context()))
    check(first.disposition == "responded_ok" and second.disposition == "responded_ok",
          "lookup-only sends succeed")
    check(len(invoker.calls) == 2, "lookup without store re-invokes")
    check(len(table.lookup_calls) == 2 and len(table.store_calls) == 0,
          "lookup-only calls lookup twice and never stores")

    table2 = SlotTable()
    invoker2 = FakeInvoker(response=encode_ok())
    gateway2, _, _, _ = make_gateway(invoker=invoker2, slot_store=table2.store)
    owner2 = start_owner(gateway2)
    gateway2.send(owner2, dispatch(context_value=idem_context()))
    gateway2.send(owner2, dispatch(context_value=idem_context()))
    check(len(invoker2.calls) == 2, "store without lookup still invokes")
    check(len(table2.lookup_calls) == 0 and len(table2.store_calls) == 2,
          "store-only calls store twice and never looks up")

    table3 = SlotTable()
    invoker3 = FakeInvoker(response=encode_ok())
    gateway3, _, _, _ = make_gateway(invoker=invoker3, slot_store=table3.store)
    owner3 = start_owner(gateway3)
    first3 = gateway3.send(owner3, dispatch(context_value=idem_context()))
    gateway3b, _, _, _ = make_gateway(
        invoker=FakeInvoker(response=encode_ok()), slot_lookup=table3.lookup,
    )
    owner3b = start_owner(gateway3b)
    replay3 = gateway3b.send(owner3b, dispatch(context_value=idem_context()))
    check(same_replay(replay3, first3), "lookup-only gateway replays stored record")
    check(len(table3.lookup_calls) == 1 and len(table3.store_calls) == 1,
          "lookup-only replay does not store again")

    replay_calls: list[Mapping[str, Any]] = []
    gateway4, _, _, _ = make_gateway(
        invoker=FakeInvoker(response=encode_ok()),
        replay_result=lambda record: replay_calls.append(record) or ExecutionResult(
            "responded_ok",
        ),
    )
    gateway4.send(start_owner(gateway4), dispatch(context_value=idem_context()))
    check(len(replay_calls) == 0, "replay_result unused without lookup")

    events: list[str] = []

    class OrderInvoker:
        def __call__(self, request_bytes: bytes) -> bytes:
            events.append("invoker")
            return encode_ok()

    def order_lookup(attempt_id: str, expected_entity_seq: int) -> Any:
        events.append("lookup")
        return table_events.lookup(attempt_id, expected_entity_seq)

    def order_store(attempt_id: str, expected_entity_seq: int,
                    record: Mapping[str, Any]) -> None:
        events.append("store")
        table_events.store(attempt_id, expected_entity_seq, record)

    def order_decoder(key: str, data: bytes) -> Mapping[str, Any]:
        events.append("decoder")
        return {"status": "ok", "output": {"value": 1}}

    def order_recorder(*args: Any) -> Mapping[str, Any]:
        events.append("recorder")
        return {"disposition": "committed"}

    table_events = SlotTable()
    gateway5, _, _, _ = make_gateway(
        invoker=OrderInvoker(),
        decoder=order_decoder,
        recorder=order_recorder,
        slot_lookup=order_lookup,
        slot_store=order_store,
    )
    owner5 = start_owner(gateway5)
    gateway5.send(owner5, dispatch(context_value=idem_context()))
    check(events == ["lookup", "invoker", "decoder", "recorder", "store"],
          "first call order")
    events.clear()
    gateway5.send(owner5, dispatch(context_value=idem_context()))
    check(events == ["lookup"], "replay call order")
    events.clear()
    gateway5.send(owner5, dispatch(
        context_value=idem_context(),
        input_value={"key": "tool.echo", "op": "echo", "input": b"other"},
    ))
    check(events == ["lookup"], "conflict call order")


def main() -> int:
    test_config_and_surface()
    test_admission_gated_default_behavior()
    test_first_call_store_and_replay()
    test_slot_key_dimensions()
    test_conflict_same_slot_different_request()
    test_replay_result_default_and_custom()
    test_authorization_precedes_idempotency()
    test_slot_lookup_failure_fail_closed()
    test_slot_store_failure_preserves_result()
    test_store_records_for_outcomes()
    test_partial_hooks_and_call_order()
    if CASES < 80:
        raise AssertionError(f"expected at least 80 cases, got {CASES}")
    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
