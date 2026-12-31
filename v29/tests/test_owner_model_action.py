#!/usr/bin/env python3
"""B3-M-1/2/3 gate: the native owner model-action profile (default off).

A real disposable PostgreSQL scratch cluster carries a real g4v2 Cordis world.  The
owner entry `v29_owner_execute_model_v1` runs the frozen owner sequence — create ->
claim -> boundary -> visibility -> clock sample -> revalidate -> IDLE -> approval ->
action -> durable evidence -> op31 outcome -> settle — with only the action slot
replaced by a synchronous parent-process Python callback.

Covered:
  * static: both FFI symbols exist, the frozen callback ABI, the Python call seam;
  * success: exactly one op31, one settle, no second send; the model result is settled
    on the Cordis effect identity and the real settlement projection reads it back as a
    committed success;
  * typed error: the same lane, projected as a committed Cordis failure;
  * negatives: callback exception / malformed JSON / illegal status / oversize response
    and a valid `send_uncertain` envelope are all `send_uncertain` — no success settle,
    no second send; a valid `known_not_sent` envelope is the frozen not-sent refusal;
  * direct C-ABI negatives prove the Rust-side response validation and the length cap;
  * crash window: a durable model result for the same execution/attempt closes into
    recovery with zero callback invocations and zero ledger mutation;
  * legacy regression: `v29_owner_execute` keeps its exact frozen callback sequence.

No network, no provider, no pytest: a plain script where exit 0 means pass.
"""
from __future__ import annotations

import ctypes
import hashlib
import inspect
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import cordis_b5_fixture as fx  # noqa: E402
import test_agent_loop as agent_loop  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.exec import model_result, native  # noqa: E402
from v29.exec.tool_result import GuardLocalToolResultBuffer, tool_result_file_name  # noqa: E402
from v29.runtime.cordis_sql_driver import CordisSqlDriver  # noqa: E402
from v29.runtime.session import SessionAPI  # noqa: E402
from v29.runtime.settlement_projection import SettlementProjectionWriter  # noqa: E402

CASES = 0
POLICY = "0" * 64
MODEL_REQUEST = native._json_bytes({
    "messages": [{"content": "b3m gate request", "role": "user"}],
    "model": "deepseek-flash",
})
# The frozen callback sequence of the old owner entry, measured by
# test_g3_native_owner.py: create -> claim -> boundary -> visibility -> clock sample ->
# revalidate -> IDLE -> outcome -> settle.  The model lane must reproduce it exactly.
FROZEN_SEQUENCE = [
    native.OP_CREATE_OBLIGATION, native.OP_CLAIM_CORE, native.OP_BOUNDARY_CORE,
    native.OP_REREAD_BOUNDARY, native.OP_CLOCK_SAMPLE, native.OP_REVALIDATE,
    native.OP_TXN_OPEN, native.OP_RECORD_OUTCOME, native.OP_SETTLE,
]


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not bool(condition):
        raise AssertionError(f"line {inspect.currentframe().f_back.f_lineno}: {label}")


def scalar(connection: Any, sql: str, params=()) -> Any:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchone()
    connection.rollback()
    return value[0] if value is not None else None


def row(connection: Any, sql: str, params=()) -> Any:
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchone()
    connection.rollback()
    return value


# ---------------------------------------------------------------------------
# Request/response helpers.
# ---------------------------------------------------------------------------

def success_body(text: str = "b3m result") -> dict:
    return {"kind": "model_call", "result": {
        "final": True, "interaction": None, "text": text, "tool_calls": [], "usage": None}}


def error_body(code: str = "provider_rate_limited") -> dict:
    # The committed Cordis model receipt contract (v29_cordis.model_receipt_valid)
    # admits exactly {"code": text, "detail"?: object} in the model failure body.
    return {"kind": "model_call", "error": {"code": code}}


def response_bytes(status: str, *, body=None, error=None, wire_sha256=None,
                   residual_debt=None) -> bytes:
    return native._json_bytes({
        "schema": model_result.MODEL_ACTION_RESPONSE_SCHEMA,
        "v": 1,
        "status": status,
        "body": body,
        "error": error,
        "wire_sha256": wire_sha256,
        "residual_debt": residual_debt,
    })


def model_envelope(execution_id: str, effect: dict | None = None) -> dict:
    envelope = native.make_obligation_create_envelope(execution_id, POLICY)
    if effect is not None:
        envelope["payload"].update({
            "effect_id": str(effect["effect_id"]),
            "run_id": str(effect["run_id"]),
            "episode_id": str(effect["episode_id"]),
            "fiber_id": str(effect["fiber_id"]),
        })
    return envelope


def model_record(execution_id: str, owner: str, fence: str, effect: dict | None = None) -> dict:
    record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
    if effect is not None:
        # Settlement projection aligns the Cordis effect input digest with the V25
        # execution identity, exactly as the real process projection lane does.
        record["input_bytes_sha256"] = str(effect["input_digest"])
    return record


