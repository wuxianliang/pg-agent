#!/usr/bin/env python3
"""V29 G7-5 live RuntimeWorker composition and fail-closed closeout gate.

I01 reuses the G2 T02 session/SqlDriver fixture. A real RuntimeWorker.drive
performs model -> one host tool -> model final. The host tool binds the admitted
artifact to the run's real pin, derives native identity from authoritative
Cordis rows, and executes one restricted query on the same backend. The gate
independently checks the result, execution context, receipt and query log; it
never substitutes a direct execute_host_step call for the worker composition.

G01/G03 prove missing, revoked, drifted and malformed policies, ordinary role
forgery and direct SQL/native bypass produce no new execution. Every refusal
checks native entered=0 plus unchanged frame, query-log, successful receipt and
V25 execution/obligation/boundary counts. Legal core execution and backend reuse
remain live controls. This is qualification only, not production or G7-X.
"""
from __future__ import annotations

import base64
import json
import struct
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_g2_successor_ready as m8r  # noqa: E402
import test_g5_executor_trust_chain as g5  # noqa: E402
import test_g7_capability as capability_gate  # noqa: E402
import test_g7_host_admission as host_gate  # noqa: E402
import test_g7_query as query_gate  # noqa: E402
import test_g7_registry as registry  # noqa: E402
import test_reentry as reentry_gate  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, canonical_digest  # noqa: E402
from v29.runtime.gateway import FakeProviderGateway  # noqa: E402
from v29.runtime.harness_gateway import G5Invoker  # noqa: E402
from v29.runtime.worker import RuntimeWorker  # noqa: E402

CHECKS = 0
NOT_RUN: list[str] = []
SECTIONS = ("I01", "G01", "G03", "B01")
CORE_GUEST = ROOT / "v29/.scratch/g62-c17/build/declared.wasm"


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(label)


def not_run(section: str, reason: str) -> None:
    NOT_RUN.append(f"{section}: {reason}")
    print(f"  NOT_RUN {section}: {reason}")


def _json(raw) -> dict:
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    if isinstance(raw, (bytes, bytearray)):
        raw = bytes(raw).decode()
    value = json.loads(raw)
    check(isinstance(value, dict), "SQL response is an object")
    return value


def _execute_host(connection, payload: bytes) -> dict:
    """Execute one host root with an independent Python RR precondition."""
    with connection.cursor() as cursor:
        cursor.execute("BEGIN ISOLATION LEVEL REPEATABLE READ")
        cursor.execute("SELECT current_setting('transaction_isolation')")
        isolation = cursor.fetchone()[0]
        check(isolation == "repeatable read",
              f"Python observes RR before the host root: {isolation}")
        cursor.execute("SELECT pgagent_wasm.execute_host_step(%s)", (payload,))
        raw = cursor.fetchone()[0]
        cursor.execute("SELECT pg_backend_pid()")
        backend_pid = cursor.fetchone()[0]
    connection.commit()
    document = json.loads(bytes(raw).decode())
    document["observed_backend_pid"] = backend_pid
    return document


def _need_inputs() -> str:
    if not CORE_GUEST.is_file():
        return f"missing core control guest: {CORE_GUEST}"
    resolver = reentry_gate.CRATE / "resolver/target/release/pgagent_wasm_resolver"
    if not resolver.is_file():
        return "pinned admit-host resolver binary is absent (not built)"
    package = ROOT / "v29/.scratch/g7-2/package"
    if not (sorted(package.rglob("*.dylib")) + sorted(package.rglob("*.so"))):
        return "G7 staged native library is absent"
    return ""


