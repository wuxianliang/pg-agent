#!/usr/bin/env python3
"""V29 G5H H2a-03 gate: Harness composition adapter (unit tests only).

This gate covers the pure-Python composition layer that closes D-G5H-16:

* ``HarnessDispatchAdapter`` token/claim-row -> ``GatewayDispatch.context`` and
  business ``input`` mapping, including fail-closed errors;
* end-to-end ``HarnessGateway.send`` with a fake invoker (no PostgreSQL, no
  provider, no network);
* ``HarnessAttemptRecorder`` record -> ``harness_event_append`` request bytes
  for prepared/dispatched/settled/unknown with required-field validation;
* import/modification discipline: worker.py, gateway.py, harness_gateway.py,
  harness_protocol.py, and cordis_sql_driver.py are not modified.

Run with:

    uv run --frozen python v29/tests/test_harness_composition.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from dataclasses import replace
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_attempts as ha  # noqa: E402
from v29.runtime import harness_composition as hc  # noqa: E402
from v29.runtime import harness_gateway as hg  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.gateway import GatewayDispatch  # noqa: E402
from v29.runtime.worker import DriverStep, RunObservation, RuntimeWorker  # noqa: E402

CASES = 0
_ABSENT = object()

ATTEMPT_ID = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
EFFECT_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
EPISODE_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc"
FIBER_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
RUN_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
ARTIFACT_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff"
ADMISSION_ID = "11111111-1111-4111-8111-111111111111"
BUILD_ID = "12345678-1234-4234-8234-123456789abc"
STEP_ID = "22222222-2222-4222-8222-222222222222"
DEBT_ID = "33333333-3333-4333-8333-333333333333"
PIN_ID = "44444444-4444-4444-8444-444444444444"
DIGEST = "0123456789abcdef" * 4
OTHER_DIGEST = "fedcba9876543210" * 4
THIRD_DIGEST = "a" * 64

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


def expect_error(
    reason: str,
    fn: Any,
    label: str,
    *,
    detail_contains: str | None = None,
) -> hc.HarnessCompositionError:
    global CASES
    CASES += 1
    try:
        fn()
    except hc.HarnessCompositionError as exc:
        if exc.reason != reason:
            raise AssertionError(
                f"{label}: expected reason {reason!r}, got {exc.reason!r} ({exc})"
            ) from exc
        if detail_contains is not None and detail_contains not in exc.detail:
            raise AssertionError(
                f"{label}: expected detail containing {detail_contains!r}, got {exc.detail!r}"
            ) from exc
        return exc
    except Exception as exc:  # noqa: BLE001 - wrong exception type is a failure
        raise AssertionError(
            f"{label}: expected HarnessCompositionError, got {type(exc).__name__}: {exc}"
        ) from exc
    raise AssertionError(f"{label}: expected HarnessCompositionError, no error was raised")


def expect_raises(exc_type: type[BaseException], fn: Any, label: str) -> None:
    global CASES
    CASES += 1
    try:
        fn()
    except exc_type:
        return
    except Exception as exc:  # noqa: BLE001
        raise AssertionError(
            f"{label}: expected {exc_type.__name__}, got {type(exc).__name__}: {exc}"
        ) from exc
    raise AssertionError(f"{label}: expected {exc_type.__name__}, no error was raised")


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def claim(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "episode_id": EPISODE_ID,
        "fiber_id": FIBER_ID,
        "binding_digest": DIGEST,
        "episode_epoch": 3,
        "run_id": RUN_ID,
        "generation": 7,
    }
    for key, item in overrides.items():
        if item is _ABSENT:
            value.pop(key, None)
        else:
            value[key] = item
    return value


def token(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {"attempt": 2, "fence": 1, "owner": "worker-1"}
    for key, item in overrides.items():
        if item is _ABSENT:
            value.pop(key, None)
        else:
            value[key] = item
    return value


def driver_input(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "v": 1,
        "run_id": RUN_ID,
        "pin_id": PIN_ID,
        "key": "tool.echo",
        "descriptor_digest": OTHER_DIGEST,
        "call_id": "call-1",
        "args": {"text": "hello", "n": 1},
        "contract": {"version": 1},
    }
    for key, item in overrides.items():
        if item is _ABSENT:
            value.pop(key, None)
        else:
            value[key] = item
    return value


def make_step(**overrides: Any) -> DriverStep:
    values: dict[str, Any] = {
        "effect_id": EFFECT_ID,
        "token": token(),
        "kind": "tool_call",
        "input": driver_input(),
        "context": {
            "run_input": {"seed": 1},
            "pending_steer": None,
            "history": [{"effect_id": EFFECT_ID, "kind": "tool_call", "status": "ok"}],
        },
    }
    values.update(overrides)
    return DriverStep(**values)


def attempt_record(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "v": 1,
        "request_kind": "dispatch",
        "profile": "s1_wasm",
        "harness_attempt_id": ATTEMPT_ID,
        "effect_id": EFFECT_ID,
        "fiber_id": FIBER_ID,
        "episode_id": EPISODE_ID,
        "episode_epoch": 3,
        "attempt": 2,
        "fence": 1,
        "owner": "worker-1",
        "binding_digest": DIGEST,
        "logical_artifact_id": ARTIFACT_ID,
        "build_id": BUILD_ID,
        "abi_version": hp.S1_ABI_VERSION,
        "call_key": "tool.echo",
        "call_op": "dispatch",
        "request_digest": OTHER_DIGEST,
        "input_digest": THIRD_DIGEST,
        "execution_lane": "g5",
        "executed": True,
        "event_kinds": ("harness.dispatched", "harness.settled"),
        "outcome": "succeeded",
        "audit_only": False,
        "output_digest": THIRD_DIGEST,
        "response_digest": OTHER_DIGEST,
        "reason_code": None,
        "debt_kind": None,
        "step_execution_id": STEP_ID,
        "run_id": RUN_ID,
        "driving_generation": 7,
        "g5_reason_code": None,
        "g5_outcome": None,
    }
    for key, item in overrides.items():
        if item is _ABSENT:
            value.pop(key, None)
        else:
            value[key] = item
    return value


def unknown_record(**overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "event_kinds": ("harness.dispatched", "harness.unknown"),
        "outcome": "unknown",
        "reason_code": "outcome_unknown",
        "debt_kind": "execution",
        "output_digest": None,
        "response_digest": None,
    }
    values.update(overrides)
    return attempt_record(**values)


def make_recorder(**overrides: Any) -> hc.HarnessAttemptRecorder:
    values: dict[str, Any] = {
        "contract_digest": OTHER_DIGEST,
        "descriptor_digest": THIRD_DIGEST,
        "budget_digest": DIGEST,
        "state_revision": 0,
    }
    values.update(overrides)
    return hc.HarnessAttemptRecorder(**values)


def budget(**overrides: Any) -> dict[str, Any]:
    value = dict(DEFAULT_BUDGET)
    value.update(overrides)
    return value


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


class CaptureRecorder:
    def __init__(self, inner: hc.HarnessAttemptRecorder) -> None:
        self.inner = inner
        self.records: list[dict[str, Any]] = []
        self.results: list[tuple[bytes, ...]] = []

    def __call__(self, record: Mapping[str, Any]) -> tuple[bytes, ...]:
        self.records.append(dict(record))
        result = self.inner(record)
        self.results.append(result)
        return result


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


MATERIAL_PREPARED = {
    "contract_digest": OTHER_DIGEST,
    "descriptor_digest": THIRD_DIGEST,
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

    def __init__(self, inner: Any = None, *, prepared: Mapping[str, Any] | None = None,
                 defaults: Mapping[str, Any] | None = None) -> None:
        self.inner = inner
        self._prepared = dict(prepared or MATERIAL_PREPARED)
        self._defaults = dict(defaults or MATERIAL_DEFAULTS)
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


def material_recorder(inner: Any) -> MaterialRecorder:
    source = inner
    if source is not None and not hasattr(source, "_prepared"):
        source = getattr(source, "inner", source)
    prepared = dict(getattr(source, "_prepared", MATERIAL_PREPARED))
    defaults = dict(getattr(source, "_defaults", MATERIAL_DEFAULTS))
    return MaterialRecorder(inner, prepared=prepared, defaults=defaults)


class FakeAdmission:
    """Fresh admission double for the composition/unit gates."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def admit(self, record: Mapping[str, Any], prepared_request: Any, *,
              claim_owner: str | None = None) -> Any:
        self.calls.append({
            "record": record,
            "prepared_request": prepared_request,
            "claim_owner": claim_owner,
        })
        return ha.AdmissionResult(
            decision=ha.AttemptDecision.fresh,
            reason=None,
            attempt_id=record.get("harness_attempt_id"),
            disposition="committed",
        )


def make_config(
    *,
    invoker: Any = None,
    decoder: Any = None,
    recorder: Any = None,
    budget_value: Mapping[str, Any] | None = None,
    admission: Any = None,
    execution: Any = None,
) -> hg.HarnessGatewayConfig:
    if invoker is None:
        invoker = FakeInvoker(response=encode_ok())
    if decoder is None:
        decoder = RecordingDecoder()
    return hg.HarnessGatewayConfig(
        budget=budget_value if budget_value is not None else budget(),
        profile=hg.S1_PROFILE,
        admission_id=ADMISSION_ID,
        build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID,
        invoker=invoker,
        output_decoder=decoder,
        attempt_recorder=recorder,
        admission=admission,
        execution=execution,
    )


def make_gateway(**kwargs: Any) -> tuple[hg.HarnessGateway, FakeInvoker, RecordingDecoder]:
    kwargs["recorder"] = material_recorder(kwargs.get("recorder"))
    if kwargs.get("admission") is None:
        kwargs["admission"] = FakeAdmission()
    config = make_config(**kwargs)
    if config.execution is None:
        config = replace(config, execution=hg.SingleShotExecution(config.invoker))
    invoker = config.invoker
    decoder = config.output_decoder
    assert isinstance(invoker, FakeInvoker)
    assert isinstance(decoder, RecordingDecoder)
    return hg.HarnessGateway(config), invoker, decoder


def start_owner(gateway: hg.HarnessGateway) -> hg.ProviderOwner:
    return gateway.start(RUN_ID, {"run_id": RUN_ID}, {"run_id": RUN_ID})


def parse_request(raw: bytes) -> dict[str, Any]:
    value = json.loads(raw.decode("utf-8"))
    check(isinstance(value, dict), "request bytes decode to an object")
    return value


def parse_payload(request: Mapping[str, Any]) -> dict[str, Any]:
    payload = request.get("payload")
    check(isinstance(payload, dict), "request payload is an object")
    return payload


# ---------------------------------------------------------------------------
# Surface
# ---------------------------------------------------------------------------


