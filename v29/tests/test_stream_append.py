#!/usr/bin/env python3
"""V29 G8-S WP2: internal run_stream_append producer CAS/append seam.

This gate covers only migration 17's internal append seam. It does not claim
cursor/read projection, the terminal trigger, durable text bytes, retention
deletion, or migration 18's Harness business schema.
"""
from __future__ import annotations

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
RESPONSE_KEYS = frozenset({"v", "disposition", "global_seq", "entry_id", "reason"})
DISPOSITIONS = frozenset({"committed", "replay", "conflict", "gap", "sealed", "refused", "unknown"})
TERMINAL_STATUSES = frozenset({"terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked"})
KINDS = (
    "harness.prepared",
    "harness.dispatched",
    "harness.settled",
    "harness.unknown",
    "harness.inverse",
    "harness.teardown",
)


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _request(
    run_id,
    *,
    stream_id: str,
    producer_id: str,
    producer_seq,
    kind: str,
    digest: str,
    payload_ref=None,
    byte_length=0,
    v=1,
) -> dict:
    return {
        "v": v,
        "run_id": str(run_id),
        "stream_id": stream_id,
        "producer_id": producer_id,
        "producer_seq": producer_seq,
        "kind": kind,
        "payload_digest": digest,
        "payload_ref": payload_ref,
        "byte_length": byte_length,
    }


def _raw_bytes(value) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    check(isinstance(value, bytes), f"bytea value is bytes, got {type(value)}")
    return value


def _invoke(cursor, request_bytes):
    cursor.execute("SELECT v29_cordis.run_stream_append(%s::bytea)", (request_bytes,))
    return _raw_bytes(cursor.fetchone()[0])


def _parse_response(cursor, raw):
    check(isinstance(raw, bytes), f"response is bytes, got {type(raw)}")
    cursor.execute(
        "SELECT convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')",
        (raw.decode("utf-8"),),
    )
    canonical = _raw_bytes(cursor.fetchone()[0])
    check(canonical == raw, f"response bytes are canonical JSON: {canonical!r} vs {raw!r}")
    response = json.loads(raw.decode("utf-8"))
    check(isinstance(response, dict), "response is a JSON object")
    check(set(response) == RESPONSE_KEYS, f"response keys are closed: {sorted(response)}")
    check(response["v"] == 1, f"response version is 1: {response['v']}")
    check(response["disposition"] in DISPOSITIONS, f"response disposition is closed: {response['disposition']}")
    check(
        response["global_seq"] is None or type(response["global_seq"]) is int,
        f"response global_seq type: {response['global_seq']!r}",
    )
    if response["global_seq"] is not None:
        check(response["global_seq"] >= 1, f"response global_seq positive: {response['global_seq']}")
    if response["entry_id"] is not None:
        check(isinstance(response["entry_id"], str), f"response entry_id is text: {response['entry_id']!r}")
        uuid.UUID(response["entry_id"])
    check(
        response["reason"] is None or isinstance(response["reason"], str),
        f"response reason type: {response['reason']!r}",
    )
    return response


def _call(cursor, request_bytes):
    raw = _invoke(cursor, request_bytes)
    return _parse_response(cursor, raw), raw


def _expect(response, disposition: str, *, global_seq=None, entry_id=None, reason=None) -> None:
    check(response["disposition"] == disposition, f"expected {disposition}, got {response['disposition']}: {response}")
    check(response["global_seq"] == global_seq, f"expected global_seq {global_seq}, got {response['global_seq']}")
    check(response["entry_id"] == entry_id, f"expected entry_id {entry_id}, got {response['entry_id']}")
    check(response["reason"] == reason, f"expected reason {reason}, got {response['reason']}")


def _allocator(cursor) -> int:
    cursor.execute("SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true")
    return int(cursor.fetchone()[0])


def _state_counts(cursor, run_id) -> tuple[int, int, int, int]:
    cursor.execute("SELECT count(*) FROM v29_cordis.events")
    events = int(cursor.fetchone()[0])
    cursor.execute("SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s", (str(run_id),))
    entries = int(cursor.fetchone()[0])
    cursor.execute("SELECT count(*) FROM v29_cordis.run_stream_producers WHERE run_id=%s", (str(run_id),))
    producers = int(cursor.fetchone()[0])
    return _allocator(cursor), events, entries, producers