def _bind_artifact_to_real_pin(world, host: dict, effect_id: str) -> None:
    """Bind the admitted host build through the existing controlled Cordis API."""
    runtime = world.runtime
    with runtime.cursor() as cursor:
        cursor.execute("SELECT input FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
        effect_input = cursor.fetchone()[0]
        pin_id = effect_input["pin_id"]
        cursor.execute(
            "SELECT f.install_id::text FROM v29_cordis.pins p "
            "JOIN v29_cordis.fibers f ON f.fiber_id=p.provider_fiber_id "
            "WHERE p.pin_id=%s::uuid AND p.consumer_run_id="
            "(SELECT run_id FROM v29_cordis.effects WHERE effect_id=%s::uuid)",
            (pin_id, effect_id),
        )
        row = cursor.fetchone()
        check(row is not None, "the real tool pin resolves to its provider install")
        install_id = row[0]
    runtime.rollback()
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT attestation_id::text FROM pgagent_wasm.artifact_build_attestation "
            "WHERE build_id=%s::uuid", (host["build"],),
        )
        attestation_id = cursor.fetchone()[0]
    world.bootstrap.rollback()
    request = canonical_json_bytes({
        "v": 1, "install_id": install_id, "build_id": host["build"],
        "approval_id": host["approval"], "attestation_id": attestation_id,
        "admission_id": host["admission"], "artifact_digest": host["info"]["artifact_digest"],
    })
    with runtime.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.harness_bind_install_artifact(%s::bytea)", (request,))
        bound = _json(cursor.fetchone()[0])
    runtime.commit()
    check(bound.get("disposition") == "committed",
          f"fresh controlled host/install binding must commit exactly once: {bound}")
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT build_id::text, approval_id::text, attestation_id::text, "
            "admission_id::text, artifact_digest FROM v29_cordis.install_artifact_bindings "
            "WHERE install_id=%s::uuid", (install_id,),
        )
        v2_binding = cursor.fetchone()
    world.bootstrap.rollback()
    check(v2_binding == (host["build"], host["approval"], attestation_id,
                         host["admission"], host["info"]["artifact_digest"]),
          "controlled v2 binding exactly matches the admitted host artifact")
    # The controlled v2 API writes install_artifact_bindings, while the frozen
    # G7 native reader (schema_v7_host_identity) deliberately consumes the
    # legacy harness_identity_get install columns. Provision the same admitted
    # identity on that legacy reader surface in this disposable fixture; native
    # still rechecks every field against the real approval/build/pin. This is
    # fixture setup, not a host-entry or policy bypass.
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT logical_artifact_id::text, artifact_kind, artifact_bytes_digest, "
            "build_id::text, approval_id::text, attestation_id::text "
            "FROM v29_cordis.installs WHERE install_id=%s::uuid", (install_id,),
        )
        previous_install = cursor.fetchone()
        check(previous_install is not None and previous_install[1] == "process_invoke"
              and previous_install[2] == "aa" * 32 and previous_install[3:] == (None, None, None),
              f"only the unbound G2 process fixture may be rebound: {previous_install}")
        cursor.execute(
            "UPDATE v29_cordis.installs SET artifact_kind='wasm_component', build_id=%s::uuid, "
            "approval_id=%s::uuid, attestation_id=%s::uuid "
            "WHERE install_id=%s::uuid AND artifact_kind='process_invoke' "
            "AND artifact_bytes_digest=%s AND build_id IS NULL AND approval_id IS NULL "
            "AND attestation_id IS NULL",
            (host["build"], host["approval"], attestation_id, install_id, "aa" * 32),
        )
        check(cursor.rowcount == 1,
              f"legacy G7 identity binding matches exactly one install; before={previous_install}")
    world.bootstrap.commit()


def _authoritative_identity(world, host: dict, dispatch) -> dict:
    """Derive native identity from the claimed effect, session and real pin."""
    runtime = world.runtime
    effect_id = dispatch.effect_id
    with runtime.cursor() as cursor:
        cursor.execute(
            "SELECT sb.principal::text, e.run_id::text, e.effect_id::text, "
            "e.fiber_id::text, e.episode_id::text, e.attempt, e.fence, e.request_actor, "
            "ep.epoch, p.pin_id::text, pg_backend_pid(), session_user::text "
            "FROM v29_cordis.effects e "
            "JOIN v29_cordis.session_bindings sb ON sb.current_run_id=e.run_id "
            "JOIN v29_cordis.episodes ep ON ep.episode_id=e.episode_id AND ep.fiber_id=e.fiber_id "
            "JOIN v29_cordis.pins p ON p.consumer_run_id=e.run_id "
            "WHERE e.effect_id=%s::uuid AND p.pin_id=%s::uuid "
            "AND sb.principal=%s AND sb.closed_at IS NULL AND p.released_at IS NULL",
            (effect_id, dispatch.input["pin_id"], host["qualification_principal"]),
        )
        row = cursor.fetchone()
        check(row is not None, "authoritative run/effect/pin identity exists")
        (principal, run_id, effect, fiber, episode, attempt, fence, actor,
         epoch, pin, backend, session_user) = row
        check(actor == session_user == world.runtime_login,
              "host execution uses the effect's authenticated request actor")
        check((attempt, fence) == (dispatch.context["attempt"], dispatch.context["fence"]),
              "worker claim token equals the authoritative attempt/fence")
        cursor.execute(
            "SELECT v29_cordis.harness_identity_get(%s::bytea)",
            (canonical_json_bytes({"v": 1, "pin_id": pin}),),
        )
        pin_identity = _json(cursor.fetchone()[0])
    runtime.rollback()
    check(pin_identity.get("found") is True, f"host pin identity is bound: {pin_identity}")
    for key, expected in (
        ("admission_id", host["admission"]), ("logical_artifact_id", host["logical"]),
        ("build_id", host["build"]), ("approval_id", host["approval"]),
    ):
        check(pin_identity.get(key) == expected, f"authoritative pin binds {key}")
    attempt_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"v29-harness-attempt:{effect}:{attempt}:{fence}"))
    return {
        "principal_id": str(principal), "backend_pid": int(backend), "run_id": str(run_id),
        "effect_id": str(effect), "attempt_id": attempt_id, "attempt": int(attempt),
        "fence": int(fence), "fiber_id": str(fiber), "episode_id": str(episode),
        "epoch": int(epoch), "pin_id": str(pin), "approval_id": pin_identity["approval_id"],
        "attestation_id": pin_identity["attestation_id"],
        "contract_digest": pin_identity["contract_digest"],
        "descriptor_digest": pin_identity["descriptor_digest"],
    }