class ModelStub:
    """Stub `ModelActionCallback`: no network, no environment, no credential."""

    def __init__(self, response: bytes | None = None, *, failure: BaseException | None = None,
                 connection: Any | None = None) -> None:
        self.response = response
        self.failure = failure
        self.calls = 0
        self.requests: list[bytes] = []
        self.remaining: list[int] = []
        self.idle: list[bool] = []
        self._connection = connection

    def __call__(self, request: bytes, remaining_ms: int) -> bytes:
        self.calls += 1
        self.requests.append(request)
        self.remaining.append(int(remaining_ms))
        if self._connection is not None:
            self.idle.append(self._connection.get_transaction_status() == 0)
        if self.failure is not None:
            raise self.failure
        assert self.response is not None
        return self.response


# ---------------------------------------------------------------------------
# World setup (g4v2: real Cordis run/effect plus the V29 exec schema).
# ---------------------------------------------------------------------------

def open_world() -> SimpleNamespace:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "b3m-model-action")
    bootstrap = cluster.connect()
    handles = []
    try:
        registry = migrations._load_step_registry(profile="g4v2")
        applied = migrations._apply_registered_steps(bootstrap, registry)
        check(tuple(applied) == migrations.G4V2_REQUIRED_VERSIONS,
              f"g4v2 migration chain applied exactly: {applied}")
        loader_handle = fx.open_login(cluster, "v29_loader_admin")
        runtime_handle = fx.open_login(cluster, "v29_runtime")
        handles.extend([loader_handle, runtime_handle])
        loader = loader_handle.connection
        root = fx.install_root(loader, label="B3-M root")
        root_owner = fx.activate(loader, bootstrap, root.payload["fiber_id"], max_steps=64,
                                 label="B3-M root activation").owner
        model = fx.install_owned(
            loader, bootstrap, root_owner,
            provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                       "contract_version": "b3m-model-v1"}],
            label="B3-M model provider",
        )
        fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=64,
                    label="B3-M model activation")
        runner = fx.install_owned(loader, bootstrap, root_owner,
                                  requires=["slot:model:main"], label="B3-M runner")
        runner_owner = fx.activate(loader, bootstrap, runner.payload["fiber_id"], max_steps=64,
                                   label="B3-M runner activation").owner
        with bootstrap.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_cordis.compensation_policies "
                "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
                " unknown_safe, approval_required, created_by) "
                "VALUES (%s, 'b3m', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'b3m-test')",
                (POLICY,),
            )
        bootstrap.commit()
        return SimpleNamespace(
            cluster=cluster, bootstrap=bootstrap, loader=loader,
            runtime=runtime_handle.connection, runtime_login=runtime_handle.login,
            runner_fiber=runner_owner.fiber_id, handles=handles,
        )
    except BaseException:
        for handle in handles:
            try:
                handle.close()
            except Exception:
                pass
        try:
            bootstrap.close()
        except Exception:
            pass
        try:
            cluster.destroy()
        except Exception:
            pass
        raise


def close_world(world: SimpleNamespace) -> None:
    for handle in world.handles:
        try:
            handle.close()
        except Exception:
            pass
    world.bootstrap.close()
    world.cluster.destroy()
    check(migrations._cleanup_proof_ok(world.cluster.cleanup_proof),
          f"scratch cleanup proof is complete: {world.cluster.cleanup_proof}")


def open_exec_owner_login(cluster: Any, owner: str, fence: str) -> Any:
    login = f"v29_b3m_owner_{uuid.uuid4().hex[:10]}"
    with cluster.connect() as bootstrap:
        with bootstrap.cursor() as cursor:
            cursor.execute(
                "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                "NOREPLICATION NOBYPASSRLS")
            cursor.execute("GRANT v29_exec_owner TO " + login)
    connection = cluster.connect(login=login)
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,60000,1000)",
            (owner, fence))
    connection.commit()
    return connection


def start_run(world: SimpleNamespace) -> str:
    api = SessionAPI(agent_loop.SqlSessionPort(world.runtime))
    started = api.start(
        principal=world.runtime_login,
        client_session_key="b3m-client-" + uuid.uuid4().hex,
        request_key="b3m-start-" + uuid.uuid4().hex,
        input={"text": "b3m"},
        budget={"steps": 4},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(started["ok"] and started["disposition"] == "committed", "session start commits")
    return str(started["run_id"])


def claim_model_step(world: SimpleNamespace) -> tuple[str, Any, Any]:
    run_id = start_run(world)
    driver = CordisSqlDriver(world.runtime, world.runtime, lease_ms=3000, claim_owner="b3m-worker")
    step = driver.step(run_id)
    check(step is not None and step.kind == "model_call", "a ready model_call effect is claimable")
    return run_id, driver, step


def effect_row(connection: Any, effect_id: str) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT effect_id::text, run_id::text, episode_id::text, fiber_id::text, kind, status, "
            "       input_digest FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (str(effect_id),))
        value = cursor.fetchone()
    connection.rollback()
    check(value is not None, f"effect {effect_id} exists")
    return {"effect_id": value[0], "run_id": value[1], "episode_id": value[2],
            "fiber_id": value[3], "kind": value[4], "status": value[5], "input_digest": value[6]}


def request_rows(connection: Any, effect_id: str) -> list[dict]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT request_key, verb FROM v29_cordis.requests WHERE effect_id=%s::uuid "
            "ORDER BY created_at, request_key", (str(effect_id),))
        rows = cursor.fetchall()
    connection.rollback()
    return [{"request_key": value[0], "verb": value[1]} for value in rows]


