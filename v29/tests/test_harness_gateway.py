#!/usr/bin/env python3
"""V29 G5H H2a-02 gate: HarnessGateway over G5 (tool_call only, unit tests).

Standalone pure-Python gate.  It uses fake invokers/connections and never
connects to PostgreSQL, a provider, or the network.  Run with:

    uv run --frozen python v29/tests/test_harness_gateway.py
"""
from __future__ import annotations

import base64
import json
import sys
import uuid
from collections import OrderedDict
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
from v29.runtime.worker import (  # noqa: E402
    DriverStep,
    RunObservation,
    RuntimeWorker,
    settlement_envelope,
)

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
    extra: Mapping[str, Any] | None = None,
) -> bytes:
    document: dict[str, Any] = {"v": 1, "disposition": "ok", "output": output}
    if usage is not None:
        document["usage"] = dict(usage)
    if extra:
        document.update(extra)
    return hp.encode_response(document, kind="dispatch")


def encode_error(
    disposition: str = "error",
    code: str = "handler_failed",
    *,
    usage: Mapping[str, int] | None = None,
    detail: str = "",
) -> bytes:
    document: dict[str, Any] = {
        "v": 1,
        "disposition": disposition,
        "error": {"code": code, "detail": detail},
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
    """Test recorder that supplies prepared identity material and delegates.

    The gateway treats the recorder as the builder for the prepared identity,
    so an executable test gateway needs the material a real
    ``HarnessAttemptRecorder`` carries.  Delegating through ``__wrapped__`` keeps
    the historical recorder arity (one or two positional arguments) visible to
    the gateway.
    """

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
        return self._builder.prepared_request(
            record, expected_entity_seq=expected_entity_seq,
        )

    def request_for_event(self, event_kind: str, record: Mapping[str, Any], *,
                          expected_entity_seq: int) -> bytes:
        return self._builder.request_for_event(
            event_kind, record, expected_entity_seq=expected_entity_seq,
        )

    def events(self, record: Mapping[str, Any], **kwargs: Any) -> Any:
        return self._builder.events(record, **kwargs)

    def requests(self, record: Mapping[str, Any], **kwargs: Any) -> Any:
        return self._builder.requests(record, **kwargs)

    def payload_for(self, event_kind: str, record: Mapping[str, Any]) -> Any:
        return self._builder.payload_for(event_kind, record)


def material_recorder(inner: Any) -> MaterialRecorder:
    return MaterialRecorder(inner)


class FakeAdmission:
    """Closed-decision admission double with optional committed replay facts."""

    def __init__(
        self,
        decision: str = "fresh",
        reason: str | None = None,
        *,
        fold: Mapping[str, Any] | None = None,
        terminal: Mapping[str, Any] | None = None,
        outcome: Any = None,
        rejection_detail: str | None = None,
        error: BaseException | None = None,
    ) -> None:
        self.decision = decision
        self.reason = reason
        self.fold = fold
        self.terminal = terminal
        self.outcome = outcome
        self.rejection_detail = rejection_detail
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.replay_calls: list[tuple[Any, ...]] = []

    def admit(self, record: Mapping[str, Any], prepared_request: Any, *,
              claim_owner: str | None = None) -> Any:
        self.calls.append({
            "record": record,
            "prepared_request": prepared_request,
            "claim_owner": claim_owner,
        })
        if self.error is not None:
            raise self.error
        return ha.AdmissionResult(
            decision=ha.AttemptDecision(self.decision),
            reason=self.reason,
            attempt_id=record.get("harness_attempt_id"),
            disposition="committed" if self.decision == "fresh" else "replay",
            fold=self.fold,
        )

    def read_terminal_payload(self, attempt_id: str) -> Any:
        self.replay_calls.append(("terminal", attempt_id))
        return self.terminal

    def read_committed_outcome(self, effect_id: str, attempt: int, fence: int,
                               terminal_payload: Any) -> Any:
        self.replay_calls.append(("outcome", effect_id, attempt, fence, terminal_payload))
        return self.outcome


class FakeCursor:
    def __init__(self, connection: "FakeConnection") -> None:
        self.connection = connection

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *exc_info: Any) -> bool:
        return False

    def execute(self, sql: str, params: Any = None) -> None:
        self.connection.statements.append((sql, params))
        if self.connection.execute_error is not None:
            raise self.connection.execute_error

    def fetchone(self) -> Any:
        if self.connection.fetch_error is not None:
            raise self.connection.fetch_error
        return self.connection.row


class FakeConnection:
    def __init__(
        self,
        row: Any = None,
        *,
        execute_error: BaseException | None = None,
        fetch_error: BaseException | None = None,
        commit_error: BaseException | None = None,
    ) -> None:
        self.row = row
        self.execute_error = execute_error
        self.fetch_error = fetch_error
        self.commit_error = commit_error
        self.statements: list[tuple[str, Any]] = []
        self.commits = 0

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def commit(self) -> None:
        if self.commit_error is not None:
            raise self.commit_error
        self.commits += 1


def make_config(
    *,
    invoker: Any = None,
    decoder: Any = None,
    recorder: Any = None,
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
        admission=admission,
        execution=execution,
    )


def make_gateway(**kwargs: Any) -> tuple[hg.HarnessGateway, FakeInvoker, RecordingDecoder, hg.HarnessGatewayConfig]:
    kwargs["recorder"] = material_recorder(kwargs.get("recorder"))
    if kwargs.get("admission") is None:
        kwargs["admission"] = FakeAdmission()
    config = make_config(**kwargs)
    if config.execution is None:
        config = replace(config, execution=hg.SingleShotExecution(config.invoker))
    invoker = config.invoker
    decoder = config.output_decoder
    assert callable(invoker)
    assert isinstance(decoder, RecordingDecoder)
    return hg.HarnessGateway(config), invoker, decoder, config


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


def decode_request(invoker: FakeInvoker, index: int = 0) -> dict[str, Any]:
    return hp.decode_request(invoker.calls[index])


def raise_error(exc: BaseException) -> Any:
    raise exc


def g5_ok_json(output: bytes = b"guest-output") -> bytes:
    return json.dumps(
        {
            "backend_pid": 42,
            "disposition": "ok",
            "entered": 1,
            "output_b64": base64.b64encode(output).decode("ascii"),
            "step_execution_id": STEP_ID,
        }
    ).encode("utf-8")


def g5_refused_json(reason: str = "executor_unwired", *, entered: int = 0) -> bytes:
    return json.dumps(
        {"disposition": "refused", "entered": entered, "reason_code": reason}
    ).encode("utf-8")


def g5_typed_json(outcome: str, reason: str = "fuel_exhausted", *, entered: int = 1) -> bytes:
    return json.dumps(
        {
            "disposition": "refused",
            "entered": entered,
            "outcome": outcome,
            "reason_code": reason,
            "step_execution_id": STEP_ID,
        }
    ).encode("utf-8")


# ---------------------------------------------------------------------------
# Surface and configuration
# ---------------------------------------------------------------------------


def test_contract_surface() -> None:
    check(hg.S1_PROFILE == "s1_wasm", "S1 profile constant")
    check(hg.S3_PROFILE == "s3_process", "S3 profile constant")
    check(hg.SUPPORTED_DISPATCH_KINDS == frozenset({"tool_call"}), "only tool_call is supported")
    check(hg.LISTENER_NOT_SUPPORTED_IN_H2A == "listener_not_supported_in_h2a",
          "listener rejection reason")
    check(hg.OPERATION_NOT_ALLOWED == "operation_not_allowed", "operation rejection reason")
    check(hg.HARNESS_EVENT_APPEND_FAILED == "harness_event_append_failed",
          "recording failure debt reason")
    check(set(hg.CLAIM_CONTEXT_FIELDS) == {
        "attempt", "fence", "owner", "episode_id", "fiber_id", "effect_id", "binding_digest",
    }, "claim context field set")
    check(hg.HARNESS_EVENT_KINDS == frozenset({
        "harness.dispatched", "harness.settled", "harness.unknown",
    }), "recorder event kind set")
    check(hg.G5_EXECUTE_SQL == "SELECT pgagent_wasm.execute_step(%s)", "G5 execute SQL")
    check(issubclass(hg.G5NativeRefusal, hg.G5InvocationError), "native refusal exception type")
    check(issubclass(hg.G5ExecutionFailure, hg.G5InvocationError), "execution failure exception type")
    check(issubclass(hg.G5InvalidOutput, hg.G5InvocationError), "invalid output exception type")
    check(issubclass(hg.G5KnownNotSent, hg.G5InvocationError), "not-sent exception type")
    for name in ("capabilities", "start", "send", "interrupt", "cleanup", "subscribe",
                 "status", "reconcile", "close"):
        check(callable(getattr(hg.HarnessGateway, name, None)), f"ProviderGateway method {name}")
    source = Path(hg.__file__).read_text(encoding="utf-8")
    for forbidden in ("import psycopg", "from psycopg", "import socket", "import requests",
                      "v29.runtime.worker", "INSERT INTO", "UPDATE ", "DELETE FROM"):
        check(forbidden not in source, f"gateway source has no forbidden dependency {forbidden!r}")
    check("pgagent_wasm.execute_step(%s)" in source, "gateway source contains G5 execute call")


def test_config_validation() -> None:
    source_budget = budget()
    config = make_config(budget_value=source_budget)
    source_budget["fuel"] = 1
    check(config.budget["fuel"] == 1_000_000, "config copies the budget mapping")
    check(config.profile == "s1_wasm", "config profile")
    check(config.admission_id == ADMISSION_ID, "config admission id")
    check(config.build_id == BUILD_ID, "config build id")
    check(config.logical_artifact_id == ARTIFACT_ID, "config logical artifact id")
    check(config.attempt_recorder is None, "recorder is optional")
    expect_raises(FrozenInstanceError, lambda: setattr(config, "profile", "s3_process"),
                  "config is frozen")
    expect_raises(ValueError, lambda: make_config(profile="s3_process"),
                  "config rejects S3 profile")
    expect_raises(ValueError, lambda: make_config(profile="wasm"),
                  "config rejects unknown profile")
    expect_raises(ValueError, lambda: make_config(budget_value="not-a-mapping"),
                  "config rejects non-mapping budget")
    for field_name in ("admission_id", "build_id", "logical_artifact_id"):
        expect_raises(ValueError, lambda f=field_name: make_config(**{f: "not-a-uuid"}),
                      f"config rejects malformed {field_name}")
        expect_raises(ValueError, lambda f=field_name: make_config(**{f: field_name.upper()}),
                      f"config rejects uppercase {field_name}")
    for label, bad_budget in (
        ("missing key", {k: v for k, v in DEFAULT_BUDGET.items() if k != "fuel"}),
        ("extra key", {**DEFAULT_BUDGET, "extra": 1}),
        ("depth zero", budget(depth=0)),
        ("depth two", budget(depth=2)),
        ("fuel zero", budget(fuel=0)),
        ("fuel over max", budget(fuel=1_000_000_001)),
        ("input zero", budget(input_bytes=0)),
        ("input over max", budget(input_bytes=1_048_577)),
        ("memory zero", budget(memory_bytes=0)),
        ("memory over max", budget(memory_bytes=16_777_217)),
        ("output zero", budget(output_bytes=0)),
        ("output over max", budget(output_bytes=1_048_577)),
        ("table over max", budget(table_elements=1_025)),
        ("bool value", budget(fuel=True)),
        ("negative value", budget(fuel=-1)),
        ("string value", budget(fuel="1")),
    ):
        expect_raises(ValueError, lambda b=bad_budget: make_config(budget_value=b),
                      f"config rejects budget {label}")
    expect_raises(ValueError, lambda: make_config(invoker=object()),
                  "config rejects non-callable invoker")
    expect_raises(ValueError, lambda: make_config(decoder=object()),
                  "config rejects non-callable output_decoder")
    expect_raises(ValueError, lambda: make_config(recorder=object()),
                  "config rejects non-callable attempt_recorder")