def _trace_tool(handler):
    def wrapped(*args):
        try:
            return handler(*args)
        except Exception:
            import traceback
            traceback.print_exc()
            raise
    return wrapped


def _ensure_principal_alias(world, host: dict, run_id: str) -> None:
    """Attach the G7 UUID-principal fixture to an actual G2 run without rewriting it."""
    principal = host["qualification_principal"]
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT principal::text, current_run_request_key FROM v29_cordis.session_bindings "
            "WHERE current_run_id=%s::uuid AND closed_at IS NULL", (run_id,),
        )
        original = cursor.fetchone()
        check(original is not None, "the actual G2 run has an open session binding")
        original_principal, request_key = original
        check(original_principal != principal, "qualification alias is distinct from the G2 login principal")
        cursor.execute(
            "UPDATE v29_cordis.session_bindings SET closed_at=pg_catalog.now() "
            "WHERE current_run_id=%s::uuid AND principal=%s AND closed_at IS NULL",
            (run_id, original_principal),
        )
        check(cursor.rowcount == 1, "close the original fixture binding before UUID qualification")
        cursor.execute(
            "SELECT verb, request_canonical_bytes, request_digest FROM v29_cordis.requests "
            "WHERE principal=%s AND request_key=%s", (original_principal, request_key),
        )
        request = cursor.fetchone()
        check(request is not None, "the original run_start request is available")
        cursor.execute(
            "INSERT INTO v29_cordis.requests "
            "(principal, request_key, verb, request_canonical_bytes, request_digest) "
            "VALUES (%s,%s,%s,%s,%s)",
            (principal, request_key, request[0], request[1], request[2]),
        )
        cursor.execute(
            "INSERT INTO v29_cordis.session_bindings "
            "(session_id, principal, client_session_key, current_run_id, current_run_request_key) "
            "VALUES (%s,%s,%s,%s,%s)",
            (str(uuid.uuid4()), principal, "g7-5-alias-" + uuid.uuid4().hex, run_id, request_key),
        )
    world.bootstrap.commit()
    with world.runtime.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.session_bindings "
                       "WHERE current_run_id=%s::uuid AND closed_at IS NULL", (run_id,))
        check(cursor.fetchone()[0] == 1, "exactly one open authoritative binding remains")
        cursor.execute("SELECT v29_cordis.run_stream_ensure(%s::bytea)",
                       (canonical_json_bytes({"v": 1, "run_id": run_id}),))
        stream = _json(cursor.fetchone()[0])
        cursor.execute("SELECT principal_id::text, session_id::text FROM v29_cordis.run_stream_state "
                       "WHERE run_id=%s::uuid", (run_id,))
        stream_row = cursor.fetchone()
    world.runtime.commit()
    check(stream.get("disposition") in {"created", "replay"},
          f"the sole qualification binding is accepted by Cordis: {stream}")
    check(stream_row is not None and stream_row[0] == principal,
          "run_stream_state binds the qualification principal, not a second alias")