def test_surface() -> None:
    check(issubclass(hc.HarnessCompositionError, ValueError), "error is a ValueError")
    error = hc.HarnessCompositionError("some_reason", "some detail")
    check(error.reason == "some_reason", "error reason attribute")
    check(error.detail == "some detail", "error detail attribute")
    check("some_reason" in str(error) and "some detail" in str(error), "error message")
    check(str(hc.HarnessCompositionError("only_reason")) == "only_reason", "bare reason message")
    check(hc.DISPATCH_OP == "dispatch", "dispatch op constant")
    check(hc.EVENT_APPEND_OPERATION == "append", "append operation constant")
    check(hc.SUPPORTED_EVENT_KINDS == frozenset({
        "harness.prepared", "harness.dispatched", "harness.settled", "harness.unknown",
    }), "supported event kinds")
    check(hc.TERMINAL_EVENT_KINDS == frozenset({
        "harness.settled", "harness.unknown",
    }), "terminal event kinds")
    check(hc.EXECUTION_LANES == frozenset({"g5", "v25"}), "execution lanes")
    check(hc.SETTLEMENT_OUTCOMES == frozenset({
        "succeeded", "failed", "not_sent", "cancelled",
    }), "settlement outcomes")
    check(hc.DEBT_KINDS == frozenset({
        "execution", "dispatch", "inverse", "cleanup", "settlement",
    }), "debt kinds")
    check(hc.EVENT_REASON_CODES >= hp.ALL_ERROR_CODES, "reason set includes protocol codes")
    for extra in (
        "prepared_interrupted", "dispatch_interrupted", "receipt_unavailable",
        "settlement_interrupted", "late_evidence", "restore_ambiguous",
    ):
        check(extra in hc.EVENT_REASON_CODES, f"reason set includes recovery code {extra}")
    check("provider_unavailable" not in hc.EVENT_REASON_CODES,
          "unmapped provider code is not in the event reason set")
    check(hc.MAX_EVENT_PAYLOAD_BYTES == 65_536, "event payload limit")
    check(hc.GatewayDispatch is GatewayDispatch, "reuses the existing GatewayDispatch type")
    check(hc.canonical_json_input_encoder("k", {"b": 1, "a": 2}, {}) ==
          canonical_json_bytes({"a": 2, "b": 1}), "default encoder is canonical JSON of args")
    adapter = hc.HarnessDispatchAdapter()
    check(callable(adapter.input_encoder), "adapter default encoder is callable")
    check(callable(adapter), "adapter is callable")
    recorder = make_recorder()
    check(callable(recorder), "recorder is callable")
    check(callable(recorder.requests), "recorder exposes requests")
    check(callable(recorder.payload_for), "recorder exposes payload_for")
    for name in (
        "HarnessCompositionError", "HarnessDispatchAdapter", "HarnessAttemptRecorder",
        "DriverStepLike", "canonical_json_input_encoder", "MANAGED_CONTEXT_FIELDS",
    ):
        check(name in hc.__all__, f"__all__ exports {name}")
    check(hc.MANAGED_CONTEXT_FIELDS == (
        "attempt", "fence", "owner", "effect_id", "episode_id", "fiber_id",
        "binding_digest", "episode_epoch", "run_id", "generation",
        "harness_attempt_id",
    ), "managed context fields")
    check(hc.INVALID_STEP == "invalid_step", "invalid step reason")
    check(hc.MISSING_TOKEN_FIELD == "missing_token_field", "missing token reason")
    check(hc.MISSING_CLAIM_FIELD == "missing_claim_field", "missing claim reason")
    check(hc.RUN_GENERATION_PAIR == "run_generation_pair", "run/generation pair reason")
    check(hc.INPUT_ENCODER_FAILED == "input_encoder_failed", "encoder failure reason")
    check(hc.MISSING_RECORD_FIELD == "missing_record_field", "missing record reason")
    check(hc.MISSING_PREPARED_FIELD == "missing_prepared_field", "missing prepared reason")


# ---------------------------------------------------------------------------
# Adapter: token / claim / context mapping
# ---------------------------------------------------------------------------


def test_adapter_context_mapping() -> None:
    adapter = hc.HarnessDispatchAdapter()
    step = make_step()
    dispatch = adapter.adapt(step, claim())
    check(isinstance(dispatch, GatewayDispatch), "adapt returns GatewayDispatch")
    check(dispatch.effect_id == EFFECT_ID, "effect_id preserved")
    check(dispatch.run_id == RUN_ID, "dispatch run_id comes from the claim row")
    check(dispatch.kind == "tool_call", "kind preserved")
    context = dispatch.context
    check(context["attempt"] == 2, "attempt from token")
    check(context["fence"] == 1, "fence from token")
    check(context["owner"] == "worker-1", "owner from token")
    check(context["effect_id"] == EFFECT_ID, "effect_id added to context")
    check(context["episode_id"] == EPISODE_ID, "episode_id from claim row")
    check(context["fiber_id"] == FIBER_ID, "fiber_id from claim row")
    check(context["binding_digest"] == DIGEST, "binding_digest from claim row")
    check(context["episode_epoch"] == 3, "episode_epoch from claim row")
    check(context["run_id"] == RUN_ID, "run_id from claim row")
    check(context["generation"] == 7, "generation from claim row")
    check(context["run_input"] == {"seed": 1}, "original run_input preserved")
    check(context["pending_steer"] is None, "original pending_steer preserved")
    check(len(context["history"]) == 1, "original history preserved")
    check("attempt" not in step.context, "original step context is not mutated")

    # Extra token / claim keys are not merged into the context.
    extra_step = make_step(
        token=token(extra="ignored", episode_id="ffffffff-ffff-4fff-8fff-ffffffffffff"),
        input=driver_input(extra="ignored"),
    )
    extra_claim = claim(
        extra="ignored",
        attempt=99,
        fence=99,
        owner="evil-owner",
        kind="tool_call",
    )
    extra_dispatch = adapter.adapt(extra_step, extra_claim)
    check(extra_dispatch.context["attempt"] == 2, "claim attempt cannot override token")
    check(extra_dispatch.context["fence"] == 1, "claim fence cannot override token")
    check(extra_dispatch.context["owner"] == "worker-1", "claim owner cannot override token")
    check(extra_dispatch.context["episode_id"] == EPISODE_ID,
          "token cannot override claim episode_id")
    check("extra" not in extra_dispatch.context, "unknown claim/token fields are not merged")

    # run_id/generation pair omitted together.
    no_run_claim = claim(run_id=None, generation=None)
    no_run_dispatch = adapter.adapt(make_step(), no_run_claim)
    check("run_id" not in no_run_dispatch.context, "no run_id in context without claim run")
    check("generation" not in no_run_dispatch.context,
          "no generation in context without claim run")
    check(no_run_dispatch.run_id == "", "dispatch run_id is empty without claim run")
    check(adapter.adapt(make_step(), no_run_claim, run_id=RUN_ID).run_id == RUN_ID,
          "explicit run_id supplies dispatch run_id")
    explicit = adapter.adapt(make_step(), no_run_claim, run_id=RUN_ID)
    check("run_id" not in explicit.context, "explicit run_id does not invent context run_id")
    check(adapter.adapt(make_step(), claim(), run_id=RUN_ID).run_id == RUN_ID,
          "explicit run_id matching the claim is accepted")
    expect_error(
        hc.RUN_ID_MISMATCH,
        lambda: adapter.adapt(make_step(), claim(), run_id="ffffffff-ffff-4fff-8fff-ffffffffffff"),
        "explicit run_id mismatch",
        detail_contains="claim",
    )
    expect_error(
        hc.INVALID_RUN_ID,
        lambda: adapter.adapt(make_step(), no_run_claim, run_id=""),
        "empty explicit run_id",
    )
    expect_error(
        hc.INVALID_RUN_ID,
        lambda: adapter.adapt(make_step(), no_run_claim, run_id=7),
        "non-string explicit run_id",
    )

    # Optional harness_attempt_id from the claim row is carried to the context.
    with_attempt_id = adapter.adapt(
        make_step(), claim(harness_attempt_id=ATTEMPT_ID))
    check(with_attempt_id.context["harness_attempt_id"] == ATTEMPT_ID,
          "claim harness_attempt_id mapped into context")
    expect_error(
        hc.INVALID_CLAIM_FIELD,
        lambda: adapter.adapt(make_step(), claim(harness_attempt_id="bad")),
        "invalid claim harness_attempt_id",
    )
    # Authoritative token/claim values replace pre-existing managed context
    # values (the token/claim row always wins over driver context).
    overridden = adapter.adapt(
        make_step(context={
            "run_input": {}, "pending_steer": None, "history": [],
            "harness_attempt_id": EFFECT_ID,
        }),
        claim(harness_attempt_id=ATTEMPT_ID),
    )
    check(overridden.context["harness_attempt_id"] == ATTEMPT_ID,
          "claim harness_attempt_id overrides context")

    # Claim fields set to None are treated as absent for optional fields.
    absent_optional = claim(episode_epoch=None, run_id=None, generation=None)
    absent_dispatch = adapter.adapt(make_step(), absent_optional)
    check("episode_epoch" not in absent_dispatch.context, "None episode_epoch is absent")
    check("run_id" not in absent_dispatch.context, "None run_id is absent")

    # Authoritative values replace conflicting pre-existing managed context.
    for field, value, expected in (
        ("attempt", 9, 2),
        ("fence", 0, 1),
        ("owner", "other-owner", "worker-1"),
        ("effect_id", "ffffffff-ffff-4fff-8fff-ffffffffffff", EFFECT_ID),
        ("episode_id", "ffffffff-ffff-4fff-8fff-ffffffffffff", EPISODE_ID),
        ("fiber_id", "ffffffff-ffff-4fff-8fff-ffffffffffff", FIBER_ID),
        ("binding_digest", OTHER_DIGEST, DIGEST),
        ("episode_epoch", 9, 3),
        ("run_id", "ffffffff-ffff-4fff-8fff-ffffffffffff", RUN_ID),
        ("generation", 9, 7),
    ):
        bad_context = {
            "run_input": {}, "pending_steer": None, "history": [], field: value,
        }
        overridden = adapter.adapt(make_step(context=bad_context), claim())
        check(overridden.context[field] == expected,
              f"authoritative {field} overrides conflicting context")
    # Equal pre-existing managed values are accepted.
    equal_context = {
        "run_input": {}, "pending_steer": None, "history": [],
        "attempt": 2, "fence": 1, "owner": "worker-1", "effect_id": EFFECT_ID,
        "episode_id": EPISODE_ID, "fiber_id": FIBER_ID, "binding_digest": DIGEST,
        "episode_epoch": 3, "run_id": RUN_ID, "generation": 7,
    }
    equal_dispatch = adapter.adapt(make_step(context=equal_context), claim())
    check(equal_dispatch.context["attempt"] == 2, "equal context claim value accepted")
    # Untrusted pre-existing claim fields are dropped when the claim lacks them.
    unverified_context = {
        "run_input": {}, "pending_steer": None, "history": [],
        "episode_epoch": 99, "run_id": RUN_ID, "generation": 99,
        "harness_attempt_id": ATTEMPT_ID,
    }
    stripped = adapter.adapt(make_step(context=unverified_context),
                             claim(episode_epoch=None, run_id=None, generation=None))
    check("episode_epoch" not in stripped.context, "unverified episode_epoch removed")
    check("run_id" not in stripped.context, "unverified run_id removed")
    check("generation" not in stripped.context, "unverified generation removed")
    check("harness_attempt_id" not in stripped.context,
          "unverified harness_attempt_id removed")

    # Callable alias.
    called = adapter(make_step(), claim())
    check(called.context == adapter.adapt(make_step(), claim()).context,
          "adapter __call__ matches adapt")
    check(adapter.to_dispatch(make_step(), claim()).context == called.context,
          "adapter to_dispatch alias")
    check(hc.HarnessDispatchAdapter(lambda k, a, d: b"positional").adapt(
        make_step(), claim()).input["input"] == b"positional",
        "adapter accepts a positional input_encoder")


