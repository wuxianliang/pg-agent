#!/usr/bin/env python3
"""V29 G8-S S2 gate: model-text append on a real session/run/claim identity.

This gate covers only the S1/S2 slice: migration step 29
(``v29_cordis.append_model_text(bytea)``) plus the Python caller and producer
helpers.  It does not claim the client read cursor (S3), subscription
backpressure (S4), terminal seal wiring (S5) or the R2 payload store/sink (S6).
The exact UTF-8 chunk bytes used here are held by the test itself: the writer
only ever sends a ``payload_ref {sha256, byte_length}``.

What is proven
--------------

* the real ``g8s-next`` chain (``g5h`` plus step 29) applies and replays, and
  the seven-kind registry / narrow ACL contract is present;
* a run is started through the real ``SessionAPI`` (no privileged fixture
  rewrites a session binding), its stream state is created through step 22's
  ``run_stream_ensure``, and the model effect is claimed through the real
  ``advance`` claim path so the append identity is a genuine
  (effect_id, attempt, fence, owner) claim;
* two chunks each commit in their own transaction, and each commit writes one
  effect-bound ``model_text_chunk/v1`` event, one stream entry and one R2
  reference with the same ``global_seq``; ``global_seq`` increases and the
  producer watermark advances by exactly one;
* the same immutable descriptor replays with zero new facts, a different
  digest/ref/length conflicts, a skipped index gaps, a wrong fence or owner
  conflicts, a re-claimed (retired) producer conflicts, and a sealed stream
  refuses a new chunk without advancing the producer;
* a rolled-back append leaves no event, entry or producer fact, and the next
  append still lands on the same index (A rollback never lets B skip ahead);
* loader/operator/readonly/PUBLIC cannot execute the writer, cannot execute the
  internal step-17 seam, and cannot write the events/entry/producer tables.

Exit 0 on success.  Run as ``uv run --frozen python v29/tests/test_stream_model_append.py``.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import cordis_b5_fixture as fx  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.cordis.stream_writer import (  # noqa: E402
    APPEND_MODEL_TEXT_SQL,
    ModelTextWriteError,
    ModelTextWriter,
)
from v29.runtime.session import SessionAPI, derive_session_id  # noqa: E402
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402

CASES = 0
TERMINAL_STATUSES = frozenset(
    {"terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked"}
)
EVENT_KIND = "model_text_chunk/v1"
# Short claim lease so a real reclaim (retired producer) is reachable without a
# long wait; the claim token itself, not the lease, is what append validates.
FIRST_CLAIM_LEASE_MS = 1200
PROFILE = "g8s-next"
EXPECTED_PROFILE = tuple(sorted(set(migrations.G5H_REQUIRED_VERSIONS) | {29, 30, 32, 33}))


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


# ---------------------------------------------------------------------------
# Canonical helpers
# ---------------------------------------------------------------------------


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _raw_bytes(value: Any) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    check(isinstance(value, bytes), f"bytea value is bytes, got {type(value)}")
    return value


def _expect_config_error(label: str, token: str, fn) -> None:
    try:
        fn()
    except migrations.MigrationConfigurationError as exc:
        check(token in str(exc), f"{label}: expected token {token!r}, got {exc}")
    else:
        raise AssertionError(label + " was not rejected")


# ---------------------------------------------------------------------------
# Static contract checks (no database)
# ---------------------------------------------------------------------------


def check_static() -> None:
    entry = migrations.MIGRATION_CATALOG[29]
    check(entry.step_name == "0029_cordis_model_text", "version 29 step name")
    check(entry.domain == "cordis", "version 29 domain is cordis")
    check(entry.depends_on == (7, 9, 17, 22), "version 29 depends on 7, 9, 17 and 22")
    check(entry.schema_filenames == ("schema_v11_model_text.sql",), "version 29 schema filename")
    check(entry.sparse is True, "version 29 is sparse")
    check(entry.deferred is False, "version 29 is executable")
    check(entry.g1_required is False, "version 29 is not a G1 requirement")
    check(max(migrations.MIGRATION_CATALOG) == 34, "catalog max is 34")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 35 is not registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    check(migrations.MIGRATION_CATALOG[6].deferred is True, "version 6 stays deferred")

    check(migrations.G8S_NEXT_REQUIRED_VERSIONS == EXPECTED_PROFILE, "g8s-next is g5h plus 29, 30, 32 and 33")
    check(
        migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS[PROFILE] == EXPECTED_PROFILE,
        "g8s-next required profile exact",
    )
    check(
        migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS[PROFILE] == frozenset(EXPECTED_PROFILE),
        "g8s-next allowed profile exact",
    )
    check(
        set(migrations.G8S_NEXT_REQUIRED_VERSIONS) - set(migrations.G5H_REQUIRED_VERSIONS) == {29, 30, 32, 33},
        "g8s-next differs from g5h by exactly versions 29, 30, 32 and 33",
    )
    # Historical profiles keep their exact sets and never gain 29 or 30.
    for name in ("g8s", "g5h", "g7", "g5", "g4r"):
        versions = migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS[name]
        check(29 not in versions and 30 not in versions, f"{name} does not gain version 29 or 30")
    check(migrations.G8S_REQUIRED_VERSIONS == tuple(sorted(set(migrations.G5_REQUIRED_VERSIONS) | {17})), "g8s set unchanged")
    check(
        migrations.G5H_REQUIRED_VERSIONS
        == tuple(sorted(set(migrations.G8S_REQUIRED_VERSIONS) | {18, 19, 20, 21, 22, 23, 24})),
        "g5h set unchanged",
    )
    check(migrations.G7_REQUIRED_VERSIONS == tuple(sorted(set(migrations.G5H_REQUIRED_VERSIONS) | {26, 27, 28})), "g7 set unchanged")

    from v29.cordis.migrations import MIGRATION_STEPS  # noqa: E402

    cordis = {step.version: step for step in MIGRATION_STEPS}
    check(29 in cordis, "cordis registrar declares version 29")
    check(cordis[29].step_name == "0029_cordis_model_text", "cordis registrar step name")
    check(cordis[29].schema_filename == "schema_v11_model_text.sql", "cordis registrar schema file")
    check(cordis[29].domain == "cordis", "cordis registrar domain")
    check(cordis[29].depends_on == (7, 9, 17, 22), "cordis registrar dependencies")

    registry = migrations._load_step_registry(profile=PROFILE)
    check(tuple(sorted(registry.steps)) == EXPECTED_PROFILE, "g8s-next loads exactly the g5h chain plus 29, 30, 32 and 33")
    check(registry.steps[29].name == "0029_cordis_model_text", "g8s-next loads step 29")
    check(registry.steps[29].digest == migrations.G8S_MODEL_TEXT_STEP_SHA256, "step 29 digest pin")
    migrations._validate_model_text_guarded_step(registry.steps[29])
    check(True, "real step 29 passes the model-text guard")
    migrations._check_profile_registration(PROFILE, set(EXPECTED_PROFILE))
    check(True, "g8s-next profile registration accepts the complete chain")
    for missing in (7, 9, 17, 22, 29, 30):
        _expect_config_error(
            f"g8s-next rejects a chain missing {missing}",
            str(missing),
            lambda missing=missing: migrations._check_profile_registration(
                PROFILE, set(EXPECTED_PROFILE) - {missing}
            ),
        )
    _expect_config_error(
        "g8s-next rejects the reserved-hole version 6",
        "reserved-hole",
        lambda: migrations._check_profile_registration(PROFILE, set(EXPECTED_PROFILE) | {6}),
    )

    step = registry.steps[29]
    sql = step.buffer
    check(sql.count("pg_advisory_xact_lock(24,1)") == 1, "step 29 takes exactly one fixed advisory lock")
    advisory_position = sql.index("pg_advisory_xact_lock(24,1)")
    lock_positions = [
        position
        for position in (
            sql.find("FOR UPDATE"),
            sql.find("FOR NO KEY UPDATE"),
            sql.find("FOR SHARE"),
            sql.find("FOR KEY SHARE"),
            sql.find("UPDATE v29_cordis."),
        )
        if position != -1
    ]
    check(bool(lock_positions) and advisory_position < min(lock_positions), "step 29 advisory precedes every row lock")
    check("CREATE TRIGGER" not in sql.upper(), "step 29 attaches no trigger")
    check("CREATE TABLE" not in sql, "step 29 creates no table")
    check("INSERT INTO v29_cordis.run_stream_state" not in sql, "step 29 is not a second state writer")
    check("run_stream_ensure" not in sql, "step 29 adds no second stream initializer")
    check("event_allocator" in sql, "step 29 uses the single global allocator")
    check("CREATE TABLE v29_cordis.event_allocator" not in sql, "step 29 adds no second allocator")
    check(sql.count("GRANT EXECUTE ON FUNCTION v29_cordis.append_model_text(bytea) TO v29_runtime") == 1, "writer grant")
    check("GRANT EXECUTE ON FUNCTION v29_cordis.run_stream_append(bytea)" not in sql, "bare step-17 append stays ungranted")
    check("INSERT INTO v29_cordis.run_stream_event_kinds" in sql, "step 29 registers its single stream kind")
    check("VALUES ('model_text_chunk/v1', 'v29-model-text-chunk-v1', 1, true)" in sql, "step 29 kind row")
    check("ADD COLUMN claim_attempt bigint" in sql and "ADD COLUMN claim_fence bigint" in sql, "producer claim columns")
    check("model_text_chunk_payload_valid" in sql, "step 29 installs the payload validator")
    check("LANGUAGE plpgsql VOLATILE SECURITY DEFINER" in sql, "writer is SECURITY DEFINER")
    check("SET search_path=pg_catalog,v29_cordis,pg_temp" in sql, "writer search_path is fixed")

    # Python caller is a thin canonical client, not a second writer.
    writer_source = (ROOT / "v29/cordis/stream_writer.py").read_text(encoding="utf-8")
    check(APPEND_MODEL_TEXT_SQL in writer_source, "writer calls only the narrow entrypoint")
    check("run_stream_append" not in writer_source, "writer never calls the bare step-17 append")
    check("INSERT INTO" not in writer_source.upper(), "writer performs no direct table write")
    check(writer_source.count("cursor.execute(APPEND_MODEL_TEXT_SQL") == 1, "writer has exactly one SQL execution site")
    check("while True" not in writer_source and "for attempt" not in writer_source, "writer has no retry loop")


def check_python_contract() -> None:
    effect_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    claim = wire.ClaimToken(attempt=1, fence=1, owner="g8s-model-worker")
    ref = wire.payload_ref_for_bytes(b"hello world")
    request = wire.build_request(run_id=run_id, effect_id=effect_id, claim=claim, delta_index=1, payload_ref=ref)
    canonical = wire.canonical_request_bytes(request)
    check(canonical == _canonical(request), "request bytes are canonical JSON")
    check(len(canonical) <= wire.MAX_REQUEST_BYTES, "request bytes within the wire bound")
    check(wire.canonical_request_bytes(canonical) == canonical, "canonical bytes round-trip")
    parsed = wire.validate_request(json.loads(canonical.decode("utf-8")))
    check(parsed["message_id"] == effect_id, "message_id is the derived effect identity")
    check(parsed["claim"] == {"attempt": 1, "fence": 1, "owner": "g8s-model-worker"}, "claim round-trips")

    identity = wire.derive_producer_identity(effect_id, claim)
    check(identity.stream_id == "model:" + effect_id, "stream id derives from the effect")
    check(identity.producer_id == f"model:{effect_id}:1:1", "producer id derives from attempt and fence")
    check(identity.identity_kind == "model_effect", "producer identity kind")
    check(identity.identity_id == effect_id, "producer identity id is the effect")
    check(identity.message_id == effect_id, "derived message identity is the effect")
    check(wire.derive_message_id(effect_id) == effect_id, "message id helper")
    check(wire.derive_stream_id(effect_id) == "model:" + effect_id, "stream id helper")
    check(wire.derive_producer_id(effect_id, claim) == f"model:{effect_id}:1:1", "producer id helper")

    # payload_ref validation: digest, length, bound, and no text smuggling.
    for bad in (
        {"sha256": "A" * 64, "byte_length": 4},
        {"sha256": "0" * 63, "byte_length": 4},
        {"sha256": "0" * 64, "byte_length": 0},
        {"sha256": "0" * 64, "byte_length": wire.MAX_CHUNK_BYTES + 1},
        {"sha256": "0" * 64, "byte_length": 4, "text": "leak"},
    ):
        try:
            wire.PayloadRef.from_mapping(bad)
        except wire.ModelTextRequestError:
            check(True, f"payload_ref {bad} rejected")
        else:
            raise AssertionError(f"payload_ref {bad} accepted")
    for bad_request in (
        {**request, "stream_id": "model:" + effect_id},
        {**request, "v": 2},
        {**request, "schema": "v29-append-model-text/v2"},
        {**request, "delta_index": 0},
        {**request, "claim": {"attempt": 0, "fence": 1, "owner": "x"}},
        {**request, "claim": {"attempt": 1, "fence": 1, "owner": "has space"}},
        {**request, "payload_ref": {"sha256": "0" * 64, "byte_length": 4, "text": "leak"}},
        {key: value for key, value in request.items() if key != "schema"},
    ):
        try:
            wire.canonical_request_bytes(bad_request)
        except wire.ModelTextContractError:
            check(True, "malformed request rejected locally")
        else:
            raise AssertionError(f"malformed request accepted: {bad_request}")
    for bad_bytes in (b'{"v":1}', b'{"v": 1}', b"[]"):
        try:
            wire.canonical_request_bytes(bad_bytes)
        except wire.ModelTextRequestError:
            check(True, f"non-canonical/incomplete request bytes rejected: {bad_bytes!r}")
        else:
            raise AssertionError(f"non-canonical request bytes accepted: {bad_bytes!r}")
    try:
        wire.build_request(
            run_id=run_id, effect_id=effect_id, claim=claim, delta_index=1,
            payload_ref=ref, message_id=str(uuid.uuid4()),
        )
    except wire.ModelTextRequestError:
        check(True, "caller-supplied foreign message_id rejected")
    else:
        raise AssertionError("foreign message_id accepted")

    # Closed response mapping.
    good = wire.parse_response(_canonical({
        "v": 1, "disposition": "committed", "event_id": str(uuid.uuid4()),
        "global_seq": 7, "delta_index": 1,
    }))
    check(good.committed and good.accepted and good.global_seq == 7, "committed response maps")
    replay = wire.parse_response(_canonical({
        "v": 1, "disposition": "replay", "event_id": str(uuid.uuid4()),
        "global_seq": 7, "delta_index": 1,
    }))
    check(replay.replay and replay.accepted and not replay.committed, "replay response maps")
    for bad_raw in (
        _canonical({"v": 1, "disposition": "committed", "event_id": None, "global_seq": None, "delta_index": None}),
        _canonical({"v": 1, "disposition": "conflict", "event_id": str(uuid.uuid4()), "global_seq": 1, "delta_index": 1}),
        _canonical({"v": 1, "disposition": "ok", "event_id": None, "global_seq": None, "delta_index": None}),
        _canonical({"v": 1, "disposition": "refused", "event_id": None, "global_seq": None, "delta_index": None, "reason": "x"}),
        b'{"disposition":"refused","delta_index":null,"event_id":null,"global_seq":null,"v":1}',
    ):
        try:
            wire.parse_response(bad_raw)
        except wire.ModelTextResponseError:
            check(True, "malformed response rejected")
        else:
            raise AssertionError(f"malformed response accepted: {bad_raw}")

    # Producer/ledger CAS window.
    model = producer_mod.ModelTextProducer(run_id=run_id, effect_id=effect_id, claim=claim)
    check(model.stream_id == identity.stream_id and model.producer_id == identity.producer_id, "producer helpers agree")
    ledger = producer_mod.DeltaIndexLedger()
    check(ledger.plan() == 1 and ledger.pending == 1, "first planned index is 1")
    try:
        ledger.plan(2)
    except producer_mod.ModelTextProducerError as exc:
        check(exc.reason == producer_mod.REASON_DELTA_CONFLICT, "pending index cannot be replaced")
    else:
        raise AssertionError("pending index replacement accepted")
    committed = wire.parse_response(_canonical({
        "v": 1, "disposition": "committed", "event_id": str(uuid.uuid4()),
        "global_seq": 11, "delta_index": 1,
    }))
    check(ledger.record(committed) == 1 and ledger.next_index == 2, "commit advances the window")
    try:
        ledger.plan(3)
    except producer_mod.ModelTextProducerError as exc:
        check(exc.reason == producer_mod.REASON_DELTA_GAP, "local gap refused")
    else:
        raise AssertionError("local gap accepted")
    try:
        ledger.plan(1)
    except producer_mod.ModelTextProducerError as exc:
        check(exc.reason == producer_mod.REASON_DELTA_DUPLICATE, "local duplicate refused")
    else:
        raise AssertionError("local duplicate accepted")
    check(ledger.plan(2) == 2, "next index is accepted")
    conflict = wire.parse_response(_canonical({
        "v": 1, "disposition": "conflict", "event_id": None, "global_seq": None, "delta_index": None,
    }))
    check(ledger.record(conflict) == 1 and ledger.next_index == 2, "conflict does not advance the window")
    model.require_current_claim(attempt=1, fence=1)
    check(True, "current claim accepted")
    try:
        model.require_current_claim(attempt=2, fence=2)
    except producer_mod.ModelTextProducerError as exc:
        check(exc.reason == producer_mod.REASON_RETIRED_PRODUCER, "retired producer refused locally")
    else:
        raise AssertionError("retired producer accepted locally")


# ---------------------------------------------------------------------------
# World fixture: real loaders, runtime login and a real SessionAPI start
# ---------------------------------------------------------------------------


class World:
    def __init__(self, cluster: Any, bootstrap: Any, loader: Any, runtime: Any,
                 readonly: Any, runner_fiber: str, runtime_login: str) -> None:
        self.cluster = cluster
        self.bootstrap = bootstrap
        self.loader = loader
        self.runtime = runtime
        self.readonly = readonly
        self.runner_fiber = runner_fiber
        self.runtime_login = runtime_login

    def close(self) -> None:
        for connection in (self.loader, self.runtime, self.readonly, self.bootstrap):
            if connection is not None:
                connection.close()


class SqlSessionPort:
    """Canonical session command port over an already-open runtime connection."""

    def __init__(self, connection: Any) -> None:
        self.connection = connection

    def send(self, request_canonical: bytes) -> bytes:
        request = json.loads(request_canonical.decode("utf-8"))
        method = request["method"]
        with self.connection.cursor() as cursor:
            cursor.execute(f"SELECT v29_cordis.session_{method}(%s::bytea)", (request_canonical,))
            raw = _raw_bytes(cursor.fetchone()[0])
        self.connection.commit()
        return raw


def _open_world(cluster: Any) -> World:
    bootstrap = cluster.connect()
    loader_handle = fx.open_login(cluster, "v29_loader_admin")
    runtime_handle = fx.open_login(cluster, "v29_runtime")
    readonly_handle = fx.open_login(cluster, "v29_readonly")
    loader = loader_handle.connection
    root = fx.install_root(loader, label="G8-S model-text root")
    root_owner = fx.activate(loader, bootstrap, root.payload["fiber_id"], max_steps=64,
                             label="G8-S model-text root activation").owner
    model = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                   "contract_version": "g8s-model-v1"}],
        label="G8-S model provider",
    )
    fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=64,
                label="G8-S model activation")
    runner = fx.install_owned(loader, bootstrap, root_owner,
                              requires=["slot:model:main"], label="G8-S runner")
    runner_owner = fx.activate(loader, bootstrap, runner.payload["fiber_id"], max_steps=64,
                               label="G8-S runner activation").owner
    return World(cluster, bootstrap, loader, runtime_handle.connection,
                 readonly_handle.connection, runner_owner.fiber_id, runtime_handle.login)


def _start_run(world: World) -> dict[str, Any]:
    api = SessionAPI(SqlSessionPort(world.runtime), incarnation_id="g8s-model-text")
    client_key = f"g8s-client-{uuid.uuid4().hex}"
    response = api.start(
        principal=world.runtime_login,
        client_session_key=client_key,
        request_key=f"g8s-start-{uuid.uuid4().hex}",
        input={"text": "stream a reply"},
        budget={"steps": 6},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(response.get("ok") is True, f"session start ok: {response}")
    check(response.get("disposition") == "committed", f"session start committed: {response.get('disposition')}")
    check(response.get("session_id") == derive_session_id(world.runtime_login, client_key), "session id derived")
    check(isinstance(response.get("run_id"), str), "session start returns the run id")
    return response


def _ensure_stream(connection: Any, run_id: str) -> dict[str, Any]:
    request = _canonical({"v": 1, "run_id": run_id})
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.run_stream_ensure(%s::bytea)", (request,))
        raw = _raw_bytes(cursor.fetchone()[0])
    connection.commit()
    response = json.loads(raw.decode("utf-8"))
    check(response.get("disposition") in {"created", "replay"}, f"stream state ensured: {response}")
    check(response.get("closed") is False, "fresh stream state is open")
    return response


def _ready_model_effect(observer: Any, run_id: str) -> str:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT effect_id::text FROM v29_cordis.effects "
            " WHERE run_id=%s::uuid AND kind='model_call' AND status='ready' "
            " ORDER BY created_at, effect_id LIMIT 1",
            (run_id,),
        )
        row = cursor.fetchone()
    observer.rollback()
    check(row is not None, "run start created a ready model_call effect")
    return str(row[0])


def _claim_effect(connection: Any, effect_id: str, *, lease_ms: int = 10000) -> dict[str, Any]:
    _raw, response, _request = fx.advance(connection, effect_id, fx.claim(lease_ms), label="g8s model claim")
    token = response.get("claim")
    check(isinstance(token, Mapping), f"claim returned a token: {response}")
    check(sorted(token) == ["attempt", "fence", "owner"], f"claim token shape: {sorted(token)}")
    return dict(token)


# ---------------------------------------------------------------------------
# Read helpers (observer/bootstrap: reads never disturb the writer transaction)
# ---------------------------------------------------------------------------


def _count_facts(observer: Any, run_id: str) -> tuple[int, int, int]:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT (SELECT count(*) FROM v29_cordis.events "
            "         WHERE entity_type='run' AND entity_id=%s::uuid AND event_kind=%s),"
            "       (SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.run_stream_producers WHERE run_id=%s::uuid)",
            (run_id, EVENT_KIND, run_id, run_id),
        )
        events, entries, producers = cursor.fetchone()
    observer.rollback()
    return int(events), int(entries), int(producers)


def _producer_watermark(observer: Any, run_id: str, producer_id: str) -> tuple[int, str | None, int | None, int | None]:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT next_seq, last_payload_digest, claim_attempt, claim_fence "
            "  FROM v29_cordis.run_stream_producers "
            " WHERE run_id=%s::uuid AND producer_id=%s",
            (run_id, producer_id),
        )
        row = cursor.fetchone()
    observer.rollback()
    check(row is not None, f"producer {producer_id} exists")
    return int(row[0]), row[1], row[2], row[3]


def _chunk_entry(observer: Any, run_id: str, producer_id: str, delta_index: int) -> dict[str, Any] | None:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT e.global_seq, e.kind, e.payload_ref, e.payload_digest, e.byte_length,"
            "       e.retention_class, ev.event_id::text, ev.effect_id::text, ev.entity_type,"
            "       ev.entity_id::text, ev.payload, ev.payload_digest"
            "  FROM v29_cordis.run_stream_entries e"
            "  JOIN v29_cordis.events ev ON ev.global_seq = e.global_seq"
            " WHERE e.run_id=%s::uuid AND e.producer_id=%s AND e.producer_seq=%s",
            (run_id, producer_id, delta_index),
        )
        row = cursor.fetchone()
    observer.rollback()
    if row is None:
        return None
    return {
        "global_seq": int(row[0]),
        "kind": row[1],
        "payload_ref": row[2],
        "payload_digest": row[3],
        "byte_length": int(row[4]),
        "retention_class": row[5],
        "event_id": row[6],
        "effect_id": row[7],
        "entity_type": row[8],
        "entity_id": row[9],
        "payload": row[10],
        "event_digest": row[11],
    }


def _run_status(observer: Any, run_id: str) -> str:
    with observer.cursor() as cursor:
        cursor.execute("SELECT status FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))
        row = cursor.fetchone()
    observer.rollback()
    check(row is not None, "run row exists")
    return str(row[0])


# ---------------------------------------------------------------------------
# Live append matrix
# ---------------------------------------------------------------------------


def _append(connection: Any, request: Mapping[str, Any] | bytes) -> wire.AppendModelTextResult:
    return ModelTextWriter(connection).append(request)


def _check_first_append(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any],
                        chunks: dict[int, bytes]) -> dict[str, Any]:
    observer = world.bootstrap
    model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
    )
    check(model.stream_id == "model:" + effect_id, "stream identity derived from the effect")
    check(model.producer_id == f"model:{effect_id}:1:1", "producer identity derived from the claim")

    before = _count_facts(observer, run_id)
    payload = b"first model delta"
    chunks[1] = payload
    result = _append(world.runtime, model.request(delta_index=1, payload_ref=wire.payload_ref_for_bytes(payload)))
    check(result.committed, f"first chunk committed: {result}")
    check(result.delta_index == 1, "first chunk delta_index is 1")
    check(result.global_seq is not None and result.global_seq >= 1, "first chunk global_seq positive")
    after = _count_facts(observer, run_id)
    check(after == (before[0] + 1, before[1] + 1, before[2] + 1), f"one event/entry/producer per commit: {before} -> {after}")

    entry = _chunk_entry(observer, run_id, model.producer_id, 1)
    check(entry is not None, "first chunk entry exists")
    assert entry is not None
    check(entry["kind"] == EVENT_KIND, "entry kind is model_text_chunk/v1")
    check(entry["event_id"] == result.event_id, "entry and response share the event id")
    check(entry["global_seq"] == result.global_seq, "entry and response share the global_seq")
    check(entry["effect_id"] == effect_id, "event is effect-associated")
    check(entry["entity_type"] == "run" and entry["entity_id"] == run_id, "event belongs to the run entity")
    ref = wire.payload_ref_for_bytes(payload)
    check(entry["payload_ref"] == ref.r2_ref, "entry records the deterministic R2 reference")
    check(entry["payload_digest"] == ref.sha256, "entry records the exact byte digest")
    check(entry["byte_length"] == len(payload), "entry records the exact byte length")
    check(entry["retention_class"] == "R1 authority", "entry stays in the R1 retention class")
    check(
        set(entry["payload"]) == wire.EVENT_PAYLOAD_KEYS,
        f"event payload keys are closed: {sorted(entry['payload'])}",
    )
    check(entry["payload"]["message_id"] == effect_id, "event message id is the effect identity")
    check(entry["payload"]["delta_index"] == 1, "event delta index")
    check(entry["payload"]["attempt"] == 1 and entry["payload"]["fence"] == 1, "event claim incantation")
    check(entry["payload"]["payload_ref"] == ref.as_mapping(), "event carries the R2 reference only")
    check("text" not in json.dumps(entry["payload"]), "event payload stores no text")
    check(
        entry["event_digest"]
        == hashlib.sha256(
            _canonical_sql(observer, entry["payload"])
        ).hexdigest(),
        "event payload digest covers the canonical payload",
    )
    watermark = _producer_watermark(observer, run_id, model.producer_id)
    check(watermark[0] == 2, "producer watermark advanced to 2")
    check(watermark[1] == entry["event_digest"], "producer records the event digest")
    check(watermark[2] == 1 and watermark[3] == 1, "producer records the claim incantation")
    return {"entry": entry, "result": result}


def _canonical_sql(observer: Any, payload: Mapping[str, Any]) -> bytes:
    with observer.cursor() as cursor:
        cursor.execute("SELECT convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')", (json.dumps(payload),))
        raw = _raw_bytes(cursor.fetchone()[0])
    observer.rollback()
    return raw


def _check_second_append(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any],
                         chunks: dict[int, bytes], first: Mapping[str, Any]) -> dict[str, Any]:
    observer = world.bootstrap
    model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
    )
    before = _count_facts(observer, run_id)
    payload = b"second model delta \xc3\xa9"  # multi-byte UTF-8 boundary
    chunks[2] = payload
    ref = wire.payload_ref_for_bytes(payload)
    result = _append(world.runtime, model.request(delta_index=2, payload_ref=ref))
    check(result.committed, f"second chunk committed: {result}")
    check(result.delta_index == 2, "second chunk delta_index is 2")
    check(result.global_seq > first["result"].global_seq, "global_seq increases across chunks")
    after = _count_facts(observer, run_id)
    check(after == (before[0] + 1, before[1] + 1, before[2]), "second commit writes one event/entry, no new producer")
    entry = _chunk_entry(observer, run_id, model.producer_id, 2)
    check(entry is not None, "second chunk entry exists")
    assert entry is not None
    check(entry["payload_ref"] == ref.r2_ref and entry["payload_digest"] == ref.sha256, "second reference")
    check(entry["byte_length"] == len(payload), "second byte length")
    watermark = _producer_watermark(observer, run_id, model.producer_id)
    check(watermark[0] == 3, "producer watermark advanced to 3")

    # Reader view: committed entries are readable in global_seq order with the
    # exact bytes verifiable from the recorded reference.
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT e.producer_seq, e.payload_ref, e.payload_digest, e.byte_length, ev.payload "
            "  FROM v29_cordis.run_stream_entries e"
            "  JOIN v29_cordis.events ev ON ev.global_seq=e.global_seq"
            " WHERE e.run_id=%s::uuid AND e.stream_id=%s"
            " ORDER BY e.global_seq",
            (run_id, model.stream_id),
        )
        rows = cursor.fetchall()
    observer.rollback()
    check(len(rows) == 2, f"reader sees two committed chunks: {len(rows)}")
    for index, (delta_index, payload_ref, payload_digest, byte_length, payload_doc) in enumerate(rows, start=1):
        exact = chunks[index]
        check(int(delta_index) == index, "reader order is the delta order")
        check(payload_ref == "sha256:" + hashlib.sha256(exact).hexdigest(), "reader ref matches exact bytes")
        check(payload_digest == hashlib.sha256(exact).hexdigest(), "reader digest matches exact bytes")
        check(int(byte_length) == len(exact), "reader byte length matches exact bytes")
        check(payload_doc["delta_index"] == index, "reader event delta index")
    return {"entry": entry, "result": result}


def _check_replay(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any],
                  second: Mapping[str, Any]) -> None:
    observer = world.bootstrap
    model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
    )
    before = _count_facts(observer, run_id)
    result = _append(world.runtime, model.request(delta_index=2, payload_ref=wire.PayloadRef(
        sha256=second["entry"]["payload_digest"], byte_length=second["entry"]["byte_length"],
    )))
    check(result.replay, f"same descriptor replays: {result}")
    check(result.event_id == second["result"].event_id, "replay returns the original event id")
    check(result.global_seq == second["result"].global_seq, "replay returns the original global_seq")
    check(result.delta_index == 2, "replay returns the same delta index")
    check(_count_facts(observer, run_id) == before, "replay writes zero new facts")
    watermark = _producer_watermark(observer, run_id, model.producer_id)
    check(watermark[0] == 3, "replay does not advance the producer")


def _check_conflict(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any]) -> None:
    observer = world.bootstrap
    model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
    )
    before = _count_facts(observer, run_id)
    other = wire.payload_ref_for_bytes(b"a different digest at the same index")
    result = _append(world.runtime, model.request(delta_index=2, payload_ref=other))
    check(result.conflict, f"same index with a different descriptor conflicts: {result}")
    check(_count_facts(observer, run_id) == before, "conflict writes zero new facts")
    watermark = _producer_watermark(observer, run_id, model.producer_id)
    check(watermark[0] == 3, "conflict does not advance the producer")
    # Same digest but a different length is still a different descriptor.
    same_digest_other_length = wire.PayloadRef(
        sha256=_digest_of_second(world, run_id, model.producer_id), byte_length=999
    )
    result = _append(world.runtime, model.request(delta_index=2, payload_ref=same_digest_other_length))
    check(result.conflict, f"same digest with a different length conflicts: {result}")
    check(_count_facts(observer, run_id) == before, "descriptor conflict writes zero new facts")


def _digest_of_second(world: World, run_id: str, producer_id: str) -> str:
    entry = _chunk_entry(world.bootstrap, run_id, producer_id, 2)
    check(entry is not None, "second entry exists for the digest probe")
    assert entry is not None
    return str(entry["payload_digest"])


def _check_rollback_then_commit(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any],
                                chunks: dict[int, bytes]) -> None:
    observer = world.bootstrap
    model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
    )
    payload = b"third model delta"
    chunks[3] = payload
    request = model.request(delta_index=3, payload_ref=wire.payload_ref_for_bytes(payload))
    before = _count_facts(observer, run_id)
    # A: the real shell writer over a transaction that is rolled back.
    with world.runtime.cursor() as cursor:
        cursor.execute(APPEND_MODEL_TEXT_SQL, (_canonical(request),))
        raw = _raw_bytes(cursor.fetchone()[0])
    world.runtime.rollback()
    rolled = wire.parse_response(raw)
    check(rolled.committed, "aborted transaction produced a committed response inside its own transaction")
    check(_count_facts(observer, run_id) == before, "aborted append left no durable fact")
    watermark = _producer_watermark(observer, run_id, model.producer_id)
    check(watermark[0] == 3, "aborted append did not advance the producer")
    # B: the same index is still next and commits exactly once.
    result = _append(world.runtime, request)
    check(result.committed and result.delta_index == 3, f"B commits the same index: {result}")
    after = _count_facts(observer, run_id)
    check(after == (before[0] + 1, before[1] + 1, before[2]), "B writes exactly one event/entry")
    check(_producer_watermark(observer, run_id, model.producer_id)[0] == 4, "B advances the producer to 4")


def _check_gap(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any]) -> None:
    observer = world.bootstrap
    model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
    )
    before = _count_facts(observer, run_id)
    result = _append(world.runtime, model.request(delta_index=5, payload_ref=wire.payload_ref_for_bytes(b"skipped")))
    check(result.gap, f"skipped index gaps: {result}")
    check(_count_facts(observer, run_id) == before, "gap writes zero new facts")
    check(_producer_watermark(observer, run_id, model.producer_id)[0] == 4, "gap does not advance the producer")


def _check_wrong_claim(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any]) -> None:
    observer = world.bootstrap
    good = wire.ClaimToken.from_mapping(claim)
    before = _count_facts(observer, run_id)
    for label, token in (
        ("wrong fence", wire.ClaimToken(attempt=good.attempt, fence=good.fence + 1, owner=good.owner)),
        ("wrong attempt", wire.ClaimToken(attempt=good.attempt + 1, fence=good.fence, owner=good.owner)),
        ("wrong owner", wire.ClaimToken(attempt=good.attempt, fence=good.fence, owner="g8s-someone-else")),
    ):
        model = producer_mod.ModelTextProducer(run_id=run_id, effect_id=effect_id, claim=token)
        result = _append(world.runtime, model.request(delta_index=4, payload_ref=wire.payload_ref_for_bytes(b"nope")))
        check(result.conflict, f"{label} conflicts: {result}")
        check(_count_facts(observer, run_id) == before, f"{label} writes zero new facts")
    model = producer_mod.ModelTextProducer(run_id=run_id, effect_id=effect_id, claim=good)
    check(_producer_watermark(observer, run_id, model.producer_id)[0] == 4, "wrong claims never advance the producer")


def _check_retired_producer(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any]) -> dict[str, Any]:
    observer = world.bootstrap
    old = wire.ClaimToken.from_mapping(claim)
    old_model = producer_mod.ModelTextProducer(run_id=run_id, effect_id=effect_id, claim=old)
    # Re-claim the same effect through the real command path once the short
    # lease expires: attempt/fence move to 2/2 and the 1/1 producer incantation
    # is retired.  The fixture marks the model contract replay-concurrent when
    # V29_REPLAY_CONCURRENT=1 (main() sets it), which is what makes a real
    # reclaim admissible instead of blocked_unknown.
    time.sleep(FIRST_CLAIM_LEASE_MS / 1000.0 + 0.4)
    new_claim = _claim_effect(world.runtime, effect_id)
    check(new_claim["attempt"] == 2 and new_claim["fence"] == 2, "re-claim bumps attempt and fence")
    before = _count_facts(observer, run_id)
    result = _append(world.runtime, old_model.request(delta_index=4, payload_ref=wire.payload_ref_for_bytes(b"late")))
    check(result.conflict, f"retired producer is refused: {result}")
    check(_count_facts(observer, run_id) == before, "retired producer writes zero new facts")
    check(_producer_watermark(observer, run_id, old_model.producer_id)[0] == 4, "retired producer watermark frozen")
    new_model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(new_claim),
    )
    try:
        old_model.require_current_claim(attempt=new_claim["attempt"], fence=new_claim["fence"])
    except producer_mod.ModelTextProducerError as exc:
        check(exc.reason == producer_mod.REASON_RETIRED_PRODUCER, "retirement visible to the Python helper")
    else:
        raise AssertionError("retired producer accepted by the Python helper")
    check(new_model.producer_id != old_model.producer_id, "a new incantation is a new producer")
    return new_claim


def _check_sealed(world: World) -> None:
    observer = world.bootstrap
    started = _start_run(world)
    run_id = started["run_id"]
    _ensure_stream(world.runtime, run_id)
    effect_id = _ready_model_effect(observer, run_id)
    claim = _claim_effect(world.runtime, effect_id)
    model = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
    )
    payload = b"pre-seal chunk"
    first = _append(world.runtime, model.request(delta_index=1, payload_ref=wire.payload_ref_for_bytes(payload)))
    check(first.committed, "pre-seal chunk commits")
    before = _count_facts(observer, run_id)
    # Close the run through the real model settlement path (final=true closes
    # the run), then apply the step-17 seal helper exactly as the terminal
    # transaction will.  S5 owns wiring the seal into the terminal write.
    _raw, settlement, _request = fx.advance(
        world.runtime, effect_id,
        fx.success(
            {"kind": "model_call",
             "result": {"text": "done", "tool_calls": [], "interaction": None,
                        "final": True, "usage": None}},
            claim,
        ),
        label="g8s model settle",
    )
    check(settlement.get("disposition") in {"committed", "replay"}, f"model settlement committed: {settlement}")
    check(_run_status(observer, run_id) in TERMINAL_STATUSES, "run reached a terminal status")
    with observer.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (run_id,))
        marker = cursor.fetchone()[0]
    observer.commit()
    check(isinstance(marker, int) and marker > 0, f"seal helper returned the marker: {marker!r}")
    before_sealed = _count_facts(observer, run_id)
    watermark = _producer_watermark(observer, run_id, model.producer_id)
    result = _append(world.runtime, model.request(delta_index=2, payload_ref=wire.payload_ref_for_bytes(b"post-seal")))
    check(result.sealed, f"sealed stream refuses a new chunk: {result}")
    check(_count_facts(observer, run_id) == before_sealed, "sealed refusal writes zero new facts")
    check(before_sealed == before, "sealing itself writes no stream chunk")
    check(_producer_watermark(observer, run_id, model.producer_id) == watermark, "sealed refusal does not advance the producer")
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT terminal_global_seq, closed FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
            (run_id,),
        )
        terminal, closed = cursor.fetchone()
    observer.rollback()
    check(closed is True and terminal == marker, "terminal watermark is frozen at the marker")


# ---------------------------------------------------------------------------
# ACL / negative surface
# ---------------------------------------------------------------------------


def _expect_insufficient_privilege(connection: Any, sql: str, params: tuple[Any, ...], label: str) -> None:
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
        connection.rollback()
    except migrations.psycopg2.errors.InsufficientPrivilege:
        connection.rollback()
        check(True, f"{label} is refused by PostgreSQL")
    except migrations.psycopg2.Error as exc:
        connection.rollback()
        raise AssertionError(f"{label} raised {type(exc).__name__} instead of InsufficientPrivilege: {exc}") from exc
    else:
        raise AssertionError(f"{label} was allowed")


def _check_acl(world: World, run_id: str, effect_id: str, claim: Mapping[str, Any]) -> None:
    observer = world.bootstrap
    request = wire.canonical_request_bytes(
        wire.build_request(
            run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
            delta_index=4, payload_ref=wire.payload_ref_for_bytes(b"acl probe"),
        )
    )
    with observer.cursor() as cursor:
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_operator', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
                   (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                     WHERE acl.grantee = 0)
              FROM pg_proc p WHERE p.oid = to_regprocedure('v29_cordis.append_model_text(bytea)')
            """
        )
        runtime_exec, loader_exec, operator_exec, readonly_exec, public_rows = cursor.fetchone()
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                   (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                     WHERE acl.grantee = 0)
              FROM pg_proc p WHERE p.oid = to_regprocedure('v29_cordis.run_stream_append(bytea)')
            """
        )
        append_runtime, append_loader, append_public = cursor.fetchone()
        cursor.execute(
            """
            SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig
              FROM pg_proc p WHERE p.oid = to_regprocedure('v29_cordis.append_model_text(bytea)')
            """
        )
        owner, security_definer, config = cursor.fetchone()
    observer.rollback()
    check(runtime_exec is True, "v29_runtime may execute the writer")
    check(loader_exec is False and operator_exec is False and readonly_exec is False, "no other group may execute the writer")
    check(int(public_rows) == 0, "PUBLIC holds no EXECUTE on the writer")
    check(append_runtime is False and append_loader is False and int(append_public) == 0, "the bare step-17 seam stays ungranted")
    check(owner == "v29_cordis_executor", "writer is owned by the cordis executor")
    check(security_definer is True, "writer is SECURITY DEFINER")
    check(tuple(config or ()) == ("search_path=pg_catalog, v29_cordis, pg_temp",), "writer search_path is pinned")

    for role in ("v29_loader_admin", "v29_operator", "v29_readonly", "v29_runtime"):
        with observer.cursor() as cursor:
            for table in ("v29_cordis.events", "v29_cordis.run_stream_entries",
                          "v29_cordis.run_stream_producers", "v29_cordis.event_allocator"):
                for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                    cursor.execute("SELECT has_table_privilege(%s, %s, %s)", (role, table, privilege))
                    check(cursor.fetchone()[0] is False, f"{role} lacks {privilege} on {table}")
        observer.rollback()

    # Real negative writes as the loader and readonly logins.
    _expect_insufficient_privilege(
        world.loader, "SELECT v29_cordis.append_model_text(%s::bytea)", (request,), "loader append_model_text"
    )
    _expect_insufficient_privilege(
        world.loader, "SELECT v29_cordis.run_stream_append(%s::bytea)", (b"{}",), "loader bare run_stream_append"
    )
    _expect_insufficient_privilege(
        world.readonly, "SELECT v29_cordis.append_model_text(%s::bytea)", (request,), "readonly append_model_text"
    )
    _expect_insufficient_privilege(
        world.readonly, "SELECT v29_cordis.run_stream_ensure(%s::bytea)", (_canonical({"v": 1, "run_id": run_id}),),
        "readonly run_stream_ensure",
    )
    for table in ("v29_cordis.events", "v29_cordis.run_stream_entries", "v29_cordis.run_stream_producers"):
        _expect_insufficient_privilege(
            world.loader,
            f"INSERT INTO {table} DEFAULT VALUES",
            (),
            f"loader direct insert into {table}",
        )
        _expect_insufficient_privilege(
            world.runtime,
            f"INSERT INTO {table} DEFAULT VALUES",
            (),
            f"runtime direct insert into {table}",
        )
    # The writer is the only path: the internal seam cannot carry a text stream.
    _expect_insufficient_privilege(
        world.runtime, "SELECT v29_cordis.run_stream_append(%s::bytea)", (request,),
        "runtime bare run_stream_append",
    )


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def check_live() -> None:
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    # Real reclaim of a claimed model effect is only admissible when the frozen
    # provider contract allows concurrent replay; the offline fixture exposes
    # that switch.  It does not weaken any append check.
    os.environ["V29_REPLAY_CONCURRENT"] = "1"

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile=PROFILE)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-model-append") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(bootstrap)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied == list(EXPECTED_PROFILE), f"g8s-next applied {applied}")
            check(applied.count(29) == 1 and applied.count(30) == 1 and applied.count(32) == 1 and applied.count(33) == 1 and applied[-1] == 33, "step 33 is the last applied step")
            check(migrations._apply_registered_steps(bootstrap, registry) == [], "replay applied nothing")
            migrations._assert_g5_executor_extension_loaded(bootstrap)
            migrations._assert_model_text_contract_loaded(bootstrap)
            check(True, "applied model-text contract assertion passes")
        finally:
            bootstrap.close()

        world = _open_world(cluster)
        try:
            run_id = _start_run(world)["run_id"]
            _ensure_stream(world.runtime, run_id)
            effect_id = _ready_model_effect(world.bootstrap, run_id)
            claim = _claim_effect(world.runtime, effect_id, lease_ms=FIRST_CLAIM_LEASE_MS)
            check(claim["attempt"] == 1 and claim["fence"] == 1, "first claim is attempt 1 fence 1")
            model = producer_mod.ModelTextProducer(
                run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim),
            )
            chunks: dict[int, bytes] = {}
            first = _check_first_append(world, run_id, effect_id, claim, chunks)
            second = _check_second_append(world, run_id, effect_id, claim, chunks, first)
            _check_replay(world, run_id, effect_id, claim, second)
            _check_conflict(world, run_id, effect_id, claim)
            _check_rollback_then_commit(world, run_id, effect_id, claim, chunks)
            _check_gap(world, run_id, effect_id, claim)
            _check_wrong_claim(world, run_id, effect_id, claim)
            _check_retired_producer(world, run_id, effect_id, claim)
            _check_acl(world, run_id, effect_id, claim)
            check(model.producer_id == f"model:{effect_id}:1:1", "producer identity is stable across the matrix")
            _check_sealed(world)
        finally:
            world.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "model-text scratch cleanup proof")


def main() -> int:
    check_static()
    check_python_contract()
    check_live()
    print(f"[passed] v29 g8s model-text append; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g8s model-text append; cases={CASES}", file=sys.stderr)
        raise