# ---------------------------------------------------------------------------
# start / profile / identity
# ---------------------------------------------------------------------------


def test_start_profile_and_identity() -> None:
    gateway, invoker, _, _ = make_gateway()
    fence = {"run_id": RUN_ID}
    catalog = {"run_id": RUN_ID, "profile": "s1_wasm"}
    owner = gateway.start("run-1", fence, catalog)
    check(isinstance(owner, ProviderOwner), "start returns ProviderOwner")
    check(owner.owner_key == "run-1", "owner key")
    check(owner.fence == fence and owner.fence is not fence, "fence copied")
    check(owner.catalog == catalog and owner.catalog is not catalog, "catalog copied")
    check(len(invoker.calls) == 0, "start does not invoke")
    check(len(gateway.started) == 1 and gateway.started[0] is owner,
          "start records started owner")
    default_owner = gateway.start("run-2", {"run_id": RUN_ID}, {"run_id": RUN_ID})
    check(default_owner.owner_key == "run-2", "start accepts missing profile as S1")
    nested_owner = gateway.start(
        "run-3", {}, {"harness": {"profile": "s1_wasm", "abi_version": hp.S1_ABI_VERSION}},
    )
    check(nested_owner.owner_key == "run-3", "start accepts nested S1 profile material")
    matching_owner = gateway.start(
        "run-4",
        {"admission_id": ADMISSION_ID, "build_id": BUILD_ID, "logical_artifact_id": ARTIFACT_ID},
        {"profile": "s1_wasm", "abi_version": hp.S1_ABI_VERSION,
         "admission_id": ADMISSION_ID, "build_id": BUILD_ID, "logical_artifact_id": ARTIFACT_ID},
    )
    check(matching_owner.owner_key == "run-4", "start accepts matching frozen identity")
    for label, bad_fence, bad_catalog in (
        ("catalog profile", {}, {"profile": "s3_process"}),
        ("fence profile", {"profile": "s3_process"}, {}),
        ("catalog harness profile", {}, {"harness_profile": "s3_process"}),
        ("nested harness profile", {}, {"harness": {"profile": "s3_process"}}),
        ("catalog ABI", {}, {"abi_version": hp.S3_ABI_VERSION}),
        ("fence ABI", {"abi_version": hp.S3_ABI_VERSION}, {}),
        ("nested ABI", {}, {"harness": {"abi_version": hp.S3_ABI_VERSION}}),
        ("admission mismatch", {}, {"admission_id": ARTIFACT_ID}),
        ("build mismatch", {}, {"build_id": ADMISSION_ID}),
        ("artifact mismatch", {}, {"logical_artifact_id": BUILD_ID}),
        ("fence build mismatch", {"build_id": ADMISSION_ID}, {}),
        ("nested build mismatch", {}, {"harness": {"build_id": ADMISSION_ID}}),
    ):
        expect_raises(
            ValueError,
            lambda f=bad_fence, c=bad_catalog: gateway.start("bad", f, c),
            f"start rejects {label}",
        )
    expect_raises(ValueError, lambda: gateway.start("", {}, {}), "start rejects empty owner key")
    expect_raises(ValueError, lambda: gateway.start(1, {}, {}), "start rejects non-str owner key")
    expect_raises(ValueError, lambda: gateway.start("x", [], {}), "start rejects non-mapping fence")
    expect_raises(ValueError, lambda: gateway.start("x", {}, []), "start rejects non-mapping catalog")
    # A fresh start clears statuses recorded for the same owner key.
    owner_a = start_owner(gateway, "reused")
    invoker.response = encode_ok()
    result = gateway.send(owner_a, dispatch())
    check(result.disposition == "responded_ok", "status seed send succeeds")
    check(gateway.status(owner_a, EFFECT_ID) == "found", "status seeded before restart")
    owner_b = start_owner(gateway, "reused")
    check(gateway.status(owner_b, EFFECT_ID) == "unknown", "restart clears prior status")
    check(gateway.status(owner_a, EFFECT_ID) == "unknown", "old owner object is no longer current")


# ---------------------------------------------------------------------------
# capabilities / lifecycle honesty
# ---------------------------------------------------------------------------


def test_capabilities_and_lifecycle() -> None:
    gateway, invoker, _, _ = make_gateway()
    caps = gateway.capabilities()
    check(caps.wasm is True, "capabilities wasm")
    check(caps.tool is True, "capabilities tool")
    check(caps.process is False, "capabilities process false")
    check(caps.model is False, "capabilities model false")
    check(caps.interrupt is False, "capabilities interrupt false")
    check(caps.subscribe is False, "capabilities subscribe false")
    check(caps.cleanup is True, "capabilities cleanup")
    check(caps.status is True, "capabilities status")
    check(caps.reconcile is True, "capabilities reconcile")
    mapping = caps.to_mapping()
    check(mapping["wasm"] is True and mapping["tool"] is True, "capabilities mapping true")
    check(mapping["process"] is False and mapping["subscribe"] is False
          and mapping["interrupt"] is False, "capabilities mapping false")

    owner = start_owner(gateway)
    check(gateway.status(owner, EFFECT_ID) == "unknown", "fresh status is unknown")
    check(gateway.status(owner, "missing") == "unknown", "unknown dispatch status")
    check(gateway.cleanup(owner) == {"state": "complete", "residual_debt": None},
          "started owner cleanup is complete")
    unknown_owner = ProviderOwner("not-started", {}, {})
    check(gateway.status(unknown_owner, EFFECT_ID) == "unknown", "unknown owner status")
    cleanup = gateway.cleanup(unknown_owner)
    check(cleanup["state"] == "unknown", "unknown owner cleanup is unknown")
    check(cleanup["residual_debt"] == {"reason": "owner_unknown"}, "unknown owner cleanup debt")
    reconcile = gateway.reconcile(owner, EFFECT_ID, {"late": "evidence"})
    check(reconcile.disposition == "send_uncertain", "reconcile returns send_uncertain")
    check(reconcile.cleanup == "unknown", "reconcile cleanup unknown")
    check(reconcile.residual_debt == {"reason": "reconcile_unavailable"},
          "reconcile returns debt")
    check(reconcile.value is None and reconcile.error is None, "reconcile fabricates nothing")
    check(len(invoker.calls) == 0, "reconcile does not invoke")
    interrupt = gateway.interrupt(owner, "request-key")
    check(interrupt["accepted"] is False, "interrupt not accepted")
    check(interrupt["reason"] == "interrupt_not_supported", "interrupt reason")
    check(gateway.subscribe(owner) == (), "subscribe is empty")
    gateway.close(owner)
    check(len(gateway.closed) == 1, "close records owner")
    check(gateway.status(owner, EFFECT_ID) == "unknown", "closed owner status unknown")
    check(gateway.cleanup(owner)["state"] == "unknown", "closed owner cleanup unknown")
    gateway.close(owner)
    check(len(gateway.closed) == 1, "close is idempotent")
    gateway.close(unknown_owner)
    check(len(gateway.closed) == 2, "close accepts unknown owner")
    check(len(invoker.calls) == 0, "lifecycle methods never invoke")


# ---------------------------------------------------------------------------
# tool_call success and request construction
# ---------------------------------------------------------------------------