# ---------------------------------------------------------------------------
# Adapter: fail-closed errors
# ---------------------------------------------------------------------------


def test_adapter_errors() -> None:
    adapter = hc.HarnessDispatchAdapter()
    encoder_calls: list[tuple[Any, Any, Any]] = []

    def counting_encoder(key: str, args: Mapping[str, Any],
                         descriptor: Mapping[str, Any]) -> bytes:
        encoder_calls.append((key, args, descriptor))
        return b"encoded"

    counting_adapter = hc.HarnessDispatchAdapter(input_encoder=counting_encoder)

    # Missing token fields.
    expect_error(hc.MISSING_TOKEN_FIELD,
                 lambda: counting_adapter.adapt(make_step(token=None), claim()),
                 "token None", detail_contains="token")
    expect_error(hc.MISSING_TOKEN_FIELD,
                 lambda: counting_adapter.adapt(make_step(token={}), claim()),
                 "empty token", detail_contains="attempt")
    for field in ("attempt", "fence", "owner"):
        expect_error(
            hc.MISSING_TOKEN_FIELD,
            lambda f=field: counting_adapter.adapt(make_step(token=token(**{f: _ABSENT})), claim()),
            f"missing token {field}",
            detail_contains=field,
        )
        expect_error(
            hc.MISSING_TOKEN_FIELD,
            lambda f=field: counting_adapter.adapt(make_step(token=token(**{f: None})), claim()),
            f"None token {field}",
            detail_contains=field,
        )
    check(encoder_calls == [], "no input encoding happens when token validation fails")

    # Invalid token fields.
    for label, bad_token in (
        ("attempt zero", token(attempt=0)),
        ("attempt bool", token(attempt=True)),
        ("attempt string", token(attempt="2")),
        ("attempt over uint53", token(attempt=hp.UINT53_MAX + 1)),
        ("fence negative", token(fence=-1)),
        ("fence bool", token(fence=True)),
        ("fence over attempt", token(fence=3)),
        ("owner empty", token(owner="")),
        ("owner too long", token(owner="x" * 64)),
        ("owner int", token(owner=1)),
        ("token not mapping", ["not", "mapping"]),
    ):
        expect_error(
            hc.INVALID_TOKEN_FIELD,
            lambda t=bad_token: counting_adapter.adapt(make_step(token=t), claim()),
            f"invalid token: {label}",
        )

    # Missing / invalid claim fields.
    expect_error(hc.MISSING_CLAIM_FIELD,
                 lambda: counting_adapter.adapt(make_step(), None),
                 "claim None", detail_contains="episode_id")
    expect_error(hc.INVALID_CLAIM_FIELD,
                 lambda: counting_adapter.adapt(make_step(), "not-a-mapping"),
                 "claim not mapping", detail_contains="claim")
    for field in ("episode_id", "fiber_id", "binding_digest"):
        expect_error(
            hc.MISSING_CLAIM_FIELD,
            lambda f=field: counting_adapter.adapt(make_step(), claim(**{f: _ABSENT})),
            f"missing claim {field}",
            detail_contains=field,
        )
        expect_error(
            hc.MISSING_CLAIM_FIELD,
            lambda f=field: counting_adapter.adapt(make_step(), claim(**{f: None})),
            f"None claim {field}",
            detail_contains=field,
        )
    check(encoder_calls == [], "no input encoding happens when claim validation fails")

    for label, bad_claim in (
        ("episode uppercase", claim(episode_id=EPISODE_ID.upper())),
        ("fiber bad", claim(fiber_id="not-a-uuid")),
        ("binding short", claim(binding_digest="abc")),
        ("binding uppercase", claim(binding_digest=DIGEST.upper())),
        ("episode_epoch zero", claim(episode_epoch=0)),
        ("episode_epoch negative", claim(episode_epoch=-1)),
        ("episode_epoch string", claim(episode_epoch="3")),
        ("episode_epoch bool", claim(episode_epoch=True)),
        ("episode_epoch over uint53", claim(episode_epoch=hp.UINT53_MAX + 1)),
        ("run_id bad", claim(run_id="bad")),
        ("generation negative", claim(generation=-1)),
        ("generation string", claim(generation="7")),
    ):
        expect_error(
            hc.INVALID_CLAIM_FIELD,
            lambda c=bad_claim: counting_adapter.adapt(make_step(), c),
            f"invalid claim: {label}",
        )
    expect_error(hc.RUN_GENERATION_PAIR,
                 lambda: counting_adapter.adapt(make_step(), claim(generation=None)),
                 "run_id without generation", detail_contains="run_id")
    expect_error(hc.RUN_GENERATION_PAIR,
                 lambda: counting_adapter.adapt(make_step(), claim(run_id=None)),
                 "generation without run_id", detail_contains="run_id")

    # Step shape and fields.
    expect_error(hc.INVALID_STEP, lambda: counting_adapter.adapt(object(), claim()),
                 "step without attributes")
    expect_error(hc.INVALID_STEP,
                 lambda: counting_adapter.adapt(make_step(effect_id="not-a-uuid"), claim()),
                 "invalid step effect_id")
    expect_error(hc.INVALID_STEP,
                 lambda: counting_adapter.adapt(make_step(effect_id=hp.ZERO_UUID), claim()),
                 "zero step effect_id")
    expect_error(hc.INVALID_STEP,
                 lambda: counting_adapter.adapt(make_step(kind=""), claim()),
                 "empty step kind")
    expect_error(hc.INVALID_STEP,
                 lambda: counting_adapter.adapt(make_step(kind=7), claim()),
                 "non-string step kind")
    expect_error(hc.INVALID_CONTEXT,
                 lambda: counting_adapter.adapt(make_step(context="bad"), claim()),
                 "context not mapping")
    expect_error(hc.INVALID_INPUT_FIELD,
                 lambda: counting_adapter.adapt(make_step(input=None), claim()),
                 "input None")
    expect_error(hc.INVALID_INPUT_FIELD,
                 lambda: counting_adapter.adapt(make_step(input="bad"), claim()),
                 "input not mapping")
    expect_error(hc.MISSING_INPUT_FIELD,
                 lambda: counting_adapter.adapt(make_step(input=driver_input(key=_ABSENT)), claim()),
                 "input missing key", detail_contains="key")
    expect_error(hc.MISSING_INPUT_FIELD,
                 lambda: counting_adapter.adapt(make_step(input=driver_input(key=None)), claim()),
                 "input None key", detail_contains="key")
    for label, bad_key in (
        ("empty", ""),
        ("whitespace", " tool"),
        ("trailing whitespace", "tool "),
        ("control", "tool\x00echo"),
        ("too long", "x" * 257),
        ("non-string", 7),
    ):
        expect_error(
            hc.INVALID_INPUT_FIELD,
            lambda k=bad_key: counting_adapter.adapt(make_step(input=driver_input(key=k)), claim()),
            f"invalid input key: {label}",
        )
    expect_error(hc.MISSING_INPUT_FIELD,
                 lambda: counting_adapter.adapt(make_step(input=driver_input(args=_ABSENT)), claim()),
                 "input missing args", detail_contains="args")
    expect_error(hc.MISSING_INPUT_FIELD,
                 lambda: counting_adapter.adapt(make_step(input=driver_input(args=None)), claim()),
                 "input None args", detail_contains="args")
    expect_error(hc.INVALID_INPUT_FIELD,
                 lambda: counting_adapter.adapt(make_step(input=driver_input(args=[1, 2])), claim()),
                 "input args not mapping")

    # Encoder configuration and failures.
    expect_error(hc.INVALID_ENCODER,
                 lambda: hc.HarnessDispatchAdapter(input_encoder="not-callable"),
                 "non-callable encoder")

    def raising_encoder(key: str, args: Mapping[str, Any],
                        descriptor: Mapping[str, Any]) -> bytes:
        raise RuntimeError("boom")

    expect_error(
        hc.INPUT_ENCODER_FAILED,
        lambda: hc.HarnessDispatchAdapter(input_encoder=raising_encoder).adapt(
            make_step(), claim()),
        "encoder raises",
        detail_contains="RuntimeError",
    )
    expect_error(
        hc.INVALID_ENCODER_OUTPUT,
        lambda: hc.HarnessDispatchAdapter(
            input_encoder=lambda k, a, d: "text").adapt(make_step(), claim()),
        "encoder returns text",
    )
    expect_error(
        hc.INVALID_ENCODER_OUTPUT,
        lambda: hc.HarnessDispatchAdapter(
            input_encoder=lambda k, a, d: 7).adapt(make_step(), claim()),
        "encoder returns int",
    )
    expect_error(
        hc.INPUT_TOO_LARGE,
        lambda: hc.HarnessDispatchAdapter(
            input_encoder=lambda k, a, d: b"x" * (hp.MAX_INPUT_BYTES + 1)
        ).adapt(make_step(), claim()),
        "encoder output too large",
    )
    # An explicit HarnessCompositionError from the encoder is preserved.
    def typed_encoder(key: str, args: Mapping[str, Any],
                      descriptor: Mapping[str, Any]) -> bytes:
        raise hc.HarnessCompositionError("custom_encoder_error", "typed")

    expect_error(
        "custom_encoder_error",
        lambda: hc.HarnessDispatchAdapter(input_encoder=typed_encoder).adapt(
            make_step(), claim()),
        "encoder typed error",
        detail_contains="typed",
    )


# ---------------------------------------------------------------------------
# Adapter: input adaptation
# ---------------------------------------------------------------------------