def _worker_composition(world, host: dict, policy_id: str) -> dict:
    """Drive a real G2 model/tool/final run with native host/query as the tool."""
    api = m8r.SessionAPI(m8r.SqlSessionPort(world.runtime), incarnation_id="g7-5-integrated")
    driver = m8r.SqlDriver(world.runtime, world.bootstrap)
    started = m8r.session_start(world, api, steps=6)
    run_id = started["run_id"]
    _ensure_principal_alias(world, host, run_id)
    model_calls = {"n": 0}
    host_calls: list[dict] = []

    def model(dispatch, context):
        m8r.idle_callback_check(world)
        model_calls["n"] += 1
        if model_calls["n"] == 1:
            return {
                "text": "one restricted host query",
                "tool_calls": [{"call_id": "g7-5-host-query", "key": "slot:tools:main",
                                "args": {"query": "n1:0"}}],
                "interaction": None, "final": False, "usage": None,
            }
        return {"text": "done", "tool_calls": [], "interaction": None,
                "final": True, "usage": None}

    def tool(dispatch, context):
        m8r.idle_callback_check(world)
        check(dispatch.input["args"] == {"query": "n1:0"}, "worker preserves host tool args")
        _bind_artifact_to_real_pin(world, host, dispatch.effect_id)
        identity = _authoritative_identity(world, host, dispatch)
        document = _execute_host(
            world.runtime,
            query_gate.root_payload(dict(host, identity=identity), policy_id, b"n1:0"),
        )
        check(document.get("disposition") == "ok", f"worker-driven host root: {document}")
        joined = query_gate.output_of(document)
        parent_len = struct.unpack(">I", joined[:4])[0]
        output = joined[4:4 + parent_len]
        child_output = joined[4 + parent_len:]
        rows = query_gate.decode_result(output)
        child_rows = query_gate.decode_result(child_output)
        check(child_rows == rows, "parent and child restricted queries return the same RLS rows")
        host_calls.append({"document": document, "identity": identity, "output": output,
                           "child_output": child_output, "rows": rows,
                           "claim_token": {name: dispatch.context[name] for name in ("attempt", "fence", "owner")},
                           "effect_id": dispatch.effect_id})
        return {"status": "ok", "output": {"rows": [list(row) for row in rows]}, "usage": None}

    gateway = FakeProviderGateway(model_handler=model,
                                  tool_handlers={"slot:tools:main": _trace_tool(tool)})
    report = RuntimeWorker(driver, gateway, max_steps=2).drive(run_id)
    check(report["terminal"] is False and report["status"] == "running",
          f"the first worker phase leaves the run and pin active: {report}")
    check(report["steps"] == 2 and gateway.send_count == 2 and model_calls["n"] == 1,
          "the first phase is exactly model -> native host tool")
    check(len(host_calls) == 1, "RuntimeWorker drove exactly one native host root")
    call = host_calls[0]
    check(call["rows"] == [(1, 10), (2, 20)], f"restricted RLS rows: {call['rows']}")
    check(call["document"]["entered"] == 1, "the positive host root really entered its guest")
    check(call["document"]["observed_backend_pid"] == call["identity"]["backend_pid"],
          "worker, native root and query share one backend")
    check(any(item.get("kind") == "tool_call" and item.get("disposition") == "responded_ok"
              for item in report["trail"]), "worker trail records the successful host tool")
    def resume():
        final = RuntimeWorker(driver, gateway, max_steps=3).drive(run_id)
        check(final["terminal"] is True and final["status"] == "terminal_success",
              f"the same G2 fixture reaches terminal after the policy matrix: {final}")
        check(final["steps"] == 1 and gateway.send_count == 3 and model_calls["n"] == 2,
              "the second phase is exactly the final model dispatch")
        return final

    call.update(run_id=run_id, report=report, resume=resume)
    return call