def op31_requests(transport: native.PermitAuthorityTransport, start: int) -> list[dict]:
    found = []
    for raw in transport.requests[start:]:
        value = json.loads(raw)
        if int(value.get("op", 0)) == native.OP_RECORD_OUTCOME:
            found.append(value)
    return found


def new_evidence_dir(root: str, execution_id: str) -> str:
    path = os.path.join(root, execution_id)
    os.mkdir(path, 0o700)
    return path


# ---------------------------------------------------------------------------
# Cases.
# ---------------------------------------------------------------------------

def static_checks() -> None:
    native.build(with_custody=True)
    lib = native._library()
    check(hasattr(lib, "v29_owner_execute"), "frozen symbol v29_owner_execute remains exported")
    check(hasattr(lib, "v29_owner_execute_model_v1"),
          "B3-M symbol v29_owner_execute_model_v1 is exported")
    check(ctypes.cast(lib.v29_owner_execute, ctypes.c_void_p).value
          != ctypes.cast(lib.v29_owner_execute_model_v1, ctypes.c_void_p).value,
          "the model entry is a distinct exported function, not an alias")
    check(hasattr(native.NativeOwnerModelExecute, "execute_model"),
          "the Python seam exposes NativeOwnerModelExecute.execute_model")
    check(getattr(native.ModelActionCallback, "_is_protocol", False) is True,
          "ModelActionCallback is a typing Protocol")
    abi = native.MODEL_ACTION_ABI
    check(abi._restype_ is ctypes.c_int, "the callback ABI returns int32")
    check(list(abi._argtypes_) == [
        ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint64,
        ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t),
    ], "the Python ctypes ABI mirrors the frozen C signature")
    source = (ROOT / "v29/exec/native/src/lib.rs").read_text()
    for token in ("v29-owner-execute/v1", "v29-owner-execute-model/v1",
                  "v29-model-action-response/v1", "v29-model-action-response/absent"):
        check(token in source, f"lib.rs names the frozen schema/domain {token}")
    abi_region = source.split('pub type ModelActionV1 = unsafe extern "C" fn(', 1)[1].split(") -> i32;", 1)[0]
    expected = ["context: *mut std::ffi::c_void", "request: *const u8", "request_len: usize",
                "remaining_ms: u64", "response: *mut u8", "response_cap: usize",
                "response_len: *mut usize"]
    positions = [abi_region.find(parameter) for parameter in expected]
    check(all(position >= 0 for position in positions) and positions == sorted(positions),
          "the frozen callback ABI parameter list is declared in order")
    legacy_signature = source.split('pub unsafe extern "C" fn v29_owner_execute(', 1)[1] \
        .split(') -> i64 {', 1)[0]
    check("ModelActionV1" not in legacy_signature and "model_" not in legacy_signature,
          "the frozen entry signature carries no model callback parameter")