def _producer_row(cursor, run_id, stream_id: str, producer_id: str):
    cursor.execute(
        """
        SELECT identity_kind, identity_id, next_seq, last_payload_digest
        FROM v29_cordis.run_stream_producers
        WHERE run_id=%s AND stream_id=%s AND producer_id=%s
        """,
        (str(run_id), stream_id, producer_id),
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
        VALUES (%s, %s, 'stream-append-test', '1', '{}'::jsonb, %s, '{}'::jsonb, %s, %s, 'wasm_component', 'installed')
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
    ended = status in TERMINAL_STATUSES
    if ended:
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
        VALUES (%s, 'stream-append-test', %s, 1, false)
        """,
        (str(run_id), str(uuid.uuid4())),
    )


def _new_open_run(cursor, fixture) -> uuid.UUID:
    run_id = _create_run(cursor, fixture, status="running")
    _insert_state(cursor, run_id)
    return run_id


def _seal_run(cursor, run_id) -> int:
    cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(run_id),))
    marker = cursor.fetchone()[0]
    check(isinstance(marker, int) and marker > 0, f"seal_run_stream returned {marker!r}")
    return marker


def _new_sealed_run(cursor, fixture) -> tuple[uuid.UUID, int]:
    run_id = _create_run(cursor, fixture, status="terminal_success")
    _insert_state(cursor, run_id)
    marker = _seal_run(cursor, run_id)
    return run_id, marker


def _assert_refused(connection, cursor, request_value, reason: str, label: str) -> None:
    before = _state_counts(cursor, uuid.uuid4())
    response, _raw = _call(cursor, request_value)
    _expect(response, "refused", reason=reason)
    after = _state_counts(cursor, uuid.uuid4())
    check(after == before, f"{label}: refused request changed state {before} -> {after}")
    connection.commit()


def check_static() -> None:
    registry = migrations._load_step_registry(profile="g8s")
    step = registry.steps[17]
    manifest = migrations._load_stream_guarded_manifest()
    functions = {entry["name"]: entry for entry in manifest["functions"]}
    check("v29_cordis.run_stream_append" in functions, "manifest declares run_stream_append")
    append_entry = functions["v29_cordis.run_stream_append"]
    check(append_entry["signature"] == "run_stream_append(bytea)", "append signature")
    check(append_entry["create"] == "create", "append create form")
    check(append_entry["returns"] == "bytea", "append return type")
    check(append_entry["language"] == "plpgsql", "append language")
    check(append_entry["volatility"] == "volatile", "append volatility")
    check(append_entry["security_definer"] is True, "append is SECURITY DEFINER")
    check(append_entry["search_path"] == "pg_catalog,v29_cordis,pg_temp", "append search_path")
    acl = {entry["name"]: entry for entry in manifest["acl"]}
    check(acl["v29_cordis.run_stream_append"]["revoke_public"] is True, "append revokes PUBLIC")
    check(acl["v29_cordis.run_stream_append"]["execute_grantees"] == [], "append has no EXECUTE grantees")
    check(manifest["step_sha256"] == migrations.G8S_STREAM_GUARDED_STEP_SHA256, "manifest digest pin")
    check(manifest["step_bytes"] == len(step.buffer.encode("utf-8")), "manifest byte count")
    migrations._validate_stream_guarded_step(step)
    check(True, "real step 17 passes the stream guard")
    check(step.buffer.count("pg_advisory") == 1, "step has exactly one advisory token")
    append_start = step.buffer.index("CREATE FUNCTION v29_cordis.run_stream_append")
    append_buffer = step.buffer[append_start:]
    check(
        append_buffer.count("pg_advisory_xact_lock(24,1)") == 1,
        "append has exactly one fixed advisory lock",
    )
    advisory_position = append_buffer.index("pg_advisory_xact_lock(24,1)")
    lock_positions = [
        position
        for position in (
            append_buffer.find("FOR UPDATE"),
            append_buffer.find("FOR NO KEY UPDATE"),
            append_buffer.find("FOR SHARE"),
            append_buffer.find("FOR KEY SHARE"),
            append_buffer.find("UPDATE v29_cordis."),
        )
        if position != -1
    ]
    check(
        bool(lock_positions) and advisory_position < min(lock_positions),
        "append advisory precedes every row lock",
    )
    check("CREATE TRIGGER" not in step.buffer.upper(), "step 17 attaches no terminal trigger")


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g8s")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-stream-append") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(migrations.G8S_REQUIRED_VERSIONS), f"fresh applied {applied}")
            check(migrations._apply_registered_steps(connection, registry) == [], "replay applied nothing")
            migrations._assert_g5_executor_extension_loaded(connection)
            migrations._assert_stream_contract_loaded(connection)
            connection.commit()
            with connection.cursor() as cursor:
                fixture = _create_fixture(cursor)
            connection.commit()
            _check_validation(connection, fixture)
            _check_first_append(connection, fixture)
            _check_sequential(connection, fixture)
            _check_replay(connection, fixture)
            _check_conflict(connection, fixture)
            _check_gap(connection, fixture)
            _check_sealed(connection, fixture)
            _check_generic_producer(connection, fixture)
            _check_multi_producer(connection, fixture)
            _check_atomic_rollback(connection, fixture)
        finally:
            connection.close()
        _check_concurrency(cluster, fixture)
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "stream append scratch cleanup proof")


def _check_validation(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        allocator_before = _allocator(cursor)
        cursor.execute("SELECT count(*) FROM v29_cordis.events")
        events_before = int(cursor.fetchone()[0])
        attempt_id = uuid.uuid4()
        stream_id = f"control:{run_id}"
        producer_id = f"harness:{attempt_id}"
        valid = _request(
            run_id,
            stream_id=stream_id,
            producer_id=producer_id,
            producer_seq=1,
            kind="harness.prepared",
            digest="a" * 64,
        )
        _assert_refused(connection, cursor, None, "invalid_request", "null request")
        _assert_refused(connection, cursor, b"", "invalid_request", "empty request")
        _assert_refused(
            connection,
            cursor,
            json.dumps(valid, sort_keys=True).encode("utf-8"),
            "invalid_request",
            "non-canonical request",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "extra": 1}),
            "invalid_request",
            "extra request key",
        )
        missing = dict(valid)
        missing.pop("byte_length")
        _assert_refused(connection, cursor, _canonical(missing), "invalid_request", "missing request key")
        _assert_refused(connection, cursor, _canonical({**valid, "v": 2}), "invalid_request", "wrong request version")
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "run_id": "not-a-uuid"}),
            "invalid_request",
            "invalid run UUID",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "payload_digest": "A" * 64}),
            "invalid_request",
            "uppercase digest",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "payload_digest": "a" * 63}),
            "invalid_request",
            "short digest",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "byte_length": -1}),
            "invalid_request",
            "negative byte length",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "byte_length": "0"}),
            "invalid_request",
            "string byte length",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "producer_seq": 0}),
            "invalid_request",
            "zero producer seq",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "producer_seq": "1"}),
            "invalid_request",
            "string producer seq",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "payload_ref": ""}),
            "invalid_request",
            "empty payload ref",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "payload_ref": 7}),
            "invalid_request",
            "non-string payload ref",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "stream_id": "   "}),
            "invalid_request",
            "whitespace stream id",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "producer_id": "   "}),
            "invalid_request",
            "whitespace producer id",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "payload_ref": "   "}),
            "invalid_request",
            "whitespace payload ref",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "kind": "harness.not_registered"}),
            "unknown_kind",
            "unknown kind",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "producer_id": "harness:not-a-uuid"}),
            "invalid_producer_identity",
            "invalid harness producer UUID",
        )
        _assert_refused(
            connection,
            cursor,
            _canonical({**valid, "stream_id": f"model:{run_id}:step-1"}),
            "invalid_stream_identity",
            "harness producer outside control stream",
        )
        unknown_run = uuid.uuid4()
        _assert_refused(
            connection,
            cursor,
            _canonical(
                _request(
                    unknown_run,
                    stream_id=f"control:{unknown_run}",
                    producer_id=f"harness:{uuid.uuid4()}",
                    producer_seq=1,
                    kind="harness.prepared",
                    digest="a" * 64,
                )
            ),
            "run_not_found",
            "unknown run",
        )
        stateless_run = _create_run(cursor, fixture, status="running")
        connection.commit()
        _assert_refused(
            connection,
            cursor,
            _canonical(
                _request(
                    stateless_run,
                    stream_id=f"control:{stateless_run}",
                    producer_id=f"harness:{uuid.uuid4()}",
                    producer_seq=1,
                    kind="harness.prepared",
                    digest="a" * 64,
                )
            ),
            "stream_state_missing",
            "run without stream state",
        )
        # A disabled registry kind is not publishable even though it exists.
        cursor.execute(
            "UPDATE v29_cordis.run_stream_event_kinds SET enabled=false WHERE kind='harness.teardown'"
        )
        response, _raw = _call(
            cursor,
            _canonical({**valid, "kind": "harness.teardown"}),
        )
        _expect(response, "refused", reason="unknown_kind")
        cursor.execute(
            "UPDATE v29_cordis.run_stream_event_kinds SET enabled=true WHERE kind='harness.teardown'"
        )
        connection.commit()
        check(_allocator(cursor) == allocator_before, "validation left the allocator unchanged")
        cursor.execute("SELECT count(*) FROM v29_cordis.events")
        check(int(cursor.fetchone()[0]) == events_before, "validation wrote no event")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s",
            (str(run_id),),
        )
        check(cursor.fetchone()[0] == 0, "validation wrote no entry")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.run_stream_producers WHERE run_id=%s",
            (str(run_id),),
        )
        check(cursor.fetchone()[0] == 0, "validation wrote no producer")
        connection.commit()
    finally:
        cursor.close()


def _check_first_append(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{run_id}"
        digest = "a" * 64
        request_object = _request(
            run_id,
            stream_id=stream_id,
            producer_id=producer_id,
            producer_seq=1,
            kind="harness.prepared",
            digest=digest,
            payload_ref=None,
            byte_length=0,
        )
        request = _canonical(request_object)
        cursor.execute(
            "SELECT convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')",
            (json.dumps(request_object),),
        )
        check(_raw_bytes(cursor.fetchone()[0]) == request, "test canonical helper matches SQL canonical_json")
        before = _state_counts(cursor, run_id)
        before_allocator = _allocator(cursor)
        response, _raw = _call(cursor, request)
        check(response["disposition"] == "committed", f"first append disposition {response}")
        check(response["global_seq"] == before_allocator, "first append global_seq is the allocator value")
        check(response["reason"] is None, "committed reason is null")
        check(isinstance(response["entry_id"], str), "committed entry_id is present")
        after = _state_counts(cursor, run_id)
        check(after[0] == before_allocator + 1, "allocator advanced exactly once")
        check(after[1] == before[1] + 1, "first append wrote exactly one event")
        check(after[2] == before[2] + 1, "first append wrote exactly one entry")
        check(after[3] == before[3] + 1, "first append created exactly one producer")
        cursor.execute(
            """
            SELECT event_id, global_seq, effect_id, entity_type, entity_id, entity_seq,
                   event_kind, payload, payload_digest
            FROM v29_cordis.events WHERE global_seq=%s
            """,
            (response["global_seq"],),
        )
        event = cursor.fetchone()
        check(event is not None, "first append event exists")
        event_id, global_seq, effect_id, entity_type, entity_id, entity_seq, event_kind, payload, payload_digest = event
        check(str(event_id) == response["entry_id"], "entry_id is the authoritative event id")
        check(global_seq == response["global_seq"], "event global_seq matches response")
        check(effect_id is None, "seam event has no effect binding")
        check(entity_type == "harness_attempt", f"harness event entity_type {entity_type}")
        check(str(entity_id) == str(attempt_id), "harness event entity_id is the attempt UUID")
        check(entity_seq == 1, f"first harness event entity_seq {entity_seq}")
        check(event_kind == "harness.prepared", f"event kind {event_kind}")
        check(payload == request_object, "event payload is the canonical append descriptor")
        cursor.execute(
            "SELECT encode(sha256(convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')),'hex')",
            (json.dumps(payload),),
        )
        check(cursor.fetchone()[0] == payload_digest, "event payload digest is canonical")
        cursor.execute(
            """
            SELECT global_seq, run_id, stream_id, producer_id, producer_seq, kind,
                   payload_ref, payload_digest, byte_length, retention_class
            FROM v29_cordis.run_stream_entries
            WHERE run_id=%s AND stream_id=%s AND producer_id=%s AND producer_seq=1
            """,
            (str(run_id), stream_id, producer_id),
        )
        entry = cursor.fetchone()
        check(entry is not None, "first append entry exists")
        check(entry[0] == response["global_seq"], "entry global_seq matches response")
        check(str(entry[1]) == str(run_id), "entry run_id")
        check(entry[2] == stream_id, "entry stream_id")
        check(entry[3] == producer_id, "entry producer_id")
        check(entry[4] == 1, "entry producer_seq")
        check(entry[5] == "harness.prepared", "entry kind")
        check(entry[6] is None, "entry payload_ref null")
        check(entry[7] == digest, "entry payload_digest")
        check(entry[8] == 0, "entry byte_length")
        check(entry[9] == "R1 authority", f"entry retention_class {entry[9]}")
        producer = _producer_row(cursor, run_id, stream_id, producer_id)
        check(producer == ("harness_attempt", str(attempt_id), 2, digest), f"producer row {producer}")
        cursor.execute(
            """
            SELECT count(*) FROM v29_cordis.run_stream_entries e
            JOIN v29_cordis.events ev ON ev.global_seq=e.global_seq
            WHERE e.global_seq=%s
            """,
            (response["global_seq"],),
        )
        check(cursor.fetchone()[0] == 1, "entry joins its authoritative event on global_seq")
        cursor.execute("SELECT v29_cordis.run_stream_is_sealed(%s)", (str(run_id),))
        check(cursor.fetchone()[0] is False, "open stream is not sealed")
        connection.commit()
    finally:
        cursor.close()


def _check_sequential(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{run_id}"
        sequence = [
            ("harness.prepared", "a" * 64, None, 0),
            ("harness.dispatched", "b" * 64, "cas:stream-2", 41),
            ("harness.settled", "c" * 64, "cas:stream-3", 7),
        ]
        start = _allocator(cursor)
        responses = []
        for index, (kind, digest, payload_ref, byte_length) in enumerate(sequence, start=1):
            response, _raw = _call(
                cursor,
                _canonical(
                    _request(
                        run_id,
                        stream_id=stream_id,
                        producer_id=producer_id,
                        producer_seq=index,
                        kind=kind,
                        digest=digest,
                        payload_ref=payload_ref,
                        byte_length=byte_length,
                    )
                ),
            )
            check(response["disposition"] == "committed", f"sequential append {index} committed")
            check(response["global_seq"] == start + index - 1, f"sequential global_seq {index}")
            responses.append(response)
            connection.commit()
        check(responses[0]["global_seq"] < responses[1]["global_seq"] < responses[2]["global_seq"], "global_seq strictly increases")
        check(_allocator(cursor) == start + 3, "allocator advanced once per committed append")
        cursor.execute(
            """
            SELECT producer_seq, kind, payload_ref, payload_digest, byte_length
            FROM v29_cordis.run_stream_entries
            WHERE run_id=%s AND producer_id=%s ORDER BY producer_seq
            """,
            (str(run_id), producer_id),
        )
        rows = cursor.fetchall()
        check(len(rows) == 3, f"sequential entries count {len(rows)}")
        check([row[0] for row in rows] == [1, 2, 3], "sequential producer_seq 1..3")
        check([row[1] for row in rows] == [item[0] for item in sequence], "sequential kinds")
        check([row[2] for row in rows] == [item[2] for item in sequence], "sequential payload_ref values")
        check([row[3] for row in rows] == [item[1] for item in sequence], "sequential payload_digest values")
        check([row[4] for row in rows] == [item[3] for item in sequence], "sequential byte_length values")
        cursor.execute(
            """
            SELECT entity_seq, event_kind, event_id FROM v29_cordis.events
            WHERE entity_type='harness_attempt' AND entity_id=%s ORDER BY entity_seq
            """,
            (str(attempt_id),),
        )
        events = cursor.fetchall()
        check(len(events) == 3, f"sequential harness events {len(events)}")
        check([row[0] for row in events] == [1, 2, 3], "harness entity_seq 1..3")
        check([row[1] for row in events] == [item[0] for item in sequence], "harness event kinds")
        check([str(row[2]) for row in events] == [item["entry_id"] for item in responses], "entry_id matches each event")
        check(_producer_row(cursor, run_id, stream_id, producer_id) == ("harness_attempt", str(attempt_id), 4, "c" * 64), "producer watermark after sequence")
        connection.commit()
    finally:
        cursor.close()


def _check_replay(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{run_id}"
        request_object = _request(
            run_id,
            stream_id=stream_id,
            producer_id=producer_id,
            producer_seq=1,
            kind="harness.prepared",
            digest="d" * 64,
            payload_ref="cas:replay",
            byte_length=12,
        )
        request = _canonical(request_object)
        first, _raw = _call(cursor, request)
        check(first["disposition"] == "committed", "replay setup committed")
        connection.commit()
        before = _state_counts(cursor, run_id)
        before_producer = _producer_row(cursor, run_id, stream_id, producer_id)
        replay, _raw = _call(cursor, request)
        _expect(replay, "replay", global_seq=first["global_seq"], entry_id=first["entry_id"], reason=None)
        after = _state_counts(cursor, run_id)
        check(after == before, f"replay changed state {before} -> {after}")
        check(_producer_row(cursor, run_id, stream_id, producer_id) == before_producer, "replay did not advance producer")
        # A replay still returns the original fact after the producer has moved on.
        second, _raw = _call(
            cursor,
            _canonical({**request_object, "producer_seq": 2, "payload_digest": "e" * 64, "kind": "harness.dispatched"}),
        )
        check(second["disposition"] == "committed", "second append committed")
        connection.commit()
        before_replay = _state_counts(cursor, run_id)
        replay_first, _raw = _call(cursor, request)
        _expect(replay_first, "replay", global_seq=first["global_seq"], entry_id=first["entry_id"], reason=None)
        check(_state_counts(cursor, run_id) == before_replay, "older replay changed no state")
        connection.commit()
    finally:
        cursor.close()


def _check_conflict(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{run_id}"
        base = _request(
            run_id,
            stream_id=stream_id,
            producer_id=producer_id,
            producer_seq=1,
            kind="harness.prepared",
            digest="f" * 64,
        )
        first, _raw = _call(cursor, _canonical(base))
        check(first["disposition"] == "committed", "conflict setup committed")
        connection.commit()
        before = _state_counts(cursor, run_id)
        before_producer = _producer_row(cursor, run_id, stream_id, producer_id)
        conflict, _raw = _call(cursor, _canonical({**base, "payload_digest": "0" * 64}))
        _expect(conflict, "conflict", reason="producer_payload_conflict")
        check(_state_counts(cursor, run_id) == before, "digest conflict wrote nothing")
        check(_producer_row(cursor, run_id, stream_id, producer_id) == before_producer, "digest conflict did not move producer")
        # A producer watermark may be ahead without a matching entry (for example
        # after an independently verified audit gap); a lower seq is a conflict.
        watermark_run = _new_open_run(cursor, fixture)
        connection.commit()
        watermark_attempt = uuid.uuid4()
        watermark_producer = f"harness:{watermark_attempt}"
        watermark_stream = f"control:{watermark_run}"
        cursor.execute(
            """
            INSERT INTO v29_cordis.run_stream_producers
              (run_id, stream_id, producer_id, identity_kind, identity_id, next_seq, last_payload_digest)
            VALUES (%s, %s, %s, 'harness_attempt', %s, 5, NULL)
            """,
            (str(watermark_run), watermark_stream, watermark_producer, str(watermark_attempt)),
        )
        connection.commit()
        watermark_before = _state_counts(cursor, watermark_run)
        regression, _raw = _call(
            cursor,
            _canonical(
                _request(
                    watermark_run,
                    stream_id=watermark_stream,
                    producer_id=watermark_producer,
                    producer_seq=3,
                    kind="harness.prepared",
                    digest="1" * 64,
                )
            ),
        )
        _expect(regression, "conflict", reason="producer_sequence_conflict")
        check(_state_counts(cursor, watermark_run) == watermark_before, "seq regression wrote nothing")
        # An existing producer row with a different frozen identity is a conflict.
        identity_run = _new_open_run(cursor, fixture)
        connection.commit()
        identity_attempt = uuid.uuid4()
        identity_producer = f"harness:{identity_attempt}"
        identity_stream = f"control:{identity_run}"
        cursor.execute(
            """
            INSERT INTO v29_cordis.run_stream_producers
              (run_id, stream_id, producer_id, identity_kind, identity_id, next_seq, last_payload_digest)
            VALUES (%s, %s, %s, 'harness_attempt', %s, 1, NULL)
            """,
            (str(identity_run), identity_stream, identity_producer, str(uuid.uuid4())),
        )
        connection.commit()
        identity_before = _state_counts(cursor, identity_run)
        identity_conflict, _raw = _call(
            cursor,
            _canonical(
                _request(
                    identity_run,
                    stream_id=identity_stream,
                    producer_id=identity_producer,
                    producer_seq=1,
                    kind="harness.prepared",
                    digest="2" * 64,
                )
            ),
        )
        _expect(identity_conflict, "conflict", reason="producer_identity_conflict")
        check(_state_counts(cursor, identity_run) == identity_before, "identity conflict wrote nothing")
        connection.commit()
    finally:
        cursor.close()


def _check_gap(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{run_id}"
        base = _request(
            run_id,
            stream_id=stream_id,
            producer_id=producer_id,
            producer_seq=2,
            kind="harness.prepared",
            digest="3" * 64,
        )
        before = _state_counts(cursor, run_id)
        gap, _raw = _call(cursor, _canonical(base))
        _expect(gap, "gap", reason="sequence_gap")
        check(_state_counts(cursor, run_id) == before, "first-seq gap wrote nothing")
        check(_producer_row(cursor, run_id, stream_id, producer_id) is None, "gap created no producer row")
        first, _raw = _call(cursor, _canonical({**base, "producer_seq": 1}))
        check(first["disposition"] == "committed", "gap filler seq 1 committed")
        connection.commit()
        before = _state_counts(cursor, run_id)
        gap_two, _raw = _call(cursor, _canonical({**base, "producer_seq": 3, "payload_digest": "4" * 64}))
        _expect(gap_two, "gap", reason="sequence_gap")
        check(_state_counts(cursor, run_id) == before, "second-seq gap wrote nothing")
        second, _raw = _call(cursor, _canonical({**base, "producer_seq": 2, "payload_digest": "5" * 64}))
        check(second["disposition"] == "committed", "gap filler seq 2 committed")
        check(second["global_seq"] == first["global_seq"] + 1, "gap filler uses the next allocator value")
        connection.commit()
        # Non-writes never consume allocator values.
        check(_allocator(cursor) == second["global_seq"] + 1, "allocator did not advance for gaps")
        connection.commit()
    finally:
        cursor.close()


def _check_sealed(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        sealed_run, marker = _new_sealed_run(cursor, fixture)
        connection.commit()
        before = _state_counts(cursor, sealed_run)
        sealed_response, _raw = _call(
            cursor,
            _canonical(
                _request(
                    sealed_run,
                    stream_id=f"control:{sealed_run}",
                    producer_id=f"harness:{uuid.uuid4()}",
                    producer_seq=1,
                    kind="harness.prepared",
                    digest="6" * 64,
                )
            ),
        )
        _expect(sealed_response, "sealed", reason="stream_sealed")
        check(_state_counts(cursor, sealed_run) == before, "sealed append wrote nothing")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s",
            (str(sealed_run),),
        )
        check(cursor.fetchone()[0] == 0, "sealed run has no stream entry")
        cursor.execute(
            "SELECT closed, terminal_global_seq FROM v29_cordis.run_stream_state WHERE run_id=%s",
            (str(sealed_run),),
        )
        check(cursor.fetchone() == (True, marker), "sealed state keeps its marker watermark")
        connection.commit()

        # Exact replay is a read of the old fact even after the terminal seal.
        replay_run = _new_open_run(cursor, fixture)
        connection.commit()
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{replay_run}"
        request = _canonical(
            _request(
                replay_run,
                stream_id=stream_id,
                producer_id=producer_id,
                producer_seq=1,
                kind="harness.prepared",
                digest="7" * 64,
            )
        )
        first, _raw = _call(cursor, request)
        check(first["disposition"] == "committed", "pre-seal append committed")
        connection.commit()
        cursor.execute(
            "UPDATE v29_cordis.runs SET status='terminal_success', ended_at=clock_timestamp() WHERE run_id=%s",
            (str(replay_run),),
        )
        connection.commit()
        marker_two = _seal_run(cursor, replay_run)
        connection.commit()
        check(marker_two > first["global_seq"], "seal marker follows the pre-seal entry")
        before_replay = _state_counts(cursor, replay_run)
        replay, _raw = _call(cursor, request)
        _expect(replay, "replay", global_seq=first["global_seq"], entry_id=first["entry_id"], reason=None)
        check(_state_counts(cursor, replay_run) == before_replay, "post-seal replay wrote nothing")
        next_response, _raw = _call(
            cursor,
            _canonical(
                _request(
                    replay_run,
                    stream_id=stream_id,
                    producer_id=producer_id,
                    producer_seq=2,
                    kind="harness.dispatched",
                    digest="8" * 64,
                )
            ),
        )
        _expect(next_response, "sealed", reason="stream_sealed")
        check(_state_counts(cursor, replay_run) == before_replay, "post-seal new append wrote nothing")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.events WHERE entity_type='run' AND entity_id=%s AND event_kind='run_stream_closed'",
            (str(replay_run),),
        )
        check(cursor.fetchone()[0] == 1, "seal wrote exactly one marker event")
        connection.commit()
    finally:
        cursor.close()


def _check_generic_producer(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        producer_id = "runtime-incarnation-test"
        stream_id = f"control:{run_id}"
        request = _canonical(
            _request(
                run_id,
                stream_id=stream_id,
                producer_id=producer_id,
                producer_seq=1,
                kind="harness.prepared",
                digest="9" * 64,
            )
        )
        response, _raw = _call(cursor, request)
        check(response["disposition"] == "committed", "generic producer append committed")
        producer = _producer_row(cursor, run_id, stream_id, producer_id)
        check(producer == ("producer", producer_id, 2, "9" * 64), f"generic producer row {producer}")
        cursor.execute(
            """
            SELECT entity_type, entity_id, entity_seq, event_kind
            FROM v29_cordis.events WHERE global_seq=%s
            """,
            (response["global_seq"],),
        )
        event = cursor.fetchone()
        check(event[0] == "run", f"generic event entity_type {event[0]}")
        check(str(event[1]) == str(run_id), "generic event entity_id is the run")
        check(event[2] == 1, f"generic event entity_seq {event[2]}")
        check(event[3] == "harness.prepared", f"generic event kind {event[3]}")
        connection.commit()
    finally:
        cursor.close()


def _check_multi_producer(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        connection.commit()
        stream_id = f"control:{run_id}"
        attempts = [uuid.uuid4(), uuid.uuid4()]
        start = _allocator(cursor)
        responses = []
        for attempt in attempts:
            response, _raw = _call(
                cursor,
                _canonical(
                    _request(
                        run_id,
                        stream_id=stream_id,
                        producer_id=f"harness:{attempt}",
                        producer_seq=1,
                        kind="harness.prepared",
                        digest="a" * 64,
                    )
                ),
            )
            check(response["disposition"] == "committed", "multi-producer first append committed")
            responses.append(response)
            connection.commit()
        check([item["global_seq"] for item in responses] == [start, start + 1], "multi-producer allocator order")
        for attempt in attempts:
            producer = _producer_row(cursor, run_id, stream_id, f"harness:{attempt}")
            check(producer == ("harness_attempt", str(attempt), 2, "a" * 64), f"multi-producer watermark {producer}")
        for attempt in attempts:
            response, _raw = _call(
                cursor,
                _canonical(
                    _request(
                        run_id,
                        stream_id=stream_id,
                        producer_id=f"harness:{attempt}",
                        producer_seq=2,
                        kind="harness.dispatched",
                        digest="b" * 64,
                    )
                ),
            )
            check(response["disposition"] == "committed", "multi-producer second append committed")
            connection.commit()
        check(_allocator(cursor) == start + 4, "multi-producer allocator advanced four times")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s",
            (str(run_id),),
        )
        check(cursor.fetchone()[0] == 4, "multi-producer wrote four entries")
        connection.commit()
    finally:
        cursor.close()


def _check_atomic_rollback(connection, fixture) -> None:
    cursor = connection.cursor()
    try:
        run_id = _new_open_run(cursor, fixture)
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{run_id}"
        request = _canonical(
            _request(
                run_id,
                stream_id=stream_id,
                producer_id=producer_id,
                producer_seq=1,
                kind="harness.prepared",
                digest="b" * 64,
            )
        )
        cursor.execute("DROP TRIGGER IF EXISTS stream_append_test_fail ON v29_cordis.run_stream_entries")
        cursor.execute(
            """
            CREATE OR REPLACE FUNCTION public.stream_append_test_fail()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              RAISE EXCEPTION 'forced stream entry failure';
            END $$;
            """
        )
        cursor.execute(
            """
            CREATE TRIGGER stream_append_test_fail
            BEFORE INSERT ON v29_cordis.run_stream_entries
            FOR EACH ROW EXECUTE FUNCTION public.stream_append_test_fail()
            """
        )
        connection.commit()
        before = _state_counts(cursor, run_id)
        failed = False
        try:
            _invoke(cursor, request)
        except migrations.psycopg2.Error as exc:
            failed = True
            check("forced stream entry failure" in str(exc), f"forced failure text: {exc}")
        connection.rollback()
        check(failed, "forced entry failure was raised")
        after = _state_counts(cursor, run_id)
        check(after == before, f"failed append left state behind {before} -> {after}")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
            (str(attempt_id),),
        )
        check(cursor.fetchone()[0] == 0, "failed append wrote no harness event")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s",
            (str(run_id),),
        )
        check(cursor.fetchone()[0] == 0, "failed append wrote no entry")
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.run_stream_producers WHERE run_id=%s",
            (str(run_id),),
        )
        check(cursor.fetchone()[0] == 0, "failed append wrote no producer")
        connection.commit()
        cursor.execute("DROP TRIGGER stream_append_test_fail ON v29_cordis.run_stream_entries")
        cursor.execute("DROP FUNCTION public.stream_append_test_fail()")
        connection.commit()
        response, _raw = _call(cursor, request)
        check(response["disposition"] == "committed", "append succeeds after the forced failure is removed")
        check(response["global_seq"] == before[0], "failed append consumed no allocator value")
        check(_allocator(cursor) == before[0] + 1, "successful retry advanced the allocator once")
        connection.commit()
    finally:
        try:
            connection.rollback()
            cursor.execute("DROP TRIGGER IF EXISTS stream_append_test_fail ON v29_cordis.run_stream_entries")
            cursor.execute("DROP FUNCTION IF EXISTS public.stream_append_test_fail()")
            connection.commit()
        finally:
            cursor.close()


def _concurrent_pair(cluster, request_a: bytes, request_b: bytes):
    conn_a = cluster.connect()
    conn_b = cluster.connect()
    result: dict[str, object] = {}
    errors: list[BaseException] = []
    started = threading.Event()

    def worker() -> None:
        try:
            started.set()
            with conn_b.cursor() as cursor:
                raw = _invoke(cursor, request_b)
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
            raw_a = _invoke(cursor, request_a)
        thread = threading.Thread(target=worker)
        thread.start()
        check(started.wait(timeout=5), "concurrent append worker started")
        time.sleep(0.25)
        conn_a.commit()
        thread.join(timeout=20)
        check(not thread.is_alive(), "concurrent append worker finished")
        check(not errors, f"concurrent append worker error: {errors}")
        with conn_a.cursor() as cursor:
            response_a = _parse_response(cursor, raw_a)
            response_b = _parse_response(cursor, result["b_raw"])
        return response_a, response_b
    finally:
        conn_a.close()
        conn_b.close()


def _check_concurrency(cluster, fixture) -> None:
    for label, digest_b, expected_b, reason_b in (
        ("same-digest", "a" * 64, "replay", None),
        ("different-digest", "b" * 64, "conflict", "producer_payload_conflict"),
    ):
        setup = cluster.connect()
        try:
            with setup.cursor() as cursor:
                run_id = _new_open_run(cursor, fixture)
                start = _allocator(cursor)
            setup.commit()
        finally:
            setup.close()
        attempt_id = uuid.uuid4()
        producer_id = f"harness:{attempt_id}"
        stream_id = f"control:{run_id}"
        request_a = _canonical(
            _request(
                run_id,
                stream_id=stream_id,
                producer_id=producer_id,
                producer_seq=1,
                kind="harness.prepared",
                digest="a" * 64,
            )
        )
        request_b = _canonical(
            _request(
                run_id,
                stream_id=stream_id,
                producer_id=producer_id,
                producer_seq=1,
                kind="harness.prepared",
                digest=digest_b,
            )
        )
        response_a, response_b = _concurrent_pair(cluster, request_a, request_b)
        check(response_a["disposition"] == "committed", f"{label}: first connection committed")
        check(response_b["disposition"] == expected_b, f"{label}: second connection got {response_b['disposition']}")
        if expected_b == "replay":
            _expect(
                response_b,
                "replay",
                global_seq=response_a["global_seq"],
                entry_id=response_a["entry_id"],
                reason=None,
            )
        else:
            _expect(response_b, "conflict", reason=reason_b)
        verify = cluster.connect()
        try:
            with verify.cursor() as cursor:
                check(_allocator(cursor) == start + 1, f"{label}: allocator advanced exactly once")
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s",
                    (str(run_id),),
                )
                check(cursor.fetchone()[0] == 1, f"{label}: exactly one entry")
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
                    (str(attempt_id),),
                )
                check(cursor.fetchone()[0] == 1, f"{label}: exactly one event")
                producer = _producer_row(cursor, run_id, stream_id, producer_id)
                check(producer == ("harness_attempt", str(attempt_id), 2, "a" * 64), f"{label}: producer watermark {producer}")
        finally:
            verify.close()


def main() -> int:
    check_static()
    check_live()
    print(f"[passed] v29 g8s stream append; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g8s stream append; cases={CASES}; error={exc}", file=sys.stderr)
        raise