def _verify_integrated_receipt(world, host: dict, policy_id: str, query_id: str, call: dict) -> None:
    """Independently bind the worker effect to native context and query evidence."""
    document = call["document"]
    identity = call["identity"]
    root_id = document["step_execution_id"]
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT f.depth, f.backend_pid, f.context_digest, r.outcome, r.build_id::text "
            "FROM pgagent_wasm.step_execution_links f "
            "JOIN pgagent_wasm.step_receipts r ON r.step_execution_id=f.step_execution_id "
            "WHERE f.step_execution_id=%s::uuid AND f.depth=1", (root_id,),
        )
        row = cursor.fetchone()
        check(row is not None, "one root frame joins its successful receipt")
        depth, backend, context, outcome, build = row
        cursor.execute(
            "SELECT outcome::text, outcome_digest FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (call["effect_id"],),
        )
        effect_outcome = cursor.fetchone()
        cursor.execute(
            "SELECT depth, step_execution_id::text, parent_step_execution_id::text, "
            "backend_pid, snapshot_digest FROM pgagent_wasm.step_execution_links "
            "WHERE root_step_execution_id=%s::uuid ORDER BY depth", (root_id,),
        )
        frames = cursor.fetchall()
    world.bootstrap.rollback()
    check((depth, backend, outcome, build) == (1, identity["backend_pid"], "ok", host["build"]),
          "root/receipt/backend/build are bound")
    fields = [
        policy_id, "principal:" + identity["principal_id"], str(identity["backend_pid"]),
        root_id, "1", identity["run_id"], identity["effect_id"], identity["attempt_id"],
        str(identity["attempt"]), str(identity["fence"]), host["build"], identity["pin_id"],
    ]
    expected_context = query_gate.domain_digest("v29-g7-host-execution-context-v2", "\n".join(fields))
    check(context == expected_context, "root context independently recomputes from the worker effect")
    check(identity["run_id"] == call["run_id"] and identity["effect_id"] == call["effect_id"],
          "native identity names the real G2 run and tool effect")
    check(effect_outcome is not None and effect_outcome[0] is not None and effect_outcome[1],
          "the real tool effect has its own committed outcome")
    outcome_document = json.loads(effect_outcome[0]) if isinstance(effect_outcome[0], str) else effect_outcome[0]
    expected_outcome = {
        "v": 1,
        "class": "success",
        "claim": call["claim_token"],
        "body": {
            "kind": "tool_call",
            "result": {
                "status": "ok",
                "output": {"rows": [[1, 10], [2, 20]]},
                "usage": None,
            },
        },
    }
    check(outcome_document == expected_outcome,
          f"worker persisted the exact successful host tool result: {outcome_document}")
    check(effect_outcome[1] == canonical_digest(outcome_document),
          "persisted tool outcome digest independently recomputes")
    tool_trail = [item for item in call["report"]["trail"] if item.get("kind") == "tool_call"]
    check(len(tool_trail) == 1
          and tool_trail[0].get("receipt", {}).get("disposition") == "committed"
          and tool_trail[0].get("receipt", {}).get("effect_id") == call["effect_id"],
          "the worker settlement receipt commits the same tool effect")

    logs = query_gate.root_query_logs(world.bootstrap, root_id)
    check(len(logs) == 2 and [row[12] for row in logs] == [1, 2],
          "root query and nested host-invoke query each produced one log")
    check(len(frames) == 2 and [row[0] for row in frames] == [1, 2],
          "the positive tree contains a real root and child host frame")
    check(frames[0][1] == root_id and frames[0][2] is None,
          "root frame identity is the public root id")
    check(frames[1][2] == root_id and frames[1][1] != root_id,
          "child host frame points to the root with a distinct execution id")
    check(all(row[3] == identity["backend_pid"] for row in frames),
          "root and nested host invoke share one backend")
    check(frames[0][4] == frames[1][4], "root and child query share one RR snapshot")
    registration = query_gate.registration_row(world.bootstrap, query_id)
    scope, expires = query_gate.callback_scope(world.bootstrap, query_id)
    expected_handle = query_gate.handle_digest(
        query_id=query_id, query_version=registration[0], template_id="scoped_rows_v1",
        sql_digest=registration[2], param_digest=registration[3], result_digest=registration[4],
        role_name=registration[5], max_rows=registration[6], max_bytes=registration[7],
        timeout_ms=registration[8], principal_scope=scope, expires_micros=expires,
    )
    expected_params = query_gate.domain_digest(query_gate.PARAMS_DIGEST_DOMAIN,
                                               query_gate.encode_params([1, 0]))
    for index, log in enumerate(logs):
        observed_output = call["output"] if index == 0 else call["child_output"]
        check(log[0] == frames[index][1] and log[1] == 0 and log[2] == query_id,
              "each query log names its own frame and the registered handle")
        check(log[3] == expected_handle, "query handle digest recomputes from the catalog")
        check(log[4] == expected_params, "query params digest recomputes")
        check(log[5] == query_gate.domain_digest(query_gate.RESULT_DIGEST_DOMAIN, observed_output),
              "query result digest recomputes")
        check(log[6] == log[14] == frames[index][4],
              "query log snapshot equals its frame snapshot")
        check(log[7:10] == (len(call["rows"]), len(observed_output), "ok"),
              "row/byte counts and outcome agree with each observed result")
        check(log[10] == root_id and log[11] == frames[index][2]
              and log[13] == identity["backend_pid"],
              "query log is attached to the same root, parent and backend")
    print(f"  I01 run={identity['run_id']} effect={identity['effect_id']} "
          f"attempt={identity['attempt']} fence={identity['fence']} root={root_id} "
          "host_roots=1 child_host_invokes=1 query_logs=2 same_backend=true")


def _counters(observer) -> tuple[int, ...]:
    """Public-safe zero-execution counters over independent committed state."""
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT "
            "(SELECT count(*) FROM pgagent_wasm.step_execution_links), "
            "(SELECT count(*) FROM pgagent_wasm.step_execution_links WHERE depth>1), "
            "(SELECT count(*) FROM pgagent_wasm.step_query_logs), "
            "(SELECT count(*) FROM pgagent_wasm.step_receipts WHERE outcome='ok'), "
            "(SELECT count(*) FROM v29_exec.execution_records), "
            "(SELECT count(*) FROM v29_exec.external_obligations), "
            "(SELECT count(*) FROM v29_exec.dispatch_boundaries)"
        )
        row = cursor.fetchone()
    observer.rollback()
    return tuple(int(value) for value in row)