def test_adapter_input() -> None:
    adapter = hc.HarnessDispatchAdapter()
    step = make_step()
    dispatch = adapter.adapt(step, claim())
    check(set(dispatch.input) == {"key", "op", "input", "args"},
          "adapted input keys are closed")
    check(dispatch.input["key"] == "tool.echo", "input key preserved")
    check(dispatch.input["op"] == "dispatch", "input op is dispatch")
    check(dispatch.input["args"] == {"text": "hello", "n": 1}, "input args preserved")
    check(dispatch.input["args"] is not step.input["args"], "args mapping is copied")
    check(dispatch.input["input"] == canonical_json_bytes({"text": "hello", "n": 1}),
          "default input bytes are canonical JSON of args")
    check(isinstance(dispatch.input["input"], bytes), "default input bytes are bytes")
    check(dispatch.input["input"] == adapter.adapt(make_step(), claim()).input["input"],
          "default encoding is deterministic")

    # Top-level args mutation does not leak back to the driver step.
    dispatch.input["args"]["text"] = "changed"
    check(step.input["args"]["text"] == "hello", "original args not mutated by adapter")

    # Custom encoder controls the bytes and receives key/args/descriptor.
    seen: list[tuple[str, Mapping[str, Any], Mapping[str, Any]]] = []

    def custom_encoder(key: str, args: Mapping[str, Any],
                       descriptor: Mapping[str, Any]) -> bytes:
        seen.append((key, dict(args), dict(descriptor)))
        return b"custom:" + key.encode("utf-8")

    custom = hc.HarnessDispatchAdapter(input_encoder=custom_encoder)
    custom_dispatch = custom.adapt(make_step(), claim())
    check(custom_dispatch.input["input"] == b"custom:tool.echo", "custom encoder bytes used")
    check(len(seen) == 1, "encoder called exactly once")
    check(seen[0][0] == "tool.echo", "encoder receives key")
    check(seen[0][1] == {"text": "hello", "n": 1}, "encoder receives args")
    check(seen[0][2] == driver_input(), "encoder receives original input descriptor")
    check(seen[0][2] is not step.input, "descriptor is a copy of the original input")

    # bytes-like encoder results are normalized to bytes.
    for label, value in (
        ("bytearray", bytearray(b"ba")),
        ("memoryview", memoryview(b"mv")),
    ):
        result = hc.HarnessDispatchAdapter(
            input_encoder=lambda k, a, d, v=value: v).adapt(make_step(), claim())
        check(result.input["input"] == bytes(value), f"encoder {label} normalized")
        check(type(result.input["input"]) is bytes, f"encoder {label} result type")

    # Key and args from a minimal input mapping (driver args-only input lacks key).
    minimal = hc.HarnessDispatchAdapter().adapt(
        make_step(input={"key": "tool.min", "args": {}}), claim())
    check(minimal.input["key"] == "tool.min", "minimal input key preserved")
    check(minimal.input["args"] == {}, "minimal empty args preserved")
    check(minimal.input["input"] == b"{}", "empty args canonical JSON")


# ---------------------------------------------------------------------------
# Adapter -> HarnessGateway.send chain
# ---------------------------------------------------------------------------


def test_gateway_send_chain() -> None:
    adapter = hc.HarnessDispatchAdapter()
    step = make_step()
    dispatch = adapter.adapt(step, claim())
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, decoder = make_gateway(invoker=invoker)
    owner = start_owner(gateway)
    result = gateway.send(owner, dispatch)
    check(result.disposition == "responded_ok", "gateway accepted the adapted dispatch")
    check(result.error is None, "ok result has no error")
    check(result.value == {"status": "ok", "output": {"value": 1}},
          "gateway decoded the business output")
    check(len(invoker.calls) == 1, "invoker called once")
    check(len(decoder.calls) == 1 and decoder.calls[0][0] == "tool.echo",
          "decoder called with the call key")
    request = hp.decode_request(invoker.calls[0])
    check(request["kind"] == "dispatch", "request kind dispatch")
    check(request["call"]["key"] == "tool.echo", "request call key")
    check(request["call"]["op"] == "dispatch", "request call op")
    check(request["call"]["input"] == dispatch.input["input"],
          "request call input carries the adapted business bytes")
    check(request["call"]["budget"] == budget(), "request budget comes from config")
    assoc = request["assoc"]
    check(assoc["effect_id"] == EFFECT_ID, "request assoc effect_id")
    check(assoc["episode_id"] == EPISODE_ID, "request assoc episode_id")
    check(assoc["fiber_id"] == FIBER_ID, "request assoc fiber_id")
    check(assoc["attempt"] == 2 and assoc["fence"] == 1, "request assoc attempt/fence")
    check(assoc["run_id"] == RUN_ID and assoc["generation"] == 7,
          "request assoc run_id/generation")
    check(assoc["harness_attempt_id"] ==
          hg._derive_attempt_id(EFFECT_ID, 2, 1), "derived harness attempt id")
    # An explicit claim-row harness_attempt_id is honoured by the gateway.
    explicit_dispatch = adapter.adapt(
        make_step(), claim(harness_attempt_id=ATTEMPT_ID))
    explicit_invoker = FakeInvoker(response=encode_ok())
    explicit_gateway, _, _ = make_gateway(invoker=explicit_invoker)
    explicit_result = explicit_gateway.send(
        start_owner(explicit_gateway), explicit_dispatch)
    check(explicit_result.disposition == "responded_ok",
          "explicit harness_attempt_id dispatch succeeds")
    explicit_request = hp.decode_request(explicit_invoker.calls[0])
    check(explicit_request["assoc"]["harness_attempt_id"] == ATTEMPT_ID,
          "explicit harness_attempt_id reaches the request assoc")
    check(request["harness"]["logical_artifact_id"] == ARTIFACT_ID, "request artifact id")
    check(request["harness"]["build_id"] == BUILD_ID, "request build id")
    check(request["harness"]["abi_version"] == hp.S1_ABI_VERSION, "request ABI")
    check(request["expect"]["output_schema_version"] == hp.OUTPUT_SCHEMA_VERSION,
          "request output schema version")

    # A claim without run_id still passes when the dispatch has no run_id context.
    no_run_dispatch = adapter.adapt(make_step(), claim(run_id=None, generation=None))
    no_run_invoker = FakeInvoker(response=encode_ok())
    no_run_gateway, _, _ = make_gateway(invoker=no_run_invoker)
    no_run_result = no_run_gateway.send(start_owner(no_run_gateway), no_run_dispatch)
    check(no_run_result.disposition == "responded_ok", "no-run claim dispatch succeeds")
    no_run_request = hp.decode_request(no_run_invoker.calls[0])
    check("run_id" not in no_run_request["assoc"], "no-run request has no assoc run_id")
    check("generation" not in no_run_request["assoc"],
          "no-run request has no assoc generation")

    # Error response propagates through the adapted dispatch.
    error_gateway, error_invoker, _ = make_gateway(
        invoker=FakeInvoker(response=encode_error("error", "handler_failed")))
    error_result = error_gateway.send(start_owner(error_gateway), dispatch)
    check(error_result.disposition == "responded_error", "gateway error disposition")
    check(error_result.error == {"code": "handler_failed"}, "gateway error code")
    check(len(error_invoker.calls) == 1, "error path invokes once")

    # Unknown response is conservative.
    unknown_gateway, unknown_invoker, _ = make_gateway(
        invoker=FakeInvoker(response=encode_error("unknown", "outcome_unknown")))
    unknown_result = unknown_gateway.send(start_owner(unknown_gateway), dispatch)
    check(unknown_result.disposition == "send_uncertain", "gateway unknown disposition")
    check(unknown_result.residual_debt == {"reason": "harness_unknown"},
          "gateway unknown residual debt")
    check(len(unknown_invoker.calls) == 1, "unknown path invokes once")

    # Invalid G5 envelope (G5Invoker refusal) becomes a definite failure.
    refusal_gateway, refusal_invoker, _ = make_gateway(
        invoker=FakeInvoker(handler=lambda raw: (_ for _ in ()).throw(hg.G5NativeRefusal())))
    refusal_result = refusal_gateway.send(start_owner(refusal_gateway), dispatch)
    check(refusal_result.disposition == "responded_error", "executor_unwired disposition")
    check(refusal_result.error == {"code": "executor_unwired"}, "executor_unwired code")
    check(len(refusal_invoker.calls) == 1, "refusal path invokes once")

    # A raw, unadapted DriverStep still yields stale_claim (the gap this adapter closes).
    raw_step = make_step(
        context={"run_input": {}, "pending_steer": None, "history": []},
    )
    raw_dispatch = GatewayDispatch(
        effect_id=raw_step.effect_id, run_id=RUN_ID, kind=raw_step.kind,
        input=dict(raw_step.input), context=dict(raw_step.context),
    )
    stale_gateway, stale_invoker, _ = make_gateway(invoker=FakeInvoker(response=encode_ok()))
    stale_result = stale_gateway.send(start_owner(stale_gateway), raw_dispatch)
    check(stale_result.disposition == "responded_error", "unadapted dispatch rejected")
    check(stale_result.error == {"code": "stale_claim"}, "unadapted dispatch stale_claim")
    check(len(stale_invoker.calls) == 0, "unadapted dispatch never invokes G5")


# ---------------------------------------------------------------------------
# RuntimeWorker wiring without modifying worker.py
# ---------------------------------------------------------------------------


class SingleStepDriver:
    def __init__(self, step: DriverStep, *, terminal: bool = True) -> None:
        self.step_obj = step
        self.terminal = terminal
        self.settled: list[dict[str, Any]] = []
        self.refreshes = 0
        self.stepped = False

    def observe(self, run_id: str) -> RunObservation:
        done = self.terminal and bool(self.settled)
        return RunObservation(
            run_id=run_id,
            status="terminal_success" if done else "running",
            terminal=done,
            blocked_unknown=False,
            active_effects=0 if done else 1,
        )

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        if self.stepped:
            return None
        self.stepped = True
        return self.step_obj

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        self.settled.append({
            "run_id": run_id, "effect_id": effect_id, "token": dict(token),
            "outcome": dict(outcome),
        })
        return {"disposition": "committed"}

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        self.refreshes += 1
        return {}


class ComposedDriver:
    """Driver-side adapter: adapt the step before handing it to the worker."""

    def __init__(self, step: DriverStep, adapter: hc.HarnessDispatchAdapter,
                 claim_row: Mapping[str, Any]) -> None:
        self.inner = SingleStepDriver(step)
        self.adapter = adapter
        self.claim_row = claim_row

    def observe(self, run_id: str) -> RunObservation:
        return self.inner.observe(run_id)

    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None:
        step = self.inner.step(run_id, allow_dispatch=allow_dispatch)
        if step is None:
            return None
        dispatch = self.adapter.adapt(step, self.claim_row)
        return DriverStep(
            effect_id=dispatch.effect_id,
            token=step.token,
            kind=dispatch.kind,
            input=dict(dispatch.input),
            context=dict(dispatch.context),
        )

    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]:
        return self.inner.settle(run_id, effect_id, token, outcome)

    def refresh(self, run_id: str) -> Mapping[str, Any]:
        return self.inner.refresh(run_id)