def test_tool_call_ok_and_request() -> None:
    recorder = RecordingRecorder(result={"disposition": "committed"})
    invoker = FakeInvoker(response=encode_ok(usage={"fuel_consumed": 5, "wall_ms": 17}))
    decoder = RecordingDecoder()
    gateway, _, _, config = make_gateway(invoker=invoker, decoder=decoder, recorder=recorder)
    owner = start_owner(gateway)
    result = gateway.send(owner, dispatch())
    check(result.disposition == "responded_ok", "ok maps to responded_ok")
    check(result.value == {"status": "ok", "output": {"value": 1}}, "ok decodes business value")
    check(result.error is None, "ok has no error")
    check(result.cleanup == "complete", "ok cleanup complete")
    check(result.residual_debt is None, "ok has no debt")
    check(result.wall_ms == 17, "ok wall_ms from usage")
    check(len(invoker.calls) == 1, "invoker called once")
    check(len(decoder.calls) == 1, "decoder called once")
    check(decoder.calls[0] == ("tool.echo", OK_OUTPUT), "decoder receives key and output bytes")
    request = decode_request(invoker)
    check(request["v"] == 1, "request v=1")
    check(request["kind"] == "dispatch", "request kind dispatch")
    check("state" not in request, "request omits state in H2a")
    check(set(request) == hp.REQUEST_REQUIRED_KEYS, "request top-level key set")
    check(request["harness"] == {
        "logical_artifact_id": ARTIFACT_ID,
        "build_id": BUILD_ID,
        "abi_version": hp.S1_ABI_VERSION,
    }, "request harness identity")
    check(request["assoc"]["harness_attempt_id"] != "", "assoc has attempt id")
    check(request["assoc"]["effect_id"] == EFFECT_ID, "assoc effect id")
    check(request["assoc"]["episode_id"] == EPISODE_ID, "assoc episode id")
    check(request["assoc"]["fiber_id"] == FIBER_ID, "assoc fiber id")
    check(request["assoc"]["attempt"] == 2, "assoc attempt")
    check(request["assoc"]["fence"] == 1, "assoc fence")
    check("run_id" not in request["assoc"], "assoc omits run without context pair")
    check(request["call"] == {
        "key": "tool.echo", "op": "echo", "input": b"payload", "budget": config.budget,
    }, "call key/op/input/budget")
    check(request["expect"] == {"output_schema_version": 1}, "expect output schema version")
    check(owner.owner_key == "run-1", "owner key retained")
    check(gateway.status(owner, EFFECT_ID) == "found", "status found after definite result")
    check(len(recorder.calls) == 1, "recorder called once")
    record = recorder.calls[0][0]
    check(record["event_kind"] == "harness.settled", "success recorder event kind")
    check(record["event_kinds"] == ("harness.dispatched", "harness.settled"),
          "success recorder event sequence")
    check(record["outcome"] == "succeeded", "success recorder outcome")
    check(record["disposition"] == "responded_ok", "success recorder disposition")
    check(record["execution_lane"] == "g5", "success recorder execution lane")
    check(record["executed"] is True, "success recorder executed")
    check(record["request_digest"] == hp.request_digest(invoker.calls[0]),
          "recorder request digest")
    check(record["input_digest"] == hp.input_digest(b"payload"), "recorder input digest")
    check(record["output_digest"] == hp.output_digest(OK_OUTPUT), "recorder output digest")
    check(record["response_digest"] == hp.response_digest(invoker.response),
          "recorder response digest")
    check(record["binding_digest"] == DIGEST, "recorder binding digest")
    check(record["harness_attempt_id"] == request["assoc"]["harness_attempt_id"],
          "recorder attempt id")
    check(record["effect_id"] == EFFECT_ID and record["fiber_id"] == FIBER_ID
          and record["episode_id"] == EPISODE_ID, "recorder identity fields")
    check(record["attempt"] == 2 and record["fence"] == 1 and record["owner"] == "worker-1",
          "recorder claim fields")
    check(record["profile"] == "s1_wasm" and record["build_id"] == BUILD_ID
          and record["logical_artifact_id"] == ARTIFACT_ID
          and record["abi_version"] == hp.S1_ABI_VERSION, "recorder artifact fields")
    check(record["call_key"] == "tool.echo" and record["call_op"] == "echo",
          "recorder call fields")
    check(record["error"] is None and record["residual_debt"] is None,
          "recorder success error/debt")
    check(record["g5_reason_code"] is None and record["g5_outcome"] is None,
          "recorder no G5 failure fields")
    check(record["reason_code"] is None and record["debt_kind"] is None
          and record["audit_only"] is False, "recorder success event fields")
    check("run_id" not in record, "recorder omits absent run")

    # Usage-less success has zero wall_ms.
    invoker2 = FakeInvoker(response=encode_ok())
    gateway2, _, _, _ = make_gateway(invoker=invoker2)
    result2 = gateway2.send(start_owner(gateway2), dispatch())
    check(result2.disposition == "responded_ok" and result2.wall_ms == 0,
          "ok without usage has wall_ms 0")

    # Bytearray/memoryview inputs are normalized to bytes.
    for raw_input in (bytearray(b"abc"), memoryview(b"abc")):
        invoker3 = FakeInvoker(response=encode_ok())
        gateway3, _, _, _ = make_gateway(invoker=invoker3)
        gateway3.send(start_owner(gateway3), dispatch(input_value={
            "key": "tool.echo", "op": "echo", "input": raw_input,
        }))
        check(decode_request(invoker3)["call"]["input"] == b"abc",
              f"input {type(raw_input).__name__} normalized")

    # Explicit harness_attempt_id is honoured.
    invoker4 = FakeInvoker(response=encode_ok())
    gateway4, _, _, _ = make_gateway(invoker=invoker4)
    gateway4.send(start_owner(gateway4), dispatch(context_value=context(
        harness_attempt_id=ATTEMPT_ID,
    )))
    check(decode_request(invoker4)["assoc"]["harness_attempt_id"] == ATTEMPT_ID,
          "explicit harness_attempt_id honoured")

    # Derived attempt id is stable for one claim and changes across attempts.
    invoker5 = FakeInvoker(response=encode_ok())
    gateway5, _, _, _ = make_gateway(invoker=invoker5)
    owner5 = start_owner(gateway5)
    gateway5.send(owner5, dispatch())
    gateway5.send(owner5, dispatch())
    first_id = decode_request(invoker5, 0)["assoc"]["harness_attempt_id"]
    second_id = decode_request(invoker5, 1)["assoc"]["harness_attempt_id"]
    check(first_id == second_id, "derived attempt id is stable")
    check(str(uuid.UUID(first_id)) == first_id, "derived attempt id is canonical UUID")
    gateway5.send(owner5, dispatch(context_value=context(attempt=3)))
    third_id = decode_request(invoker5, 2)["assoc"]["harness_attempt_id"]
    check(third_id != first_id, "derived attempt id changes with attempt")

    # Optional run_id/generation pair and episode_epoch are carried.
    recorder6 = RecordingRecorder()
    invoker6 = FakeInvoker(response=encode_ok())
    gateway6, _, _, _ = make_gateway(invoker=invoker6, recorder=recorder6)
    gateway6.send(start_owner(gateway6), dispatch(context_value=context(
        run_id=RUN_ID, generation=4, episode_epoch=9,
    )))
    request6 = decode_request(invoker6)
    check(request6["assoc"]["run_id"] == RUN_ID and request6["assoc"]["generation"] == 4,
          "run_id/generation pair in assoc")
    record6 = recorder6.calls[0][0]
    check(record6["run_id"] == RUN_ID and record6["driving_generation"] == 4,
          "recorder run fields")
    check(record6["episode_epoch"] == 9, "recorder episode epoch")

    # Decoder may return any Mapping and is converted to a plain dict.
    ordered = OrderedDict([("status", "ok"), ("output", {"v": 2})])
    invoker7 = FakeInvoker(response=encode_ok())
    gateway7, _, _, _ = make_gateway(
        invoker=invoker7, decoder=RecordingDecoder(lambda key, data: ordered),
    )
    result7 = gateway7.send(start_owner(gateway7), dispatch())
    check(type(result7.value) is dict and result7.value == dict(ordered),
          "mapping decoder result normalized to dict")


# ---------------------------------------------------------------------------
# Four guest dispositions -> V25 labels
# ---------------------------------------------------------------------------


def test_four_dispositions() -> None:
    # ok -> responded_ok (also covered above)
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_ok", "ok -> responded_ok")
    check(result.value is not None and not isinstance(result.value, (bytes, bytearray)),
          "ok value is decoded, never raw bytes")

    # error -> responded_error
    for code in ("invalid_input", "invalid_state", "handler_failed"):
        invoker = FakeInvoker(response=encode_error("error", code, usage={"fuel_consumed": 1, "wall_ms": 3}))
        decoder = RecordingDecoder()
        gateway, _, _, _ = make_gateway(invoker=invoker, decoder=decoder)
        result = gateway.send(start_owner(gateway), dispatch())
        check(result.disposition == "responded_error", f"error {code} -> responded_error")
        check(result.error == {"code": code}, f"error {code} code preserved")
        check(result.value is None, f"error {code} has no fabricated value")
        check(result.cleanup == "complete", f"error {code} cleanup complete")
        check(result.wall_ms == 3, f"error {code} wall_ms")
        check(len(decoder.calls) == 0, f"error {code} does not call decoder")

    # refused -> responded_error
    for code in ("unsupported_operation", "unsupported_schema", "state_required", "operation_refused"):
        invoker = FakeInvoker(response=encode_error("refused", code))
        decoder = RecordingDecoder()
        gateway, _, _, _ = make_gateway(invoker=invoker, decoder=decoder)
        result = gateway.send(start_owner(gateway), dispatch())
        check(result.disposition == "responded_error", f"refused {code} -> responded_error")
        check(result.error == {"code": code}, f"refused {code} code preserved")
        check(result.value is None, f"refused {code} has no value")
        check(len(decoder.calls) == 0, f"refused {code} does not call decoder")

    # unknown -> send_uncertain with debt
    for code in ("outcome_unknown", "result_unavailable"):
        invoker = FakeInvoker(response=encode_error("unknown", code, usage={"fuel_consumed": 2, "wall_ms": 11}))
        decoder = RecordingDecoder()
        recorder = RecordingRecorder()
        gateway, _, _, _ = make_gateway(invoker=invoker, decoder=decoder, recorder=recorder)
        owner = start_owner(gateway)
        result = gateway.send(owner, dispatch())
        check(result.disposition == "send_uncertain", f"unknown {code} -> send_uncertain")
        check(result.error is None, f"unknown {code} has no error")
        check(result.value is None, f"unknown {code} has no value")
        check(result.cleanup == "unknown", f"unknown {code} cleanup unknown")
        check(result.residual_debt == {"reason": "harness_unknown"},
              f"unknown {code} debt")
        check(result.wall_ms == 11, f"unknown {code} wall_ms")
        check(len(decoder.calls) == 0, f"unknown {code} does not call decoder")
        check(gateway.status(owner, EFFECT_ID) == "unknown",
              f"unknown {code} status stays unknown")
        check(len(recorder.calls) == 1, f"unknown {code} recorder called once")
        record = recorder.calls[0][0]
        check(record["event_kind"] == "harness.unknown", f"unknown {code} event kind")
        check(record["event_kinds"] == ("harness.dispatched", "harness.unknown"),
              f"unknown {code} event sequence")
        check(record["outcome"] == "unknown", f"unknown {code} recorder outcome")
        check(record["residual_debt"] == {"reason": "harness_unknown"},
              f"unknown {code} recorder debt")
        check(record["reason_code"] == code, f"unknown {code} recorder reason code")
        check(record["debt_kind"] == "execution", f"unknown {code} recorder debt kind")


# ---------------------------------------------------------------------------
# Rejected routes
# ---------------------------------------------------------------------------


def test_listener_and_model_rejection() -> None:
    invoker = FakeInvoker(response=encode_ok())
    decoder = RecordingDecoder()
    recorder = RecordingRecorder()
    gateway, _, _, _ = make_gateway(invoker=invoker, decoder=decoder, recorder=recorder)
    owner = start_owner(gateway)
    for label, kind in (
        ("listener", "listener_call"),
        ("model", "model_call"),
        ("barrier", "barrier"),
        ("empty", ""),
        ("none", None),
        ("integer", 7),
    ):
        result = gateway.send(owner, dispatch(kind=kind))
        expected = (
            hg.LISTENER_NOT_SUPPORTED_IN_H2A if kind == "listener_call"
            else hg.OPERATION_NOT_ALLOWED
        )
        check(result.disposition == "responded_error", f"{label} rejected as error")
        check(result.error == {"code": expected}, f"{label} rejection code")
        check(result.value is None and result.residual_debt is None, f"{label} rejection shape")
        check(result.cleanup == "complete", f"{label} rejection cleanup")
    check(len(invoker.calls) == 0, "rejected routes never invoke G5")
    check(len(decoder.calls) == 0, "rejected routes never decode")
    check(len(recorder.calls) == 0, "rejected routes never record events")
    check(gateway.status(owner, EFFECT_ID) == "unknown", "rejected routes record no status")
    # listener rejection is independent of claim context validity
    for ctx in (None, {}, context()):
        result = gateway.send(owner, dispatch(kind="listener_call", context_value=ctx))
        check(result.error == {"code": "listener_not_supported_in_h2a"},
              "listener rejection regardless of context")
    check(len(invoker.calls) == 0 and len(recorder.calls) == 0,
          "listener rejection remains zero-execution")


# ---------------------------------------------------------------------------
# Claim context validation
# ---------------------------------------------------------------------------