def _expect_zero(world, host: dict, policy_id: str, reason: str, label: str,
                 *, payload: bytes | None = None, native: bool = True) -> dict:
    before = _counters(world.bootstrap)
    body = payload if payload is not None else query_gate.root_payload(host, policy_id, b"q1:0")
    document = _execute_host(world.runtime, body)
    after = _counters(world.bootstrap)
    check(document.get("disposition") == "refused" and document.get("reason_code") == reason,
          f"{label}: expected {reason}: {document}")
    if native:
        check(type(document.get("entered")) is int and document["entered"] == 0,
              f"{label}: native explicitly reports zero guest entries")
        entry_evidence = "entered=0"
    else:
        check("entered" not in document,
              f"{label}: SQL preflight returns before native without an entry field")
        entry_evidence = "sql_preflight_no_native"
    check(after == before, f"{label}: no callback/query/child frame/success/external execution: {before} -> {after}")
    check(document.get("observed_backend_pid") == host["identity"]["backend_pid"],
          f"{label}: refusal is on the reused bound backend")
    print(f"  {label}: {reason} {entry_evidence} frame_delta=0 query_delta=0 "
          "child_delta=0 ok_receipt_delta=0 external_delta=0")
    return document


def _expect_sql_denied(world, connection, sql: str, params: tuple, label: str) -> None:
    before = _counters(world.bootstrap)
    code = None
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
            cursor.fetchone()
    except Exception as exc:
        code = getattr(exc, "pgcode", None)
    finally:
        connection.rollback()
    after = _counters(world.bootstrap)
    check(code == "42501", f"{label}: expected SQLSTATE 42501, got {code}")
    check(after == before, f"{label}: direct SQL bypass changes no execution fact")
    print(f"  {label}: sqlstate=42501 execution_delta=0")


def _publish_native_drift_policy(world, name: str) -> str:
    policy_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-g7-5-native-drift-" + name))
    published = g5.call_function(
        world.loader, "SELECT pgagent_wasm.host_import_policy_publish(%s)",
        registry._policy_envelope(
            policy_id,
            host_runtime_manifest_digest=query_gate.host_manifest()["manifest_digest"],
            resolver_manifest_digest=host_gate.HOST_RESOLVER,
            native_build_digest="00" * 32,
            callback_set_digest=query_gate.registration_set_commitment(world.bootstrap),
            qualification_cluster_nonce="g7-5-native-drift",
        ),
    )
    check(published["disposition"] == "committed", f"native drift policy fixture: {published}")
    return policy_id


def _revoke_policy(world, policy_id: str) -> None:
    revoked = g5.call_function(
        world.loader, "SELECT pgagent_wasm.host_import_policy_revoke(%s)",
        registry._apply_envelope(
            v="1", policy_id=policy_id,
            reason_digest=g5.sha256(("g7-5-revoke:" + policy_id).encode()),
        ),
    )
    check(revoked["disposition"] == "committed", f"controlled policy revoke: {revoked}")


def _core_control(world, core: dict, request: bytes, expected: bytes, label: str) -> None:
    budget = {
        "depth": 1, "fuel": 1_000_000_000, "input_bytes": 1_048_576,
        "memory_bytes": 16_777_216, "output_bytes": 1_048_576, "table_elements": 1024,
    }
    invoker = G5Invoker(
        world.runtime, admission_id=core["admission"], build_id=core["build"],
        logical_artifact_id=core["logical"], budget=budget,
    )
    document, output = invoker.invoke_document(request)
    world.runtime.commit()
    check(document.get("disposition") == "ok" and document.get("entered") == 1,
          f"{label}: legal core execute_step remains available: {document}")
    check(output == expected, f"{label}: core golden output is unchanged")
    check(invoker.execute_calls == 1, f"{label}: exactly one legal core call")


