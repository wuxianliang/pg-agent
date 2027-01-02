#!/usr/bin/env python3
"""V29 G5H H1-02: Harness attempt state machine, fold, and stream entry projection.

This gate covers migration 18's narrow ``harness_event_append`` writer, the
read-only ``harness_attempt_fold`` and migration 17's controlled
``run_stream_project_entry``.  It uses a disposable PostgreSQL 18.4 scratch
cluster and never calls a provider.
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
RESPONSE_KEYS = frozenset({"v", "disposition", "entity_seq", "global_seq", "event_id", "reason"})
DISPOSITIONS = frozenset({"committed", "replay", "conflict", "stale", "refused", "unknown"})
EVENT_KINDS = (
    "harness.prepared",
    "harness.dispatched",
    "harness.settled",
    "harness.unknown",
    "harness.inverse_started",
    "harness.inverse_done",
    "harness.torn_down",
)
STREAM_KIND_MAP = {
    "harness.prepared": "harness.prepared",
    "harness.dispatched": "harness.dispatched",
    "harness.settled": "harness.settled",
    "harness.unknown": "harness.unknown",
    "harness.inverse_started": "harness.inverse",
    "harness.inverse_done": "harness.inverse",
    "harness.torn_down": "harness.teardown",
}
FOLD_KEYS = frozenset({
    "operation", "execution_state", "outcome", "cleanup_result",
    "debt_ids", "last_entity_seq", "late_audit",
})
TERMINAL_STATUSES = frozenset({
    "terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked",
})


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _raw_bytes(value) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    check(isinstance(value, bytes), f"bytea value is bytes, got {type(value)}")
    return value


def _invoke_raw(cursor, request_bytes: bytes) -> bytes:
    cursor.execute("SELECT v29_cordis.harness_event_append(%s::bytea)", (request_bytes,))
    return _raw_bytes(cursor.fetchone()[0])


def _parse_response(cursor, raw: bytes) -> dict:
    check(isinstance(raw, bytes), f"response is bytes, got {type(raw)}")
    cursor.execute(
        "SELECT convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')",
        (raw.decode("utf-8"),),
    )
    check(_raw_bytes(cursor.fetchone()[0]) == raw, "response bytes are canonical JSON")
    response = json.loads(raw.decode("utf-8"))
    check(isinstance(response, dict), "response is a JSON object")
    check(set(response) == RESPONSE_KEYS, f"response keys are closed: {sorted(response)}")
    check(response["v"] == 1, f"response version is 1: {response['v']}")
    check(response["disposition"] in DISPOSITIONS, f"response disposition is closed: {response['disposition']}")
    for key in ("entity_seq", "global_seq"):
        check(
            response[key] is None or (type(response[key]) is int and response[key] >= 1),
            f"response {key} type: {response[key]!r}",
        )
    check(
        response["event_id"] is None or isinstance(response["event_id"], str),
        f"response event_id type: {response['event_id']!r}",
    )
    if response["event_id"] is not None:
        uuid.UUID(response["event_id"])
    check(
        response["reason"] is None or isinstance(response["reason"], str),
        f"response reason type: {response['reason']!r}",
    )
    return response


def _call(cursor, request_value) -> dict:
    request = _canonical(request_value) if isinstance(request_value, dict) else request_value
    raw = _invoke_raw(cursor, request)
    return _parse_response(cursor, raw)


def _expect(
    response: dict,
    disposition: str,
    *,
    reason=None,
    entity_seq=None,
    global_seq=None,
    event_id=None,
) -> None:
    check(response["disposition"] == disposition, f"expected {disposition}, got {response['disposition']}: {response}")
    check(response["reason"] == reason, f"expected reason {reason}, got {response['reason']}")
    check(response["entity_seq"] == entity_seq, f"expected entity_seq {entity_seq}, got {response['entity_seq']}")
    check(response["global_seq"] == global_seq, f"expected global_seq {global_seq}, got {response['global_seq']}")
    check(response["event_id"] == event_id, f"expected event_id {event_id}, got {response['event_id']}")


def _allocator(cursor) -> int:
    cursor.execute("SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true")
    return int(cursor.fetchone()[0])


def _producer_id(attempt_id) -> str:
    return f"harness:{attempt_id}"


def _state(cursor, attempt_id) -> tuple[int, int, int, int]:
    allocator = _allocator(cursor)
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
        (str(attempt_id),),
    )
    events = int(cursor.fetchone()[0])
    producer_id = _producer_id(attempt_id)
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
        (producer_id,),
    )
    entries = int(cursor.fetchone()[0])
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
        (producer_id,),
    )
    producers = int(cursor.fetchone()[0])
    return allocator, events, entries, producers


def _producer_row(cursor, run_id, attempt_id):
    cursor.execute(
        """
        SELECT identity_kind, identity_id, next_seq, last_payload_digest
        FROM v29_cordis.run_stream_producers
        WHERE run_id=%s AND stream_id=%s AND producer_id=%s
        """,
        (str(run_id), f"control:{run_id}", _producer_id(attempt_id)),
    )
    return cursor.fetchone()


def _create_fixture(cursor) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    scope_id = uuid.uuid4()
    install_id = uuid.uuid4()
    fiber_id = uuid.uuid4()
    episode_id = uuid.uuid4()
    digest = "a" * 64
    cursor.execute("INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)", (str(scope_id),))
    cursor.execute(
        """
        INSERT INTO v29_cordis.installs
          (install_id, scope_id, identity, version, manifest, manifest_digest,
           contracts, contracts_digest, logical_artifact_id, artifact_kind, state)
        VALUES (%s, %s, 'h1-attempt-test', '1', '{}'::jsonb, %s, '{}'::jsonb, %s, %s, 'wasm_component', 'installed')
        """,
        (str(install_id), str(scope_id), digest, digest, digest),
    )
    cursor.execute(
        "INSERT INTO v29_cordis.fibers (fiber_id, install_id, scope_id) VALUES (%s, %s, %s)",
        (str(fiber_id), str(install_id), str(scope_id)),
    )
    cursor.execute(
        "INSERT INTO v29_cordis.episodes (episode_id, fiber_id, epoch, state) VALUES (%s, %s, 0, 'active')",
        (str(episode_id), str(fiber_id)),
    )
    return scope_id, fiber_id, episode_id


def _create_run(cursor, fixture, *, status: str = "running") -> uuid.UUID:
    scope_id, fiber_id, episode_id = fixture
    run_id = uuid.uuid4()
    if status in TERMINAL_STATUSES:
        cursor.execute(
            """
            INSERT INTO v29_cordis.runs
              (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps, ended_at)
            VALUES (%s, %s, %s, %s, %s, 0, clock_timestamp())
            """,
            (str(run_id), str(fiber_id), str(episode_id), str(scope_id), status),
        )
    else:
        cursor.execute(
            """
            INSERT INTO v29_cordis.runs
              (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps)
            VALUES (%s, %s, %s, %s, %s, 0)
            """,
            (str(run_id), str(fiber_id), str(episode_id), str(scope_id), status),
        )
    return run_id


def _insert_state(cursor, run_id) -> None:
    cursor.execute(
        """
        INSERT INTO v29_cordis.run_stream_state
          (run_id, principal_id, session_id, binding_generation, closed)
        VALUES (%s, 'h1-attempt-test', %s, 1, false)
        """,
        (str(run_id), str(uuid.uuid4())),
    )


def _new_open_run(cursor, fixture) -> uuid.UUID:
    run_id = _create_run(cursor, fixture, status="running")
    _insert_state(cursor, run_id)
    return run_id


def _create_effect(
    cursor,
    fixture,
    run_id=None,
    *,
    kind: str = "tool_call",
    attempt: int = 1,
    fence: int = 1,
) -> uuid.UUID:
    _scope_id, fiber_id, episode_id = fixture
    effect_id = uuid.uuid4()
    cursor.execute(
        """
        INSERT INTO v29_cordis.effects
          (effect_id, fiber_id, episode_id, run_id, kind, status, input, input_digest,
           request_actor, claim_owner, attempt, fence, lease_until)
        VALUES (%s, %s, %s, %s, %s, 'claimed', '{}'::jsonb, %s, 'h1-attempt-test',
                'v29_runtime', %s, %s, clock_timestamp() + interval '1 hour')
        """,
        (
            str(effect_id), str(fiber_id), str(episode_id),
            None if run_id is None else str(run_id), kind, "a" * 64, attempt, fence,
        ),
    )
    return effect_id


def _base_fields(
    effect_id,
    attempt_id,
    fiber_id,
    episode_id,
    *,
    request_kind: str = "dispatch",
    attempt: int = 1,
    fence: int = 1,
    run_id=None,
    build_id=None,
    origin_effect_id=None,
    contribution_id=None,
    contribution_seq=None,
    pin_id=None,
    binding_digest: str = "b" * 64,
    request_digest: str = "c" * 64,
    input_digest: str = "d" * 64,
) -> dict:
    fields = {
        "v": 1,
        "harness_attempt_id": str(attempt_id),
        "effect_id": str(effect_id),
        "request_kind": request_kind,
        "fiber_id": str(fiber_id),
        "episode_id": str(episode_id),
        "episode_epoch": 1,
        "attempt": attempt,
        "fence": fence,
        "binding_digest": binding_digest,
        "request_digest": request_digest,
        "input_digest": input_digest,
    }
    if build_id is not None:
        fields["build_id"] = str(build_id)
    if run_id is not None:
        fields["run_id"] = str(run_id)
        fields["driving_generation"] = 1
    if request_kind == "inverse":
        fields["origin_effect_id"] = str(origin_effect_id)
        fields["contribution_id"] = str(contribution_id)
        fields["contribution_seq"] = contribution_seq
    elif request_kind == "teardown":
        fields["origin_effect_id"] = str(origin_effect_id)
    if pin_id is not None:
        fields["pin_id"] = str(pin_id)
    return fields


def _new_context(
    cursor,
    fixture,
    *,
    run_id=None,
    request_kind: str = "dispatch",
    effect_kind: str | None = None,
    effect_attempt: int = 1,
    effect_fence: int = 1,
    binding_digest: str = "b" * 64,
    build_id=None,
    origin_effect_id=None,
    contribution_id=None,
    contribution_seq=None,
    pin_id=None,
):
    if effect_kind is None:
        effect_kind = {"dispatch": "tool_call", "inverse": "inverse", "teardown": "barrier"}[request_kind]
    effect_id = _create_effect(
        cursor, fixture, run_id, kind=effect_kind, attempt=effect_attempt, fence=effect_fence
    )
    attempt_id = uuid.uuid4()
    if build_id is None:
        build_id = uuid.uuid4()
    if request_kind == "inverse":
        if origin_effect_id is None:
            origin_effect_id = uuid.uuid4()
        if contribution_id is None:
            contribution_id = uuid.uuid4()
        if contribution_seq is None:
            contribution_seq = 0
    if request_kind == "teardown" and origin_effect_id is None:
        origin_effect_id = uuid.uuid4()
    fields = _base_fields(
        effect_id,
        attempt_id,
        fixture[1],
        fixture[2],
        request_kind=request_kind,
        attempt=effect_attempt,
        fence=effect_fence,
        run_id=run_id,
        build_id=build_id,
        origin_effect_id=origin_effect_id,
        contribution_id=contribution_id,
        contribution_seq=contribution_seq,
        pin_id=pin_id,
        binding_digest=binding_digest,
    )
    return attempt_id, effect_id, fields


def _prepared(fields: dict) -> dict:
    payload = dict(fields)
    payload.update({
        "profile": "s1_wasm",
        "logical_artifact_id": str(uuid.uuid4()),
        "abi_version": "pgagent:fiber-core@1.0.0#fiber",
        "contract_digest": "e" * 64,
        "descriptor_digest": "f" * 64,
        "budget_digest": "1" * 64,
        "state_revision": 0,
    })
    if payload["request_kind"] == "inverse":
        payload["inverse_op"] = "delete_row"
        payload["inverse_digest"] = "2" * 64
    return payload


def _dispatched(fields: dict) -> dict:
    return dict(fields, execution_lane="g5")


def _settled(fields: dict, **extra) -> dict:
    payload = dict(fields)
    payload.update({"outcome": "succeeded", "audit_only": False, "output_digest": "3" * 64})
    payload.update(extra)
    return payload


def _unknown(fields: dict, *, debt_kind: str = "execution", **extra) -> dict:
    payload = dict(fields)
    payload.update({
        "reason_code": "outcome_unknown",
        "debt_id": str(uuid.uuid4()),
        "debt_kind": debt_kind,
    })
    payload.update(extra)
    return payload


def _inverse_started(fields: dict) -> dict:
    return dict(fields, inverse_op="delete_row", inverse_digest="2" * 64)


def _inverse_done(fields: dict, *, result: str = "applied", audit_only: bool = False, **extra) -> dict:
    payload = dict(fields)
    payload.update({"inverse_op": "delete_row", "result": result, "audit_only": audit_only})
    payload.update(extra)
    return payload


def _torn_down(fields: dict, *, result: str = "applied", audit_only: bool = False, **extra) -> dict:
    payload = dict(fields)
    payload.update({"result": result, "audit_only": audit_only})
    payload.update(extra)
    return payload


def _request(
    attempt_id,
    effect_id,
    expected_seq: int,
    kind: str,
    payload: dict,
    *,
    operation: str = "append",
    binding_digest: str | None = None,
    historical: str = "9" * 64,
) -> dict:
    request = {
        "v": 1,
        "operation": operation,
        "effect_id": str(effect_id),
        "harness_attempt_id": str(attempt_id),
        "expected_entity_seq": expected_seq,
        "event_kind": kind,
        "payload": payload,
        "binding_digest": payload["binding_digest"] if binding_digest is None else binding_digest,
    }
    if operation == "audit":
        request["historical_evidence_digest"] = historical
    return request


def _payload_digest(cursor, payload: dict) -> str:
    cursor.execute(
        "SELECT encode(sha256(convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')),'hex')",
        (json.dumps(payload),),
    )
    return cursor.fetchone()[0]


def _append_commit(
    cursor,
    attempt_id,
    effect_id,
    expected_seq: int,
    kind: str,
    payload: dict,
    *,
    operation: str = "append",
    run_id=None,
    binding_digest: str | None = None,
) -> dict:
    before_allocator = _allocator(cursor)
    before_entries = _state(cursor, attempt_id)[2]
    before_producer = _producer_row(cursor, run_id, attempt_id) if run_id is not None else None
    response = _call(
        cursor,
        _request(
            attempt_id, effect_id, expected_seq, kind, payload,
            operation=operation, binding_digest=binding_digest,
        ),
    )
    check(response["disposition"] == "committed", f"expected committed, got {response}")
    check(response["reason"] is None, f"committed reason is null: {response['reason']}")
    expected_entity_seq = expected_seq + 1
    check(
        response["entity_seq"] == expected_entity_seq,
        f"committed entity_seq {expected_entity_seq}: {response['entity_seq']}",
    )
    check(response["global_seq"] == before_allocator, "committed global_seq is the allocator value")
    event_id = response["event_id"]
    check(isinstance(event_id, str), "committed event_id is present")
    uuid.UUID(event_id)
    check(_allocator(cursor) == before_allocator + 1, "committed allocator advanced exactly once")
    digest = _payload_digest(cursor, payload)
    cursor.execute(
        """
        SELECT event_id, global_seq, effect_id, entity_type, entity_id, entity_seq,
               event_kind, payload, payload_digest
        FROM v29_cordis.events WHERE global_seq=%s
        """,
        (response["global_seq"],),
    )
    event = cursor.fetchone()
    check(event is not None, "committed event row exists")
    check(str(event[0]) == event_id, "event_id matches the authoritative row")
    check(event[1] == response["global_seq"], "event global_seq matches response")
    check(str(event[2]) == str(effect_id), "event effect_id matches the request")
    check(event[3] == "harness_attempt", f"event entity_type {event[3]}")
    check(str(event[4]) == str(attempt_id), "event entity_id is the attempt UUID")
    check(event[5] == expected_entity_seq, f"event entity_seq {event[5]}")
    check(event[6] == kind, f"event kind {event[6]}")
    check(event[7] == payload, "event payload is the canonical request payload")
    check(event[8] == digest, "event payload_digest is canonical")

    audit_only = payload.get("audit_only") is True
    expect_projection = run_id is not None and not audit_only and operation == "append"
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE global_seq=%s",
        (response["global_seq"],),
    )
    entry_for_global = int(cursor.fetchone()[0])
    if expect_projection:
        check(entry_for_global == 1, "projected event has exactly one stream entry")
        expected_producer_seq = before_entries + 1
        cursor.execute(
            """
            SELECT global_seq, run_id, stream_id, producer_id, producer_seq, kind,
                   payload_ref, payload_digest, byte_length, retention_class
            FROM v29_cordis.run_stream_entries WHERE global_seq=%s
            """,
            (response["global_seq"],),
        )
        entry = cursor.fetchone()
        check(entry is not None, "stream entry exists")
        check(entry[0] == response["global_seq"], "entry global_seq matches the event")
        check(str(entry[1]) == str(run_id), "entry run_id")
        check(entry[2] == f"control:{run_id}", "entry stream_id is control:<run_id>")
        check(entry[3] == _producer_id(attempt_id), "entry producer_id is harness:<attempt>")
        check(entry[4] == expected_producer_seq, f"entry producer_seq {entry[4]} == {expected_producer_seq}")
        check(entry[5] == STREAM_KIND_MAP[kind], f"entry kind {entry[5]} for {kind}")
        check(entry[6] is None, "entry payload_ref is null")
        check(entry[7] == digest, "entry payload_digest matches the event digest")
        check(entry[8] == 0, "entry byte_length is zero")
        check(entry[9] == "R1 authority", f"entry retention_class {entry[9]}")
        producer = _producer_row(cursor, run_id, attempt_id)
        check(
            producer == ("harness_attempt", str(attempt_id), expected_producer_seq + 1, digest),
            f"producer row after commit {producer}",
        )
    else:
        check(entry_for_global == 0, "events-only event has no stream entry")
        if run_id is not None:
            check(
                _producer_row(cursor, run_id, attempt_id) == before_producer,
                "events-only event did not advance the producer",
            )
        else:
            cursor.execute(
                "SELECT count(*) FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
                (_producer_id(attempt_id),),
            )
            check(cursor.fetchone()[0] == 0, "run-less event created no producer")
    return response


def _fold(cursor, attempt_id) -> dict:
    cursor.execute("SELECT v29_cordis.harness_attempt_fold(%s)", (str(attempt_id),))
    result = cursor.fetchone()[0]
    check(isinstance(result, dict), "fold returns a JSON object")
    return result


def _expect_fold(
    cursor,
    attempt_id,
    *,
    operation: str,
    execution_state: str,
    outcome,
    cleanup_result: str,
    last_entity_seq: int,
    late_audit: bool = False,
    debt_ids=None,
) -> dict:
    result = _fold(cursor, attempt_id)
    check(set(result) == FOLD_KEYS, f"fold keys are closed: {sorted(result)}")
    check(result["operation"] == operation, f"fold operation {result['operation']}")
    check(result["execution_state"] == execution_state, f"fold execution_state {result['execution_state']}")
    check(result["outcome"] == outcome, f"fold outcome {result['outcome']}")
    check(result["cleanup_result"] == cleanup_result, f"fold cleanup_result {result['cleanup_result']}")
    check(result["last_entity_seq"] == last_entity_seq, f"fold last_entity_seq {result['last_entity_seq']}")
    if late_audit:
        check(isinstance(result["late_audit"], dict), "fold late_audit is present")
        check(result["late_audit"]["payload"]["audit_only"] is True, "fold late_audit is audit-only")
    else:
        check(result["late_audit"] is None, "fold late_audit is absent")
    if debt_ids is not None:
        check(result["debt_ids"] == debt_ids, f"fold debt_ids {result['debt_ids']} == {debt_ids}")
    return result


def _expect_no_write(
    cursor,
    attempt_id,
    request,
    *,
    disposition: str = "refused",
    reason: str,
) -> dict:
    before = _state(cursor, attempt_id)
    response = _call(cursor, request)
    _expect(response, disposition, reason=reason)
    after = _state(cursor, attempt_id)
    check(after == before, f"non-committed request changed state {before} -> {after}")
    return response


def _insert_raw_event(
    cursor,
    attempt_id,
    effect_id,
    entity_seq: int,
    event_kind: str,
    payload: dict,
    *,
    digest: str | None = None,
) -> int:
    cursor.execute(
        "UPDATE v29_cordis.event_allocator SET next_global_seq=next_global_seq+1 "
        "WHERE singleton=true RETURNING next_global_seq-1"
    )
    global_seq = int(cursor.fetchone()[0])
    if digest is None:
        digest = _payload_digest(cursor, payload)
    cursor.execute(
        """
        INSERT INTO v29_cordis.events
          (event_id, global_seq, effect_id, entity_type, entity_id, entity_seq,
           event_kind, payload, payload_digest)
        VALUES (gen_random_uuid(), %s, %s, 'harness_attempt', %s, %s, %s, %s::jsonb, %s)
        """,
        (global_seq, str(effect_id), str(attempt_id), entity_seq, event_kind, json.dumps(payload), digest),
    )
    return global_seq


def check_static() -> None:
    manifest = migrations._load_harness_guarded_manifest()
    functions = {entry["name"]: entry for entry in manifest["functions"]}
    check(len(functions) == 3, "harness manifest declares three functions")
    check(
        functions["v29_cordis.harness_event_append"]["signature"] == "harness_event_append(bytea)",
        "harness_event_append signature",
    )
    check(
        functions["v29_cordis.harness_event_append"]["security_definer"] is True,
        "harness_event_append is security definer",
    )
    check(
        functions["v29_cordis.harness_attempt_fold"]["signature"] == "harness_attempt_fold(uuid)",
        "harness_attempt_fold signature",
    )
    check(
        functions["v29_cordis.harness_attempt_fold"]["security_definer"] is True,
        "harness_attempt_fold is security definer",
    )
    acl = {entry["name"]: entry for entry in manifest["acl"]}
    check(acl["v29_cordis.harness_event_append"]["execute_grantees"] == ["v29_runtime"], "append runtime grant")
    check(acl["v29_cordis.harness_attempt_fold"]["execute_grantees"] == ["v29_runtime"], "fold runtime grant")
    check(acl["v29_cordis.event_payload_valid"]["execute_grantees"] == [], "validator keeps no execute grant")
    step18 = migrations._load_step_registry(profile="g5h").steps[18]
    migrations._validate_harness_guarded_step(step18)
    check(True, "real step 18 passes the harness guard")
    check(step18.buffer.count("pg_advisory") == 1, "step 18 has exactly one advisory token")
    check("pg_advisory" not in step18.buffer[step18.buffer.index("harness_attempt_fold") :], "fold has no advisory")
    step17 = migrations._load_step_registry(profile="g8s").steps[17]
    migrations._validate_stream_guarded_step(step17)
    check(True, "real step 17 passes the stream guard")
    stream_manifest = migrations._load_stream_guarded_manifest()
    stream_functions = {entry["name"]: entry for entry in stream_manifest["functions"]}
    check("v29_cordis.run_stream_project_entry" in stream_functions, "stream manifest declares project_entry")
    stream_acl = {entry["name"]: entry for entry in stream_manifest["acl"]}
    check(
        stream_acl["v29_cordis.run_stream_project_entry"]["execute_grantees"] == ["v29_runtime"],
        "project_entry runtime grant",
    )
    check(
        stream_manifest["step_sha256"] == migrations.G8S_STREAM_GUARDED_STEP_SHA256,
        "stream manifest digest pin",
    )
    check(manifest["step_sha256"] == migrations.G5H_HARNESS_GUARDED_STEP_SHA256, "harness manifest digest pin")
    check(19 in migrations.G5H_REQUIRED_VERSIONS, "g5h includes episode snapshot version 19")
    check(20 in migrations.G5H_REQUIRED_VERSIONS, "g5h includes cleanup debt version 20")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "unknown probe 37 is not registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 37, "unknown probe 37 is max(catalog)+1")


def _check_contract(connection) -> None:
    cursor = connection.cursor()
    try:
        for function in (
            "v29_cordis.harness_event_append(bytea)",
            "v29_cordis.harness_attempt_fold(uuid)",
            "v29_cordis.run_stream_project_entry(bytea)",
        ):
            cursor.execute("SELECT to_regprocedure(%s)", (function,))
            check(cursor.fetchone()[0] is not None, f"{function} exists")
        cursor.execute("SELECT to_regclass('v29_cordis.harness_attempts')")
        check(cursor.fetchone()[0] is None, "no attempt table was created")
        for function, security_definer in (
            ("v29_cordis.harness_event_append(bytea)", True),
            ("v29_cordis.harness_attempt_fold(uuid)", True),
            ("v29_cordis.run_stream_project_entry(bytea)", True),
        ):
            cursor.execute(
                """
                SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig,
                       has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                       has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                       has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
                       (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                         WHERE acl.grantee = 0)
                FROM pg_proc AS p WHERE p.oid = to_regprocedure(%s)
                """,
                (function,),
            )
            row = cursor.fetchone()
            check(row is not None, f"{function} catalog row")
            owner, definer, config, runtime_execute, loader_execute, readonly_execute, public_rows = row
            check(owner == "v29_cordis_executor", f"{function} owner")
            check(bool(definer) is security_definer, f"{function} security definer")
            check(
                all(part in " ".join(config or ()) for part in ("pg_catalog", "v29_cordis", "pg_temp")),
                f"{function} fixed search_path",
            )
            check(runtime_execute is True, f"{function} runtime EXECUTE")
            check(loader_execute is False, f"{function} loader EXECUTE denied")
            check(readonly_execute is False, f"{function} readonly EXECUTE denied")
            check(int(public_rows) == 0, f"{function} PUBLIC EXECUTE absent")
        cursor.execute("SELECT count(*) FROM v29_cordis.events")
        check(cursor.fetchone()[0] == 0, "fresh contract has no events")
    finally:
        cursor.close()


def _check_validation(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        prepared = _prepared(fields)
        valid = _request(attempt_id, effect_id, 0, "harness.prepared", prepared)
        connection.commit()

        for label, request in (
            ("null request", None),
            ("empty request", b""),
            ("malformed JSON", b"{"),
            ("non-canonical request", json.dumps(valid, sort_keys=True).encode("utf-8")),
            ("array request", _canonical([1, 2, 3])),
            ("extra request key", _canonical({**valid, "extra": 1})),
            ("missing operation", _canonical({k: v for k, v in valid.items() if k != "operation"})),
            ("missing binding_digest", _canonical({k: v for k, v in valid.items() if k != "binding_digest"})),
            ("wrong version", _canonical({**valid, "v": 2})),
            ("unknown operation", _canonical({**valid, "operation": "observe"})),
            ("invalid effect UUID", _canonical({**valid, "effect_id": "not-a-uuid"})),
            ("uppercase effect UUID", _canonical({**valid, "effect_id": str(effect_id).upper()})),
            ("invalid attempt UUID", _canonical({**valid, "harness_attempt_id": "not-a-uuid"})),
            ("uppercase attempt UUID", _canonical({**valid, "harness_attempt_id": str(attempt_id).upper()})),
            ("negative expected seq", _canonical({**valid, "expected_entity_seq": -1})),
            ("oversized expected seq", _canonical({**valid, "expected_entity_seq": 9007199254740992})),
            ("string expected seq", _canonical({**valid, "expected_entity_seq": "0"})),
            ("unknown event kind", _canonical({**valid, "event_kind": "harness.observe"})),
            ("missing event kind", _canonical({k: v for k, v in valid.items() if k != "event_kind"})),
            ("payload not object", _canonical({**valid, "payload": []})),
            ("payload missing field", _canonical({**valid, "payload": {k: v for k, v in prepared.items() if k != "state_revision"}})),
            ("payload extra field", _canonical({**valid, "payload": {**prepared, "extra": 1}})),
            ("binding digest mismatch", _canonical({**valid, "binding_digest": "a" * 64})),
            ("payload binding mismatch", _canonical({**valid, "payload": {**prepared, "binding_digest": "a" * 64}})),
            ("payload effect mismatch", _canonical({**valid, "payload": {**prepared, "effect_id": str(uuid.uuid4())}})),
            ("payload attempt mismatch", _canonical({**valid, "payload": {**prepared, "harness_attempt_id": str(uuid.uuid4())}})),
            ("audit missing historical digest", _canonical({
                "v": 1, "operation": "audit", "effect_id": str(effect_id),
                "harness_attempt_id": str(attempt_id), "expected_entity_seq": 0,
                "event_kind": "harness.settled", "payload": _settled(fields, audit_only=True),
                "binding_digest": "b" * 64,
            })),
            ("audit malformed historical digest", _canonical({
                **valid, "operation": "audit", "historical_evidence_digest": "xyz",
                "event_kind": "harness.settled", "payload": _settled(fields, audit_only=True),
            })),
            ("append carrying historical digest", _canonical({**valid, "historical_evidence_digest": "9" * 64})),
            ("append audit_only true", _canonical({
                **valid, "event_kind": "harness.settled",
                "payload": _settled(fields, audit_only=True),
            })),
            ("audit prepared kind", _canonical({
                **valid, "operation": "audit", "historical_evidence_digest": "9" * 64,
                "event_kind": "harness.prepared", "payload": prepared,
            })),
            ("audit unknown kind", _canonical({
                **valid, "operation": "audit", "historical_evidence_digest": "9" * 64,
                "event_kind": "harness.unknown", "payload": _unknown(fields),
            })),
            ("audit audit_only false", _canonical({
                **valid, "operation": "audit", "historical_evidence_digest": "9" * 64,
                "event_kind": "harness.settled", "payload": _settled(fields, audit_only=False),
            })),
        ):
            _expect_no_write(cursor, attempt_id, request, reason="invalid_request" if label not in {
                "append audit_only true", "audit prepared kind", "audit unknown kind", "audit audit_only false"
            } else "invalid_transition")
            connection.commit()

        missing_effect = uuid.uuid4()
        missing_attempt = uuid.uuid4()
        missing_fields = _base_fields(
            missing_effect, missing_attempt, fixture[1], fixture[2], run_id=run_id, build_id=uuid.uuid4()
        )
        response = _call(
            cursor,
            _request(missing_attempt, missing_effect, 0, "harness.prepared", _prepared(missing_fields)),
        )
        _expect(response, "refused", reason="state_conflict")
        connection.commit()

        missing_run = uuid.uuid4()
        missing_run_attempt, missing_run_effect, missing_run_fields = _new_context(
            cursor, fixture, run_id=run_id
        )
        missing_run_fields["run_id"] = str(missing_run)
        missing_run_fields["driving_generation"] = 1
        response = _call(
            cursor,
            _request(missing_run_attempt, missing_run_effect, 0, "harness.prepared", _prepared(missing_run_fields)),
        )
        _expect(response, "refused", reason="projection_unavailable")
        connection.commit()

        stale_attempt, stale_effect, stale_fields = _new_context(cursor, fixture, run_id=run_id)
        cursor.execute(
            "UPDATE v29_cordis.effects SET attempt=2, fence=2 WHERE effect_id=%s",
            (str(stale_effect),),
        )
        response = _call(
            cursor,
            _request(stale_attempt, stale_effect, 0, "harness.prepared", _prepared(stale_fields)),
        )
        _expect(response, "stale", reason="stale_claim")
        connection.commit()
    finally:
        cursor.close()


def _check_dispatch_paths(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        # Normal dispatch: prepared -> dispatched -> settled(succeeded).
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="dispatch", execution_state="prepared",
            outcome=None, cleanup_result="not_applicable", last_entity_seq=1,
        )
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields), run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="dispatch", execution_state="dispatched",
            outcome=None, cleanup_result="not_applicable", last_entity_seq=2,
        )
        _append_commit(cursor, attempt_id, effect_id, 2, "harness.settled", _settled(fields), run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="dispatch", execution_state="completed",
            outcome="succeeded", cleanup_result="not_applicable", last_entity_seq=3, debt_ids=[],
        )
        connection.commit()

        # Dispatch prepared -> dispatched -> unknown.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields), run_id=run_id)
        unknown_payload = _unknown(fields)
        _append_commit(cursor, attempt_id, effect_id, 2, "harness.unknown", unknown_payload, run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="dispatch", execution_state="unknown",
            outcome="unknown", cleanup_result="not_applicable", last_entity_seq=3,
            debt_ids=[unknown_payload["debt_id"]],
        )
        connection.commit()

        # Dispatch prepared -> settled (trusted pre-dispatch failure).
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        failed_settled = _settled(fields, outcome="failed", output_digest=None, reason_code="invalid_input")
        failed_settled.pop("output_digest", None)
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.settled", failed_settled, run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="dispatch", execution_state="completed",
            outcome="failed", cleanup_result="not_applicable", last_entity_seq=2,
        )
        connection.commit()

        # Run-less dispatch stays events-only.
        attempt_id, effect_id, fields = _new_context(cursor, fixture)
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields))
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields))
        _append_commit(cursor, attempt_id, effect_id, 2, "harness.settled", _settled(fields))
        _expect_fold(
            cursor, attempt_id, operation="dispatch", execution_state="completed",
            outcome="succeeded", cleanup_result="not_applicable", last_entity_seq=3,
        )
        connection.commit()
    finally:
        cursor.close()


def _check_inverse_teardown_paths(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        # Inverse applied.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(
            cursor, fixture, run_id=run_id, request_kind="inverse"
        )
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="inverse", execution_state="prepared",
            outcome=None, cleanup_result="pending", last_entity_seq=1,
        )
        _append_commit(
            cursor, attempt_id, effect_id, 1, "harness.inverse_started",
            _inverse_started(fields), run_id=run_id,
        )
        _append_commit(
            cursor, attempt_id, effect_id, 2, "harness.inverse_done",
            _inverse_done(fields), run_id=run_id,
        )
        _expect_fold(
            cursor, attempt_id, operation="inverse", execution_state="completed",
            outcome="applied", cleanup_result="applied", last_entity_seq=3,
        )
        connection.commit()

        # Inverse failed with debt.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(
            cursor, fixture, run_id=run_id, request_kind="inverse"
        )
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        _append_commit(
            cursor, attempt_id, effect_id, 1, "harness.inverse_started",
            _inverse_started(fields), run_id=run_id,
        )
        debt_id = str(uuid.uuid4())
        failed_done = _inverse_done(
            fields, result="failed", reason_code="inverse_failed", debt_id=debt_id
        )
        _append_commit(cursor, attempt_id, effect_id, 2, "harness.inverse_done", failed_done, run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="inverse", execution_state="completed",
            outcome="failed", cleanup_result="failed", last_entity_seq=3, debt_ids=[debt_id],
        )
        connection.commit()

        # Inverse unknown.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(
            cursor, fixture, run_id=run_id, request_kind="inverse"
        )
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        unknown_payload = _unknown(fields, debt_kind="inverse")
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.unknown", unknown_payload, run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="inverse", execution_state="unknown",
            outcome="unknown", cleanup_result="unknown", last_entity_seq=2,
            debt_ids=[unknown_payload["debt_id"]],
        )
        connection.commit()

        # Teardown applied.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(
            cursor, fixture, run_id=run_id, request_kind="teardown"
        )
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="teardown", execution_state="prepared",
            outcome=None, cleanup_result="pending", last_entity_seq=1,
        )
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields), run_id=run_id)
        _append_commit(
            cursor, attempt_id, effect_id, 2, "harness.torn_down",
            _torn_down(fields), run_id=run_id,
        )
        _expect_fold(
            cursor, attempt_id, operation="teardown", execution_state="completed",
            outcome="applied", cleanup_result="applied", last_entity_seq=3,
        )
        connection.commit()

        # Teardown failed with debt.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(
            cursor, fixture, run_id=run_id, request_kind="teardown"
        )
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields), run_id=run_id)
        debt_id = str(uuid.uuid4())
        failed_down = _torn_down(
            fields, result="failed", reason_code="teardown_failed", debt_id=debt_id
        )
        _append_commit(cursor, attempt_id, effect_id, 2, "harness.torn_down", failed_down, run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="teardown", execution_state="completed",
            outcome="failed", cleanup_result="failed", last_entity_seq=3, debt_ids=[debt_id],
        )
        connection.commit()

        # Teardown unknown.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(
            cursor, fixture, run_id=run_id, request_kind="teardown"
        )
        connection.commit()
        _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
        unknown_payload = _unknown(fields, debt_kind="cleanup")
        _append_commit(cursor, attempt_id, effect_id, 1, "harness.unknown", unknown_payload, run_id=run_id)
        _expect_fold(
            cursor, attempt_id, operation="teardown", execution_state="unknown",
            outcome="unknown", cleanup_result="unknown", last_entity_seq=2,
            debt_ids=[unknown_payload["debt_id"]],
        )
        connection.commit()
    finally:
        cursor.close()


def _check_slots_replay_conflict(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        prepared = _prepared(fields)
        connection.commit()
        first = _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", prepared, run_id=run_id)
        connection.commit()

        # Exact replay of prepare.
        before = _state(cursor, attempt_id)
        replay = _call(cursor, _request(attempt_id, effect_id, 0, "harness.prepared", prepared))
        _expect(
            replay, "replay", reason=None, entity_seq=1,
            global_seq=first["global_seq"], event_id=first["event_id"],
        )
        check(_state(cursor, attempt_id) == before, "prepare replay wrote nothing")
        # Same slot, different payload.
        _expect_no_write(
            cursor, attempt_id,
            _request(attempt_id, effect_id, 0, "harness.prepared", _prepared(fields)),
            disposition="conflict", reason="event_conflict",
        )
        connection.commit()

        # Start slot replay/conflict.
        dispatched = _dispatched(fields)
        second = _append_commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", dispatched, run_id=run_id)
        connection.commit()
        before = _state(cursor, attempt_id)
        replay = _call(cursor, _request(attempt_id, effect_id, 1, "harness.dispatched", dispatched))
        _expect(
            replay, "replay", reason=None, entity_seq=2,
            global_seq=second["global_seq"], event_id=second["event_id"],
        )
        check(_state(cursor, attempt_id) == before, "start replay wrote nothing")
        _expect_no_write(
            cursor, attempt_id,
            _request(
                attempt_id, effect_id, 1, "harness.dispatched",
                {**_dispatched(fields), "execution_lane": "v25"},
            ),
            disposition="conflict", reason="event_conflict",
        )
        connection.commit()

        # Terminal slot replay/conflict.
        settled = _settled(fields)
        third = _append_commit(cursor, attempt_id, effect_id, 2, "harness.settled", settled, run_id=run_id)
        connection.commit()
        before = _state(cursor, attempt_id)
        replay = _call(cursor, _request(attempt_id, effect_id, 2, "harness.settled", settled))
        _expect(
            replay, "replay", reason=None, entity_seq=3,
            global_seq=third["global_seq"], event_id=third["event_id"],
        )
        check(_state(cursor, attempt_id) == before, "terminal replay wrote nothing")
        _expect_no_write(
            cursor, attempt_id,
            _request(attempt_id, effect_id, 2, "harness.settled", _settled(fields, output_digest="4" * 64)),
            disposition="conflict", reason="event_conflict",
        )
        _expect_no_write(
            cursor, attempt_id,
            _request(attempt_id, effect_id, 3, "harness.unknown", _unknown(fields)),
            reason="terminal_immutable",
        )
        connection.commit()

        # First event must be prepared.
        run_id2 = _new_open_run(cursor, fixture)
        attempt2, effect2, fields2 = _new_context(cursor, fixture, run_id=run_id2)
        connection.commit()
        _expect_no_write(
            cursor, attempt2,
            _request(attempt2, effect2, 0, "harness.dispatched", _dispatched(fields2)),
            reason="invalid_transition",
        )
        _expect_no_write(
            cursor, attempt2,
            _request(attempt2, effect2, 1, "harness.prepared", _prepared(fields2)),
            reason="sequence_gap",
        )
        connection.commit()

        # Expected predecessor stale.
        _append_commit(cursor, attempt2, effect2, 0, "harness.prepared", _prepared(fields2), run_id=run_id2)
        connection.commit()
        _expect_no_write(
            cursor, attempt2,
            _request(attempt2, effect2, 0, "harness.dispatched", _dispatched(fields2)),
            disposition="stale", reason="stale_claim",
        )
        connection.commit()

        # Identity drift is rejected.
        drifted = _dispatched(fields2)
        drifted["fiber_id"] = str(uuid.uuid4())
        _expect_no_write(
            cursor, attempt2,
            _request(attempt2, effect2, 1, "harness.dispatched", drifted),
            reason="state_conflict",
        )
        connection.commit()

        # Unknown then ordinary terminal is terminal immutable.
        unknown_payload = _unknown(fields2)
        _append_commit(cursor, attempt2, effect2, 1, "harness.unknown", unknown_payload, run_id=run_id2)
        connection.commit()
        _expect_no_write(
            cursor, attempt2,
            _request(attempt2, effect2, 2, "harness.settled", _settled(fields2)),
            reason="terminal_immutable",
        )
        connection.commit()

        # Audit before terminal is refused.
        run_id3 = _new_open_run(cursor, fixture)
        attempt3, effect3, fields3 = _new_context(cursor, fixture, run_id=run_id3)
        connection.commit()
        _append_commit(cursor, attempt3, effect3, 0, "harness.prepared", _prepared(fields3), run_id=run_id3)
        connection.commit()
        _expect_no_write(
            cursor, attempt3,
            _request(
                attempt3, effect3, 1, "harness.settled",
                _settled(fields3, audit_only=True), operation="audit",
            ),
            reason="invalid_transition",
        )
        connection.commit()

        # Audit after ordinary terminal is refused.
        _append_commit(cursor, attempt3, effect3, 1, "harness.dispatched", _dispatched(fields3), run_id=run_id3)
        _append_commit(cursor, attempt3, effect3, 2, "harness.settled", _settled(fields3), run_id=run_id3)
        connection.commit()
        _expect_no_write(
            cursor, attempt3,
            _request(
                attempt3, effect3, 3, "harness.settled",
                _settled(fields3, audit_only=True), operation="audit",
            ),
            reason="terminal_immutable",
        )
        connection.commit()

        # Late audit after unknown: events-only, replay and conflict.
        run_id4 = _new_open_run(cursor, fixture)
        attempt4, effect4, fields4 = _new_context(cursor, fixture, run_id=run_id4)
        connection.commit()
        _append_commit(cursor, attempt4, effect4, 0, "harness.prepared", _prepared(fields4), run_id=run_id4)
        _append_commit(cursor, attempt4, effect4, 1, "harness.dispatched", _dispatched(fields4), run_id=run_id4)
        unknown4 = _unknown(fields4)
        _append_commit(cursor, attempt4, effect4, 2, "harness.unknown", unknown4, run_id=run_id4)
        connection.commit()
        audit_payload = _settled(fields4, audit_only=True)
        audit_response = _append_commit(
            cursor, attempt4, effect4, 3, "harness.settled", audit_payload,
            operation="audit", run_id=run_id4,
        )
        check(audit_response["entity_seq"] == 4, "late audit entity_seq is 4")
        connection.commit()
        _expect_fold(
            cursor, attempt4, operation="dispatch", execution_state="unknown",
            outcome="unknown", cleanup_result="not_applicable", last_entity_seq=4,
            late_audit=True, debt_ids=[unknown4["debt_id"]],
        )
        before = _state(cursor, attempt4)
        replay = _call(
            cursor,
            _request(
                attempt4, effect4, 3, "harness.settled", audit_payload,
                operation="audit",
            ),
        )
        _expect(
            replay, "replay", reason=None, entity_seq=4,
            global_seq=audit_response["global_seq"], event_id=audit_response["event_id"],
        )
        check(_state(cursor, attempt4) == before, "late audit replay wrote nothing")
        _expect_no_write(
            cursor, attempt4,
            _request(
                attempt4, effect4, 3, "harness.settled",
                _settled(fields4, audit_only=True, output_digest="5" * 64),
                operation="audit",
            ),
            disposition="conflict", reason="event_conflict",
        )
        inverse_audit = _inverse_done(
            {
                **fields4,
                "request_kind": "inverse",
                "origin_effect_id": str(uuid.uuid4()),
                "contribution_id": str(uuid.uuid4()),
                "contribution_seq": 0,
            },
            audit_only=True,
        )
        _expect_no_write(
            cursor, attempt4,
            _request(
                attempt4, effect4, 4, "harness.inverse_done",
                inverse_audit, operation="audit",
            ),
            disposition="conflict", reason="event_conflict",
        )
        connection.commit()

        # A wrong audit completion kind for an unknown dispatch terminal is refused.
        run_id_wrong = _new_open_run(cursor, fixture)
        attempt_wrong, effect_wrong, fields_wrong = _new_context(cursor, fixture, run_id=run_id_wrong)
        connection.commit()
        _append_commit(
            cursor, attempt_wrong, effect_wrong, 0, "harness.prepared",
            _prepared(fields_wrong), run_id=run_id_wrong,
        )
        _append_commit(
            cursor, attempt_wrong, effect_wrong, 1, "harness.dispatched",
            _dispatched(fields_wrong), run_id=run_id_wrong,
        )
        _append_commit(
            cursor, attempt_wrong, effect_wrong, 2, "harness.unknown",
            _unknown(fields_wrong), run_id=run_id_wrong,
        )
        connection.commit()
        wrong_audit = _inverse_done(
            {
                **fields_wrong,
                "request_kind": "inverse",
                "origin_effect_id": str(uuid.uuid4()),
                "contribution_id": str(uuid.uuid4()),
                "contribution_seq": 0,
            },
            audit_only=True,
        )
        _expect_no_write(
            cursor, attempt_wrong,
            _request(
                attempt_wrong, effect_wrong, 3, "harness.inverse_done",
                wrong_audit, operation="audit",
            ),
            reason="invalid_transition",
        )
        connection.commit()

        # Ordinary append after late audit is terminal immutable.
        _expect_no_write(
            cursor, attempt4,
            _request(attempt4, effect4, 4, "harness.settled", _settled(fields4)),
            reason="terminal_immutable",
        )
        connection.commit()

        # Terminal after unknown with a different terminal event kind is immutable.
        run_id5 = _new_open_run(cursor, fixture)
        attempt5, effect5, fields5 = _new_context(cursor, fixture, run_id=run_id5)
        connection.commit()
        _append_commit(cursor, attempt5, effect5, 0, "harness.prepared", _prepared(fields5), run_id=run_id5)
        _append_commit(cursor, attempt5, effect5, 1, "harness.unknown", _unknown(fields5), run_id=run_id5)
        connection.commit()
        _expect_no_write(
            cursor, attempt5,
            _request(attempt5, effect5, 2, "harness.settled", _settled(fields5)),
            reason="terminal_immutable",
        )
        connection.commit()
    finally:
        cursor.close()


def _check_sealed_and_audit(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        # Sealed stream rejects a normal append.
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        prepared_payload = _prepared(fields)
        connection.commit()
        prepared_response = _append_commit(
            cursor, attempt_id, effect_id, 0, "harness.prepared", prepared_payload, run_id=run_id
        )
        connection.commit()
        cursor.execute(
            "UPDATE v29_cordis.runs SET status='terminal_success', ended_at=clock_timestamp() WHERE run_id=%s",
            (str(run_id),),
        )
        cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(run_id),))
        marker = cursor.fetchone()[0]
        check(isinstance(marker, int) and marker > 0, f"seal marker {marker}")
        connection.commit()
        before = _state(cursor, attempt_id)
        response = _call(
            cursor,
            _request(attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields)),
        )
        _expect(response, "refused", reason="stream_sealed")
        check(_state(cursor, attempt_id) == before, "sealed normal append wrote nothing")
        connection.commit()
        # Exact replay still returns the old fact after seal.
        replay = _call(
            cursor,
            _request(attempt_id, effect_id, 0, "harness.prepared", prepared_payload),
        )
        _expect(
            replay, "replay", reason=None, entity_seq=1,
            global_seq=prepared_response["global_seq"], event_id=prepared_response["event_id"],
        )
        connection.commit()

        # Sealed stream allows a controlled late audit events-only.
        run_id2 = _new_open_run(cursor, fixture)
        attempt2, effect2, fields2 = _new_context(cursor, fixture, run_id=run_id2)
        connection.commit()
        _append_commit(cursor, attempt2, effect2, 0, "harness.prepared", _prepared(fields2), run_id=run_id2)
        _append_commit(cursor, attempt2, effect2, 1, "harness.dispatched", _dispatched(fields2), run_id=run_id2)
        unknown2 = _unknown(fields2)
        _append_commit(cursor, attempt2, effect2, 2, "harness.unknown", unknown2, run_id=run_id2)
        connection.commit()
        cursor.execute(
            "UPDATE v29_cordis.runs SET status='terminal_failure', ended_at=clock_timestamp() WHERE run_id=%s",
            (str(run_id2),),
        )
        cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(run_id2),))
        marker2 = cursor.fetchone()[0]
        check(isinstance(marker2, int) and marker2 > 0, f"second seal marker {marker2}")
        connection.commit()
        before = _state(cursor, attempt2)
        audit_payload = _settled(fields2, audit_only=True)
        audit_response = _append_commit(
            cursor, attempt2, effect2, 3, "harness.settled", audit_payload,
            operation="audit", run_id=run_id2,
        )
        check(audit_response["global_seq"] > marker2, "late audit global_seq may exceed the seal marker")
        check(_state(cursor, attempt2)[2] == before[2], "late audit wrote no stream entry")
        check(_state(cursor, attempt2)[3] == before[3], "late audit advanced no producer")
        _expect_fold(
            cursor, attempt2, operation="dispatch", execution_state="unknown",
            outcome="unknown", cleanup_result="not_applicable", last_entity_seq=4,
            late_audit=True, debt_ids=[unknown2["debt_id"]],
        )
        connection.commit()
    finally:
        cursor.close()


def _check_fold_integrity(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        # Missing events and null input.
        cursor.execute("SELECT v29_cordis.harness_attempt_fold(%s)", (str(uuid.uuid4()),))
        missing = cursor.fetchone()[0]
        check(missing.get("integrity_error") is True, "fold missing events returns integrity_error")
        cursor.execute("SELECT v29_cordis.harness_attempt_fold(NULL)")
        null_fold = cursor.fetchone()[0]
        check(null_fold.get("integrity_error") is True, "fold NULL returns integrity_error")

        run_id = _new_open_run(cursor, fixture)
        connection.commit()

        # Gap: first event is at entity_seq 2.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 2, "harness.prepared", _prepared(fields))
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold detects sequence gap")
        check(result.get("reason") == "sequence_gap", f"gap reason {result.get('reason')}")

        # First event not prepared.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields))
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects first non-prepared event")
        check(result.get("reason") == "invalid_transition", f"first-kind reason {result.get('reason')}")

        # Illegal transition: prepared -> unknown -> dispatched.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.prepared", _prepared(fields))
        _insert_raw_event(cursor, attempt_id, effect_id, 2, "harness.unknown", _unknown(fields))
        _insert_raw_event(cursor, attempt_id, effect_id, 3, "harness.dispatched", _dispatched(fields))
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects illegal transition")
        check(result.get("reason") == "invalid_transition", f"transition reason {result.get('reason')}")

        # Cross identity.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.prepared", _prepared(fields))
        drifted = _dispatched(fields)
        drifted["fiber_id"] = str(uuid.uuid4())
        _insert_raw_event(cursor, attempt_id, effect_id, 2, "harness.dispatched", drifted)
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects cross identity")
        check(result.get("reason") == "cross_identity", f"identity reason {result.get('reason')}")

        # Terminal immutable.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.prepared", _prepared(fields))
        _insert_raw_event(cursor, attempt_id, effect_id, 2, "harness.unknown", _unknown(fields))
        _insert_raw_event(cursor, attempt_id, effect_id, 3, "harness.settled", _settled(fields))
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects terminal replacement")
        check(result.get("reason") == "terminal_immutable", f"terminal reason {result.get('reason')}")

        # Duplicate late audit.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.prepared", _prepared(fields))
        _insert_raw_event(cursor, attempt_id, effect_id, 2, "harness.dispatched", _dispatched(fields))
        _insert_raw_event(cursor, attempt_id, effect_id, 3, "harness.unknown", _unknown(fields))
        _insert_raw_event(
            cursor, attempt_id, effect_id, 4, "harness.settled",
            _settled(fields, audit_only=True),
        )
        _insert_raw_event(
            cursor, attempt_id, effect_id, 5, "harness.settled",
            _settled(fields, audit_only=True, output_digest="5" * 64),
        )
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects a second late audit")
        check(result.get("reason") == "invalid_transition", f"late audit reason {result.get('reason')}")

        # Duplicate prepare slot.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.prepared", _prepared(fields))
        _insert_raw_event(cursor, attempt_id, effect_id, 2, "harness.prepared", _prepared(fields))
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects a duplicate prepare slot")
        check(result.get("reason") == "duplicate_slot", f"duplicate reason {result.get('reason')}")

        # Payload digest mismatch.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(
            cursor, attempt_id, effect_id, 1, "harness.prepared", _prepared(fields), digest="0" * 64
        )
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects a payload digest mismatch")
        check(result.get("reason") == "payload_digest_mismatch", f"digest reason {result.get('reason')}")

        # Invalid payload shape.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        invalid_payload = {"v": 1}
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.prepared", invalid_payload)
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects an invalid payload")
        check(result.get("reason") == "invalid_payload", f"payload reason {result.get('reason')}")

        # Late audit without an unknown terminal.
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        _insert_raw_event(cursor, attempt_id, effect_id, 1, "harness.prepared", _prepared(fields))
        _insert_raw_event(
            cursor, attempt_id, effect_id, 2, "harness.settled",
            _settled(fields, audit_only=True),
        )
        connection.commit()
        result = _fold(cursor, attempt_id)
        check(result.get("integrity_error") is True, "fold rejects late audit before unknown")
        check(result.get("reason") == "invalid_transition", f"late audit precondition reason {result.get('reason')}")
    finally:
        cursor.close()


def _check_atomic_rollback(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        # Missing stream state: event and allocator roll back.
        run_id = _create_run(cursor, fixture, status="running")
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        connection.commit()
        before = _state(cursor, attempt_id)
        response = _call(
            cursor,
            _request(attempt_id, effect_id, 0, "harness.prepared", _prepared(fields)),
        )
        _expect(response, "refused", reason="projection_unavailable")
        check(_state(cursor, attempt_id) == before, "missing stream state rolled back the event")
        connection.commit()

        # Forced stream-entry failure rolls back the whole append.
        run_id2 = _new_open_run(cursor, fixture)
        attempt2, effect2, fields2 = _new_context(cursor, fixture, run_id=run_id2)
        connection.commit()
        cursor.execute("DROP TRIGGER IF EXISTS harness_attempt_test_fail ON v29_cordis.run_stream_entries")
        cursor.execute(
            """
            CREATE OR REPLACE FUNCTION public.harness_attempt_test_fail()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              RAISE EXCEPTION 'forced harness projection failure';
            END $$;
            """
        )
        cursor.execute(
            """
            CREATE TRIGGER harness_attempt_test_fail
            BEFORE INSERT ON v29_cordis.run_stream_entries
            FOR EACH ROW EXECUTE FUNCTION public.harness_attempt_test_fail()
            """
        )
        connection.commit()
        before = _state(cursor, attempt2)
        failed = False
        try:
            _invoke_raw(cursor, _canonical(_request(attempt2, effect2, 0, "harness.prepared", _prepared(fields2))))
        except migrations.psycopg2.Error as exc:
            failed = True
            check("forced harness projection failure" in str(exc), f"forced failure text: {exc}")
        connection.rollback()
        check(failed, "forced stream entry failure was raised")
        check(_state(cursor, attempt2) == before, "forced projection failure rolled back event and allocator")
        connection.commit()
        cursor.execute("DROP TRIGGER harness_attempt_test_fail ON v29_cordis.run_stream_entries")
        cursor.execute("DROP FUNCTION public.harness_attempt_test_fail()")
        connection.commit()
        response = _append_commit(
            cursor, attempt2, effect2, 0, "harness.prepared", _prepared(fields2), run_id=run_id2
        )
        check(response["global_seq"] == before[0], "failed append consumed no allocator value")
        connection.commit()
    finally:
        try:
            connection.rollback()
            cursor.execute("DROP TRIGGER IF EXISTS harness_attempt_test_fail ON v29_cordis.run_stream_entries")
            cursor.execute("DROP FUNCTION IF EXISTS public.harness_attempt_test_fail()")
            connection.commit()
        finally:
            cursor.close()


def _concurrent_append(cluster, request_a: bytes, request_b: bytes):
    conn_a = cluster.connect()
    conn_b = cluster.connect()
    result: dict[str, object] = {}
    errors: list[BaseException] = []
    started = threading.Event()

    def worker() -> None:
        try:
            started.set()
            with conn_b.cursor() as cursor:
                raw = _invoke_raw(cursor, request_b)
            conn_b.commit()
            result["b_raw"] = raw
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            try:
                conn_b.rollback()
            except Exception:  # noqa: BLE001
                pass

    try:
        with conn_a.cursor() as cursor:
            raw_a = _invoke_raw(cursor, request_a)
        thread = threading.Thread(target=worker)
        thread.start()
        check(started.wait(timeout=5), "concurrent harness worker started")
        time.sleep(0.25)
        conn_a.commit()
        thread.join(timeout=20)
        check(not thread.is_alive(), "concurrent harness worker finished")
        check(not errors, f"concurrent harness worker error: {errors}")
        with conn_a.cursor() as cursor:
            response_a = _parse_response(cursor, raw_a)
            response_b = _parse_response(cursor, result["b_raw"])
        return response_a, response_b
    finally:
        conn_a.close()
        conn_b.close()


def _check_concurrency(cluster, fixture) -> None:
    for label, digest_b, expected_b, reason_b in (
        ("same-payload", "b" * 64, "replay", None),
        ("different-payload", "c" * 64, "conflict", "event_conflict"),
    ):
        setup = cluster.connect()
        try:
            with setup.cursor() as cursor:
                run_id = _new_open_run(cursor, fixture)
                attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
                payload_a = _prepared(fields)
                payload_b = dict(payload_a)
                payload_b["binding_digest"] = digest_b
                request_a = _canonical(_request(attempt_id, effect_id, 0, "harness.prepared", payload_a))
                request_b = _canonical(_request(attempt_id, effect_id, 0, "harness.prepared", payload_b))
                start_allocator = _allocator(cursor)
            setup.commit()
        finally:
            setup.close()
        response_a, response_b = _concurrent_append(cluster, request_a, request_b)
        check(response_a["disposition"] == "committed", f"{label}: first connection committed")
        check(response_b["disposition"] == expected_b, f"{label}: second connection got {response_b['disposition']}")
        if expected_b == "replay":
            _expect(
                response_b, "replay", reason=None,
                entity_seq=1, global_seq=response_a["global_seq"], event_id=response_a["event_id"],
            )
        else:
            _expect(response_b, "conflict", reason=reason_b)
        verify = cluster.connect()
        try:
            with verify.cursor() as cursor:
                check(_allocator(cursor) == start_allocator + 1, f"{label}: allocator advanced exactly once")
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
                    (str(attempt_id),),
                )
                check(cursor.fetchone()[0] == 1, f"{label}: exactly one harness event")
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
                    (_producer_id(attempt_id),),
                )
                check(cursor.fetchone()[0] == 1, f"{label}: exactly one stream entry")
                producer = _producer_row(cursor, run_id, attempt_id)
                check(producer is not None and producer[2] == 2, f"{label}: producer watermark {producer}")
        finally:
            verify.close()

    # Concurrent terminal slot: only one ordinary terminal succeeds.
    setup = cluster.connect()
    try:
        with setup.cursor() as cursor:
            run_id = _new_open_run(cursor, fixture)
            attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
            _append_commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields), run_id=run_id)
            _append_commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields), run_id=run_id)
            payload_a = _settled(fields)
            payload_b = _settled(fields, output_digest="4" * 64)
            request_a = _canonical(_request(attempt_id, effect_id, 2, "harness.settled", payload_a))
            request_b = _canonical(_request(attempt_id, effect_id, 2, "harness.settled", payload_b))
            start_allocator = _allocator(cursor)
        setup.commit()
    finally:
        setup.close()
    response_a, response_b = _concurrent_append(cluster, request_a, request_b)
    check(response_a["disposition"] == "committed", "terminal concurrency: first connection committed")
    check(response_b["disposition"] == "conflict", "terminal concurrency: second connection conflicted")
    check(response_b["reason"] == "event_conflict", "terminal concurrency: conflict reason")
    verify = cluster.connect()
    try:
        with verify.cursor() as cursor:
            check(_allocator(cursor) == start_allocator + 1, "terminal concurrency: allocator advanced once")
            cursor.execute(
                "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
                (str(attempt_id),),
            )
            check(cursor.fetchone()[0] == 3, "terminal concurrency: exactly three harness events")
    finally:
        verify.close()


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-harness-attempt") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(migrations.G5H_REQUIRED_VERSIONS), f"fresh applied {applied}")
            check(migrations._apply_registered_steps(connection, registry) == [], "replay applied nothing")
            migrations._assert_g5_executor_extension_loaded(connection)
            migrations._assert_stream_contract_loaded(connection)
            migrations._assert_harness_contract_loaded(connection, registry)
            connection.commit()
            with connection.cursor() as cursor:
                fixture = _create_fixture(cursor)
            connection.commit()
            _check_contract(connection)
            _check_validation(connection, fixture)
            _check_dispatch_paths(connection, fixture)
            _check_inverse_teardown_paths(connection, fixture)
            _check_slots_replay_conflict(connection, fixture)
            _check_sealed_and_audit(connection, fixture)
            _check_fold_integrity(connection, fixture)
            _check_atomic_rollback(connection, fixture)
        finally:
            connection.close()
        _check_concurrency(cluster, fixture)
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "harness attempt scratch cleanup proof")


def main() -> int:
    check_static()
    check_live()
    print(f"[passed] v29 g5h harness attempt; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h harness attempt; cases={CASES}; error={exc}", file=sys.stderr)
        raise