def run_success_and_projection(world: SimpleNamespace, transport: native.PermitAuthorityTransport,
                               owner: native.NativeOwnerModelExecute, evidence_root: str) -> None:
    run_id, driver, step = claim_model_step(world)
    effect = effect_row(world.bootstrap, str(step.effect_id))
    execution_id = "exec-b3m-ok-" + uuid.uuid4().hex[:10]
    record = model_record(execution_id, world.owner, world.fence, effect)
    envelope = model_envelope(execution_id, effect)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    wire = hashlib.sha256(b"b3m stub provider wire").hexdigest()
    body = success_body()
    stub = ModelStub(response_bytes("responded_ok", body=body, wire_sha256=wire),
                     connection=world.owner_connection)
    call_start = len(transport.calls)
    request_start = len(transport.requests)
    transaction_start = transport.transactions

    code, report = owner.execute_model(record=record, auth=world.auth, evidence_dir=evidence_dir,
                                       obligation_envelope=envelope,
                                       model_request=MODEL_REQUEST, callback=stub)
    check(code == 0 and report.get("stage") == "settled" and report.get("reason") == "committed",
          f"successful model action settles through the frozen owner flow: {code} {report}")
    check(report.get("action_attempted") is True and report.get("outcome") == "responded_ok",
          f"the settled report carries the responded_ok action facts: {report}")
    check(report.get("schema") == "v29-owner-execute-report/v1" and len(report.get("outcome_digest", "")) == 64,
          f"the report keeps the frozen schema and a sha256 outcome digest: {report}")
    check(stub.calls == 1, "the model callback is invoked exactly once")
    check(stub.requests == [MODEL_REQUEST], "the opaque model request bytes reach the callback unchanged")
    check(stub.remaining == [250], "remaining_ms carries the validated action deadline")
    check(stub.idle == [True], "the model action runs while the owner connection is IDLE")
    check(transport.calls[call_start:] == FROZEN_SEQUENCE,
          f"the model lane reproduces the frozen owner callback sequence: {transport.calls[call_start:]}")
    check(transport.transactions - transaction_start == 8,
          "the model lane commits the same eight short owner transactions")
    check(world.owner_connection.get_transaction_status() == 0,
          "the owner connection is IDLE after the model action")
    op31 = op31_requests(transport, request_start)
    check(len(op31) == 1 and "model_result" in op31[0] and "tool_result" not in op31[0],
          f"exactly one op31 carries model_result (never tool_result): {op31}")
    metadata = op31[0]["model_result"]
    check(set(metadata) == {"effect_id", "local_buffer_digest", "outcome", "path", "response_digest"},
          f"the op31 model_result metadata is the frozen five-field set: {metadata}")
    check(metadata["outcome"] == "responded_ok" and metadata["effect_id"] == str(step.effect_id),
          "the op31 model_result is bound to the settled outcome and Cordis effect")
    loaded = model_result.load_validated_model_result(
        metadata, "responded_ok", op31[0]["evidence"]["response_digest"], execution_id, 1)
    body_digest = hashlib.sha256(native._json_bytes(body)).hexdigest()
    check(loaded["body"] == body and loaded["normalized_value"] == body,
          "the validated model result restores the canonical model body")
    check(loaded["response_digest"] == body_digest == metadata["response_digest"],
          "the response digest is sha256 of the canonical body bytes")
    check(loaded["exact_response_bytes"] == native._json_bytes(body),
          "the persisted exact bytes are the canonical model body")
    check(loaded["effect_id"] == str(step.effect_id),
          "the model result keeps the Cordis effect identity")

    execution = row(world.owner_connection,
                    "SELECT core_state, outcome, outcome_digest FROM v29_exec.execution_records "
                    "WHERE execution_id=%s AND attempt=1", (execution_id,))
    check(execution is not None and execution[0] == "SETTLED" and execution[1] == "responded_ok"
          and execution[2] == report.get("outcome_digest"),
          f"the owner settles the original execution once: {execution}")
    records = row(world.owner_connection,
                  "SELECT settlement_state, effect_id::text, response_digest, "
                  "       normalized_value IS NOT NULL, exact_response_bytes IS NOT NULL "
                  "  FROM v29_exec.tool_result_records "
                  " WHERE external_execution_id=%s AND attempt=1", (execution_id,))
    check(records is not None and records[0] == "settled"
          and records[1] == str(step.effect_id) and records[2] == body_digest
          and records[3] is True and records[4] is False,
          f"the model result is settled on the effect identity in normalized form: {records}")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s", (execution_id,)) == 1,
          "exactly one settle receipt exists for the model action")
    evidence = row(world.owner_connection,
                   "SELECT observation, response_digest, wire_sha256, cleanup_status "
                   "  FROM v29_exec.evidence_index WHERE execution_id=%s AND attempt=1", (execution_id,))
    check(evidence is not None and evidence[0] == "responded_ok" and evidence[1] == body_digest
          and evidence[2] == wire and evidence[3] == "not_applicable",
          f"the evidence row binds the model response digest and wire digest: {evidence}")
    files = sorted(os.listdir(evidence_dir))
    buffer_name = tool_result_file_name(execution_id, 1, metadata["local_buffer_digest"])
    check(len(files) == 2 and buffer_name in files,
          f"the guard-local model buffer uses the frozen tool-result file naming: {files}")
    check(hashlib.sha256(Path(evidence_dir, buffer_name).read_bytes()).hexdigest()
          == metadata["local_buffer_digest"],
          "the guard-local buffer holds the exact canonical response bytes")
    check(len(files) == 2 and len([name for name in files if name != buffer_name]) == 1,
          "exactly one durable owner evidence file accompanies the buffer")

    writer = SettlementProjectionWriter(driver)
    projected = writer.project_effect(run_id, str(step.effect_id), dict(step.token))
    after = effect_row(world.bootstrap, str(step.effect_id))
    check(projected.disposition == "committed" and after["status"] == "succeeded",
          f"the real settlement projection reads the model result back as a committed success: {projected}")
    receipts = request_rows(world.bootstrap, str(step.effect_id))
    replay = writer.project_effect(run_id, str(step.effect_id), dict(step.token))
    check(replay.disposition == "replay" and effect_row(world.bootstrap, str(step.effect_id)) == after
          and request_rows(world.bootstrap, str(step.effect_id)) == receipts,
          f"a repeated projection is an exact replay, not a second terminal write: {replay}")
    check(stub.calls == 1, "projection never resends the model action")

    # A repeat invocation is not a retryable action.  With the durable local slot still
    # present it closes into recovery before any ledger call; even with an empty
    # evidence directory the claim CAS refuses the durable intent.  The callback is
    # never reached again in either shape.
    repeat_stub = ModelStub(response_bytes("responded_ok", body=body), connection=world.owner_connection)
    repeat_start = len(transport.calls)
    code, repeat = owner.execute_model(record=record, auth=world.auth, evidence_dir=evidence_dir,
                                       obligation_envelope=envelope,
                                       model_request=MODEL_REQUEST, callback=repeat_stub)
    check(code == 1 and repeat.get("stage") == "tool_result_recovery"
          and repeat.get("reason") == "durable_tool_result_exists"
          and repeat.get("action_attempted") is False,
          f"a repeat with the durable slot still present closes into recovery: {code} {repeat}")
    check(transport.calls[repeat_start:] == [],
          "the recovery repeat performs zero ledger calls")
    fresh_dir = new_evidence_dir(evidence_root, execution_id + "-repeat")
    code, claim_repeat = owner.execute_model(record=record, auth=world.auth, evidence_dir=fresh_dir,
                                             obligation_envelope=envelope,
                                             model_request=MODEL_REQUEST, callback=repeat_stub)
    check(code == 1 and claim_repeat.get("stage") == "claim"
          and claim_repeat.get("reason") == "intent_already_exists"
          and claim_repeat.get("action_attempted") is False,
          f"even without the local slot the claim CAS refuses a second model action: {code} {claim_repeat}")
    check(repeat_stub.calls == 0, "the refused repeats invoke zero model callbacks")
    check(native.OP_RECORD_OUTCOME not in transport.calls[repeat_start:]
          and native.OP_SETTLE not in transport.calls[repeat_start:],
          "the refused repeats write no second outcome and no second settle")