def test_claim_context_validation() -> None:
    invoker = FakeInvoker(response=encode_ok())
    recorder = RecordingRecorder()
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    for field_name in hg.CLAIM_CONTEXT_FIELDS:
        result = gateway.send(owner, dispatch(context_value=context(**{field_name: _ABSENT})))
        check(result.disposition == "responded_error", f"missing {field_name} rejected")
        check(result.error == {"code": "stale_claim"}, f"missing {field_name} -> stale_claim")
    check(len(invoker.calls) == 0, "missing claim fields never invoke")
    check(len(recorder.calls) == 0, "missing claim fields never record")

    for label, bad_ctx in (
        ("none context", None),
        ("list context", []),
        ("string context", "context"),
    ):
        result = gateway.send(owner, dispatch(context_value=bad_ctx))
        check(result.error == {"code": "stale_claim"}, f"{label} -> stale_claim")

    for label, overrides in (
        ("attempt zero", {"attempt": 0}),
        ("attempt negative", {"attempt": -1}),
        ("attempt bool", {"attempt": True}),
        ("attempt string", {"attempt": "2"}),
        ("attempt float", {"attempt": 2.0}),
        ("attempt over uint53", {"attempt": hp.UINT53_MAX + 1}),
        ("fence negative", {"fence": -1}),
        ("fence bool", {"fence": True}),
        ("fence string", {"fence": "1"}),
        ("fence over attempt", {"fence": 3, "attempt": 2}),
        ("owner empty", {"owner": ""}),
        ("owner too long", {"owner": "x" * 64}),
        ("owner non-str", {"owner": 123}),
        ("episode uppercase", {"episode_id": EPISODE_ID.upper()}),
        ("episode malformed", {"episode_id": "not-a-uuid"}),
        ("fiber malformed", {"fiber_id": "not-a-uuid"}),
        ("effect malformed", {"effect_id": "not-a-uuid"}),
        ("effect zero uuid", {"effect_id": hp.ZERO_UUID}),
        ("binding short", {"binding_digest": "abcd"}),
        ("binding uppercase", {"binding_digest": DIGEST.upper()}),
        ("binding non-str", {"binding_digest": 123}),
        ("effect mismatch", {"effect_id": ATTEMPT_ID}),
        ("run without generation", {"run_id": RUN_ID}),
        ("generation without run", {"generation": 1}),
        ("run mismatch", {"run_id": ATTEMPT_ID, "generation": 1}),
        ("run malformed", {"run_id": "bad", "generation": 1}),
        ("generation negative", {"run_id": RUN_ID, "generation": -1}),
        ("generation bool", {"run_id": RUN_ID, "generation": True}),
        ("explicit attempt id malformed", {"harness_attempt_id": "bad"}),
        ("episode epoch zero", {"episode_epoch": 0}),
        ("episode epoch string", {"episode_epoch": "9"}),
        ("pre-boundary flag non-bool", {"pre_boundary_not_sent": 1}),
    ):
        result = gateway.send(owner, dispatch(context_value=context(**overrides)))
        check(result.error == {"code": "stale_claim"}, f"invalid claim {label} -> stale_claim")
    check(len(invoker.calls) == 0, "invalid claim contexts never invoke")
    check(len(recorder.calls) == 0, "invalid claim contexts never record")

    # Valid boundary values.
    invoker_valid = FakeInvoker(response=encode_ok())
    gateway_valid, _, _, _ = make_gateway(invoker=invoker_valid)
    owner_valid = start_owner(gateway_valid)
    result = gateway_valid.send(owner_valid, dispatch(context_value=context(
        attempt=5, fence=5, owner="x" * 63, episode_epoch=1,
        run_id=RUN_ID, generation=0, harness_attempt_id=ATTEMPT_ID,
    )))
    check(result.disposition == "responded_ok", "valid boundary claim accepted")
    request = decode_request(invoker_valid)
    check(request["assoc"]["attempt"] == 5 and request["assoc"]["fence"] == 5,
          "boundary attempt/fence passed through")
    check(request["assoc"]["run_id"] == RUN_ID and request["assoc"]["generation"] == 0,
          "boundary run pair passed through")
    check(request["assoc"]["harness_attempt_id"] == ATTEMPT_ID,
          "boundary explicit attempt id passed through")

    # Extra context fields are allowed (existing driver context shape).
    result = gateway_valid.send(owner_valid, dispatch(context_value=context(
        run_input={"text": "x"}, pending_steer=None, history=[],
    )))
    check(result.disposition == "responded_ok", "extra context fields allowed")

    # Owner fence consistency is checked when the owner carries attempt/fence.
    invoker_owner = FakeInvoker(response=encode_ok())
    gateway_owner, _, _, _ = make_gateway(invoker=invoker_owner)
    owner_ok = gateway_owner.start("run-fence", {"attempt": 2, "fence": 1}, {})
    result = gateway_owner.send(owner_ok, dispatch())
    check(result.disposition == "responded_ok", "matching owner fence accepted")
    owner_bad = gateway_owner.start("run-bad-fence", {"attempt": 3, "fence": 1}, {})
    result = gateway_owner.send(owner_bad, dispatch())
    check(result.error == {"code": "stale_claim"}, "owner fence attempt mismatch -> stale_claim")
    owner_bad2 = gateway_owner.start("run-bad-fence2", {"attempt": 2, "fence": 0}, {})
    result = gateway_owner.send(owner_bad2, dispatch())
    check(result.error == {"code": "stale_claim"}, "owner fence mismatch -> stale_claim")
    owner_bad3 = gateway_owner.start("run-bad-run", {"run_id": ATTEMPT_ID}, {})
    result = gateway_owner.send(owner_bad3, dispatch(context_value=context(
        run_id=RUN_ID, generation=0,
    )))
    check(result.error == {"code": "stale_claim"}, "owner fence run mismatch -> stale_claim")

    # Trusted pre-boundary negative evidence is passed through honestly.
    invoker_not_sent = FakeInvoker(response=encode_ok())
    recorder_not_sent = RecordingRecorder()
    gateway_not_sent, _, _, _ = make_gateway(
        invoker=invoker_not_sent, recorder=recorder_not_sent,
    )
    owner_not_sent = start_owner(gateway_not_sent)
    result = gateway_not_sent.send(owner_not_sent, dispatch(context_value=context(
        pre_boundary_not_sent=True,
    )))
    check(result.disposition == "known_not_sent", "trusted pre-boundary -> known_not_sent")
    check(result.cleanup == "complete" and result.value is None and result.error is None,
          "known_not_sent shape")
    check(len(invoker_not_sent.calls) == 0, "known_not_sent never invokes")
    check(len(recorder_not_sent.calls) == 0, "known_not_sent writes no attempt event")
    check(gateway_not_sent.status(owner_not_sent, EFFECT_ID) == "known_not_sent",
          "known_not_sent status recorded")


# ---------------------------------------------------------------------------
# Request building / budget passing
# ---------------------------------------------------------------------------


def test_request_building_and_budget() -> None:
    invoker = FakeInvoker(response=encode_ok())
    recorder = RecordingRecorder()
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    for label, bad_input, expected_code in (
        ("not mapping", b"bytes", "invalid_input"),
        ("missing key", {"op": "echo", "input": b"x"}, "invalid_type"),
        ("missing op", {"key": "tool.echo", "input": b"x"}, "invalid_type"),
        ("missing input", {"key": "tool.echo", "op": "echo"}, "invalid_type"),
        ("key empty", {"key": "", "op": "echo", "input": b"x"}, "invalid_value"),
        ("key whitespace", {"key": " tool.echo", "op": "echo", "input": b"x"}, "invalid_value"),
        ("key control", {"key": "tool\x00echo", "op": "echo", "input": b"x"}, "invalid_value"),
        ("key too long", {"key": "k" * 257, "op": "echo", "input": b"x"}, "invalid_value"),
        ("op empty", {"key": "tool.echo", "op": "", "input": b"x"}, "invalid_value"),
        ("op too long", {"key": "tool.echo", "op": "o" * 129, "input": b"x"}, "invalid_value"),
        ("op non-str", {"key": "tool.echo", "op": 1, "input": b"x"}, "invalid_type"),
        ("input str", {"key": "tool.echo", "op": "echo", "input": "text"}, "invalid_type"),
        ("input dict", {"key": "tool.echo", "op": "echo", "input": {"a": 1}}, "invalid_type"),
        ("input none", {"key": "tool.echo", "op": "echo", "input": None}, "invalid_type"),
        ("input int", {"key": "tool.echo", "op": "echo", "input": 1}, "invalid_type"),
    ):
        result = gateway.send(owner, dispatch(input_value=bad_input))
        check(result.disposition == "responded_error", f"request {label} rejected")
        check(result.error == {"code": expected_code}, f"request {label} code {expected_code}")
    check(len(invoker.calls) == 0, "invalid requests never invoke")
    check(len(recorder.calls) == 0, "invalid requests never record")

    # Input larger than budget.input_bytes is rejected before execution.
    small_budget = budget(input_bytes=32)
    invoker_small = FakeInvoker(response=encode_ok())
    gateway_small, _, _, _ = make_gateway(invoker=invoker_small, budget_value=small_budget)
    result = gateway_small.send(start_owner(gateway_small), dispatch(
        input_value={"key": "tool.echo", "op": "echo", "input": b"x" * 64},
    ))
    check(result.disposition == "responded_error" and result.error == {"code": "input_too_large"},
          "oversized call input rejected")
    check(len(invoker_small.calls) == 0, "oversized input never invokes")

    # Full request larger than input_bytes is also rejected.
    tiny_budget = budget(input_bytes=8)
    invoker_tiny = FakeInvoker(response=encode_ok())
    gateway_tiny, _, _, _ = make_gateway(invoker=invoker_tiny, budget_value=tiny_budget)
    result = gateway_tiny.send(start_owner(gateway_tiny), dispatch())
    check(result.disposition == "responded_error" and result.error == {"code": "input_too_large"},
          "oversized full request rejected")
    check(len(invoker_tiny.calls) == 0, "oversized full request never invokes")

    # Custom budget is passed to the request; guest cannot widen it.
    custom_budget = budget(fuel=777, memory_bytes=4096, output_bytes=2048, table_elements=7)
    invoker_custom = FakeInvoker(response=encode_ok())
    gateway_custom, _, _, _ = make_gateway(
        invoker=invoker_custom, budget_value=custom_budget,
    )
    result = gateway_custom.send(start_owner(gateway_custom), dispatch(input_value={
        "key": "tool.echo", "op": "echo", "input": b"x",
        "budget": {"fuel": 1_000_000_000, "depth": 1},
    }))
    check(result.disposition == "responded_ok", "custom budget send succeeds")
    request = decode_request(invoker_custom)
    check(request["call"]["budget"] == custom_budget, "configured budget passed through")
    check(request["call"]["budget"]["fuel"] == 777, "guest budget override ignored")
    check(set(request["call"]["budget"]) == hp.BUDGET_KEYS, "request budget exact keys")

    # Extra dispatch.input keys are ignored.
    invoker_extra = FakeInvoker(response=encode_ok())
    gateway_extra, _, _, _ = make_gateway(invoker=invoker_extra)
    gateway_extra.send(start_owner(gateway_extra), dispatch(input_value={
        "key": "tool.echo", "op": "echo", "input": b"x", "args": {"ignored": True},
        "call_id": "call-1",
    }))
    check(decode_request(invoker_extra)["call"]["key"] == "tool.echo",
          "extra dispatch input ignored")

    # Zero-length input is valid.
    invoker_empty = FakeInvoker(response=encode_ok())
    gateway_empty, _, _, _ = make_gateway(invoker=invoker_empty)
    gateway_empty.send(start_owner(gateway_empty), dispatch(input_value={
        "key": "tool.echo", "op": "echo", "input": b"",
    }))
    check(decode_request(invoker_empty)["call"]["input"] == b"", "empty input accepted")


# ---------------------------------------------------------------------------
# Invoker exceptions / G5 refusals
# ---------------------------------------------------------------------------