def test_worker_wiring() -> None:
    adapter = hc.HarnessDispatchAdapter()
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _ = make_gateway(invoker=invoker)
    driver = ComposedDriver(make_step(), adapter, claim())
    worker = RuntimeWorker(driver, gateway)
    report = worker.drive(RUN_ID)
    check(report["terminal"] is True, "worker terminal after adapted tool success")
    check(report["steps"] == 1, "worker executed one adapted step")
    check(report["trail"][0]["disposition"] == "responded_ok", "worker trail disposition")
    check(len(invoker.calls) == 1, "worker invokes G5 once through the adapter")
    check(len(gateway.closed) == 1, "worker closes the owner at terminal")
    check(len(driver.inner.settled) == 1, "worker settles once")
    settled = driver.inner.settled[0]
    check(settled["outcome"]["class"] == "success", "worker success settlement")
    check(settled["outcome"]["claim"] == {"attempt": 2, "fence": 1, "owner": "worker-1"},
          "worker settlement keeps the token claim")
    check(settled["outcome"]["body"]["result"]["status"] == "ok",
          "worker settlement result status")

    # The drive run_id must equal the claim row run_id when the claim carries one.
    mismatch_gateway, mismatch_invoker, _ = make_gateway(
        invoker=FakeInvoker(response=encode_ok()))
    mismatch_driver = ComposedDriver(make_step(), adapter, claim())
    mismatch_report = RuntimeWorker(mismatch_driver, mismatch_gateway).drive("run-other")
    check(mismatch_report["trail"][0]["disposition"] == "responded_error",
          "drive/claim run_id mismatch is rejected")
    check(len(mismatch_invoker.calls) == 0, "run_id mismatch never invokes G5")

    # Without the adapter, the legacy driver step still yields stale_claim.
    stale_gateway, stale_invoker, _ = make_gateway(invoker=FakeInvoker(response=encode_ok()))
    raw_driver = SingleStepDriver(make_step(
        context={"run_input": {}, "pending_steer": None, "history": []},
    ))
    stale_report = RuntimeWorker(raw_driver, stale_gateway).drive(RUN_ID)
    check(len(stale_invoker.calls) == 0, "unadapted worker step never invokes G5")
    check(raw_driver.settled[0]["outcome"]["class"] == "failure",
          "unadapted worker step settles failure")
    check(raw_driver.settled[0]["outcome"]["body"]["result"]["output"]["error"]["code"]
          == "stale_claim", "unadapted worker step error code")
    check(stale_report["trail"][0]["disposition"] == "responded_error",
          "unadapted worker trail")


# ---------------------------------------------------------------------------
# Recorder: constructor validation
# ---------------------------------------------------------------------------


def test_recorder_constructor() -> None:
    base = {
        "contract_digest": OTHER_DIGEST,
        "descriptor_digest": THIRD_DIGEST,
        "budget_digest": DIGEST,
        "state_revision": 0,
    }
    for field in ("contract_digest", "descriptor_digest", "budget_digest", "state_revision"):
        missing = dict(base)
        missing.pop(field)
        expect_error(
            hc.MISSING_PREPARED_FIELD,
            lambda m=missing: hc.HarnessAttemptRecorder(**m),
            f"missing prepared {field}",
            detail_contains=field,
        )
    for field in ("contract_digest", "descriptor_digest", "budget_digest"):
        for bad in ("bad", DIGEST.upper(), "0" * 63, 7):
            expect_error(
                hc.INVALID_PREPARED_FIELD,
                lambda f=field, b=bad: hc.HarnessAttemptRecorder(**{**base, f: b}),
                f"invalid prepared {field}",
            )
    for bad in (-1, "0", True, hp.UINT53_MAX + 1):
        expect_error(
            hc.INVALID_PREPARED_FIELD,
            lambda b=bad: hc.HarnessAttemptRecorder(**{**base, "state_revision": b}),
            f"invalid state_revision {bad!r}",
        )
    for field, bad in (
        ("state_digest", "bad"),
        ("supersedes_attempt_id", "bad"),
        ("logical_artifact_id", "bad"),
        ("build_id", "bad"),
        ("abi_version", "bad-abi"),
        ("pin_id", "bad"),
        ("execution_lane", "wasm"),
        ("boundary_digest", "bad"),
        ("debt_id", "bad"),
        ("debt_kind", "other"),
        ("evidence_digest", "bad"),
        ("receipt_digest", "bad"),
        ("state_revision_after", -1),
        ("state_digest_after", "bad"),
        ("start_entity_seq", -1),
        ("start_entity_seq", "0"),
        ("start_entity_seq", True),
    ):
        expect_error(
            hc.INVALID_PREPARED_FIELD,
            lambda f=field, b=bad: hc.HarnessAttemptRecorder(**{**base, f: b}),
            f"invalid prepared optional {field} {bad!r}",
        )
    expect_error(
        hc.INVALID_PREPARED_FIELD,
        lambda: hc.HarnessAttemptRecorder(**{**base, "profile": "wasm"}),
        "invalid profile",
    )
    expect_error(
        hc.UNSUPPORTED_PROFILE,
        lambda: hc.HarnessAttemptRecorder(**{**base, "profile": "s3_process"}),
        "s3 profile unsupported",
    )
    expect_error(
        hc.INVALID_PREPARED_FIELD,
        lambda: hc.HarnessAttemptRecorder(**{**base, "include_prepared": 1}),
        "include_prepared not bool",
    )
    expect_error(
        hc.INVALID_PREPARED_FIELD,
        lambda: hc.HarnessAttemptRecorder(**{**base, "state_revision_after": 1}),
        "state_revision_after without digest",
    )
    expect_error(
        hc.INVALID_PREPARED_FIELD,
        lambda: hc.HarnessAttemptRecorder(**{**base, "state_digest_after": DIGEST}),
        "state_digest_after without revision",
    )
    valid = hc.HarnessAttemptRecorder(
        **base,
        state_digest=DIGEST,
        supersedes_attempt_id=ATTEMPT_ID,
        profile="s1_wasm",
        logical_artifact_id=ARTIFACT_ID,
        build_id=BUILD_ID,
        abi_version=hp.S1_ABI_VERSION,
        pin_id=PIN_ID,
        execution_lane="g5",
        boundary_digest=None,
        debt_id=DEBT_ID,
        debt_kind="execution",
        evidence_digest=DIGEST,
        receipt_digest=DIGEST,
        state_revision_after=4,
        state_digest_after=DIGEST,
        include_prepared=False,
        start_entity_seq=1,
    )
    check(valid.include_prepared is False, "include_prepared stored")
    check(valid.start_entity_seq == 1, "start_entity_seq stored")
    check(valid._prepared["state_revision"] == 0, "prepared state_revision stored")
    check(valid._prepared["state_digest"] == DIGEST, "prepared state_digest stored")
    check(valid._defaults["debt_id"] == DEBT_ID, "debt_id default stored")


# ---------------------------------------------------------------------------
# Recorder: prepared payload
# ---------------------------------------------------------------------------


def test_recorder_prepared() -> None:
    recorder = make_recorder(
        state_digest=DIGEST,
        supersedes_attempt_id=ATTEMPT_ID,
        pin_id=PIN_ID,
    )
    record = attempt_record()
    payload = recorder.payload_for(hc.PREPARED_EVENT, record)
    expected_keys = {
        "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
        "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
        "request_digest", "input_digest", "run_id", "driving_generation", "build_id",
        "pin_id", "profile", "logical_artifact_id", "abi_version", "contract_digest",
        "descriptor_digest", "budget_digest", "state_revision", "state_digest",
        "supersedes_attempt_id",
    }
    check(set(payload) == expected_keys, f"prepared payload keys closed: {sorted(payload)}")
    check(payload["v"] == 1, "prepared payload v")
    check(payload["harness_attempt_id"] == ATTEMPT_ID, "prepared harness_attempt_id")
    check(payload["effect_id"] == EFFECT_ID, "prepared effect_id")
    check(payload["request_kind"] == "dispatch", "prepared request_kind")
    check(payload["fiber_id"] == FIBER_ID, "prepared fiber_id")
    check(payload["episode_id"] == EPISODE_ID, "prepared episode_id")
    check(payload["episode_epoch"] == 3, "prepared episode_epoch")
    check(payload["attempt"] == 2 and payload["fence"] == 1, "prepared attempt/fence")
    check(payload["binding_digest"] == DIGEST, "prepared binding_digest")
    check(payload["request_digest"] == OTHER_DIGEST, "prepared request_digest")
    check(payload["input_digest"] == THIRD_DIGEST, "prepared input_digest")
    check(payload["run_id"] == RUN_ID, "prepared run_id")
    check(payload["driving_generation"] == 7, "prepared driving_generation")
    check(payload["build_id"] == BUILD_ID, "prepared build_id")
    check(payload["pin_id"] == PIN_ID, "prepared pin_id")
    check(payload["profile"] == "s1_wasm", "prepared profile")
    check(payload["logical_artifact_id"] == ARTIFACT_ID, "prepared logical_artifact_id")
    check(payload["abi_version"] == hp.S1_ABI_VERSION, "prepared abi_version")
    check(payload["contract_digest"] == OTHER_DIGEST, "prepared contract_digest")
    check(payload["descriptor_digest"] == THIRD_DIGEST, "prepared descriptor_digest")
    check(payload["budget_digest"] == DIGEST, "prepared budget_digest")
    check(payload["state_revision"] == 0, "prepared state_revision")
    check(payload["state_digest"] == DIGEST, "prepared state_digest")
    check(payload["supersedes_attempt_id"] == ATTEMPT_ID, "prepared supersedes")

    # Optional fields absent when not configured / supplied.
    bare = make_recorder().payload_for(hc.PREPARED_EVENT, attempt_record())
    for key in ("state_digest", "supersedes_attempt_id", "pin_id"):
        check(key not in bare, f"prepared optional {key} absent")
    no_run = make_recorder().payload_for(
        hc.PREPARED_EVENT, attempt_record(run_id=None, driving_generation=None))
    check("run_id" not in no_run and "driving_generation" not in no_run,
          "prepared no-run keys absent")
    check("pin_id" not in no_run, "prepared no pin")

    # Constructor identity defaults fill missing record identity fields.
    from_ctor = make_recorder(
        profile="s1_wasm",
        logical_artifact_id=ARTIFACT_ID,
        build_id=BUILD_ID,
        abi_version=hp.S1_ABI_VERSION,
    ).payload_for(hc.PREPARED_EVENT, attempt_record(
        profile=_ABSENT, logical_artifact_id=_ABSENT, build_id=_ABSENT, abi_version=_ABSENT,
    ))
    check(from_ctor["profile"] == "s1_wasm", "profile from constructor")
    check(from_ctor["logical_artifact_id"] == ARTIFACT_ID, "artifact from constructor")
    check(from_ctor["build_id"] == BUILD_ID, "build_id from constructor")
    check(from_ctor["abi_version"] == hp.S1_ABI_VERSION, "abi from constructor")

    # Missing required record fields.
    for field in (
        "harness_attempt_id", "effect_id", "fiber_id", "episode_id", "episode_epoch",
        "attempt", "fence", "binding_digest", "request_digest", "input_digest",
        "request_kind", "build_id", "profile", "logical_artifact_id", "abi_version",
    ):
        expect_error(
            hc.MISSING_RECORD_FIELD,
            lambda f=field: make_recorder().payload_for(
                hc.PREPARED_EVENT, attempt_record(**{f: _ABSENT})),
            f"prepared missing record field {field}",
            detail_contains=field,
        )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: make_recorder().payload_for(hc.PREPARED_EVENT, "not-a-record"),
        "prepared record not mapping",
    )

    # Invalid record field values.
    for label, record in (
        ("episode_epoch zero", attempt_record(episode_epoch=0)),
        ("episode_epoch string", attempt_record(episode_epoch="3")),
        ("episode_epoch bool", attempt_record(episode_epoch=True)),
        ("attempt zero", attempt_record(attempt=0)),
        ("fence over attempt", attempt_record(fence=3)),
        ("fence negative", attempt_record(fence=-1)),
        ("binding digest bad", attempt_record(binding_digest="bad")),
        ("request digest bad", attempt_record(request_digest="bad")),
        ("input digest bad", attempt_record(input_digest="bad")),
        ("attempt id uppercase", attempt_record(harness_attempt_id=ATTEMPT_ID.upper())),
        ("effect id bad", attempt_record(effect_id="bad")),
        ("effect id zero", attempt_record(effect_id=hp.ZERO_UUID)),
        ("fiber id bad", attempt_record(fiber_id="bad")),
        ("episode id bad", attempt_record(episode_id="bad")),
        ("run_id without generation", attempt_record(driving_generation=_ABSENT)),
        ("generation without run_id", attempt_record(run_id=_ABSENT)),
        ("run_id bad", attempt_record(run_id="bad")),
        ("generation negative", attempt_record(driving_generation=-1)),
        ("generation string", attempt_record(driving_generation="7")),
        ("build_id bad", attempt_record(build_id="bad")),
        ("profile other", attempt_record(profile="wasm")),
        ("abi wrong", attempt_record(abi_version="other")),
        ("artifact bad", attempt_record(logical_artifact_id="bad")),
        ("pin bad", attempt_record(pin_id="bad")),
    ):
        expect_error(
            hc.INVALID_RECORD_FIELD,
            lambda r=record: make_recorder().payload_for(hc.PREPARED_EVENT, r),
            f"prepared invalid record: {label}",
        )
    expect_error(
        hc.UNSUPPORTED_REQUEST_KIND,
        lambda: make_recorder().payload_for(
            hc.PREPARED_EVENT, attempt_record(request_kind="inverse")),
        "inverse request kind unsupported",
    )
    expect_error(
        hc.UNSUPPORTED_PROFILE,
        lambda: make_recorder().payload_for(
            hc.PREPARED_EVENT, attempt_record(profile="s3_process")),
        "s3 record profile unsupported",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: make_recorder().payload_for(
            hc.PREPARED_EVENT, attempt_record(external_execution_id="ext")),
        "external execution field forbidden for S1",
    )
    expect_error(
        hc.RECORD_CONFLICT,
        lambda: make_recorder(build_id="ffffffff-ffff-4fff-8fff-ffffffffffff").payload_for(
            hc.PREPARED_EVENT, attempt_record()),
        "build_id conflict",
    )
    expect_error(
        hc.RECORD_CONFLICT,
        lambda: make_recorder(profile="s1_wasm").payload_for(
            hc.PREPARED_EVENT, attempt_record(profile="s3_process")),
        "profile conflict",
    )
    # Record-supplied optional state digest and supersedes are honoured.
    supplied = make_recorder().payload_for(
        hc.PREPARED_EVENT,
        attempt_record(state_digest=DIGEST, supersedes_attempt_id=ATTEMPT_ID),
    )
    check(supplied["state_digest"] == DIGEST, "record state_digest mapped")
    check(supplied["supersedes_attempt_id"] == ATTEMPT_ID,
          "record supersedes_attempt_id mapped")
    # A claim-style ``generation`` key is accepted when ``driving_generation``
    # is absent (the gateway record itself uses ``driving_generation``).
    alias_record = attempt_record(driving_generation=_ABSENT, generation=7)
    alias_payload = make_recorder().payload_for(hc.PREPARED_EVENT, alias_record)
    check(alias_payload["driving_generation"] == 7,
          "claim-style generation key maps to driving_generation")
    expect_error(
        hc.RECORD_CONFLICT,
        lambda: make_recorder(state_digest=OTHER_DIGEST).payload_for(
            hc.PREPARED_EVENT, attempt_record(state_digest=DIGEST)),
        "state_digest conflict",
    )