def run_error_projection(world: SimpleNamespace, transport: native.PermitAuthorityTransport,
                         owner: native.NativeOwnerModelExecute, evidence_root: str) -> None:
    run_id, driver, step = claim_model_step(world)
    effect = effect_row(world.bootstrap, str(step.effect_id))
    execution_id = "exec-b3m-err-" + uuid.uuid4().hex[:10]
    record = model_record(execution_id, world.owner, world.fence, effect)
    envelope = model_envelope(execution_id, effect)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    body = error_body()
    stub = ModelStub(response_bytes("responded_error", body=body), connection=world.owner_connection)
    request_start = len(transport.requests)
    code, report = owner.execute_model(record=record, auth=world.auth, evidence_dir=evidence_dir,
                                       obligation_envelope=envelope,
                                       model_request=MODEL_REQUEST, callback=stub)
    check(code == 0 and report.get("stage") == "settled" and report.get("outcome") == "responded_error",
          f"a typed model error settles through the same frozen flow: {code} {report}")
    records = row(world.owner_connection,
                  "SELECT settlement_state, effect_id::text, normalized_value IS NOT NULL, "
                  "       exact_response_bytes IS NOT NULL "
                  "  FROM v29_exec.tool_result_records "
                  " WHERE external_execution_id=%s AND attempt=1", (execution_id,))
    check(records is not None and records[0] == "settled" and records[1] == str(step.effect_id)
          and records[2] is False and records[3] is True,
          f"the typed error is promoted as exact bytes, not a normalized success: {records}")
    metadata = op31_requests(transport, request_start)[0]["model_result"]
    loaded = model_result.load_validated_model_result(
        metadata, "responded_error", hashlib.sha256(native._json_bytes(body)).hexdigest(),
        execution_id, 1)
    check(loaded["normalized_value"] is None
          and loaded["exact_response_bytes"] == native._json_bytes(body),
          "the validated typed error keeps the canonical body as exact bytes only")
    projected = SettlementProjectionWriter(driver).project_effect(
        run_id, str(step.effect_id), dict(step.token))
    after = effect_row(world.bootstrap, str(step.effect_id))
    check(projected.disposition == "committed" and after["status"] == "failed",
          f"the real projection terminates the model error as a committed failure: {projected}")