def test_invoker_exceptions_and_g5_refusals() -> None:
    # Plain exceptions -> send_uncertain + debt, no retry.
    for exc in (RuntimeError("boom"), ValueError("bad"), KeyError("missing")):
        invoker = FakeInvoker(handler=lambda request_bytes, e=exc: raise_error(e))
        recorder = RecordingRecorder()
        gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
        owner = start_owner(gateway)
        result = gateway.send(owner, dispatch())
        check(result.disposition == "send_uncertain", f"{type(exc).__name__} -> send_uncertain")
        check(result.error is None and result.value is None, f"{type(exc).__name__} no error/value")
        check(result.cleanup == "unknown", f"{type(exc).__name__} cleanup unknown")
        check(result.residual_debt == {
            "reason": "send_exception", "error_type": type(exc).__name__,
        }, f"{type(exc).__name__} debt")
        check(len(invoker.calls) == 1, f"{type(exc).__name__} no retry")
        check(gateway.status(owner, EFFECT_ID) == "unknown",
              f"{type(exc).__name__} status unknown")
        check(len(recorder.calls) == 1, f"{type(exc).__name__} recorder called once")
        record = recorder.calls[0][0]
        check(record["event_kind"] == "harness.unknown", f"{type(exc).__name__} event kind")
        check(record["event_kinds"] == ("harness.unknown",), f"{type(exc).__name__} event sequence")
        check(record["executed"] is False, f"{type(exc).__name__} executed false")
        check(record["outcome"] == "unknown", f"{type(exc).__name__} recorder outcome")
        check(record["reason_code"] == "execution_uncertain",
              f"{type(exc).__name__} recorder reason code")
        check(record["debt_kind"] == "execution", f"{type(exc).__name__} recorder debt kind")
        check(record["response"] is None, f"{type(exc).__name__} no fabricated response")

    # Non-deterministic G5InvocationError -> send_uncertain.
    invoker = FakeInvoker(handler=lambda request_bytes: raise_error(
        hg.G5InvocationError("internal_error", reason_code="invalid_public_json"),
    ))
    gateway, _, _, _ = make_gateway(invoker=invoker)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "send_uncertain", "G5InvocationError -> send_uncertain")
    check(result.residual_debt == {
        "reason": "send_exception", "error_type": "G5InvocationError",
    }, "G5InvocationError debt")

    # Deterministic non-refusal codes map to responded_error.
    for code in ("executor_unwired", "guest_trap", "guest_denied", "guest_error", "invalid_response"):
        invoker = FakeInvoker(handler=lambda request_bytes, c=code: raise_error(
            hg.G5InvocationError(c, deterministic=True),
        ))
        gateway, _, _, _ = make_gateway(invoker=invoker)
        result = gateway.send(start_owner(gateway), dispatch())
        check(result.disposition == "responded_error", f"deterministic {code} -> responded_error")
        check(result.error == {"code": code}, f"deterministic {code} code")
        check(result.cleanup == "complete", f"deterministic {code} cleanup")

    # G5KnownNotSent -> known_not_sent with no recorder call.
    invoker = FakeInvoker(handler=lambda request_bytes: raise_error(
        hg.G5KnownNotSent(reason_code="pre_boundary"),
    ))
    recorder = RecordingRecorder()
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    result = gateway.send(owner, dispatch())
    check(result.disposition == "known_not_sent", "G5KnownNotSent -> known_not_sent")
    check(result.cleanup == "complete" and result.value is None and result.error is None,
          "G5KnownNotSent shape")
    check(len(invoker.calls) == 1, "G5KnownNotSent invoked once")
    check(len(recorder.calls) == 0, "G5KnownNotSent writes no event")
    check(gateway.status(owner, EFFECT_ID) == "known_not_sent",
          "G5KnownNotSent status recorded")

    # Typed known_not_sent G5InvocationError is also passed through honestly.
    invoker = FakeInvoker(handler=lambda request_bytes: raise_error(
        hg.G5InvocationError("known_not_sent", deterministic=True),
    ))
    recorder = RecordingRecorder()
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    result = gateway.send(owner, dispatch())
    check(result.disposition == "known_not_sent", "typed known_not_sent error")
    check(len(recorder.calls) == 0, "typed known_not_sent writes no event")
    check(gateway.status(owner, EFFECT_ID) == "known_not_sent",
          "typed known_not_sent status")

    # G5NativeRefusal -> responded_error executor_unwired.
    invoker = FakeInvoker(handler=lambda request_bytes: raise_error(
        hg.G5NativeRefusal(reason_code="catalog_conflict", entered=0, step_execution_id=None),
    ))
    recorder = RecordingRecorder()
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    result = gateway.send(owner, dispatch())
    check(result.disposition == "responded_error", "native refusal -> responded_error")
    check(result.error == {"code": "executor_unwired"}, "native refusal public code")
    check(result.cleanup == "complete" and result.value is None, "native refusal shape")
    record = recorder.calls[0][0]
    check(record["event_kind"] == "harness.settled", "native refusal event kind")
    check(record["event_kinds"] == ("harness.settled",), "native refusal event sequence")
    check(record["executed"] is False, "native refusal not executed")
    check(record["g5_reason_code"] == "catalog_conflict", "native refusal diagnostic reason")
    check(record["reason_code"] == "executor_unwired", "native refusal event reason code")
    check(gateway.status(owner, EFFECT_ID) == "found", "native refusal status found")

    # G5ExecutionFailure trap/denied.
    for outcome, code, entered, events, executed in (
        ("trap", "guest_trap", 1, ("harness.dispatched", "harness.settled"), True),
        ("denied", "guest_denied", 0, ("harness.settled",), False),
        ("trap", "guest_trap", None, ("harness.dispatched", "harness.settled"), True),
    ):
        invoker = FakeInvoker(handler=lambda request_bytes, o=outcome, c=code, e=entered: raise_error(
            hg.G5ExecutionFailure(
                c, reason_code="fuel_exhausted", outcome=o, entered=e,
                step_execution_id=STEP_ID,
            )
        ))
        recorder = RecordingRecorder()
        gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
        owner = start_owner(gateway)
        result = gateway.send(owner, dispatch())
        check(result.disposition == "responded_error", f"{code} -> responded_error")
        check(result.error == {"code": code}, f"{code} error code")
        check(result.cleanup == "complete", f"{code} cleanup")
        record = recorder.calls[0][0]
        check(record["event_kinds"] == events, f"{code} event sequence")
        check(record["executed"] is executed, f"{code} executed flag")
        check(record["g5_outcome"] == outcome, f"{code} g5 outcome")
        check(record["g5_reason_code"] == "fuel_exhausted", f"{code} g5 reason")
        check(record["step_execution_id"] == STEP_ID, f"{code} step id")
        check(gateway.status(owner, EFFECT_ID) == "found", f"{code} status found")

    # G5InvalidOutput -> responded_error invalid_response.
    invoker = FakeInvoker(handler=lambda request_bytes: raise_error(
        hg.G5InvalidOutput(reason_code="output_missing", step_execution_id=STEP_ID),
    ))
    recorder = RecordingRecorder()
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_error", "G5InvalidOutput -> responded_error")
    check(result.error == {"code": "invalid_response"}, "G5InvalidOutput code")
    record = recorder.calls[0][0]
    check(record["event_kinds"] == ("harness.dispatched", "harness.settled"),
          "G5InvalidOutput event sequence")
    check(record["executed"] is True, "G5InvalidOutput executed")
    check(record["step_execution_id"] == STEP_ID, "G5InvalidOutput step id")


# ---------------------------------------------------------------------------
# Invalid response bytes and output decoder failures
# ---------------------------------------------------------------------------


def test_invalid_responses_and_decoder() -> None:
    invalid_payloads: list[tuple[str, Any]] = [
        ("empty bytes", b""),
        ("zero byte", b"\x00"),
        ("ff byte", b"\xff"),
        ("not cbor", b"not-cbor"),
        ("cbor integer", hp.encode_cbor(1)),
        ("cbor list", hp.encode_cbor([1, 2])),
        ("cbor empty map", hp.encode_cbor({})),
        ("cbor wrong version", hp.encode_cbor({"v": 2, "disposition": "ok", "output": b""})),
        ("cbor unknown field", hp.encode_cbor({
            "v": 1, "disposition": "ok", "output": b"", "extra": 1,
        })),
        ("ok without output", hp.encode_cbor({"v": 1, "disposition": "ok"})),
        ("ok with error", hp.encode_cbor({
            "v": 1, "disposition": "ok", "output": b"",
            "error": {"code": "handler_failed", "detail": ""},
        })),
        ("error without error", hp.encode_cbor({"v": 1, "disposition": "error"})),
        ("error with output", hp.encode_cbor({
            "v": 1, "disposition": "error", "output": b"",
            "error": {"code": "handler_failed", "detail": ""},
        })),
        ("unknown with output", hp.encode_cbor({
            "v": 1, "disposition": "unknown", "output": b"",
            "error": {"code": "outcome_unknown", "detail": ""},
        })),
        ("non-ok with state", hp.encode_cbor({
            "v": 1, "disposition": "error",
            "error": {"code": "handler_failed", "detail": ""},
            "state": {"revision": 0, "bytes": b""},
        })),
        ("trailing bytes", hp.encode_response({
            "v": 1, "disposition": "ok", "output": b"",
        }, kind="dispatch") + b"\x00"),
        ("invalid disposition", hp.encode_cbor({"v": 1, "disposition": "maybe"})),
        ("bad error code", hp.encode_cbor({
            "v": 1, "disposition": "error",
            "error": {"code": "not_a_guest_code", "detail": ""},
        })),
        ("string response", "not bytes"),
        ("list response", [1, 2]),
        ("none response", None),
    ]
    for label, payload in invalid_payloads:
        if payload is None:
            invoker = FakeInvoker(handler=lambda request_bytes: None)
        else:
            invoker = FakeInvoker(response=payload)
        decoder = RecordingDecoder()
        recorder = RecordingRecorder()
        gateway, _, _, _ = make_gateway(invoker=invoker, decoder=decoder, recorder=recorder)
        owner = start_owner(gateway)
        result = gateway.send(owner, dispatch())
        check(result.disposition == "responded_error", f"invalid response {label} rejected")
        check(result.error == {"code": "invalid_response"}, f"invalid response {label} code")
        check(result.value is None, f"invalid response {label} no value")
        check(result.cleanup == "complete", f"invalid response {label} cleanup")
        check(len(decoder.calls) == 0, f"invalid response {label} no decoder call")
        check(len(invoker.calls) == 1, f"invalid response {label} no retry")
        check(len(recorder.calls) == 1, f"invalid response {label} recorder once")
        record = recorder.calls[0][0]
        check(record["event_kind"] == "harness.settled", f"invalid response {label} event kind")
        check(record["outcome"] == "failed", f"invalid response {label} outcome")
        check(record["response"] is None and record["response_digest"] is None,
              f"invalid response {label} no response digest")
        check(gateway.status(owner, EFFECT_ID) == "found", f"invalid response {label} status")

    # Response larger than budget.output_bytes is rejected.
    small_output_budget = budget(output_bytes=64)
    invoker = FakeInvoker(response=encode_ok(output=b"x" * 100))
    gateway, _, _, _ = make_gateway(
        invoker=invoker, budget_value=small_output_budget,
    )
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_error"
          and result.error == {"code": "invalid_response"},
          "oversized response rejected")

    # Decoder failures -> responded_error output_schema_mismatch, no value.
    def raise_decoder(key: str, data: bytes) -> Mapping[str, Any]:
        raise ValueError("decoder boom")

    for label, decoder_handler in (
        ("raises", raise_decoder),
        ("returns list", lambda key, data: [1, 2]),
        ("returns bytes", lambda key, data: b"raw"),
        ("returns str", lambda key, data: "text"),
        ("returns none", lambda key, data: None),
        ("returns int", lambda key, data: 1),
        ("returns tuple", lambda key, data: (("a", 1),)),
    ):
        invoker = FakeInvoker(response=encode_ok())
        recorder = RecordingRecorder()
        decoder = RecordingDecoder(decoder_handler)
        gateway, _, _, _ = make_gateway(invoker=invoker, decoder=decoder, recorder=recorder)
        owner = start_owner(gateway)
        result = gateway.send(owner, dispatch())
        check(result.disposition == "responded_error", f"decoder {label} rejected")
        check(result.error == {"code": "output_schema_mismatch"}, f"decoder {label} code")
        check(result.value is None, f"decoder {label} has no fabricated value")
        check(result.cleanup == "complete", f"decoder {label} cleanup")
        check(len(decoder.calls) == 1, f"decoder {label} called once")
        check(len(invoker.calls) == 1, f"decoder {label} invoker once")
        check(len(recorder.calls) == 1, f"decoder {label} recorder once")
        record = recorder.calls[0][0]
        check(record["event_kind"] == "harness.settled", f"decoder {label} event kind")
        check(record["outcome"] == "failed", f"decoder {label} outcome")
        check(record["output_digest"] is None, f"decoder {label} no success output digest")
        check(record["reason_code"] == "output_schema_mismatch",
              f"decoder {label} reason code")
        check(gateway.status(owner, EFFECT_ID) == "found", f"decoder {label} status")

    # Zero-length ok output is still decoded.
    invoker = FakeInvoker(response=encode_ok(output=b""))
    decoder = RecordingDecoder(lambda key, data: {"status": "ok", "empty": data == b""})
    gateway, _, _, _ = make_gateway(invoker=invoker, decoder=decoder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_ok" and result.value["empty"] is True,
          "zero-length output decoded")
    check(decoder.calls[0][1] == b"", "zero-length output passed to decoder")