# ---------------------------------------------------------------------------
# Recorder: dispatched payload
# ---------------------------------------------------------------------------


def test_recorder_dispatched() -> None:
    recorder = make_recorder()
    payload = recorder.payload_for(hc.DISPATCHED_EVENT, attempt_record())
    expected_keys = {
        "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
        "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
        "request_digest", "input_digest", "run_id", "driving_generation", "build_id",
        "execution_lane",
    }
    check(set(payload) == expected_keys, f"dispatched payload keys closed: {sorted(payload)}")
    check(payload["execution_lane"] == "g5", "dispatched g5 lane")
    check("boundary_digest" not in payload, "no boundary digest for g5")
    check(payload["run_id"] == RUN_ID, "dispatched common run_id")
    check(payload["build_id"] == BUILD_ID, "dispatched common build_id")
    check(payload["attempt"] == 2 and payload["fence"] == 1,
          "dispatched common attempt/fence")
    check("profile" not in payload, "dispatched has no prepared-only profile")
    check("outcome" not in payload, "dispatched has no settlement outcome")

    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: make_recorder().payload_for(
            hc.DISPATCHED_EVENT, attempt_record(execution_lane=None)),
        "dispatched missing execution_lane",
        detail_contains="execution_lane",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: make_recorder().payload_for(
            hc.DISPATCHED_EVENT, attempt_record(execution_lane="wasm")),
        "dispatched invalid execution_lane",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: make_recorder(boundary_digest=DIGEST).payload_for(
            hc.DISPATCHED_EVENT, attempt_record()),
        "boundary digest forbidden for g5",
    )
    v25_payload = make_recorder(boundary_digest=DIGEST).payload_for(
        hc.DISPATCHED_EVENT, attempt_record(execution_lane="v25"))
    check(v25_payload["execution_lane"] == "v25", "dispatched v25 lane")
    check(v25_payload["boundary_digest"] == DIGEST, "v25 boundary digest mapped")
    v25_record_payload = make_recorder().payload_for(
        hc.DISPATCHED_EVENT,
        attempt_record(execution_lane="v25", boundary_digest=OTHER_DIGEST),
    )
    check(v25_record_payload["boundary_digest"] == OTHER_DIGEST,
          "record boundary digest mapped for v25")
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: make_recorder().payload_for(
            hc.DISPATCHED_EVENT,
            attempt_record(execution_lane="v25", boundary_digest="bad"),
        ),
        "v25 invalid boundary digest",
    )
    expect_error(
        hc.RECORD_CONFLICT,
        lambda: make_recorder(execution_lane="g5").payload_for(
            hc.DISPATCHED_EVENT, attempt_record(execution_lane="v25")),
        "execution lane conflict",
    )
    lane_from_ctor = make_recorder(execution_lane="g5").payload_for(
        hc.DISPATCHED_EVENT, attempt_record(execution_lane=None))
    check(lane_from_ctor["execution_lane"] == "g5",
          "execution lane from constructor")


# ---------------------------------------------------------------------------
# Recorder: settled payload
# ---------------------------------------------------------------------------


def test_recorder_settled() -> None:
    recorder = make_recorder()
    payload = recorder.payload_for(hc.SETTLED_EVENT, attempt_record())
    expected_keys = {
        "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
        "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
        "request_digest", "input_digest", "run_id", "driving_generation", "build_id",
        "outcome", "audit_only", "output_digest", "step_execution_id", "response_digest",
    }
    check(set(payload) == expected_keys, f"settled payload keys closed: {sorted(payload)}")
    check(payload["outcome"] == "succeeded", "settled outcome")
    check(payload["audit_only"] is False, "settled audit_only")
    check(payload["output_digest"] == THIRD_DIGEST, "settled output_digest")
    check(payload["step_execution_id"] == STEP_ID, "settled step_execution_id")
    check(payload["response_digest"] == OTHER_DIGEST, "settled response_digest")
    check("reason_code" not in payload, "succeeded settled has no reason_code")

    failed_record = attempt_record(
        outcome="failed", output_digest=None, reason_code="handler_failed")
    failed_payload = recorder.payload_for(hc.SETTLED_EVENT, failed_record)
    check(failed_payload["outcome"] == "failed", "failed outcome")
    check(failed_payload["reason_code"] == "handler_failed", "failed reason_code")
    check("output_digest" not in failed_payload, "failed has no output_digest")
    for outcome in ("not_sent", "cancelled"):
        extra = recorder.payload_for(
            hc.SETTLED_EVENT,
            attempt_record(outcome=outcome, output_digest=None,
                           reason_code="execution_interrupted"),
        )
        check(extra["outcome"] == outcome, f"{outcome} outcome mapped")
        check(extra["reason_code"] == "execution_interrupted", f"{outcome} reason mapped")
    succeeded_reason = recorder.payload_for(
        hc.SETTLED_EVENT, attempt_record(reason_code="execution_uncertain"))
    check(succeeded_reason["reason_code"] == "execution_uncertain",
          "succeeded with a closed reason code is allowed")

    # Required-field failures.
    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT, attempt_record(output_digest=None)),
        "succeeded missing output_digest",
        detail_contains="output_digest",
    )
    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT,
            attempt_record(outcome="failed", output_digest=None, reason_code=None)),
        "failed missing reason_code",
        detail_contains="reason_code",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT,
            attempt_record(outcome="failed", output_digest=THIRD_DIGEST,
                           reason_code="handler_failed")),
        "failed with output_digest forbidden",
    )
    for bad_outcome in ("unknown", "ok", "done"):
        expect_error(
            hc.INVALID_RECORD_FIELD,
            lambda o=bad_outcome: recorder.payload_for(
                hc.SETTLED_EVENT, attempt_record(outcome=o)),
            f"invalid settled outcome {bad_outcome}",
        )
    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: recorder.payload_for(hc.SETTLED_EVENT, attempt_record(audit_only=_ABSENT)),
        "settled missing audit_only",
        detail_contains="audit_only",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(hc.SETTLED_EVENT, attempt_record(audit_only=1)),
        "settled audit_only not bool",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT,
            attempt_record(outcome="failed", output_digest=None, reason_code="not_a_code")),
        "invalid reason code",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT, attempt_record(reason_code="not_a_code")),
        "succeeded invalid reason code",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT, attempt_record(step_execution_id="bad")),
        "invalid step_execution_id",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT, attempt_record(response_digest="bad")),
        "invalid response_digest",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT, attempt_record(output_digest="bad")),
        "invalid output_digest",
    )

    # Optional receipt digest and paired state writeback.
    receipt = make_recorder(receipt_digest=DIGEST).payload_for(
        hc.SETTLED_EVENT, attempt_record())
    check(receipt["receipt_digest"] == DIGEST, "receipt_digest mapped")
    writeback = make_recorder(
        state_revision_after=4, state_digest_after=DIGEST).payload_for(
            hc.SETTLED_EVENT, attempt_record())
    check(writeback["state_revision_after"] == 4, "state_revision_after mapped")
    check(writeback["state_digest_after"] == DIGEST, "state_digest_after mapped")
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: make_recorder(
            state_revision_after=4, state_digest_after=DIGEST).payload_for(
                hc.SETTLED_EVENT,
                attempt_record(outcome="failed", output_digest=None,
                               reason_code="handler_failed")),
        "state writeback forbidden for failed outcome",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: make_recorder(
            state_revision_after=4, state_digest_after=DIGEST).payload_for(
                hc.SETTLED_EVENT, attempt_record(audit_only=True)),
        "state writeback forbidden for audit-only settlement",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT,
            attempt_record(state_revision_after=4),
        ),
        "unpaired state_revision_after",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT,
            attempt_record(state_digest_after=DIGEST),
        ),
        "unpaired state_digest_after",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.SETTLED_EVENT,
            attempt_record(state_revision_after=4, state_digest_after="bad"),
        ),
        "invalid state_digest_after",
    )