def run_uncertain_case(world: SimpleNamespace, transport: native.PermitAuthorityTransport,
                       owner: native.NativeOwnerModelExecute, evidence_root: str, *,
                       label: str, stub: ModelStub, expected_error: str | None) -> None:
    execution_id = "exec-b3m-" + label + "-" + uuid.uuid4().hex[:8]
    record = model_record(execution_id, world.owner, world.fence)
    envelope = model_envelope(execution_id)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    call_start = len(transport.calls)
    request_start = len(transport.requests)
    code, report = owner.execute_model(record=record, auth=world.auth, evidence_dir=evidence_dir,
                                       obligation_envelope=envelope,
                                       model_request=MODEL_REQUEST, callback=stub)
    check(code == 0 and report.get("stage") == "settled"
          and report.get("outcome") == "send_uncertain" and report.get("action_attempted") is True,
          f"[{label}] an unclassified model action settles as send_uncertain: {code} {report}")
    check(stub.calls == 1, f"[{label}] the callback is attempted exactly once")
    check(transport.calls[call_start:] == FROZEN_SEQUENCE,
          f"[{label}] send_uncertain keeps the frozen owner sequence: {transport.calls[call_start:]}")
    if expected_error is not None:
        check(expected_error in (owner.callback_error + " " + owner.response_error),
              f"[{label}] the boundary recorded the typed failure ({expected_error!r}): "
              f"callback={owner.callback_error!r} response={owner.response_error!r}")
    else:
        check(owner.callback_error == "" and owner.response_error == "",
              f"[{label}] a valid send_uncertain envelope is a classified result, "
              f"not an adapter error: {owner.callback_error!r} {owner.response_error!r}")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.tool_result_records "
                 " WHERE external_execution_id=%s", (execution_id,)) == 0,
          f"[{label}] send_uncertain never fabricates a durable model result")
    execution = row(world.owner_connection,
                    "SELECT core_state, outcome FROM v29_exec.execution_records "
                    " WHERE execution_id=%s AND attempt=1", (execution_id,))
    check(execution == ("SETTLED", "send_uncertain"),
          f"[{label}] the execution is settled exactly once as send_uncertain: {execution}")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s",
                 (execution_id,)) == 1,
          f"[{label}] exactly one settle receipt exists")
    op31 = op31_requests(transport, request_start)
    check(len(op31) == 1 and "model_result" not in op31[0] and "tool_result" not in op31[0],
          f"[{label}] a send_uncertain outcome carries no result metadata: {op31}")
    evidence = row(world.owner_connection,
                   "SELECT observation, cleanup_status FROM v29_exec.evidence_index "
                   " WHERE execution_id=%s AND attempt=1", (execution_id,))
    check(evidence == ("send_uncertain", "unknown"),
          f"[{label}] the evidence reports unknown cleanup for an unclassified send: {evidence}")
    files = os.listdir(evidence_dir)
    check(len(files) == 1 and not files[0].startswith("tool-result-"),
          f"[{label}] send_uncertain leaves durable evidence but no model-result buffer: {files}")


def run_known_not_sent(world: SimpleNamespace, transport: native.PermitAuthorityTransport,
                       owner: native.NativeOwnerModelExecute, evidence_root: str) -> None:
    execution_id = "exec-b3m-notsent-" + uuid.uuid4().hex[:8]
    record = model_record(execution_id, world.owner, world.fence)
    envelope = model_envelope(execution_id)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    stub = ModelStub(response_bytes("known_not_sent"), connection=world.owner_connection)
    call_start = len(transport.calls)
    code, report = owner.execute_model(record=record, auth=world.auth, evidence_dir=evidence_dir,
                                       obligation_envelope=envelope,
                                       model_request=MODEL_REQUEST, callback=stub)
    check(code == 1 and report.get("stage") == "model_action"
          and report.get("reason") == "known_not_sent"
          and report.get("outcome") == "known_not_sent"
          and report.get("action_attempted") is False,
          f"a proven zero-send model response takes the frozen not-sent refusal: {code} {report}")
    check(stub.calls == 1, "the proven not-sent classification came from one callback")
    check(transport.calls[call_start:] == FROZEN_SEQUENCE[:7],
          f"known_not_sent stops before op31 and settle: {transport.calls[call_start:]}")
    execution = row(world.owner_connection,
                    "SELECT core_state, outcome FROM v29_exec.execution_records "
                    " WHERE execution_id=%s AND attempt=1", (execution_id,))
    check(execution == ("DISPATCHED", None),
          f"known_not_sent writes no outcome for the original execution: {execution}")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s",
                 (execution_id,)) == 0,
          "known_not_sent settles nothing")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.tool_result_records "
                 " WHERE external_execution_id=%s", (execution_id,)) == 0,
          "known_not_sent records no model result")
    files = os.listdir(evidence_dir)
    check(len(files) == 1 and not files[0].startswith("tool-result-"),
          f"known_not_sent keeps owner evidence but writes no model-result buffer: {files}")