# ---------------------------------------------------------------------------
# attempt_recorder failure isolation and parameters
# ---------------------------------------------------------------------------


def test_recorder_failures_and_parameters() -> None:
    # Recording exception never changes success.
    recorder = RecordingRecorder(error=RuntimeError("append failed"))
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_ok", "recording failure keeps success")
    check(result.value == {"status": "ok", "output": {"value": 1}},
          "recording failure keeps value")
    check(result.error is None and result.cleanup == "complete",
          "recording failure keeps error/cleanup")
    check(result.residual_debt == {"reason": "harness_event_append_failed"},
          "recording failure writes debt")
    check(len(recorder.calls) == 1, "recording failure still called once")

    # Recording refusal never changes a definite failure.
    recorder = RecordingRecorder(result={"disposition": "refused", "reason": "invalid_request"})
    invoker = FakeInvoker(response=encode_error("error", "handler_failed"))
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_error", "recording refusal keeps failure")
    check(result.error == {"code": "handler_failed"}, "recording refusal keeps error")
    check(result.residual_debt == {"reason": "harness_event_append_failed"},
          "recording refusal writes debt")

    # Recording failure on unknown keeps send_uncertain and marks append failure.
    recorder = RecordingRecorder(error=RuntimeError("append failed"))
    invoker = FakeInvoker(response=encode_error("unknown", "outcome_unknown"))
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "send_uncertain", "recording failure keeps unknown")
    check(result.cleanup == "unknown", "recording failure keeps unknown cleanup")
    check(result.residual_debt == {"reason": "harness_event_append_failed"},
          "recording failure on unknown writes append debt")

    # Every explicit failure shape triggers the debt.
    for label, outcome in (
        ("refused", {"disposition": "refused"}),
        ("conflict", {"disposition": "conflict"}),
        ("stale", {"disposition": "stale"}),
        ("unknown", {"disposition": "unknown"}),
        ("deferred", {"disposition": "deferred"}),
        ("error field", {"error": {"code": "x"}}),
        ("ok false", {"ok": False}),
        ("bool false", False),
        ("string refused", "refused"),
    ):
        recorder = RecordingRecorder(result=outcome)
        invoker = FakeInvoker(response=encode_ok())
        gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
        result = gateway.send(start_owner(gateway), dispatch())
        check(result.disposition == "responded_ok", f"recorder {label} keeps success")
        check(result.residual_debt == {"reason": "harness_event_append_failed"},
              f"recorder {label} writes debt")

    # Every success shape leaves the result clean.
    for label, outcome in (
        ("committed", {"disposition": "committed"}),
        ("replay", {"disposition": "replay"}),
        ("ok", {"disposition": "ok"}),
        ("none", None),
        ("true", True),
        ("string committed", "committed"),
    ):
        recorder = RecordingRecorder(result=outcome)
        invoker = FakeInvoker(response=encode_ok())
        gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
        result = gateway.send(start_owner(gateway), dispatch())
        check(result.disposition == "responded_ok" and result.residual_debt is None,
              f"recorder {label} leaves success clean")

    # Two-argument recorder signature receives (event_kind, record).
    two_arg_calls: list[tuple[str, Mapping[str, Any]]] = []

    def two_arg(event_kind: str, payload: Mapping[str, Any]) -> Mapping[str, Any]:
        two_arg_calls.append((event_kind, payload))
        return {"disposition": "committed"}

    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=two_arg)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_ok", "two-arg recorder send succeeds")
    check(len(two_arg_calls) == 1, "two-arg recorder called once")
    check(two_arg_calls[0][0] == "harness.settled", "two-arg recorder event kind arg")
    check(two_arg_calls[0][1]["event_kind"] == "harness.settled",
          "two-arg recorder payload matches")

    # Callable object recorder works.
    object_recorder = RecordingRecorder()
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=object_recorder)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_ok" and len(object_recorder.calls) == 1,
          "callable object recorder called once")

    # Recorder is not called for pre-invocation rejections.
    recorder = RecordingRecorder()
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    owner = start_owner(gateway)
    gateway.send(owner, dispatch(kind="listener_call"))
    gateway.send(owner, dispatch(kind="model_call"))
    gateway.send(owner, dispatch(context_value=context(attempt=0)))
    gateway.send(owner, dispatch(input_value={"key": "", "op": "echo", "input": b"x"}))
    check(len(recorder.calls) == 0, "pre-invocation rejections write no event")

    # Record contains no raw success output on failed outcomes.
    recorder = RecordingRecorder()
    invoker = FakeInvoker(response=encode_error("error", "handler_failed"))
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    gateway.send(start_owner(gateway), dispatch())
    record = recorder.calls[0][0]
    check(record["outcome"] == "failed" and record["output_digest"] is None,
          "failed record carries no output digest")
    check(record["response_digest"] is not None, "failed record carries response digest")
    check(record["reason_code"] == "handler_failed", "failed record reason code")

    # Record fields for an invalid response have no response.
    recorder = RecordingRecorder()
    invoker = FakeInvoker(response=b"\x00")
    gateway, _, _, _ = make_gateway(invoker=invoker, recorder=recorder)
    gateway.send(start_owner(gateway), dispatch())
    record = recorder.calls[0][0]
    check(record["response"] is None and record["response_bytes"] is None,
          "invalid response record has no response")
    check(record["executed"] is True and record["outcome"] == "failed",
          "invalid response record executed failure")
    check(record["reason_code"] == "invalid_response",
          "invalid response record reason code")


# ---------------------------------------------------------------------------
# G5Invoker
# ---------------------------------------------------------------------------


def test_g5_invoker_construction_and_envelope() -> None:
    conn = FakeConnection(row=(g5_ok_json(),))
    invoker = hg.G5Invoker(
        conn,
        admission_id=ADMISSION_ID,
        build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID,
        budget=budget(),
    )
    request_bytes = b"harness-request-bytes"
    envelope = invoker.build_envelope(request_bytes)
    check(isinstance(envelope, bytes), "native envelope is bytes")
    document = hp.decode_cbor(envelope)
    check(set(document) == {
        "v", "admission_id", "budget", "build_id", "input", "logical_artifact_id",
    }, "native envelope exact six keys")
    check(document["v"] == 1, "native envelope v=1")
    check(document["admission_id"] == ADMISSION_ID, "native envelope admission")
    check(document["build_id"] == BUILD_ID, "native envelope build")
    check(document["logical_artifact_id"] == ARTIFACT_ID, "native envelope logical artifact")
    check(document["input"] == request_bytes, "native envelope input is request bytes")
    check(document["budget"] == budget(), "native envelope budget")
    check(hp.encode_cbor(document) == envelope, "native envelope canonical encoding")
    expect_raises(TypeError, lambda: invoker.build_envelope("text"),
                  "native envelope rejects non-bytes request")

    # Config-object construction and callable alias.
    config = make_config()
    invoker_from_config = hg.G5Invoker(conn, config)
    check(invoker_from_config.admission_id == ADMISSION_ID, "invoker config admission")
    check(invoker_from_config.build_id == BUILD_ID, "invoker config build")
    check(invoker_from_config.logical_artifact_id == ARTIFACT_ID, "invoker config artifact")
    check(invoker_from_config.budget == config.budget, "invoker config budget")
    check(invoker_from_config.commit is False, "invoker default no commit")
    invoker_from_mapping = hg.G5Invoker(conn, {
        "admission_id": ADMISSION_ID,
        "build_id": BUILD_ID,
        "logical_artifact_id": ARTIFACT_ID,
        "budget": budget(),
    })
    check(invoker_from_mapping.admission_id == ADMISSION_ID, "invoker mapping config")
    check(invoker_from_mapping.build_id == BUILD_ID, "invoker mapping build")
    check(invoker_from_mapping.logical_artifact_id == ARTIFACT_ID, "invoker mapping artifact")
    invoker_positional = hg.G5Invoker(
        conn, ADMISSION_ID, BUILD_ID, ARTIFACT_ID, budget(),
    )
    check(invoker_positional.admission_id == ADMISSION_ID
          and invoker_positional.build_id == BUILD_ID
          and invoker_positional.logical_artifact_id == ARTIFACT_ID,
          "invoker positional construction")
    check(invoker_positional.budget == budget(), "invoker positional budget")

    # Constructor validation.
    expect_raises(ValueError, lambda: hg.G5Invoker(None, config), "invoker requires connection")
    expect_raises(ValueError, lambda: hg.G5Invoker(conn), "invoker requires identity/budget")
    expect_raises(ValueError, lambda: hg.G5Invoker(
        conn, admission_id="bad", build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    ), "invoker rejects malformed admission id")
    expect_raises(ValueError, lambda: hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id="bad",
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    ), "invoker rejects malformed build id")
    expect_raises(ValueError, lambda: hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id="bad", budget=budget(),
    ), "invoker rejects malformed artifact id")
    expect_raises(ValueError, lambda: hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget="bad",
    ), "invoker rejects non-mapping budget")
    expect_raises(ValueError, lambda: hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(depth=2),
    ), "invoker rejects invalid budget")
    expect_raises(ValueError, lambda: hg.G5Invoker(
        conn, config, commit="yes",
    ), "invoker rejects non-bool commit")
    expect_raises(ValueError, lambda: hg.G5Invoker(
        conn, {
            "profile": "s3_process",
            "admission_id": ADMISSION_ID,
            "build_id": BUILD_ID,
            "logical_artifact_id": ARTIFACT_ID,
            "budget": budget(),
        },
    ), "invoker rejects non-S1 profile config")
    expect_raises(TypeError, lambda: hg.G5Invoker(
        conn, ADMISSION_ID, BUILD_ID, ARTIFACT_ID, budget(), "extra",
    ), "invoker rejects extra positional arguments")