# ---------------------------------------------------------------------------
# Recorder: unknown payload
# ---------------------------------------------------------------------------


def test_recorder_unknown() -> None:
    recorder = make_recorder(debt_id=DEBT_ID)
    record = unknown_record()
    payload = recorder.payload_for(hc.UNKNOWN_EVENT, record)
    expected_keys = {
        "v", "harness_attempt_id", "effect_id", "request_kind", "fiber_id",
        "episode_id", "episode_epoch", "attempt", "fence", "binding_digest",
        "request_digest", "input_digest", "run_id", "driving_generation", "build_id",
        "reason_code", "debt_id", "debt_kind", "step_execution_id",
    }
    check(set(payload) == expected_keys, f"unknown payload keys closed: {sorted(payload)}")
    check(payload["reason_code"] == "outcome_unknown", "unknown reason_code")
    check(payload["debt_id"] == DEBT_ID, "unknown debt_id from constructor")
    check(payload["debt_kind"] == "execution", "unknown debt_kind from record")
    check(payload["step_execution_id"] == STEP_ID, "unknown step_execution_id")
    check("output_digest" not in payload, "unknown has no output_digest")

    from_record = make_recorder().payload_for(
        hc.UNKNOWN_EVENT, unknown_record(debt_id=DEBT_ID))
    check(from_record["debt_id"] == DEBT_ID, "unknown debt_id from record")
    no_step = make_recorder(debt_id=DEBT_ID).payload_for(
        hc.UNKNOWN_EVENT, unknown_record(step_execution_id=None))
    check("step_execution_id" not in no_step, "unknown omits absent step_execution_id")
    evidence = make_recorder(debt_id=DEBT_ID, evidence_digest=DIGEST).payload_for(
        hc.UNKNOWN_EVENT, unknown_record())
    check(evidence["evidence_digest"] == DIGEST, "unknown evidence_digest from constructor")
    record_evidence = make_recorder(debt_id=DEBT_ID).payload_for(
        hc.UNKNOWN_EVENT, unknown_record(evidence_digest=OTHER_DIGEST))
    check(record_evidence["evidence_digest"] == OTHER_DIGEST,
          "unknown evidence_digest from record")

    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.UNKNOWN_EVENT, unknown_record(reason_code=None)),
        "unknown missing reason_code",
        detail_contains="reason_code",
    )
    expect_error(
        hc.INVALID_PAYLOAD_FIELD,
        lambda: recorder.payload_for(
            hc.UNKNOWN_EVENT, unknown_record(reason_code="not_a_code")),
        "unknown invalid reason_code",
    )
    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: make_recorder().payload_for(hc.UNKNOWN_EVENT, unknown_record()),
        "unknown missing debt_id",
        detail_contains="debt_id",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: make_recorder().payload_for(
            hc.UNKNOWN_EVENT, unknown_record(debt_id="bad")),
        "unknown invalid debt_id",
    )
    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: make_recorder(debt_id=DEBT_ID).payload_for(
            hc.UNKNOWN_EVENT, unknown_record(debt_kind=None)),
        "unknown missing debt_kind",
        detail_contains="debt_kind",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.UNKNOWN_EVENT, unknown_record(debt_kind="other")),
        "unknown invalid debt_kind",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.UNKNOWN_EVENT, unknown_record(step_execution_id="bad")),
        "unknown invalid step_execution_id",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.payload_for(
            hc.UNKNOWN_EVENT, unknown_record(evidence_digest="bad")),
        "unknown invalid evidence_digest",
    )
    expect_error(
        hc.RECORD_CONFLICT,
        lambda: make_recorder(debt_id=OTHER_DIGEST[:8] + DEBT_ID[8:]).payload_for(
            hc.UNKNOWN_EVENT, unknown_record(debt_id=DEBT_ID)),
        "unknown debt_id conflict",
    )
    expect_error(
        hc.UNSUPPORTED_EVENT_KIND,
        lambda: recorder.payload_for("harness.inverse_started", unknown_record()),
        "unsupported event kind",
    )


# ---------------------------------------------------------------------------
# Recorder: request bytes and ordering
# ---------------------------------------------------------------------------


def test_recorder_requests() -> None:
    recorder = make_recorder(debt_id=DEBT_ID)
    record = attempt_record()
    requests = recorder(record)
    check(isinstance(requests, tuple) and len(requests) == 3,
          "full chain has prepared/dispatched/settled")
    parsed = [parse_request(raw) for raw in requests]
    request_keys = {
        "v", "operation", "effect_id", "harness_attempt_id",
        "expected_entity_seq", "event_kind", "payload", "binding_digest",
    }
    for index, (raw, request) in enumerate(zip(requests, parsed)):
        check(set(request) == request_keys, f"append request keys closed at {index}")
        check(canonical_json_bytes(request) == raw, f"request bytes are canonical at {index}")
        check(request["v"] == 1, f"request v at {index}")
        check(request["operation"] == "append", f"request operation at {index}")
        check(request["effect_id"] == EFFECT_ID, f"request effect_id at {index}")
        check(request["harness_attempt_id"] == ATTEMPT_ID, f"request attempt at {index}")
        payload = parse_payload(request)
        check(request["binding_digest"] == payload["binding_digest"],
              f"request binding digest matches payload at {index}")
    check([request["event_kind"] for request in parsed] == [
        "harness.prepared", "harness.dispatched", "harness.settled",
    ], "event kind order")
    check([request["expected_entity_seq"] for request in parsed] == [0, 1, 2],
          "expected entity sequence 0,1,2")
    check(parse_payload(parsed[0]) == recorder.payload_for(hc.PREPARED_EVENT, record),
          "prepared payload matches payload_for")
    check(parse_payload(parsed[1]) == recorder.payload_for(hc.DISPATCHED_EVENT, record),
          "dispatched payload matches payload_for")
    check(parse_payload(parsed[2]) == recorder.payload_for(hc.SETTLED_EVENT, record),
          "settled payload matches payload_for")

    # T2-only slice after an already-appended prepared event.
    slice_requests = recorder.requests(record, include_prepared=False)
    slice_parsed = [parse_request(raw) for raw in slice_requests]
    check(len(slice_requests) == 2, "include_prepared=False omits prepared")
    check([request["event_kind"] for request in slice_parsed] == [
        "harness.dispatched", "harness.settled",
    ], "T2 slice event order")
    check([request["expected_entity_seq"] for request in slice_parsed] == [1, 2],
          "T2 slice starts at sequence 1")
    explicit_start = [parse_request(raw) for raw in
                      recorder.requests(record, start_entity_seq=10)]
    check([request["expected_entity_seq"] for request in explicit_start] == [10, 11, 12],
          "explicit start_entity_seq")
    explicit_slice = [parse_request(raw) for raw in recorder.requests(
        record, include_prepared=False, start_entity_seq=5)]
    check([request["expected_entity_seq"] for request in explicit_slice] == [5, 6],
          "explicit start with T2 slice")
    check(recorder.prepared_request(record) == requests[0],
          "prepared_request equals the chain's first request")
    explicit_prepared = recorder.prepared_request(record, expected_entity_seq=3)
    check(isinstance(explicit_prepared, bytes),
          "prepared_request accepts an explicit sequence")
    check(parse_request(explicit_prepared)["expected_entity_seq"] == 3,
          "prepared_request explicit sequence value")
    check(recorder.request_for_event("harness.settled", record, expected_entity_seq=2) ==
          requests[2], "request_for_event matches the chain")

    # A record that already lists prepared is not duplicated.
    with_prepared = attempt_record(event_kinds=(
        "harness.prepared", "harness.dispatched", "harness.settled"))
    chain = [parse_request(raw) for raw in recorder(with_prepared)]
    check([request["event_kind"] for request in chain] == [
        "harness.prepared", "harness.dispatched", "harness.settled",
    ], "prepared event is not duplicated")
    check([request["expected_entity_seq"] for request in chain] == [0, 1, 2],
          "prepared-included chain sequence")

    # Unknown-only chain (for example an invoker exception before dispatch).
    unknown_chain = [parse_request(raw) for raw in recorder(unknown_record(
        event_kinds=("harness.unknown",)))]
    check([request["event_kind"] for request in unknown_chain] == [
        "harness.prepared", "harness.unknown",
    ], "prepared -> unknown chain")
    check([request["expected_entity_seq"] for request in unknown_chain] == [0, 1],
          "prepared -> unknown sequence")
    check(parse_payload(unknown_chain[1])["debt_id"] == DEBT_ID,
          "unknown chain carries the supplied debt_id")

    # Settled-only chain (G5 pre-guest refusal).
    settled_only = [parse_request(raw) for raw in recorder(attempt_record(
        event_kinds=("harness.settled",), outcome="failed", output_digest=None,
        reason_code="executor_unwired", execution_lane=None))]
    check([request["event_kind"] for request in settled_only] == [
        "harness.prepared", "harness.settled",
    ], "prepared -> settled chain")
    check(parse_payload(settled_only[1])["reason_code"] == "executor_unwired",
          "settled-only reason code")

    # Callable returns the same requests as requests().
    check(recorder(record) == recorder.requests(record), "__call__ matches requests")
    check(recorder.record(record) == requests, "record alias matches requests")

    # Invalid event kinds.
    expect_error(
        hc.MISSING_RECORD_FIELD,
        lambda: recorder(attempt_record(event_kinds=_ABSENT)),
        "missing event_kinds",
        detail_contains="event_kinds",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder(attempt_record(event_kinds="harness.dispatched")),
        "event_kinds string",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder(attempt_record(event_kinds=())),
        "event_kinds empty",
    )
    expect_error(
        hc.UNSUPPORTED_EVENT_KIND,
        lambda: recorder(attempt_record(event_kinds=("harness.inverse_started",))),
        "unsupported event kind in list",
    )
    expect_error(
        hc.UNSUPPORTED_EVENT_KIND,
        lambda: recorder(attempt_record(event_kinds=(7,))),
        "non-string event kind in list",
    )
    expect_error(
        hc.INVALID_EVENT_ORDER,
        lambda: recorder(attempt_record(event_kinds=(
            "harness.dispatched", "harness.dispatched"))),
        "duplicate event kind",
    )
    expect_error(
        hc.INVALID_EVENT_ORDER,
        lambda: recorder(attempt_record(event_kinds=(
            "harness.dispatched", "harness.prepared"))),
        "prepared after dispatched",
    )
    expect_error(
        hc.INVALID_EVENT_ORDER,
        lambda: recorder(attempt_record(event_kinds=(
            "harness.settled", "harness.dispatched"))),
        "dispatched after settled",
    )
    expect_error(
        hc.INVALID_EVENT_ORDER,
        lambda: recorder(attempt_record(event_kinds=(
            "harness.dispatched", "harness.settled", "harness.unknown"))),
        "two terminal events",
    )
    expect_error(
        hc.INVALID_PREPARED_FIELD,
        lambda: recorder.requests(record, include_prepared="yes"),
        "include_prepared not bool at call time",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.requests(record, start_entity_seq=-1),
        "negative start_entity_seq",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.requests(record, start_entity_seq="0"),
        "string start_entity_seq",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder("not-a-record"),
        "record not mapping for requests",
    )
    expect_error(
        hc.INVALID_RECORD_FIELD,
        lambda: recorder.request_for_event("harness.settled", record,
                                           expected_entity_seq=-1),
        "negative request_for_event sequence",
    )