def run_direct_abi_case(world: SimpleNamespace, transport: native.PermitAuthorityTransport,
                        evidence_root: str, *, label: str, behaviour) -> None:
    """Call the frozen C entry directly with a hand-written callback (no Python adapter)."""
    execution_id = "exec-b3m-abi-" + label + "-" + uuid.uuid4().hex[:8]
    record = model_record(execution_id, world.owner, world.fence)
    envelope = model_envelope(execution_id)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    request = {
        "schema": "v29-owner-execute-model/v1",
        "record": record,
        "auth": world.auth,
        "evidence_dir": evidence_dir,
        "obligation_envelope": envelope,
        "model_request": MODEL_REQUEST.decode("utf-8"),
    }
    raw_request = native._json_bytes(request)
    calls = {"count": 0, "remaining": []}

    def invoke(_context, _request, _request_len, remaining_ms, response, response_cap, response_len):
        calls["count"] += 1
        calls["remaining"].append(int(remaining_ms))
        return behaviour(response, int(response_cap), response_len)

    raw_callback = native.MODEL_ACTION_ABI(invoke)
    lib = native._library()
    lib.v29_owner_execute_model_v1.restype = ctypes.c_int64
    lib.v29_owner_execute_model_v1.argtypes = [
        native.LEDGER_CALL, native.MODEL_ACTION_ABI, ctypes.c_void_p, ctypes.c_char_p,
        ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t,
    ]
    buffer = ctypes.create_string_buffer(65536)
    call_start = len(transport.calls)
    code = lib.v29_owner_execute_model_v1(
        transport.callback, raw_callback, None, raw_request, len(raw_request),
        buffer, len(buffer))
    report = json.loads(buffer.value.decode("utf-8")) if buffer.value else {}
    check(int(code) == 0 and report.get("stage") == "settled"
          and report.get("outcome") == "send_uncertain" and report.get("action_attempted") is True,
          f"[{label}] the C boundary turns an unvalidatable response into send_uncertain: {code} {report}")
    check(calls["count"] == 1, f"[{label}] the raw callback is invoked exactly once")
    check(calls["remaining"] == [250],
          f"[{label}] the C boundary passes the validated remaining_ms=250: {calls['remaining']}")
    check(transport.calls[call_start:] == FROZEN_SEQUENCE,
          f"[{label}] the direct C entry keeps the frozen owner sequence: {transport.calls[call_start:]}")
    execution = row(world.owner_connection,
                    "SELECT core_state, outcome FROM v29_exec.execution_records "
                    " WHERE execution_id=%s AND attempt=1", (execution_id,))
    check(execution == ("SETTLED", "send_uncertain"),
          f"[{label}] the direct entry settles send_uncertain and never a success: {execution}")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.tool_result_records "
                 " WHERE external_execution_id=%s", (execution_id,)) == 0,
          f"[{label}] the direct entry stores no model result for an invalid response")


def run_python_preflight_negative(world: SimpleNamespace,
                                 transport: native.PermitAuthorityTransport,
                                 owner: native.NativeOwnerModelExecute,
                                 evidence_root: str) -> None:
    """A malformed/oversize model request is a zero-send, zero-ledger refusal."""
    execution_id = "exec-b3m-preflight-" + uuid.uuid4().hex[:8]
    record = model_record(execution_id, world.owner, world.fence)
    envelope = model_envelope(execution_id)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    stub = ModelStub(response_bytes("responded_ok", body=success_body()),
                     connection=world.owner_connection)
    call_start = len(transport.calls)
    for label, request in (("empty", b""),
                           ("noncanonical", b'{ "model": "deepseek-flash" }'),
                           ("oversize", native._json_bytes({"text": "x" * (64 * 1024)}))):
        code, report = owner.execute_model(record=record, auth=world.auth,
                                           evidence_dir=evidence_dir,
                                           obligation_envelope=envelope,
                                           model_request=request, callback=stub)
        check(code == 1 and report.get("stage") == "input"
              and report.get("action_attempted") is False
              and str(report.get("reason", "")).startswith(("malformed_model_request",
                                                            "model_request_not_canonical")),
              f"[preflight:{label}] the Python seam refuses a bad model request before the C ABI: "
              f"{code} {report}")
    check(stub.calls == 0, "the preflight refusals invoke zero model callbacks")
    check(transport.calls[call_start:] == [],
          f"the preflight refusals perform zero ledger calls: {transport.calls[call_start:]}")
    check(os.listdir(evidence_dir) == [], "the preflight refusals write no local evidence")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s",
                 (execution_id,)) == 0,
          "the preflight refusals write no execution record")


def run_crash_recovery(world: SimpleNamespace, transport: native.PermitAuthorityTransport,
                       owner: native.NativeOwnerModelExecute, evidence_root: str) -> None:
    execution_id = "exec-b3m-recovery-" + uuid.uuid4().hex[:8]
    record = model_record(execution_id, world.owner, world.fence)
    envelope = model_envelope(execution_id)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    payload = response_bytes("responded_ok", body=success_body("already durable"))
    buffered = GuardLocalToolResultBuffer(evidence_dir, execution_id, 1).write_exact_once(payload)
    check(Path(buffered.path).name == tool_result_file_name(execution_id, 1, buffered.digest),
          "the crash fixture wrote the frozen digest-addressed slot")
    stub = ModelStub(response_bytes("responded_ok", body=success_body("must not run")),
                     connection=world.owner_connection)
    call_start = len(transport.calls)
    code, report = owner.execute_model(record=record, auth=world.auth, evidence_dir=evidence_dir,
                                       obligation_envelope=envelope,
                                       model_request=MODEL_REQUEST, callback=stub)
    check(code == 1 and report.get("stage") == "tool_result_recovery"
          and report.get("reason") == "durable_tool_result_exists"
          and report.get("action_attempted") is False,
          f"a durable model result closes into recovery before any ledger mutation: {code} {report}")
    check(stub.calls == 0, "crash recovery invokes zero model callbacks")
    check(transport.calls[call_start:] == [],
          f"crash recovery performs zero ledger calls: {transport.calls[call_start:]}")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s",
                 (execution_id,)) == 0,
          "crash recovery writes no execution record")
    check(scalar(world.owner_connection,
                 "SELECT count(*) FROM v29_exec.external_obligations WHERE external_execution_id=%s",
                 (execution_id,)) == 0,
          "crash recovery creates no obligation")
    check(len(os.listdir(evidence_dir)) == 1,
          "crash recovery leaves the single durable slot untouched")