def test_g5_invoker_execution() -> None:
    request_bytes = b"request"
    for raw in (
        g5_ok_json(b"guest-output"),
        memoryview(g5_ok_json(b"guest-output")),
        bytearray(g5_ok_json(b"guest-output")),
        g5_ok_json(b"guest-output").decode("utf-8"),
    ):
        conn = FakeConnection(row=(raw,))
        invoker = hg.G5Invoker(
            conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
            logical_artifact_id=ARTIFACT_ID, budget=budget(),
        )
        output = invoker.invoke(request_bytes)
        check(output == b"guest-output", f"invoker extracts output from {type(raw).__name__}")
        check(len(conn.statements) == 1, "invoker executes exactly one SQL statement")
        sql, params = conn.statements[0]
        check(sql == hg.G5_EXECUTE_SQL, "invoker SQL is execute_step")
        check(isinstance(params, tuple) and len(params) == 1 and isinstance(params[0], bytes),
              "invoker passes one bytea parameter")
        envelope = hp.decode_cbor(params[0])
        check(envelope["input"] == request_bytes, "invoker envelope carries request bytes")
        check(envelope["budget"] == budget(), "invoker envelope carries budget")
        check(conn.commits == 0, "invoker does not commit by default")

    # __call__ is invoke.
    conn = FakeConnection(row=(g5_ok_json(b"abc"),))
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    )
    check(invoker(b"x") == b"abc", "invoker is callable")

    # commit=True commits once; commit failure propagates.
    conn = FakeConnection(row=(g5_ok_json(),))
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(), commit=True,
    )
    invoker(b"x")
    check(conn.commits == 1, "invoker commit=True commits once")
    conn = FakeConnection(row=(g5_ok_json(),), commit_error=RuntimeError("commit failed"))
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(), commit=True,
    )
    expect_raises(RuntimeError, lambda: invoker(b"x"), "invoker commit error propagates")

    # Missing row -> non-deterministic invocation error.
    conn = FakeConnection(row=None)
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    )
    expect_raises(hg.G5InvocationError, lambda: invoker(b"x"), "invoker missing row")
    try:
        invoker(b"x")
    except hg.G5InvocationError as exc:
        check(exc.deterministic is False, "missing row is non-deterministic")
    else:
        raise AssertionError("missing row did not raise")

    # Public refusal -> G5NativeRefusal with executor_unwired semantics.
    for reason in ("executor_unwired", "malformed_envelope", "catalog_conflict"):
        conn = FakeConnection(row=(g5_refused_json(reason, entered=0),))
        invoker = hg.G5Invoker(
            conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
            logical_artifact_id=ARTIFACT_ID, budget=budget(),
        )
        try:
            invoker(b"x")
        except hg.G5NativeRefusal as exc:
            check(exc.code == "executor_unwired", f"refusal {reason} public code")
            check(exc.reason_code == reason, f"refusal {reason} diagnostic reason")
            check(exc.deterministic is True, f"refusal {reason} deterministic")
            check(exc.entered == 0, f"refusal {reason} entered")
        else:
            raise AssertionError(f"refusal {reason} did not raise")

    # Trap/denied -> G5ExecutionFailure with typed codes.
    for outcome, expected in (("trap", "guest_trap"), ("denied", "guest_denied")):
        conn = FakeConnection(row=(g5_typed_json(outcome, entered=1),))
        invoker = hg.G5Invoker(
            conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
            logical_artifact_id=ARTIFACT_ID, budget=budget(),
        )
        try:
            invoker(b"x")
        except hg.G5ExecutionFailure as exc:
            check(exc.code == expected, f"{outcome} code {expected}")
            check(exc.outcome == outcome, f"{outcome} outcome attr")
            check(exc.reason_code == "fuel_exhausted", f"{outcome} reason attr")
            check(exc.step_execution_id == STEP_ID, f"{outcome} step id attr")
            check(exc.entered == 1, f"{outcome} entered attr")
            check(exc.deterministic is True, f"{outcome} deterministic")
        else:
            raise AssertionError(f"{outcome} did not raise")

    # ok with missing/invalid output -> G5InvalidOutput (deterministic).
    for payload, reason in (
        (json.dumps({"disposition": "ok", "entered": 1}).encode(), "output_missing"),
        (json.dumps({"disposition": "ok", "entered": 1, "output_b64": 7}).encode(), "output_missing"),
        (json.dumps({"disposition": "ok", "entered": 1, "output_b64": "!!!"}).encode(),
         "invalid_output_base64"),
    ):
        conn = FakeConnection(row=(payload,))
        invoker = hg.G5Invoker(
            conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
            logical_artifact_id=ARTIFACT_ID, budget=budget(),
        )
        try:
            invoker(b"x")
        except hg.G5InvalidOutput as exc:
            check(exc.code == "invalid_response", "invalid output code")
            check(exc.reason_code == reason, f"invalid output reason {reason}")
            check(exc.deterministic is True, "invalid output deterministic")
        else:
            raise AssertionError("invalid output did not raise")

    # Malformed public result -> non-deterministic invocation error.
    for label, raw in (
        ("malformed json", b"{"),
        ("non-object json", b"[1, 2]"),
        ("invalid utf8", b"\xff\xfe"),
        ("wrong type", 123),
        ("missing disposition", json.dumps({"entered": 1}).encode()),
        ("unexpected disposition", json.dumps({"disposition": "committed"}).encode()),
    ):
        conn = FakeConnection(row=(raw,))
        invoker = hg.G5Invoker(
            conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
            logical_artifact_id=ARTIFACT_ID, budget=budget(),
        )
        try:
            invoker(b"x")
        except hg.G5InvocationError as exc:
            check(exc.deterministic is False, f"malformed {label} non-deterministic")
            check(not isinstance(exc, (hg.G5NativeRefusal, hg.G5ExecutionFailure)),
                  f"malformed {label} is not deterministic refusal")
        else:
            raise AssertionError(f"malformed {label} did not raise")

    # Gateway + G5Invoker integration through a fake connection.
    conn = FakeConnection(row=(g5_ok_json(encode_ok(b'{"status":"ok","output":{"v":1}}')),))
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    )
    gateway, _, _, _ = make_gateway(invoker=invoker)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_ok", "gateway + G5Invoker ok")
    check(result.value == {"status": "ok", "output": {"v": 1}},
          "gateway + G5Invoker decoded value")
    check(len(conn.statements) == 1, "gateway + G5Invoker one execute_step")
    envelope = hp.decode_cbor(conn.statements[0][1][0])
    check(envelope["input"] == hp.encode_request(decode_request_from_bytes(
        envelope["input"],
    )), "gateway + G5Invoker request envelope")
    # trap through gateway
    conn = FakeConnection(row=(g5_typed_json("trap", entered=1),))
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    )
    gateway, _, _, _ = make_gateway(invoker=invoker)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_error" and result.error == {"code": "guest_trap"},
          "gateway + G5Invoker trap")
    # refusal through gateway
    conn = FakeConnection(row=(g5_refused_json(),))
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    )
    gateway, _, _, _ = make_gateway(invoker=invoker)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "responded_error"
          and result.error == {"code": "executor_unwired"},
          "gateway + G5Invoker refusal")
    # malformed public JSON through gateway -> send_uncertain
    conn = FakeConnection(row=(b"{",))
    invoker = hg.G5Invoker(
        conn, admission_id=ADMISSION_ID, build_id=BUILD_ID,
        logical_artifact_id=ARTIFACT_ID, budget=budget(),
    )
    gateway, _, _, _ = make_gateway(invoker=invoker)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "send_uncertain", "gateway + G5Invoker malformed -> uncertain")


def decode_request_from_bytes(request_bytes: bytes) -> dict[str, Any]:
    return hp.decode_request(request_bytes)


# ---------------------------------------------------------------------------
# Worker wiring assumptions (no PG, fake DriverPort)
# ---------------------------------------------------------------------------


class SingleStepDriver:
    def __init__(self, step: DriverStep, *, terminal: bool = True) -> None:
        self.step_obj = step
        self.terminal = terminal
        self.settled: list[dict[str, Any]] = []
        self.refreshes = 0
        self.observes = 0
        self.stepped = False

    def observe(self, run_id: str) -> RunObservation:
        self.observes += 1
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


def worker_step(*, context_value: Mapping[str, Any] | None = None,
                kind: str = "tool_call") -> DriverStep:
    return DriverStep(
        effect_id=EFFECT_ID,
        token={"attempt": 2, "fence": 1, "owner": "worker-1"},
        kind=kind,
        input={"key": "tool.echo", "op": "echo", "input": b"payload"},
        context=context() if context_value is None else dict(context_value),
    )


