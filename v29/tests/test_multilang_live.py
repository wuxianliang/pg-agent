#!/usr/bin/env python3
"""V29 G6 live gate: formal C17/Rust/MoonBit envelope-v1 guests through RuntimeWorker.

Run from the repository root (exit code 0 = PASS)::

    uv run --frozen python v29/tests/test_multilang_live.py

The gate builds the committed C17, Rust, and MoonBit formal language trees, admits the
declared components into a disposable PostgreSQL 18.4 + G5 + ``g5h`` world,
and drives one real ``RuntimeWorker(harness_opt_in=True)`` attempt per language.
The tool dispatch goes through the real Cordis driver claim, T1/T2 harness
gateway and G5 ``execute_step``; the only test adapter is the input projection
that turns the G6 business argument ``n`` into the frozen 8-byte big-endian
``call.input`` (the generic provider composition emits canonical JSON args).

The gate proves:

* C17, Rust, and MoonBit components execute real envelope-v1 requests and consume
  ``call.input`` (different N values would produce different business output);
* the L2 response bytes for N=42 match the locked G6 vector response, across
  all three languages (response and output digest parity);
* T1 prepared + T2 dispatched/settled events, exactly one execute_step and one
  new step receipt for the normal attempt, with duplicate/replay adding none;
* one deterministic guest failure (N = 2^53) settles as a failed effect with
  the frozen ``invalid_input`` response, still through real G5;
* the same world's ``harness_opt_in=False`` path writes zero Harness events.

No production activation, no frozen SQL changes, no direct-execute_step gate.
Scratch evidence is written under ``v29/.scratch/g6-live/<run-id>/``.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR), str(ROOT / "v29/wasm/pgagent_wasm/resolver")):
    if path not in sys.path:
        sys.path.insert(0, path)

import test_harness_dispatch_live as r1  # noqa: E402
import v29.migrations as migrations  # noqa: E402
import v29.runtime.harness_dispatch as hd  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.runtime import harness_protocol as hp  # noqa: E402
from v29.runtime.cordis_sql_driver import CordisSqlDriver  # noqa: E402
from v29.runtime.gateway import (  # noqa: E402
    ExecutionResult,
    FakeProviderGateway,
    GatewayDispatch,
    ProviderOwner,
)
from v29.runtime.harness_runtime import RoutingGateway  # noqa: E402
from v29.runtime.harness_runtime_compose import (  # noqa: E402
    HarnessRuntimeComposition,
    PerAttemptHarnessGateway,
    RuntimeCompositionError,
)
from v29.runtime.harness_runtime_identity import RuntimeIdentityError  # noqa: E402
from v29.runtime.harness_writer import HarnessWriter  # noqa: E402
from v29.runtime.worker import RuntimeWorker, settlement_envelope  # noqa: E402

LANGUAGES = ("c17", "rust", "moonbit")
BUILD_SCRIPTS = {
    "c17": "build.sh",
    "rust": "build.sh",
    "moonbit": "build_harness.sh",
}
NORMAL_N = 42
OVER_UINT53_N = 9_007_199_254_740_992
TREE_ROOT = ROOT / "v29" / "wasm" / "languages"
VECTOR_ROOT = ROOT / "v29" / "wasm" / "vectors"
LIVE_ROOT = ROOT / "v29" / ".scratch" / "g6-live"
TOOL_KIND = "tool_call"
CASES = 0
LAST: dict[str, Any] = {}


def check(value: Any, label: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(label)


def scalar(connection: Any, sql: str, args: tuple[Any, ...] = ()) -> Any:
    with connection.cursor() as cursor:
        cursor.execute(sql, args)
        row = cursor.fetchone()
    return None if row is None else row[0]


def call(connection: Any, sql: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    raw = json.dumps(dict(payload), sort_keys=True, separators=(",", ":")).encode()
    with connection.cursor() as cursor:
        cursor.execute(sql, (raw,))
        row = cursor.fetchone()
    value = row[0]
    if isinstance(value, memoryview):
        value = value.tobytes()
    if isinstance(value, (bytes, bytearray)):
        value = value.decode("utf-8")
    return json.loads(value)


def build_formal_component(language: str) -> tuple[bytes, dict[str, Any]]:
    tree = TREE_ROOT / language
    script = tree / BUILD_SCRIPTS[language]
    check(script.is_file() and os.access(script, os.X_OK), f"{language}: build.sh executable")
    with tempfile.TemporaryDirectory(prefix=f"g6-live-{language}-") as folder:
        env = os.environ.copy()
        env["OUT_DIR"] = folder
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        completed = subprocess.run(
            ["bash", str(script)],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=900,
        )
        check(completed.returncode == 0, f"{language}: clean build failed: {(completed.stderr or completed.stdout)[-1200:]}")
        declared = Path(folder) / "declared.wasm"
        metadata = json.loads((Path(folder) / "build.json").read_text(encoding="utf-8"))
        check(declared.is_file(), f"{language}: declared component exists")
        return declared.read_bytes(), metadata


class G6InputGateway(PerAttemptHarnessGateway):
    """Real per-attempt gateway with the G6 8-byte ``call.input`` projection.

    This is not a fake executor: ``HarnessRuntimeComposition.build`` still
    creates the real T1/T2 harness gateway and the real G5 invoker.  It only
    replaces the generic provider's canonical-JSON tool args with the frozen
    G6 business input bytes; the guest itself still parses the full request.
    """

    def __init__(self, composition: HarnessRuntimeComposition) -> None:
        super().__init__(composition)
        self.captured_invokers: list[Any] = []

    @staticmethod
    def _input_bytes(args: Mapping[str, Any]) -> tuple[str, bytes]:
        op = args.get("op")
        op = op if isinstance(op, str) and op else "invoke"
        raw_hex = args.get("raw_input_hex")
        if isinstance(raw_hex, str):
            try:
                return op, bytes.fromhex(raw_hex)
            except ValueError:
                return op, b""
        value = args.get("n", 0)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            value = 0
        return op, int(value & ((1 << 64) - 1)).to_bytes(8, "big")

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        if dispatch.kind != TOOL_KIND:
            return self._reject("operation_not_allowed")
        try:
            replay = self._committed_replay(dispatch)
        except RuntimeCompositionError as exc:
            return self._recover(exc.reason)
        if replay is not None:
            return replay
        context = dispatch.context
        if not isinstance(context, Mapping):
            return self._reject("invalid_context")
        try:
            context = self._authoritative_context(dispatch, context)
            built = self.composition.build(dispatch, context=context)
            self.last_composition = built
            gateway = getattr(built, "gateway", built)
            attempt = getattr(built, "attempt", None)
            if attempt is not None:
                merged = dict(context)
                merged["binding_digest"] = attempt.binding_digest
                merged["harness_attempt_id"] = None
                call_key = context.get("handler_key") or "tool"
                call_args = context.get("effect_args") if isinstance(context.get("effect_args"), Mapping) else {}
                op, input_bytes = self._input_bytes(call_args)
                dispatch = GatewayDispatch(
                    effect_id=dispatch.effect_id,
                    run_id=dispatch.run_id,
                    kind=dispatch.kind,
                    input={"key": call_key, "op": op, "input": input_bytes, "args": dict(call_args)},
                    context=merged,
                )
            raw = getattr(built, "raw", None)
            invoker = getattr(getattr(raw, "config", None), "invoker", None)
            if invoker is not None:
                self.captured_invokers.append(invoker)
            result = gateway.send(owner, dispatch)
            self.last_result = result
            return result
        except RuntimeIdentityError as exc:
            return self._reject(f"identity_{exc.reason}")
        except RuntimeCompositionError as exc:
            if exc.reason in ("connection_not_idle", "connection_discarded"):
                return self._recover(exc.reason)
            return self._reject(exc.reason)
        except Exception as exc:  # noqa: BLE001 - composition boundary fails closed
            return self._recover(f"composition_{type(exc).__name__}")


def _decode_output(_key: str, raw: bytes) -> Mapping[str, Any]:
    document = json.loads(raw.decode("utf-8"))
    if not isinstance(document, dict):
        raise ValueError("formal guest business output is not an object")
    return document


def _event_rows(connection: Any, effect_id: str) -> list[tuple[int, str]]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT entity_seq, event_kind FROM v29_cordis.events "
            "WHERE entity_type='harness_attempt' AND payload->>'effect_id'=%s ORDER BY entity_seq",
            (effect_id,),
        )
        return [(int(row[0]), str(row[1])) for row in cursor.fetchall()]


def _guest_response(invoker: Any) -> bytes:
    documents = [item for item in invoker.documents if isinstance(item, Mapping)]
    check(len(documents) == 1, f"expected one G5 public document, got {len(documents)}")
    encoded = documents[0].get("output_b64")
    check(isinstance(encoded, str), "G5 public document carries output_b64")
    return base64.b64decode(encoded, validate=True)


def _vector_response(n: int) -> bytes:
    golden = json.loads((VECTOR_ROOT / "golden.json").read_text(encoding="utf-8"))
    for case in golden["cases"]:
        if case.get("n") == n and case.get("category") == "dispatch_ok":
            return base64.b64decode(case["response"]["data"], validate=True)
    raise AssertionError(f"no golden vector for N={n}")


def _vector_guest_negative(case_id: str) -> bytes:
    abi = json.loads((VECTOR_ROOT / "abi-negative.json").read_text(encoding="utf-8"))
    for case in abi["cases"]:
        if case.get("id") == case_id:
            return base64.b64decode(case["expected"]["response"]["data"], validate=True)
    raise AssertionError(f"no guest negative vector {case_id}")


def _probe_case(case_id: str) -> Mapping[str, Any]:
    probes = json.loads((VECTOR_ROOT / "probes.json").read_text(encoding="utf-8"))
    for case in probes["cases"]:
        if case.get("id") == case_id:
            return case
    raise AssertionError(f"no formal probe vector {case_id}")


def _assert_events_custom(connection: Any, effect_id: str, expected_kinds: list[str]) -> dict[str, Any]:
    events = _event_rows(connection, effect_id)
    kinds = [kind for _, kind in events]
    seqs = [seq for seq, _ in events]
    check(kinds == expected_kinds, f"event kinds {kinds} != {expected_kinds}")
    check(seqs == list(range(1, len(expected_kinds) + 1)), f"event seqs {seqs}")
    terminal_kind = expected_kinds[-1]
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT payload FROM v29_cordis.events "
            "WHERE entity_type='harness_attempt' AND payload->>'effect_id'=%s "
            "AND event_kind=%s ORDER BY entity_seq DESC LIMIT 1",
            (effect_id, terminal_kind),
        )
        row = cursor.fetchone()
    check(row is not None, f"terminal event present: {terminal_kind}")
    payload = row[0]
    if isinstance(payload, memoryview):
        payload = payload.tobytes()
    if isinstance(payload, (bytes, bytearray)):
        payload = json.loads(payload.decode("utf-8"))
    return {"event_kinds": kinds, "event_seqs": seqs, "terminal": payload}


def _probe_run(world: Any, language: str, artifact: Mapping[str, Any], case_id: str) -> dict[str, Any]:
    case = _probe_case(case_id)
    expected = case["expected"]
    op = case["op"]
    tag = "probe-" + op.split(".", 1)[-1]
    run_id, tool_effect = _prepare_run(
        world, language, {"n": NORMAL_N, "op": op}, tag
    )
    worker_driver, tool_gateway, gateway, connection, state = _worker_components(
        world, language, tag, artifact, run_id, tool_effect
    )
    before = len(r1.receipt_ids(world.bootstrap))
    report = RuntimeWorker(worker_driver, gateway, max_steps=4, harness_opt_in=True).drive(run_id)
    invokers = state["invokers"]
    check(len(invokers) == 1, f"{language}/{tag}: one G5 invoker")
    invoker = invokers[0]
    check(len(invoker.documents) == 1, f"{language}/{tag}: one G5 public result")
    document = invoker.documents[0]
    check(invoker.execute_calls == 1, f"{language}/{tag}: execute_step count {invoker.execute_calls}")
    check(
        getattr(_transaction(tool_gateway), "commits", None) == 1,
        f"{language}/{tag}: T2 commits {getattr(_transaction(tool_gateway), 'commits', None)}",
    )
    check(
        len(r1.receipt_ids(world.bootstrap)) == before + expected["receipts_delta"],
        f"{language}/{tag}: receipt delta",
    )
    effect = r1.effect_state(world.bootstrap, tool_effect)
    check(effect["status"] == expected["effect_status"], f"{language}/{tag}: effect status {effect['status']}")
    trails = [item for item in report["trail"] if item.get("kind") == "tool_call"]
    check(len(trails) == 1, f"{language}/{tag}: worker trails {trails}")
    check(trails[0]["disposition"] == expected["host_result"], f"{language}/{tag}: disposition {trails[0]}")
    check(trails[0]["settlement"] == expected["settlement"], f"{language}/{tag}: settlement {trails[0]}")
    check(trails[0]["driver_decision"] == expected["driver_decision"], f"{language}/{tag}: decision {trails[0]}")
    if case_id == "PROBE-GUEST-UNKNOWN-01":
        guest_response = _guest_response(invoker)
        expected_response = base64.b64decode(expected["response"]["data"], validate=True)
        check(guest_response == expected_response, f"{language}/{tag}: guest response equals vector")
        check(document.get("disposition") == "ok", f"{language}/{tag}: G5 public disposition {document}")
        events = _assert_events_custom(
            world.bootstrap, tool_effect, ["harness.prepared", "harness.dispatched", "harness.unknown"]
        )
        check(
            events["terminal"].get("reason_code") == expected["terminal_reason_code"],
            f"{language}/{tag}: terminal reason {events['terminal']}",
        )
        check(
            trails[0]["settlement"] == "withheld" and trails[0]["driver_decision"] == "stop_recovery",
            f"{language}/{tag}: unknown withdrawal {trails[0]}",
        )
        connection.close()
        return {
            "language": language,
            "run_id": run_id,
            "effect_id": tool_effect,
            "guest_response_sha256": hashlib.sha256(guest_response).hexdigest(),
            "host_result": trails[0]["disposition"],
            "effect_status": effect["status"],
            "reviewed": "unknown",
        }
    check(document.get("disposition") == "refused", f"{language}/{tag}: G5 public disposition {document}")
    outcome = "trap" if case_id == "PROBE-GUEST-TRAP-01" else "denied"
    check(document.get("outcome") == outcome, f"{language}/{tag}: G5 outcome {document}")
    events = _assert_events(world.bootstrap, tool_effect, "failed")
    check(
        events["terminal"].get("reason_code") == expected["terminal_reason_code"],
        f"{language}/{tag}: terminal reason {events['terminal']}",
    )
    connection.close()
    return {
        "language": language,
        "run_id": run_id,
        "effect_id": tool_effect,
        "host_result": trails[0]["disposition"],
        "error_code": expected["error_code"],
        "effect_status": effect["status"],
        "reviewed": outcome,
    }


def _business_output(response: bytes) -> bytes:
    decoded = hp.decode_response(response, kind="dispatch", output_budget=r1.LANE_BUDGET["output_bytes"])
    check(decoded.get("disposition") == "ok", f"guest response disposition {decoded.get('disposition')}")
    return bytes(decoded["output"])


def _transaction(gateway: Any) -> Any:
    built = getattr(gateway, "last_composition", None)
    raw = getattr(built, "raw", None)
    return getattr(raw, "transaction", None)


def _build_world(language: str) -> Any:
    r1.FIXTURE_RUN_ID = f"g6-{language}-{uuid.uuid4().hex[:8]}"
    original = r1.build_lane_fixtures
    r1.build_lane_fixtures = lambda world, run_id: {}
    try:
        return r1.build_world()
    finally:
        r1.build_lane_fixtures = original


def _bind_artifact(world: Any, connection: Any, artifact: Mapping[str, Any], effect_id: str) -> None:
    bootstrap = world.bootstrap
    input_doc = json.loads(
        scalar(bootstrap, "SELECT input::text FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    )
    pin_id = input_doc["pin_id"]
    provider_fiber = str(
        scalar(bootstrap, "SELECT provider_fiber_id FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pin_id,))
    )
    install = str(
        scalar(
            bootstrap,
            "SELECT install_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid",
            (provider_fiber,),
        )
    )
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT attestation_id FROM pgagent_wasm.artifact_build_attestation WHERE build_id=%s",
            (artifact["build_id"],),
        )
        attestation = str(cursor.fetchone()[0])
    with bootstrap.cursor() as cursor:
        cursor.execute("GRANT SELECT ON v29_cordis.episode_snapshots TO v29_runtime")
    bootstrap.commit()
    bound = call(
        connection,
        "SELECT v29_cordis.harness_bind_install_artifact(%s::bytea)",
        {
            "v": 1,
            "install_id": install,
            "build_id": artifact["build_id"],
            "approval_id": artifact["approval_id"],
            "attestation_id": attestation,
            "admission_id": artifact["admission_id"],
            "artifact_digest": artifact["artifact_digest"],
        },
    )
    check(
        bound.get("disposition") in ("committed", "refused")
        and bound.get("reason") in (None, "already_bound"),
        f"install artifact binding failed: {bound}",
    )
    connection.commit()


def _prepare_run(world: Any, language: str, args: Mapping[str, Any], tag: str) -> tuple[str, str]:
    bootstrap = world.bootstrap
    run_id = r1.start_run(world, f"g6-{language}-{tag}")
    driver = CordisSqlDriver(world.runtime, world.runtime, lease_ms=300_000, claim_owner=f"g6-{language}-{tag}-model")
    model = driver.step(run_id)
    check(model is not None and model.kind == "model_call", f"{language}/{tag}: model claim")
    fake = FakeProviderGateway(
        model_handler={
            "text": "use tool",
            "tool_calls": [
                {
                    "call_id": f"g6-{language}-{tag}-call",
                    "key": r1.TOOL_KEY,
                    "args": dict(args),
                }
            ],
            "interaction": None,
            "final": False,
            "usage": None,
        }
    )
    owner = fake.start(run_id, {"run_id": run_id}, {"run_id": run_id})
    result = fake.send(
        owner,
        GatewayDispatch(
            effect_id=model.effect_id,
            run_id=run_id,
            kind=model.kind,
            input=dict(model.input),
            context=dict(model.context),
        ),
    )
    receipt = driver.settle(run_id, model.effect_id, model.token, settlement_envelope(model, result))
    check(receipt.get("disposition") in {"committed", "replay"}, f"{language}/{tag}: model settlement {receipt}")
    tool = scalar(
        bootstrap,
        "SELECT effect_id FROM v29_cordis.effects "
        "WHERE run_id=%s::uuid AND kind='tool_call' AND status='ready' "
        "ORDER BY created_at LIMIT 1",
        (run_id,),
    )
    check(tool is not None, f"{language}/{tag}: tool effect ready")
    return run_id, str(tool)


def _worker_components(
    world: Any,
    language: str,
    tag: str,
    artifact: Mapping[str, Any],
    run_id: str,
    tool_effect: str,
) -> tuple[Any, G6InputGateway, RoutingGateway, Any, dict[str, Any]]:
    bootstrap = world.bootstrap
    connection = world.connect_runtime()
    writer = HarnessWriter(connection)
    invokers: list[Any] = []

    def compose_dispatch(**kwargs: Any) -> Any:
        budget = kwargs.pop("budget")
        invoker = r1.RecordingInvoker(
            kwargs["connection"],
            admission_id=kwargs["admission_id"],
            build_id=kwargs["build_id"],
            logical_artifact_id=kwargs["logical_artifact_id"],
            budget=budget,
        )
        invokers.append(invoker)
        return hd.compose_harness_dispatch(invoker=invoker, budget=budget, **kwargs)

    def ensure_stream(run: str) -> Any:
        value = call(writer, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", {"v": 1, "run_id": run})
        writer.commit()
        return value

    def identity_get(pin_id: str) -> Any:
        value = call(writer, "SELECT v29_cordis.harness_identity_get_v2(%s::bytea)", {"v": 1, "pin_id": pin_id})
        writer.rollback()
        return value

    worker_driver = CordisSqlDriver(writer, writer, lease_ms=300_000, claim_owner=f"g6-{language}-{tag}-worker")
    composition = HarnessRuntimeComposition(
        connection=writer,
        driver=worker_driver,
        ensure_stream=ensure_stream,
        identity_get=identity_get,
        compose_dispatch=compose_dispatch,
        output_decoder=_decode_output,
        budget=dict(r1.LANE_BUDGET),
    )
    tool_gateway = G6InputGateway(composition)
    model_gateway = FakeProviderGateway(
        model_handler={
            "text": "done",
            "tool_calls": [],
            "interaction": None,
            "final": True,
            "usage": None,
        }
    )
    gateway = RoutingGateway(model_gateway, tool_gateway, enabled=True)
    return worker_driver, tool_gateway, gateway, connection, {
        "invokers": invokers,
        "run_id": run_id,
        "tool_effect": tool_effect,
        "artifact": dict(artifact),
        "bootstrap": bootstrap,
    }


def _assert_events(connection: Any, effect_id: str, expected_outcome: str) -> dict[str, Any]:
    events = _event_rows(connection, effect_id)
    kinds = [kind for _, kind in events]
    seqs = [seq for seq, _ in events]
    check(kinds == ["harness.prepared", "harness.dispatched", "harness.settled"], f"event kinds {kinds}")
    check(seqs == [1, 2, 3], f"event seqs {seqs}")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT payload FROM v29_cordis.events "
            "WHERE entity_type='harness_attempt' AND payload->>'effect_id'=%s "
            "AND event_kind='harness.settled' ORDER BY entity_seq DESC LIMIT 1",
            (effect_id,),
        )
        row = cursor.fetchone()
    check(row is not None, "terminal event present")
    payload = row[0]
    if isinstance(payload, memoryview):
        payload = payload.tobytes()
    if isinstance(payload, (bytes, bytearray)):
        payload = json.loads(payload.decode("utf-8"))
    return {"event_kinds": kinds, "event_seqs": seqs, "terminal": payload, "outcome": expected_outcome}


def _normal_run(world: Any, language: str, artifact: Mapping[str, Any]) -> dict[str, Any]:
    run_id, tool_effect = _prepare_run(world, language, {"n": NORMAL_N}, "normal")
    # Bind once for this world; subsequent runs in this world reuse the same
    # install binding and the same declared artifact.
    bootstrap = world.bootstrap
    connection = world.connect_runtime()
    _bind_artifact(world, connection, artifact, tool_effect)
    connection.close()
    worker_driver, tool_gateway, gateway, connection, state = _worker_components(
        world, language, "normal", artifact, run_id, tool_effect
    )
    before = len(r1.receipt_ids(bootstrap))
    report = RuntimeWorker(worker_driver, gateway, max_steps=4, harness_opt_in=True).drive(run_id)
    invokers = state["invokers"]
    check(len(invokers) == 1, f"{language}: one G5 invoker for normal run, got {len(invokers)}; last_error={tool_gateway.last_error}; last_result={tool_gateway.last_result}; report={report}")
    invoker = invokers[0]
    guest_response = _guest_response(invoker)
    expected_response = _vector_response(NORMAL_N)
    check(guest_response == expected_response, f"{language}: guest response equals N=42 vector")
    business_output = _business_output(guest_response)
    check(
        business_output == canonical_json_bytes({"output": {"value": NORMAL_N}, "status": "ok", "usage": None}),
        f"{language}: business output equals canonical N=42 JSON",
    )
    check(invoker.execute_calls == 1, f"{language}: exactly one execute_step call ({invoker.execute_calls})")
    transaction = _transaction(tool_gateway)
    check(transaction is not None, f"{language}: T2 transaction is present")
    check(getattr(transaction, "commits", None) == 1, f"{language}: T2 commits {getattr(transaction, 'commits', None)}")
    check(getattr(transaction, "execute_calls", None) == 1, f"{language}: T2 execute calls {getattr(transaction, 'execute_calls', None)}")
    events = _assert_events(bootstrap, tool_effect, "succeeded")
    check(events["terminal"].get("outcome") == "succeeded", f"{language}: terminal outcome {events['terminal']}")
    effect = r1.effect_state(bootstrap, tool_effect)
    check(effect["status"] == "succeeded", f"{language}: effect status {effect['status']}")
    check(len(r1.receipt_ids(bootstrap)) == before + 1, f"{language}: receipt delta one")
    stream_count = int(
        scalar(
            bootstrap,
            "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid",
            (run_id,),
        )
    )
    check(stream_count >= 3, f"{language}: stream rows {stream_count}")
    trails = [item for item in report["trail"] if item.get("kind") == "tool_call"]
    check(len(trails) == 1, f"{language}: worker tool trails {trails}")
    check(trails[0]["disposition"] == "responded_ok", f"{language}: tool disposition {trails[0]}")
    check(trails[0]["settlement"] == "withheld", f"{language}: worker settlement {trails[0]}")
    check(trails[0]["driver_decision"] == "continue", f"{language}: worker decision {trails[0]}")
    check(report.get("terminal") is True, f"{language}: normal run is not terminal: {report}")
    model_trails = [item for item in report["trail"] if item.get("kind") == "model_call"]
    check(len(model_trails) >= 1, f"{language}: missing final model trail: {report['trail']}")
    # Duplicate after terminal settlement must replay with no new execution or
    # event/receipt; this is the G6 duplicate guard on the same real artifact.
    dup_owner = gateway.start(run_id, {}, {})
    last_claim_owner = scalar(
        bootstrap,
        "SELECT last_claim_owner FROM v29_cordis.effects WHERE effect_id=%s::uuid",
        (tool_effect,),
    )
    duplicate = gateway.send(
        dup_owner,
        GatewayDispatch(
            effect_id=tool_effect,
            run_id=run_id,
            kind="tool_call",
            input={},
            context={
                "attempt": int(effect["attempt"]),
                "fence": int(effect["fence"]),
                "owner": str(last_claim_owner),
            },
        ),
    )
    check(duplicate.replayed is True, f"{language}: duplicate did not replay: {duplicate}")
    check(duplicate.settlement == "withheld", f"{language}: duplicate settlement {duplicate.settlement}")
    check(invoker.execute_calls == 1, f"{language}: duplicate executed again")
    check(len(r1.receipt_ids(bootstrap)) == before + 1, f"{language}: duplicate added a receipt")
    check(_event_rows(bootstrap, tool_effect) == [(1, "harness.prepared"), (2, "harness.dispatched"), (3, "harness.settled")],
          f"{language}: duplicate changed event rows")
    again = RuntimeWorker(
        CordisSqlDriver(connection, connection, lease_ms=300_000, claim_owner=f"g6-{language}-again"),
        gateway,
        max_steps=4,
        harness_opt_in=True,
    ).drive(run_id)
    check(again["steps"] == 0, f"{language}: terminal re-drive steps {again['steps']}")
    check(len(r1.receipt_ids(bootstrap)) == before + 1, f"{language}: re-drive added a receipt")
    connection.close()
    return {
        "language": language,
        "run_id": run_id,
        "effect_id": tool_effect,
        "guest_response_sha256": hashlib.sha256(guest_response).hexdigest(),
        "guest_response_bytes": len(guest_response),
        "output_digest": hp.output_digest(business_output),
        "reviewed": "normal",
    }


def _failure_run(world: Any, language: str, artifact: Mapping[str, Any]) -> dict[str, Any]:
    run_id, tool_effect = _prepare_run(world, language, {"raw_input_hex": "0020000000000000"}, "fail")
    worker_driver, tool_gateway, gateway, connection, state = _worker_components(
        world, language, "fail", artifact, run_id, tool_effect
    )
    before = len(r1.receipt_ids(world.bootstrap))
    report = RuntimeWorker(worker_driver, gateway, max_steps=4, harness_opt_in=True).drive(run_id)
    invokers = state["invokers"]
    check(len(invokers) == 1, f"{language}: one G5 invoker for failure run")
    invoker = invokers[0]
    guest_response = _guest_response(invoker)
    expected = _vector_guest_negative("NEG-GUEST-INPUT-OVER-UINT53-01")
    check(guest_response == expected, f"{language}: guest failure response equals frozen vector")
    check(invoker.execute_calls == 1, f"{language}: failure execute_step count {invoker.execute_calls}")
    transaction = _transaction(tool_gateway)
    check(transaction is not None, f"{language}: failure T2 transaction is present")
    check(getattr(transaction, "commits", None) == 1, f"{language}: failure T2 commits {getattr(transaction, 'commits', None)}")
    events = _assert_events(world.bootstrap, tool_effect, "failed")
    check(events["terminal"].get("outcome") == "failed", f"{language}: failure terminal {events['terminal']}")
    effect = r1.effect_state(world.bootstrap, tool_effect)
    check(effect["status"] == "failed", f"{language}: failure effect status {effect['status']}")
    check(len(r1.receipt_ids(world.bootstrap)) == before + 1, f"{language}: failure receipt delta")
    trails = [item for item in report["trail"] if item.get("kind") == "tool_call"]
    check(len(trails) == 1, f"{language}: failure worker trails {trails}")
    check(trails[0]["disposition"] == "responded_error", f"{language}: failure disposition {trails[0]}")
    check(trails[0]["settlement"] == "withheld", f"{language}: failure worker settlement {trails[0]}")
    check(trails[0]["driver_decision"] == "continue", f"{language}: failure worker decision {trails[0]}")
    check(tool_gateway.last_result is not None and tool_gateway.last_result.error == {"code": "invalid_input"}, f"{language}: failure error {tool_gateway.last_result}")
    connection.close()
    return {
        "language": language,
        "run_id": run_id,
        "effect_id": tool_effect,
        "guest_response_sha256": hashlib.sha256(guest_response).hexdigest(),
        "reviewed": "failure",
    }


def _refused_run(world: Any, language: str, artifact: Mapping[str, Any]) -> dict[str, Any]:
    run_id, tool_effect = _prepare_run(
        world, language, {"n": NORMAL_N, "op": "g6.unsupported"}, "refused"
    )
    worker_driver, tool_gateway, gateway, connection, state = _worker_components(
        world, language, "refused", artifact, run_id, tool_effect
    )
    before = len(r1.receipt_ids(world.bootstrap))
    report = RuntimeWorker(worker_driver, gateway, max_steps=4, harness_opt_in=True).drive(run_id)
    invokers = state["invokers"]
    check(len(invokers) == 1, f"{language}: one G5 invoker for refused run")
    invoker = invokers[0]
    guest_response = _guest_response(invoker)
    expected = _vector_guest_negative("NEG-GUEST-UNSUPPORTED-OP-01")
    check(guest_response == expected, f"{language}: guest refused response equals frozen vector")
    check(invoker.execute_calls == 1, f"{language}: refused execute_step count {invoker.execute_calls}")
    transaction = _transaction(tool_gateway)
    check(transaction is not None, f"{language}: refused T2 transaction is present")
    check(getattr(transaction, "commits", None) == 1, f"{language}: refused T2 commits {getattr(transaction, 'commits', None)}")
    events = _assert_events(world.bootstrap, tool_effect, "failed")
    check(events["terminal"].get("outcome") == "failed", f"{language}: refused terminal {events['terminal']}")
    effect = r1.effect_state(world.bootstrap, tool_effect)
    check(effect["status"] == "failed", f"{language}: refused effect status {effect['status']}")
    check(len(r1.receipt_ids(world.bootstrap)) == before + 1, f"{language}: refused receipt delta")
    trails = [item for item in report["trail"] if item.get("kind") == "tool_call"]
    check(len(trails) == 1, f"{language}: refused worker trails {trails}")
    check(trails[0]["disposition"] == "responded_error", f"{language}: refused disposition {trails[0]}")
    check(trails[0]["settlement"] == "withheld", f"{language}: refused worker settlement {trails[0]}")
    check(trails[0]["driver_decision"] == "continue", f"{language}: refused worker decision {trails[0]}")
    check(
        tool_gateway.last_result is not None
        and tool_gateway.last_result.error == {"code": "unsupported_operation"},
        f"{language}: refused error {tool_gateway.last_result}",
    )
    connection.close()
    return {
        "language": language,
        "run_id": run_id,
        "effect_id": tool_effect,
        "guest_response_sha256": hashlib.sha256(guest_response).hexdigest(),
        "reviewed": "refused",
    }


def _legacy_run(world: Any) -> dict[str, Any]:
    run_id, tool_effect = _prepare_run(world, "legacy", {"n": NORMAL_N}, "legacy")
    connection = world.connect_runtime()
    legacy = FakeProviderGateway(
        model_handler={
            "text": "done",
            "tool_calls": [],
            "interaction": None,
            "final": True,
            "usage": None,
        },
        tool_handlers={r1.TOOL_KEY: {"status": "ok", "output": {"value": NORMAL_N}, "usage": None}},
    )
    worker = RuntimeWorker(
        CordisSqlDriver(connection, connection, lease_ms=300_000, claim_owner="g6-legacy"),
        legacy,
        max_steps=4,
    )
    report = worker.drive(run_id)
    effect = r1.effect_state(world.bootstrap, tool_effect)
    check(effect["status"] == "succeeded", f"legacy effect status {effect['status']}")
    check(int(scalar(
        world.bootstrap,
        "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND payload->>'effect_id'=%s",
        (tool_effect,),
    )) == 0, "harness_opt_in=False wrote Harness events")
    connection.close()
    return {"reviewed": "legacy_opt_in_false", "steps": report.get("steps"), "effect_id": tool_effect}


def _run_language(language: str) -> dict[str, Any]:
    component, metadata = build_formal_component(language)
    original_scratch_root = migrations.SCRATCH_ROOT
    world = _build_world(language)
    try:
        artifact = r1.build_artifact(
            world,
            f"g6-{language}",
            "",
            component=component,
            source=f"g6-{language}-formal-tree",
            warm_budget=dict(r1.LANE_BUDGET),
        )
        check(world.provisioning.get("migration_profile") == "g5h", "world profile is g5h")
        check(
            tuple(world.provisioning.get("applied_versions", [])) == tuple(migrations.G5H_REQUIRED_VERSIONS),
            f"g5h applied versions differ: {world.provisioning.get('applied_versions')}",
        )
        normal = _normal_run(world, language, artifact)
        failure = _failure_run(world, language, artifact)
        refused = _refused_run(world, language, artifact)
        unknown = _probe_run(world, language, artifact, "PROBE-GUEST-UNKNOWN-01")
        trap = _probe_run(world, language, artifact, "PROBE-GUEST-TRAP-01")
        denied = _probe_run(world, language, artifact, "PROBE-GUEST-DENIED-01")
        legacy = _legacy_run(world)
        return {
            "language": language,
            "component_digest": artifact["component_digest"],
            "component_bytes": artifact["component_bytes"],
            "build": metadata,
            "normal": normal,
            "failure": failure,
            "refused": refused,
            "unknown": unknown,
            "trap": trap,
            "denied": denied,
            "legacy": legacy,
            "g5h_applied": world.provisioning.get("applied_versions"),
        }
    finally:
        world.close()
        migrations.SCRATCH_ROOT = original_scratch_root


def main() -> int:
    evidence_root = LIVE_ROOT / f"run-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{os.getpid()}"
    evidence_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(evidence_root, 0o700)
    results = []
    try:
        for language in LANGUAGES:
            print(f"[world] formal language={language}", flush=True)
            results.append(_run_language(language))
        by_language = {item["language"]: item for item in results}
        expected_digest = hashlib.sha256(_vector_response(NORMAL_N)).hexdigest()
        expected_output_digest = hp.output_digest(
            canonical_json_bytes({"output": {"value": NORMAL_N}, "status": "ok", "usage": None})
        )
        for language in LANGUAGES:
            check(
                by_language[language]["normal"]["guest_response_sha256"] == expected_digest,
                f"{language}: normal response digest equals vector",
            )
            check(
                by_language[language]["normal"]["output_digest"] == expected_output_digest,
                f"{language}: normal output digest equals canonical JSON",
            )
            check(
                by_language[language]["refused"]["guest_response_sha256"]
                == hashlib.sha256(_vector_guest_negative("NEG-GUEST-UNSUPPORTED-OP-01")).hexdigest(),
                f"{language}: refused response digest equals vector",
            )
            expected_unknown = _probe_case("PROBE-GUEST-UNKNOWN-01")
            expected_unknown_bytes = base64.b64decode(expected_unknown["expected"]["response"]["data"], validate=True)
            check(
                by_language[language]["unknown"]["guest_response_sha256"]
                == hashlib.sha256(expected_unknown_bytes).hexdigest(),
                f"{language}: unknown response digest equals vector",
            )
        check(
            len({by_language[language]["normal"]["guest_response_sha256"] for language in LANGUAGES}) == 1,
            "C17/Rust/MoonBit normal response digest parity",
        )
        check(
            len({by_language[language]["normal"]["output_digest"] for language in LANGUAGES}) == 1,
            "C17/Rust/MoonBit normal output digest parity",
        )
        check(
            len({
                by_language[language]["unknown"]["guest_response_sha256"]
                for language in LANGUAGES
            }) == 1,
            "C17/Rust/MoonBit unknown response digest parity",
        )
        for probe_name in ("unknown", "trap", "denied"):
            check(
                len({
                    (by_language[language][probe_name]["host_result"],
                     by_language[language][probe_name]["effect_status"])
                    for language in LANGUAGES
                }) == 1,
                f"C17/Rust/MoonBit {probe_name} host classification parity",
            )
        document = {
            "schema": "v29-g6-live-evidence-v3",
            "languages": results,
            "normal_response_digest": expected_digest,
            "checks": CASES,
        }
        (evidence_root / "evidence.json").write_text(
            json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        print(f"[passed] v29 g6 live; languages={len(results)}; checks={CASES}; evidence={evidence_root}")
        return 0
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        print(f"[failed] v29 g6 live; cases={CASES}; error={exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