def _zero_execution_matrix(world, host: dict, core: dict, policy_id: str,
                           query_id: str, scope: str, first_role: str) -> None:
    golden = json.loads((ROOT / "v29/wasm/vectors/golden.json").read_text())
    case = next(item for item in golden["cases"] if item["id"] == "GOLD-DISPATCH-N-0000000000000042")
    request = base64.b64decode(case["request"]["data"])
    expected = base64.b64decode(case["response"]["data"])
    _core_control(world, core, request, expected, "B01 pre-revoke core control")

    _expect_zero(world, host, str(uuid.uuid4()), "host_import_disabled", "G01 missing policy",
                 native=False)
    _expect_zero(world, host, policy_id, "malformed_envelope", "G01 malformed root envelope",
                 payload=b"{}", native=False)
    native_drift = _publish_native_drift_policy(world, "wrong-native")
    _expect_zero(world, host, native_drift, "native_build_mismatch", "G03 native build drift")
    callback_drift = query_gate.publish_policy(
        world.bootstrap, world.loader, name="integrated-callback-drift", commitment="00" * 32,
    )
    _expect_zero(world, host, callback_drift, "callback_set_mismatch", "G03 callback-set drift")

    successor = query_gate.register_query_version(
        world.bootstrap, world.loader, name="integrated", query_id=query_id, version=2,
        template_id="scoped_rows_v1", role=first_role, scope=scope,
        max_rows=64, max_bytes=4096, timeout_ms=1000,
    )
    check(successor["disposition"] == "committed", "query version drift fixture")
    _expect_zero(world, host, policy_id, "callback_set_mismatch", "G03 registration-version drift")

    # Bind a fresh policy to the current (version-2) registration set and prove
    # it is executable before revocation. Otherwise the revoke negative would
    # only exercise an already stale policy.
    current_policy = query_gate.publish_policy(world.bootstrap, world.loader,
                                               name="integrated-revoke-current")
    positive = _execute_host(world.runtime, query_gate.root_payload(host, current_policy, b"q1:0"))
    check(positive.get("disposition") == "ok" and positive.get("entered") == 1,
          f"the current policy executes before revocation: {positive}")
    _revoke_policy(world, current_policy)
    _expect_zero(world, host, current_policy, "host_import_disabled",
                 "G03 valid policy revoked/backend reuse", native=False)
    _expect_zero(world, host, current_policy, "host_import_disabled",
                 "G03 repeated valid-policy revoke/new root", native=False)

    valid_forgery = registry._policy_envelope(
        str(uuid.uuid4()),
        host_runtime_manifest_digest=query_gate.host_manifest()["manifest_digest"],
        resolver_manifest_digest=host_gate.HOST_RESOLVER,
        native_build_digest=reentry_gate._native_build_identity(),
        callback_set_digest=query_gate.registration_set_commitment(world.bootstrap),
        qualification_cluster_nonce="g7-5-forgery",
    )
    _expect_sql_denied(world, world.readonly,
                       "SELECT pgagent_wasm.host_import_policy_publish(%s)", (valid_forgery,),
                       "G01 ordinary role policy forgery")
    _expect_sql_denied(world, world.readonly,
                       "INSERT INTO pgagent_wasm.host_import_policy(policy_id) VALUES (%s::uuid)",
                       (str(uuid.uuid4()),), "G01 direct policy-table bypass")
    _expect_sql_denied(world, world.readonly,
                       "SELECT pgagent_wasm.execute_host_step(%s)",
                       (query_gate.root_payload(host, policy_id, b"q1:0"),),
                       "G01 ordinary role public host bypass")
    _expect_sql_denied(world, world.runtime,
                       "SELECT pgagent_wasm._execute_host_step_native(%s)",
                       (query_gate.root_payload(host, policy_id, b"q1:0"),),
                       "G01 private native bypass on bound backend")
    _core_control(world, core, request, expected, "B01 post-revoke core control")
    with world.runtime.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        row = cursor.fetchone()
    world.runtime.commit()
    check(row[0] == host["identity"]["backend_pid"], "same backend remains healthy after the full matrix")