# ---------------------------------------------------------------------------
# Gateway -> recorder chain
# ---------------------------------------------------------------------------


def test_gateway_recorder_chain() -> None:
    adapter = hc.HarnessDispatchAdapter()
    dispatch = adapter.adapt(make_step(), claim())
    inner = make_recorder(debt_id=DEBT_ID)
    capture = CaptureRecorder(inner)
    gateway, invoker, _ = make_gateway(
        invoker=FakeInvoker(response=encode_ok()), recorder=capture)
    result = gateway.send(start_owner(gateway), dispatch)
    check(result.disposition == "responded_ok", "recorded success disposition")
    check(result.residual_debt is None, "recorded success has no append debt")
    check(len(capture.records) == 1, "gateway calls the recorder once")
    record = capture.records[0]
    check(record["event_kinds"] == ("harness.dispatched", "harness.settled"),
          "success record event kinds")
    check(record["outcome"] == "succeeded", "success record outcome")
    check(record["request_digest"] == hp.request_digest(invoker.calls[0]),
          "record request digest matches the gateway request")
    check(record["input_digest"] == hp.input_digest(dispatch.input["input"]),
          "record input digest matches the adapted business input")
    chain = [parse_request(raw) for raw in capture.results[0]]
    check([request["event_kind"] for request in chain] == [
        "harness.prepared", "harness.dispatched", "harness.settled",
    ], "recorded success chain")
    check([request["expected_entity_seq"] for request in chain] == [0, 1, 2],
          "recorded success sequence")
    prepared = parse_payload(chain[0])
    check(prepared["contract_digest"] == OTHER_DIGEST, "recorded prepared contract digest")
    check(prepared["descriptor_digest"] == THIRD_DIGEST, "recorded prepared descriptor digest")
    check(prepared["budget_digest"] == DIGEST, "recorded prepared budget digest")
    check(prepared["state_revision"] == 0, "recorded prepared state revision")
    check(prepared["run_id"] == RUN_ID and prepared["driving_generation"] == 7,
          "recorded prepared run identity")
    check(prepared["episode_epoch"] == 3, "recorded prepared episode epoch")
    check(prepared["build_id"] == BUILD_ID, "recorded prepared build id")
    dispatched = parse_payload(chain[1])
    check(dispatched["execution_lane"] == "g5", "recorded dispatched lane")
    settled = parse_payload(chain[2])
    check(settled["outcome"] == "succeeded", "recorded settled outcome")
    check(settled["output_digest"] == hp.output_digest(OK_OUTPUT),
          "recorded settled output digest")
    check(settled["response_digest"] == record["response_digest"],
          "recorded settled response digest")

    # Failed response.
    fail_capture = CaptureRecorder(make_recorder(debt_id=DEBT_ID))
    fail_gateway, _, _ = make_gateway(
        invoker=FakeInvoker(response=encode_error("error", "handler_failed")),
        recorder=fail_capture,
    )
    fail_result = fail_gateway.send(start_owner(fail_gateway), dispatch)
    check(fail_result.disposition == "responded_error", "recorded failure disposition")
    check(fail_result.residual_debt is None, "recorded failure has no append debt")
    fail_chain = [parse_request(raw) for raw in fail_capture.results[0]]
    fail_settled = parse_payload(fail_chain[2])
    check(fail_settled["outcome"] == "failed", "recorded failed outcome")
    check(fail_settled["reason_code"] == "handler_failed", "recorded failed reason code")
    check("output_digest" not in fail_settled, "recorded failed has no output digest")

    # Unknown response.
    unknown_capture = CaptureRecorder(make_recorder(debt_id=DEBT_ID))
    unknown_gateway, _, _ = make_gateway(
        invoker=FakeInvoker(response=encode_error("unknown", "outcome_unknown")),
        recorder=unknown_capture,
    )
    unknown_result = unknown_gateway.send(start_owner(unknown_gateway), dispatch)
    check(unknown_result.disposition == "send_uncertain", "recorded unknown disposition")
    check(unknown_result.residual_debt == {"reason": "harness_unknown"},
          "recorded unknown keeps the gateway debt")
    unknown_chain = [parse_request(raw) for raw in unknown_capture.results[0]]
    check([request["event_kind"] for request in unknown_chain] == [
        "harness.prepared", "harness.dispatched", "harness.unknown",
    ], "recorded unknown chain")
    unknown_payload = parse_payload(unknown_chain[2])
    check(unknown_payload["reason_code"] == "outcome_unknown",
          "recorded unknown reason code")
    check(unknown_payload["debt_kind"] == "execution", "recorded unknown debt kind")
    check(unknown_payload["debt_id"] == DEBT_ID, "recorded unknown debt id")

    # Invoker exception -> prepared + unknown (no dispatched).
    exception_capture = CaptureRecorder(make_recorder(debt_id=DEBT_ID))
    exception_gateway, _, _ = make_gateway(
        invoker=FakeInvoker(handler=lambda raw: (_ for _ in ()).throw(RuntimeError("x"))),
        recorder=exception_capture,
    )
    exception_result = exception_gateway.send(start_owner(exception_gateway), dispatch)
    check(exception_result.disposition == "send_uncertain", "exception disposition")
    exception_chain = [parse_request(raw) for raw in exception_capture.results[0]]
    check([request["event_kind"] for request in exception_chain] == [
        "harness.prepared", "harness.unknown",
    ], "exception chain has no dispatched event")
    exception_payload = parse_payload(exception_chain[1])
    check(exception_payload["reason_code"] == "execution_uncertain",
          "exception unknown reason code")
    check(exception_payload["debt_kind"] == "execution",
          "exception unknown debt kind")

    # Pre-guest refusal -> prepared + settled (no dispatched).
    refusal_capture = CaptureRecorder(make_recorder(debt_id=DEBT_ID))
    refusal_gateway, _, _ = make_gateway(
        invoker=FakeInvoker(handler=lambda raw: (_ for _ in ()).throw(hg.G5NativeRefusal())),
        recorder=refusal_capture,
    )
    refusal_result = refusal_gateway.send(start_owner(refusal_gateway), dispatch)
    check(refusal_result.disposition == "responded_error", "refusal disposition")
    refusal_chain = [parse_request(raw) for raw in refusal_capture.results[0]]
    check([request["event_kind"] for request in refusal_chain] == [
        "harness.prepared", "harness.settled",
    ], "refusal chain has no dispatched event")
    refusal_payload = parse_payload(refusal_chain[1])
    check(refusal_payload["outcome"] == "failed", "refusal settled failed")
    check(refusal_payload["reason_code"] == "executor_unwired",
          "refusal settled reason code")

    # Missing debt_id fails closed: the gateway records append debt instead of
    # silently dropping the unknown event.
    missing_debt_capture = CaptureRecorder(make_recorder())
    missing_debt_gateway, _, _ = make_gateway(
        invoker=FakeInvoker(response=encode_error("unknown", "outcome_unknown")),
        recorder=missing_debt_capture,
    )
    missing_debt_result = missing_debt_gateway.send(
        start_owner(missing_debt_gateway), dispatch)
    check(missing_debt_result.disposition == "send_uncertain",
          "missing debt recorder keeps uncertain disposition")
    check(missing_debt_result.residual_debt == {"reason": "harness_event_append_failed"},
          "missing debt recorder adds append debt")
    check(len(missing_debt_capture.records) == 1,
          "gateway still calls the recorder once")
    check(missing_debt_capture.results == [],
          "missing debt recorder produced no request bytes")


# ---------------------------------------------------------------------------
# Import and modification discipline
# ---------------------------------------------------------------------------


def test_import_discipline() -> None:
    source = Path(hc.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "v29.runtime.worker",
        "v29.runtime.cordis_sql_driver",
        "import psycopg",
        "from psycopg",
        "import socket",
        "import sqlite3",
        "INSERT INTO",
        "UPDATE ",
        "DELETE FROM",
        "cursor",
        "connection",
    ):
        check(forbidden not in source, f"composition source has no forbidden token {forbidden!r}")
    check("from v29.runtime.gateway import GatewayDispatch" in source,
          "composition imports GatewayDispatch from the gateway")
    check("from v29.runtime import harness_protocol as hp" in source,
          "composition reuses harness_protocol validators")
    check("canonical_json_bytes" in source, "composition uses the canonical JSON encoder")
    check("class HarnessDispatchAdapter" in source, "adapter class present")
    check("class HarnessAttemptRecorder" in source, "recorder class present")

    worker_source = (ROOT / "v29/runtime/worker.py").read_text(encoding="utf-8")
    gateway_source = (ROOT / "v29/runtime/gateway.py").read_text(encoding="utf-8")
    harness_gateway_source = (ROOT / "v29/runtime/harness_gateway.py").read_text(encoding="utf-8")
    harness_protocol_source = (ROOT / "v29/runtime/harness_protocol.py").read_text(encoding="utf-8")
    driver_source = (ROOT / "v29/runtime/cordis_sql_driver.py").read_text(encoding="utf-8")
    for label, text in (
        ("worker", worker_source),
        ("gateway", gateway_source),
        ("harness_gateway", harness_gateway_source),
        ("harness_protocol", harness_protocol_source),
        ("cordis_sql_driver", driver_source),
    ):
        check("harness_composition" not in text,
              f"{label} was not modified to import the composition module")
    check("dispatch_context = dict(step.context)" in worker_source
          and "dispatch_context[name] = token[name]" in worker_source,
          "worker copies step context and adds the claim token")
    check("class GatewayDispatch" in gateway_source, "gateway dispatch type unchanged")
    check("class HarnessGateway" in harness_gateway_source, "harness gateway unchanged")
    check("harness_event_append" in harness_gateway_source,
          "harness gateway still documents the append boundary")
    check("from v29.runtime.gateway import" in worker_source,
          "worker still imports only the existing gateway boundary")
    check("from v29.runtime.gateway import" in harness_protocol_source,
          "protocol still imports the existing gateway result types")
    check("def _context" in driver_source, "driver context helper still present")
    check(hc.HarnessDispatchAdapter.__module__ == hc.__name__,
          "adapter class defined in the composition module")
    check(hc.HarnessAttemptRecorder.__module__ == hc.__name__,
          "recorder class defined in the composition module")


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


def main() -> int:
    test_surface()
    test_adapter_context_mapping()
    test_adapter_errors()
    test_adapter_input()
    test_gateway_send_chain()
    test_worker_wiring()
    test_recorder_constructor()
    test_recorder_prepared()
    test_recorder_dispatched()
    test_recorder_settled()
    test_recorder_unknown()
    test_recorder_requests()
    test_gateway_recorder_chain()
    test_import_discipline()
    if CASES < 80:
        raise AssertionError(f"expected at least 80 cases, got {CASES}")
    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