def run_legacy_regression(world: SimpleNamespace, transport: native.PermitAuthorityTransport,
                          evidence_root: str) -> None:
    execution_id = "exec-b3m-legacy-" + uuid.uuid4().hex[:8]
    record = model_record(execution_id, world.owner, world.fence)
    envelope = model_envelope(execution_id)
    evidence_dir = new_evidence_dir(evidence_root, execution_id)
    driver = native.NativeOwnerExecute(transport)
    call_start = len(transport.calls)
    code, report = driver.execute(record, world.auth, evidence_dir, envelope)
    check(code == 0 and report.get("stage") == "settled" and report.get("action_attempted") is True,
          f"the frozen entry still settles its offline fixture action: {code} {report}")
    check(transport.calls[call_start:] == FROZEN_SEQUENCE,
          f"the frozen entry keeps its exact callback sequence: {transport.calls[call_start:]}")
    check(report.get("outcome_digest") is not None
          and report.get("settle_receipt_id") is not None,
          f"the frozen entry keeps its settled report fields: {report}")


def live_checks() -> None:
    world = open_world()
    owner_connection = None
    try:
        owner = "b3m-owner-" + uuid.uuid4().hex[:8]
        fence = "b3m-fence-" + uuid.uuid4().hex[:8]
        owner_connection = open_exec_owner_login(world.cluster, owner, fence)
        world.owner = owner
        world.fence = fence
        world.owner_connection = owner_connection
        world.auth = native.make_auth(owner, fence)
        transport = native.PermitAuthorityTransport(owner_connection)
        model_owner = native.NativeOwnerModelExecute(transport)

        with tempfile.TemporaryDirectory(prefix="v29-b3m-evidence-") as evidence_root:
            run_success_and_projection(world, transport, model_owner, evidence_root)
            run_error_projection(world, transport, model_owner, evidence_root)
            run_uncertain_case(
                world, transport, model_owner, evidence_root, label="callback_raises",
                stub=ModelStub(failure=RuntimeError("stub provider exploded"), connection=owner_connection),
                expected_error="stub provider exploded")
            run_uncertain_case(
                world, transport, model_owner, evidence_root, label="malformed_json",
                stub=ModelStub(b'{"schema":"v29-model-action-response/v1","v":1,',
                               connection=owner_connection),
                expected_error="model_response_malformed")
            run_uncertain_case(
                world, transport, model_owner, evidence_root, label="illegal_status",
                stub=ModelStub(response_bytes("provider_error", wire_sha256="a" * 64),
                               connection=owner_connection),
                expected_error="model_response_status")
            run_uncertain_case(
                world, transport, model_owner, evidence_root, label="oversize_response",
                stub=ModelStub(response_bytes("responded_ok", body=success_body("x" * 70000),
                                              wire_sha256="a" * 64),
                               connection=owner_connection),
                expected_error="model_response_too_large")
            run_uncertain_case(
                world, transport, model_owner, evidence_root, label="send_uncertain",
                stub=ModelStub(response_bytes("send_uncertain", wire_sha256="a" * 64),
                               connection=owner_connection),
                expected_error=None)
            run_known_not_sent(world, transport, model_owner, evidence_root)
            noncanonical = b'{ "schema":"v29-model-action-response/v1" }'

            def write_noncanonical(response, cap, length) -> int:
                ctypes.memmove(response, noncanonical, len(noncanonical))
                length[0] = len(noncanonical)
                return 0

            def write_oversize_length(response, cap, length) -> int:
                length[0] = cap + 1
                return 0

            def write_empty_length(response, cap, length) -> int:
                length[0] = 0
                return 0

            run_direct_abi_case(world, transport, evidence_root,
                                label="noncanonical", behaviour=write_noncanonical)
            run_direct_abi_case(world, transport, evidence_root,
                                label="oversize_length", behaviour=write_oversize_length)
            run_direct_abi_case(world, transport, evidence_root,
                                label="empty_response", behaviour=write_empty_length)
            run_python_preflight_negative(world, transport, model_owner, evidence_root)
            run_crash_recovery(world, transport, model_owner, evidence_root)
            run_legacy_regression(world, transport, evidence_root)
    finally:
        if owner_connection is not None:
            owner_connection.close()
        close_world(world)


def main() -> int:
    global CASES
    CASES = 0
    static_checks()
    live_checks()
    print(f"[passed] v29 b3-m owner model action; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