def live() -> int:
    budget, reason = reentry_gate.build_inputs()
    missing = _need_inputs()
    if budget is None or reason or missing:
        detail = missing or reason or "native harness unavailable"
        for section in SECTIONS:
            not_run(section, detail)
        return 2
    package = ROOT / "v29/.scratch/g7-2/package"
    libraries = sorted(package.rglob("*.dylib")) + sorted(package.rglob("*.so"))
    if libraries[0].read_bytes() != budget.ensure_library().read_bytes():
        for section in SECTIONS:
            not_run(section, "G7 staged library differs from the current native build")
        return 2
    try:
        query_guest = query_gate.build_query_guest()
    except Exception as exc:
        for section in SECTIONS:
            not_run(section, f"query guest build failed: {exc}")
        return 2

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-integrated")
    bag = m8r.ConnectionBag()
    try:
        reentry_gate.stage_host_extension(cluster.install_dir)
        bootstrap = m8r.connect_bootstrap(cluster, bag)
        migrations._apply_registered_steps(bootstrap, migrations._load_step_registry(profile="g7"))
        with bootstrap.cursor() as cursor:
            cursor.execute("DROP EXTENSION IF EXISTS pgagent_wasm")
            cursor.execute("CREATE ROLE v29_query_installer NOLOGIN SUPERUSER")
            cursor.execute("SET LOCAL ROLE v29_query_installer")
            cursor.execute("CREATE EXTENSION pgagent_wasm WITH SCHEMA pgagent_wasm VERSION '1.0.0'")
            cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.1.0'")
            cursor.execute("RESET ROLE")
            cursor.execute("ALTER ROLE v29_query_installer NOSUPERUSER NOBYPASSRLS")
        bootstrap.commit()
        cas = ROOT / "v29/.scratch/g7-integrated-cas"
        cas.mkdir(mode=0o700, parents=True, exist_ok=True)
        with bootstrap.cursor() as cursor:
            cursor.execute("ALTER DATABASE " + cluster.database + " SET pgagent_wasm.cas_root = %s", (str(cas),))
            # Disposable deployment ACL, not a migration or production activation.
            cursor.execute("GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_host_step(bytea) TO v29_runtime")
            cursor.execute("GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime")
        bootstrap.commit()
        bootstrap.close()
        bootstrap = m8r.connect_bootstrap(cluster, bag)

        world = m8r.install_world(cluster, bootstrap, bag, "g7-5")
        migration_login = "v29t_" + uuid.uuid4().hex[:12]
        with bootstrap.cursor() as cursor:
            cursor.execute("CREATE ROLE " + migration_login + " LOGIN INHERIT NOSUPERUSER NOBYPASSRLS")
            cursor.execute("GRANT v29_migration_admin TO " + migration_login)
        bootstrap.commit()
        migration = bag.add(cluster.connect(login=migration_login))
        capability_gate._register_contracts(migration)
        g5.arm(bootstrap, str(cas))
        owner_role = "v29_query_owner_" + query_gate._role_suffix()
        first_role = "v29_query_first_" + query_gate._role_suffix()
        second_role = "v29_query_second_" + query_gate._role_suffix()
        with bootstrap.cursor() as cursor:
            cursor.execute("CREATE ROLE " + owner_role + " NOLOGIN NOSUPERUSER NOBYPASSRLS")
            for role in (first_role, second_role):
                cursor.execute("CREATE ROLE " + role + " LOGIN NOSUPERUSER NOBYPASSRLS")
        bootstrap.commit()
        query_gate.provision_fixture(
            bootstrap, owner_role=owner_role, first_role=first_role, second_role=second_role,
            rows=[(1, 1, 10), (2, 1, 20), (3, 2, 30), (4, 2, 40)],
        )
        host = reentry_gate._admit_host(
            bootstrap, world.loader, cas, query_guest.read_bytes(), "g7-5-query-host", "c17", budget,
        )
        core = reentry_gate._admit_core(
            bootstrap, world.loader, cas, CORE_GUEST.read_bytes(), "g7-5-core-control", "c17", budget,
        )

        # The native host contract uses a UUID principal. Bind that fixture to
        # each real G2 run after SessionAPI has created its original binding.
        principal = str(uuid.uuid4())
        host["qualification_principal"] = principal
        scope = "principal:" + principal
        name = "integrated"
        query_id = query_gate.query_registration_id(name)
        registered = query_gate.register_query(
            bootstrap, world.loader, name=name, template_id="scoped_rows_v1",
            role=first_role, scope=scope, max_rows=64, max_bytes=4096, timeout_ms=1000,
        )
        check(registered["disposition"] == "committed", "integrated restricted query registration")
        query_gate.register_query_callback(bootstrap, world.loader, name=name,
                                           query_id=query_id, scope=scope)
        query_gate.register_invoke_callback(bootstrap, world.loader, name=name + "-child",
                                            approval=host["approval"], scope=scope,
                                            op=query_gate.QUERY_OP)
        policy_id = query_gate.publish_policy(bootstrap, world.loader, name=name)

        call = _worker_composition(world, host, policy_id)
        check(call["identity"]["principal_id"] == str(principal),
              "composition and registration use the same authenticated principal")
        _verify_integrated_receipt(world, host, policy_id, query_id, call)
        host["identity"] = call["identity"]
        _zero_execution_matrix(world, host, core, policy_id, query_id, scope, first_role)
        call["resume"]()
        print("test_g7_integrated: all live cases passed")
        return 0
    finally:
        bag.close_all()
        cluster.destroy()


def main() -> int:
    try:
        code = live()
    except AssertionError as exc:
        import traceback
        traceback.print_exc()
        print(f"[failed] v29 g7 integrated; cases={CHECKS}; error={exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print(f"[failed] v29 g7 integrated; cases={CHECKS}; error={type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"test_g7_integrated: total checks={CHECKS} not_run={len(NOT_RUN)}")
    if code == 0 and NOT_RUN:
        return 2
    return code


if __name__ == "__main__":
    sys.exit(main())