def test_worker_wiring() -> None:
    # Success: RuntimeWorker -> HarnessGateway -> settlement_envelope -> driver.
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker)
    driver = SingleStepDriver(worker_step())
    worker = RuntimeWorker(driver, gateway)
    report = worker.drive("run-1")
    check(report["terminal"] is True, "worker terminal after tool success")
    check(report["steps"] == 1, "worker executed one step")
    check(len(driver.settled) == 1, "worker settled once")
    settled = driver.settled[0]
    check(settled["outcome"]["class"] == "success", "worker success settlement class")
    check(settled["outcome"]["claim"] == {"attempt": 2, "fence": 1, "owner": "worker-1"},
          "worker settlement claim token")
    check(settled["outcome"]["body"]["kind"] == "tool_call", "worker settlement kind")
    check(settled["outcome"]["body"]["result"]["status"] == "ok",
          "worker settlement result status")
    check(report["trail"][0]["disposition"] == "responded_ok", "worker trail disposition")
    check(len(invoker.calls) == 1, "worker invokes G5 once")
    check(len(gateway.closed) == 1, "worker closes owner at terminal")

    # Error response -> worker failure settlement.
    invoker = FakeInvoker(response=encode_error("error", "handler_failed"))
    gateway, _, _, _ = make_gateway(invoker=invoker)
    driver = SingleStepDriver(worker_step())
    report = RuntimeWorker(driver, gateway).drive("run-1")
    check(report["steps"] == 1, "worker error step")
    check(driver.settled[0]["outcome"]["class"] == "failure",
          "worker error settlement class")
    check(driver.settled[0]["outcome"]["body"]["result"]["output"]["error"]["code"]
          == "handler_failed", "worker error code propagated")
    check(report["trail"][0]["disposition"] == "responded_error",
          "worker error trail")

    # Refused response -> worker failure settlement.
    invoker = FakeInvoker(response=encode_error("refused", "unsupported_operation"))
    gateway, _, _, _ = make_gateway(invoker=invoker)
    driver = SingleStepDriver(worker_step())
    report = RuntimeWorker(driver, gateway).drive("run-1")
    check(driver.settled[0]["outcome"]["class"] == "failure",
          "worker refused settlement class")
    check(report["trail"][0]["disposition"] == "responded_error",
          "worker refused trail")

    # Unknown response -> worker unknown settlement.
    invoker = FakeInvoker(response=encode_error("unknown", "outcome_unknown"))
    gateway, _, _, _ = make_gateway(invoker=invoker)
    driver = SingleStepDriver(worker_step())
    report = RuntimeWorker(driver, gateway).drive("run-1")
    check(driver.settled[0]["outcome"]["class"] == "unknown",
          "worker unknown settlement class")
    check(report["trail"][0]["disposition"] == "send_uncertain",
          "worker unknown trail")

    # Invoker exception -> worker unknown settlement, no retry.
    invoker = FakeInvoker(handler=lambda request_bytes: raise_error(RuntimeError("x")))
    gateway, _, _, _ = make_gateway(invoker=invoker)
    driver = SingleStepDriver(worker_step())
    report = RuntimeWorker(driver, gateway).drive("run-1")
    check(driver.settled[0]["outcome"]["class"] == "unknown",
          "worker exception settlement class")
    check(len(invoker.calls) == 1, "worker exception does not retry")
    check(report["trail"][0]["disposition"] == "send_uncertain",
          "worker exception trail")

    # Existing driver context without claim token -> stale_claim, zero invoker.
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker)
    driver = SingleStepDriver(worker_step(context_value={
        "run_input": {}, "pending_steer": None, "history": [],
    }))
    report = RuntimeWorker(driver, gateway).drive("run-1")
    check(len(invoker.calls) == 0, "context without claim token never invokes")
    check(driver.settled[0]["outcome"]["class"] == "failure",
          "missing claim context settles failure")
    check(driver.settled[0]["outcome"]["body"]["result"]["output"]["error"]["code"]
          == "stale_claim", "missing claim context error code")
    check(report["trail"][0]["disposition"] == "responded_error",
          "missing claim context trail")

    # model_call misroute through worker -> rejected, zero invoker.
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker)
    model_step = DriverStep(
        effect_id=EFFECT_ID,
        token={"attempt": 2, "fence": 1, "owner": "worker-1"},
        kind="model_call",
        input={"key": "model.main", "op": "complete", "input": b"payload"},
        context=context(),
    )
    driver = SingleStepDriver(model_step)
    report = RuntimeWorker(driver, gateway).drive("run-1")
    check(len(invoker.calls) == 0, "worker model_call misroute never invokes")
    check(driver.settled[0]["outcome"]["class"] == "failure",
          "worker model_call misroute settles failure")
    check(driver.settled[0]["outcome"]["body"]["error"]["code"] == "operation_not_allowed",
          "worker model_call misroute code")
    check(report["trail"][0]["disposition"] == "responded_error",
          "worker model_call misroute trail")

    # settlement_envelope maps all four labels correctly for tool_call.
    step = worker_step()
    check(settlement_envelope(step, ExecutionResult(
        "responded_ok", value={"status": "ok", "output": {}, "usage": None},
    ))["class"] == "success", "settlement envelope responded_ok")
    check(settlement_envelope(step, ExecutionResult(
        "responded_error", error={"code": "handler_failed"},
    ))["class"] == "failure", "settlement envelope responded_error")
    check(settlement_envelope(step, ExecutionResult(
        "send_uncertain", cleanup="unknown", residual_debt={"reason": "harness_unknown"},
    ))["class"] == "unknown", "settlement envelope send_uncertain")
    known = settlement_envelope(step, ExecutionResult("known_not_sent", cleanup="complete"))
    check(known["class"] == "failure", "settlement envelope known_not_sent is not success")


# ---------------------------------------------------------------------------
# Admission and execution ports (R1-02)
# ---------------------------------------------------------------------------


def test_admission_execution_ports() -> None:
    config = make_config()
    check(config.admission is None and config.execution is None,
          "plain config has no admission/execution")
    gateway = hg.HarnessGateway(config)
    result = gateway.send(start_owner(gateway), dispatch())
    check(result.disposition == "send_uncertain", "no admission is uncertain")
    check(result.residual_debt == {"reason": hg.ADMISSION_UNAVAILABLE},
          "no admission reason")
    check(result.settlement == "withheld", "no admission is withheld")
    check(result.replayed is False, "no admission is not a replay")
    expect_raises(ValueError, lambda: make_config(admission=object()),
                  "config rejects an admission without admit()")
    expect_raises(ValueError, lambda: make_config(execution=object()),
                  "config rejects an execution without execute()")

    gateway2, invoker2, _, config2 = make_gateway()
    check(config2.admission is not None and config2.execution is not None,
          "make_gateway wires admission and execution")
    check(getattr(config2.execution, "owns_attempt_events", False) is False,
          "single-shot execution does not own attempt events")
    result2 = gateway2.send(start_owner(gateway2), dispatch())
    check(result2.settlement == "eligible", "single-shot success stays eligible")
    check(result2.replayed is False, "single-shot success is not a replay")
    check(len(invoker2.calls) == 1, "fresh admission invokes once")
    check(len(config2.admission.calls) == 1, "fresh admission consulted once")
    call = config2.admission.calls[0]
    check(call["claim_owner"] == "worker-1", "admission receives the claim token owner")
    prepared = json.loads(call["prepared_request"].decode("utf-8"))
    check(prepared["event_kind"] == "harness.prepared", "admission receives prepared bytes")
    check(prepared["expected_entity_seq"] == 0, "prepared request expects seq 0")
    check(prepared["payload"]["episode_epoch"] == 1, "prepared payload episode epoch")

    gateway3, invoker3, _, _ = make_gateway()
    result3 = gateway3.send(
        start_owner(gateway3),
        dispatch(context_value=context(episode_epoch=_ABSENT)),
    )
    check(result3.residual_debt["reason"] == "missing_episode_epoch",
          "missing episode_epoch fails before admission")
    check(result3.settlement == "withheld", "missing episode_epoch is withheld")
    check(len(invoker3.calls) == 0, "missing episode_epoch never invokes")

    gateway4, invoker4, _, config4 = make_gateway()
    result4 = gateway4.send(
        start_owner(gateway4),
        dispatch(context_value=context(pre_boundary_not_sent=True)),
    )
    check(result4.disposition == "known_not_sent", "pre-boundary maps to known_not_sent")
    check(len(invoker4.calls) == 0 and len(config4.admission.calls) == 0,
          "pre-boundary never admits or invokes")

    for decision, expected in (
        ("pending", hg.ATTEMPT_PENDING),
        ("unknown", hg.ATTEMPT_UNKNOWN),
        ("conflict", hg.ATTEMPT_CONFLICT),
        ("stale", hg.STALE_CLAIM),
        ("integrity_error", hg.INTEGRITY_ERROR),
    ):
        gateway5, invoker5, _, _ = make_gateway(
            admission=FakeAdmission(decision),
        )
        result5 = gateway5.send(start_owner(gateway5), dispatch())
        check(result5.disposition == "send_uncertain", f"{decision} is uncertain")
        check(result5.residual_debt == {"reason": expected}, f"{decision} reason")
        check(result5.settlement == "withheld", f"{decision} is withheld")
        check(len(invoker5.calls) == 0, f"{decision} never invokes")

    gateway6, invoker6, _, _ = make_gateway(
        admission=FakeAdmission("refused", "invalid_request"),
    )
    result6 = gateway6.send(start_owner(gateway6), dispatch())
    check(result6.disposition == "responded_error", "refused invalid_request is an error")
    check(result6.error == {"code": "invalid_request"}, "refused invalid_request code")
    check(result6.settlement == "withheld", "refused invalid_request is withheld")
    check(len(invoker6.calls) == 0, "refused invalid_request never invokes")

    gateway7, invoker7, _, _ = make_gateway(admission=FakeAdmission("replay"))
    result7 = gateway7.send(start_owner(gateway7), dispatch())
    check(result7.disposition == "send_uncertain", "unprovable replay is uncertain")
    check(result7.residual_debt["reason"] == hg.REPLAY_UNAVAILABLE,
          "unprovable replay reason")
    check(result7.settlement == "withheld", "unprovable replay is withheld")
    check(result7.value is None and result7.error is None,
          "unprovable replay synthesizes nothing")
    check(len(invoker7.calls) == 0, "replay never invokes")


# ---------------------------------------------------------------------------
# Result shape invariants
# ---------------------------------------------------------------------------


def test_result_invariants() -> None:
    invoker = FakeInvoker(response=encode_ok())
    gateway, _, _, _ = make_gateway(invoker=invoker)
    owner = start_owner(gateway)
    cases = [
        ("ok", dispatch()),
        ("error", dispatch()),
        ("listener", dispatch(kind="listener_call")),
        ("model", dispatch(kind="model_call")),
        ("stale", dispatch(context_value=context(attempt=0))),
    ]
    for label, item in cases:
        if label == "error":
            invoker.response = encode_error("error", "handler_failed")
        elif label == "ok":
            invoker.response = encode_ok()
        result = gateway.send(owner, item)
        check(isinstance(result, ExecutionResult), f"{label} returns ExecutionResult")
        check(result.cleanup in {"complete", "pending", "unknown"}, f"{label} cleanup valid")
        check(type(result.wall_ms) is int and result.wall_ms >= 0, f"{label} wall_ms valid")
        check(result.settlement in {"eligible", "withheld"}, f"{label} settlement valid")
        check(type(result.replayed) is bool, f"{label} replayed valid")
        if result.disposition == "responded_ok":
            check(result.error is None, f"{label} ok has no error")
        if result.disposition == "send_uncertain":
            check(result.error is None and result.value is None,
                  f"{label} uncertain has no error/value")
        if result.disposition == "known_not_sent":
            check(result.error is None and result.value is None,
                  f"{label} not_sent has no error/value")
    # The gateway never returns a raw bytes value for ok.
    invoker.response = encode_ok()
    result = gateway.send(owner, dispatch())
    check(not isinstance(result.value, (bytes, bytearray, memoryview)),
          "result value is never raw bytes")


def main() -> int:
    test_contract_surface()
    test_config_validation()
    test_start_profile_and_identity()
    test_capabilities_and_lifecycle()
    test_tool_call_ok_and_request()
    test_four_dispositions()
    test_listener_and_model_rejection()
    test_claim_context_validation()
    test_request_building_and_budget()
    test_invoker_exceptions_and_g5_refusals()
    test_invalid_responses_and_decoder()
    test_recorder_failures_and_parameters()
    test_g5_invoker_construction_and_envelope()
    test_g5_invoker_execution()
    test_worker_wiring()
    test_admission_execution_ports()
    test_result_invariants()
    if CASES < 120:
        raise AssertionError(f"expected at least 120 cases, got {CASES}")
    print(f"PASS: {CASES} cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
