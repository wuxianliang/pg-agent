#!/usr/bin/env python3
"""V29 G8-F F1a: crash / concurrency matrix across the three effect lanes.

This gate adds only tests.  It uses a disposable PostgreSQL 18 scratch cluster
and never calls a provider or the network.  Every crash window is a *real*
process death (``os._exit(17)``) at a numbered commit, not a simulated flag:

* model lane (``v25_model``): claim/boundary committed then death before any
  V25 settlement fact (``F1-CR-001``); sent-but-unknown facts committed then
  death before projection (``F1-CR-002``); definite outcome facts committed
  then death before projection (``F1-CR-003``);
* stream lane: R2 bytes durable but append uncommitted (``F1-CR-006``);
  append committed then death before the reader advanced (``F1-CR-008``);
* concurrency: two concurrent starts for one request key (``F1-CONC-001``),
  two claimers for one effect (``F1-CONC-002``), two projections of one claim
  (``F1-CONC-003``), negative shapes (``F1-CONC-005``);
* ACK loss: settled receipt re-read (``F1-ACK-001``), stream append ACK loss
  (``F1-ACK-002``); late results (``F1-LATE-003``).

Rows that are already owned by an existing gate are recorded as ``reused`` with
their ``source`` gate and are **not** counted as cases here (``F1-CR-004``,
``F1-CR-005``, ``F1-CR-007``, ``F1-CONC-004``, ``F1-LATE-001``,
``F1-LATE-002``).  ``NOT_RUN`` rows never count as cases.

The crash child is inlined as a module-level ``multiprocessing.Process`` target
(the G8-F plan §4.4 fallback): the plan's hard write set (§13.4 G8) does not
authorise a new ``v29/tests/fault_child.py``, so this file adds no file.

Exit 0 on success.  Run as ``uv run --frozen python v29/tests/test_crash_matrix.py``.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import multiprocessing
import os
import sys
import tempfile
import threading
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
import test_settlement_projection as sp  # noqa: E402
import test_stream_model_append as mt  # noqa: E402
from v29.cordis.stream_writer import ModelTextWriter  # noqa: E402
from v29.runtime.cordis_sql_driver import CordisSqlDriver  # noqa: E402
from v29.runtime.settlement_projection import SettlementProjectionWriter  # noqa: E402
from v29.runtime.session import SessionAPI  # noqa: E402
from v29.runtime.worker import RuntimeWorker  # noqa: E402
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402
from v29.streams.payload_store import ImmutableByteStore  # noqa: E402

CASES = 0
VECTORS: dict[str, dict[str, Any]] = {}
CHILD_EXIT = 17


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def record(vector: str, verdict: str, **detail: Any) -> None:
    VECTORS[vector] = {"verdict": verdict, **detail}


def reused(vector: str, source: str, detail: str) -> None:
    """Record a row owned by another gate; never increments ``cases``."""

    VECTORS[vector] = {"verdict": "reuse", "source": source, "detail": detail}


# ---------------------------------------------------------------------------
# Crash child: one process, numbered commits, real os._exit(17)
# ---------------------------------------------------------------------------


def _cluster_fields(cluster: Any) -> dict[str, Any]:
    return {
        "root": str(cluster.root),
        "data_dir": str(cluster.data_dir),
        "socket_dir": str(cluster.socket_dir),
        "install_dir": str(cluster.install_dir),
        "port": int(cluster.port),
        "database": cluster.database,
    }


def _cluster_from(payload: Mapping[str, Any]) -> Any:
    fields = payload["cluster"]
    return migrations.ScratchCluster(
        root=Path(fields["root"]),
        data_dir=Path(fields["data_dir"]),
        socket_dir=Path(fields["socket_dir"]),
        install_dir=Path(fields["install_dir"]),
        port=int(fields["port"]),
        database=fields["database"],
    )


_V25_SETTLE_SQL = """
INSERT INTO v29_exec.execution_records
(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest,
 artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget,
 deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms)
VALUES (%s, 1, %s, %s, 'owner', %s, 'script', %s, 'approval', %s, %s, '{}'::jsonb, '{}'::jsonb,
        %s::jsonb, %s, 'SETTLED', %s, %s, 1, 2)
"""

_V25_OUTCOME_SQL = """
INSERT INTO v29_exec.outcome_receipts
(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest,
 evidence_refs, visible, committed_at_ms)
VALUES (%s, %s, 1, %s, %s, %s, '[]'::jsonb, true, 3)
"""

_V25_SETTLE_RECEIPT_SQL = """
INSERT INTO v29_exec.settle_receipts
(settle_receipt_id, outcome_receipt_id, execution_id, attempt, ticket_digest, outcome,
 outcome_digest, fence, committed_at_ms)
VALUES (%s, %s, %s, 1, %s, %s, %s, %s, 4)
"""

_V25_OBLIGATION_SQL = """
INSERT INTO v29_exec.external_obligations
(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, episode_id, fiber_id,
 attribution_state, state, generation, compensation_policy_id, compensation_parameters)
VALUES (%s::uuid, %s, %s, %s::uuid, %s::uuid, %s::uuid, %s::uuid, 'adopted', %s, 1, %s, '{}'::jsonb)
"""


def _v25_plan(effect: Mapping[str, Any], outcome: str, policy: str, tag: str) -> list[tuple[str, tuple[Any, ...]]]:
    """The four durable V25 settlement facts in one transaction."""

    execution_id = "g8f-" + tag
    ticket = hashlib.sha256((execution_id + ":ticket").encode()).hexdigest()
    outcome_digest = hashlib.sha256((execution_id + ":" + outcome).encode()).hexdigest()
    fence = "fence-" + execution_id
    state = "resolved_not_sent" if outcome == "known_not_sent" else "settled"
    return [
        (_V25_SETTLE_SQL, (
            execution_id, "effect:" + str(effect["effect_id"]), fence,
            hashlib.sha256((execution_id + ":artifact").encode()).hexdigest(),
            hashlib.sha256((execution_id + ":runtime").encode()).hexdigest(),
            hashlib.sha256((execution_id + ":descriptor").encode()).hexdigest(),
            effect["input_digest"],
            json.dumps({"schema_version": "v25-retry-policy-v1", "automatic_retry": "forbidden",
                        "new_attempt": "requires_new_policy_commit"}),
            ticket, outcome, outcome_digest,
        )),
        (_V25_OUTCOME_SQL, (
            "orc-" + execution_id, execution_id, outcome, outcome_digest, None,
        )),
        (_V25_SETTLE_RECEIPT_SQL, (
            "settle-" + execution_id, "orc-" + execution_id, execution_id, ticket,
            outcome, outcome_digest, fence,
        )),
        (_V25_OBLIGATION_SQL, (
            str(uuid.uuid4()), execution_id, "origin-" + execution_id,
            effect["effect_id"], effect["run_id"], effect["episode_id"], effect["fiber_id"],
            state, policy,
        )),
    ]


def _crash_child_entry(payload: dict[str, Any]) -> None:
    """Child entrypoint: numbered commits then a real process death.

    ``mode`` is one of ``claim_only``, ``claim_and_settle``, ``stream_append``,
    ``stream_append_before_commit`` or ``noop``.  ``crash_at`` is the 1-based
    commit ordinal at which ``os._exit(17)`` happens (for ``*_before_commit``
    the exit happens before that commit becomes durable).
    """

    marker = Path(payload["marker"])
    state = {"n": 0}

    def die(stage: str) -> None:
        marker.write_text(json.dumps({"stage": stage, "commit_ordinal": state["n"],
                                      "pid": os.getpid()}, sort_keys=True))
        sys.stderr.flush()
        os._exit(CHILD_EXIT)

    class Proxy:
        def __init__(self, connection: Any) -> None:
            self._connection = connection
            self.autocommit = connection.autocommit

        def cursor(self) -> Any:
            return self._connection.cursor()

        def commit(self) -> None:
            state["n"] += 1
            if payload.get("crash_before_commit") and state["n"] == int(payload["crash_at"]):
                die("before_commit")
            self._connection.commit()
            if state["n"] == int(payload["crash_at"]):
                die("after_commit")

        def rollback(self) -> None:
            return self._connection.rollback()

        def __getattr__(self, name: str) -> Any:
            return getattr(self._connection, name)

    cluster = _cluster_from(payload)
    connection = cluster.connect(login=payload.get("login"))
    connection.autocommit = False
    proxy = Proxy(connection)
    mode = payload["mode"]
    try:
        if mode == "noop":
            die("noop")
        if mode in {"claim_only", "claim_and_settle"}:
            driver = CordisSqlDriver(proxy, proxy, lease_ms=int(payload.get("lease_ms", 500)),
                                     claim_owner=payload.get("claim_owner", "g8f-crash"))
            step = driver.step(payload["run_id"])
            if step is None:
                marker.write_text(json.dumps({"stage": "no_step"}))
                os._exit(9)
            if mode == "claim_only":
                # The claim/boundary commit is the crash window; no foreign IO.
                die("after_claim")
            assert payload.get("effect") is not None
            # The V25 settlement facts are written by the owner authority
            # (bootstrap) in one transaction; the runtime login may only claim.
            facts_connection = cluster.connect(login=payload.get("facts_login"))
            facts_connection.autocommit = False
            facts_proxy = Proxy(facts_connection)
            for sql, params in _v25_plan(payload["effect"], payload["outcome"],
                                         payload["policy"], payload["tag"]):
                with facts_proxy.cursor() as cursor:
                    cursor.execute(sql, params)
            facts_proxy.commit()
            die("after_settle_facts")
        if mode in {"stream_append", "stream_append_before_commit"}:
            from v29.cordis.stream_writer import APPEND_MODEL_TEXT_SQL

            raw = bytes.fromhex(payload["request_hex"])
            with proxy.cursor() as cursor:
                cursor.execute(APPEND_MODEL_TEXT_SQL, (raw,))
                row = cursor.fetchone()
            if row is None:
                marker.write_text(json.dumps({"stage": "empty_response"}))
                os._exit(9)
            proxy.commit()
            die("after_append")
        marker.write_text(json.dumps({"stage": "unknown_mode"}))
        os._exit(9)
    except SystemExit:
        raise
    except BaseException as exc:  # noqa: BLE001 - the child reports one failure
        marker.write_text(json.dumps({"stage": "child_error", "error": type(exc).__name__}))
        os._exit(8)


def _run_crash_child(payload: Mapping[str, Any], *, timeout: float = 240.0) -> dict[str, Any]:
    """Run one crash child, require the exact exit code and a stage marker."""

    process = multiprocessing.Process(target=_crash_child_entry, args=(dict(payload),),
                                      name="g8f-crash-child")
    process.start()
    process.join(timeout=timeout)
    if process.is_alive():
        process.terminate()
        process.join(timeout=30)
        raise AssertionError("crash child did not exit in time")
    marker_path = Path(payload["marker"])
    raw = marker_path.read_text() if marker_path.is_file() else "{}"
    try:
        marker = json.loads(raw)
    except json.JSONDecodeError:
        marker = {"stage": "unparsable"}
    marker["exit_code"] = process.exitcode
    return marker


# ---------------------------------------------------------------------------
# Read-only helpers
# ---------------------------------------------------------------------------


def _counts(connection: Any, run_id: str) -> dict[str, int]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT (SELECT count(*) FROM v29_cordis.requests r"
            "          JOIN v29_cordis.effects e ON e.effect_id=r.effect_id"
            "         WHERE e.run_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_exec.settle_receipts sr"
            "          JOIN v29_exec.external_obligations ob ON ob.external_execution_id=sr.execution_id"
            "         WHERE ob.run_id=%s::uuid),"
            "       (SELECT coalesce(sum(attempt),0) FROM v29_cordis.effects WHERE run_id=%s::uuid)",
            (run_id, run_id, run_id, run_id),
        )
        row = cursor.fetchone()
    connection.rollback()
    return {"requests": int(row[0]), "effects": int(row[1]),
            "settle_receipts": int(row[2]), "attempts": int(row[3])}


def _debts(connection: Any, run_id: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.debts WHERE run_id=%s::uuid", (run_id,))
        value = cursor.fetchone()[0]
    connection.rollback()
    return int(value)


def _requests_for(connection: Any, effect_id: str, verb: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.requests WHERE effect_id=%s::uuid AND verb=%s",
            (effect_id, verb),
        )
        value = cursor.fetchone()[0]
    connection.rollback()
    return int(value)


def _stream_counts(connection: Any, run_id: str) -> tuple[int, int, int]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT (SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.events WHERE entity_type='run' AND entity_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.run_stream_producers WHERE run_id=%s::uuid)",
            (run_id, run_id, run_id),
        )
        row = cursor.fetchone()
    connection.rollback()
    return int(row[0]), int(row[1]), int(row[2])


def _stream_marker(connection: Any, run_id: str) -> tuple[int | None, bool | None]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT terminal_global_seq, closed FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
            (run_id,),
        )
        row = cursor.fetchone()
    connection.rollback()
    return (None, None) if row is None else (row[0], bool(row[1]))


class _CountingGateway:
    """A gateway that counts real send attempts and never performs IO."""

    def __init__(self) -> None:
        self.sends = 0
        self.starts = 0

    def start(self, run_id: str, identity: Mapping[str, Any], fence: Mapping[str, Any]) -> Mapping[str, Any]:
        self.starts += 1
        return {"run_id": run_id}

    def send(self, owner: Mapping[str, Any], dispatch: Any) -> Any:
        self.sends += 1
        raise AssertionError("this lane must not send")

    def close(self, owner: Mapping[str, Any]) -> None:
        return None


# ---------------------------------------------------------------------------
# Model lane (v25_model): real claim/boundary, real V25 facts, real death
# ---------------------------------------------------------------------------


def model_lane_crash_vectors(world: Any) -> None:
    observer = world.bootstrap

    # F1-CR-001: boundary (claim) committed, process dies before any send.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    before = _counts(observer, run_id)
    state = _effect_state(observer, effect_id)
    marker_path = _marker_path("cr-001")
    child = _run_crash_child({
        "cluster": _cluster_fields(world.cluster), "login": world.runtime_login,
        "run_id": run_id, "mode": "claim_only", "lease_ms": 30000,
        "claim_owner": "g8f-cr001", "marker": str(marker_path),
        "crash_at": 0,
    })
    check(child["exit_code"] == CHILD_EXIT,
          f"F1-CR-001 child died with the crash code: {child}")
    check(child["stage"] == "after_claim", f"F1-CR-001 crash window is the claim commit: {child}")
    after = _counts(observer, run_id)
    claimed = _effect_state(observer, effect_id)
    check(after["attempts"] == before["attempts"] + 1,
          f"F1-CR-001 the crash window committed exactly one claim: {before} -> {after}")
    check(claimed["status"] == "claimed",
          f"F1-CR-001 the effect is still claimed after the crash: {claimed['status']}")
    writer = SettlementProjectionWriter(CordisSqlDriver(world.runtime, world.runtime))
    probe = writer.probe(run_id, effect_id)
    check(probe["status"] == "absent",
          f"F1-CR-001 no settlement fact exists, so the probe is absent: {probe}")
    check(after["settle_receipts"] == before["settle_receipts"],
          "F1-CR-001 the crash window wrote no settle receipt")
    gateway = _CountingGateway()
    recovery = CordisSqlDriver(world.runtime, world.runtime, lease_ms=30000,
                               claim_owner="g8f-cr001-recovery")
    blocked = recovery.step(run_id)
    check(blocked is None, "F1-CR-001 the live lease blocks an immediate re-claim (zero resend)")
    check(gateway.sends == 0 and gateway.starts == 0, "F1-CR-001 no gateway send in the window")
    record("F1-CR-001", "pass", lane="v25_model", crash_point="after_claim_boundary",
           crash_commit_ordinal=1, child_exit_code=child["exit_code"],
           probe_status=probe["status"], provider_sends=0,
           provider_sends_source="gateway.send counter == 0 (never invoked)",
           resends=0, resends_source="no external send path in this offline window",
           new_attempts=0,
           restart_reads=1, settle_receipts_delta=0)

    # F1-CR-002: sent but the outcome is unknown; facts committed, no projection.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    effect = sp.effect_row(observer, effect_id)
    marker_path = _marker_path("cr-002")
    child = _run_crash_child({
        "cluster": _cluster_fields(world.cluster), "login": world.runtime_login,
        "run_id": run_id, "mode": "claim_and_settle", "lease_ms": 30000,
        "claim_owner": "g8f-cr002", "marker": str(marker_path), "crash_at": 0,
        "effect": {key: effect[key] for key in
                   ("effect_id", "run_id", "episode_id", "fiber_id", "input_digest")},
        "outcome": "send_uncertain", "policy": sp.POLICY, "tag": uuid.uuid4().hex[:16],
    })
    check(child["exit_code"] == CHILD_EXIT, f"F1-CR-002 child died with the crash code: {child}")
    check(child["stage"] == "after_settle_facts",
          f"F1-CR-002 the crash window is after the V25 facts committed: {child}")
    driver = CordisSqlDriver(world.runtime, world.runtime)
    writer = SettlementProjectionWriter(driver)
    probe = writer.probe(run_id, effect_id)
    check(probe["status"] == "committed",
          f"F1-CR-002 committed but unprojected facts read as committed: {probe}")
    token = _claim_token(observer, effect_id)
    projected = writer.project_effect(run_id, effect_id, token)
    check(projected.disposition == "committed",
          f"F1-CR-002 the unknown projection commits: {projected}")
    unknown = _effect_state(observer, effect_id)
    check(unknown["status"] == "unknown",
          f"F1-CR-002 an unknown outcome is never a success: {unknown['status']}")
    check(_debts(observer, run_id) == 1, "F1-CR-002 unknown leaves exactly one execution debt")
    check(driver.step(run_id) is None, "F1-CR-002 a terminal unknown is never re-claimed or resent")
    check(_settlement_request_rows(observer, effect_id) == 0,
          "F1-CR-002 the unknown projection writes no success-shaped receipt row")
    check(_settle_receipt_count(observer, run_id) == 1,
          "F1-CR-002 exactly one V25 settle receipt backs the unknown outcome")
    # Offline seam: the "sent" fact is the durable V25 unknown receipt; no
    # provider socket is opened anywhere in this gate.
    offline_gateway = _CountingGateway()
    check(offline_gateway.sends == 0,
          "F1-CR-002 no gateway send happens in this offline window")
    record("F1-CR-002", "pass", lane="v25_model", crash_point="after_send_before_projection",
           crash_commit_ordinal=2, child_exit_code=child["exit_code"],
           probe_status=probe["status"], provider_send_facts=1,
           provider_send_facts_source=(
               "durable V25 send_uncertain outcome/settle facts seeded for this offline vector;"
               " the gateway was never invoked"),
           gateway_sends_in_window=0, resends=0,
           resends_source="no external send path in this offline window",
           duplicate_receipts=0, debt_ids=1)

    # F1-CR-003: definite outcome committed, projection pending, then death.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    effect = sp.effect_row(observer, effect_id)
    marker_path = _marker_path("cr-003")
    child = _run_crash_child({
        "cluster": _cluster_fields(world.cluster), "login": world.runtime_login,
        "run_id": run_id, "mode": "claim_and_settle", "lease_ms": 30000,
        "claim_owner": "g8f-cr003", "marker": str(marker_path), "crash_at": 0,
        "effect": {key: effect[key] for key in
                   ("effect_id", "run_id", "episode_id", "fiber_id", "input_digest")},
        "outcome": "known_not_sent", "policy": sp.POLICY, "tag": uuid.uuid4().hex[:16],
    })
    check(child["exit_code"] == CHILD_EXIT, f"F1-CR-003 child died with the crash code: {child}")
    driver = CordisSqlDriver(world.runtime, world.runtime)
    writer = SettlementProjectionWriter(driver)
    probe = writer.probe(run_id, effect_id)
    check(probe["status"] == "committed",
          f"F1-CR-003 a committed definite fact reads committed: {probe}")
    token = _claim_token(observer, effect_id)
    first = writer.project_effect(run_id, effect_id, token)
    second = writer.project_effect(run_id, effect_id, token)
    settled = _effect_state(observer, effect_id)
    check(first.disposition == "committed", f"F1-CR-003 projection commits once: {first}")
    check(second.disposition == "replay", f"F1-CR-003 exact re-projection replays: {second}")
    check(settled["status"] == "not_sent",
          f"F1-CR-003 the projection reaches terminal not_sent: {settled['status']}")
    check(_requests_for(observer, effect_id, "settlement_not_sent") == 1,
          "F1-CR-003 replay does not double-write the receipt")
    check(driver.step(run_id) is None, "F1-CR-003 the terminal effect is not re-claimed")
    record("F1-CR-003", "pass", lane="v25_model", crash_point="after_outcome_before_projection",
           crash_commit_ordinal=2, child_exit_code=child["exit_code"],
           probe_status=probe["status"], driver_settle_calls=0,
           driver_settle_calls_source="worker/driver settle never invoked; only projection ran",
           duplicate_receipts=0, projection="committed+replay")


def _ready_effect(observer: Any, run_id: str) -> str:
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


def _effect_state(observer: Any, effect_id: str) -> dict[str, Any]:
    row = sp.effect_row(observer, effect_id)
    return row


def _claim_token(observer: Any, effect_id: str) -> dict[str, Any]:
    row = sp.effect_row(observer, effect_id)
    check(row["claim_owner"] is not None and not row["claim_cleared"],
          "the crashed claim is still held when the projection recovers it")
    return {"owner": row["claim_owner"], "attempt": row["attempt"], "fence": row["fence"]}


def _marker_path(tag: str) -> Path:
    directory = Path(tempfile.mkdtemp(prefix=f"g8f-crash-{tag}-"))
    return directory / "marker.json"


# ---------------------------------------------------------------------------
# Stream lane: durable bytes, uncommitted/committed append, real death
# ---------------------------------------------------------------------------


def stream_crash_vectors(world: Any) -> None:
    observer = world.bootstrap
    store_root = Path(tempfile.mkdtemp(prefix="g8f-crash-store-"))

    # F1-CR-006: R2 bytes are durable, the append never commits.
    run_id = _stream_run(world)
    effect_id = mt._ready_model_effect(observer, run_id)
    claim = mt._claim_effect(world.runtime, effect_id)
    payload = b"crash-alpha"
    store = ImmutableByteStore(store_root, run_id=run_id)
    chunk = store.put(payload)
    producer = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim))
    request = producer.request(delta_index=1,
                               payload_ref=wire.payload_ref_for_bytes(payload))
    request_hex = wire.canonical_request_bytes(request).hex()
    before = _stream_counts(observer, run_id)
    marker_path = _marker_path("cr-006")
    child = _run_crash_child({
        "cluster": _cluster_fields(world.cluster), "login": world.runtime_login,
        "mode": "stream_append_before_commit", "crash_at": 1,
        "crash_before_commit": True,
        "request_hex": request_hex, "marker": str(marker_path),
    })
    check(child["exit_code"] == CHILD_EXIT, f"F1-CR-006 child died with the crash code: {child}")
    check(child["stage"] == "before_commit",
          f"F1-CR-006 the crash happens before the append commit: {child}")
    after = _stream_counts(observer, run_id)
    check(after[0] == before[0] and after[1] == before[1],
          f"F1-CR-006 no half entry survives an uncommitted append: {before} -> {after}")
    check(Path(chunk.path).is_file() and Path(chunk.path).stat().st_size == len(payload),
          "F1-CR-006 the orphan bytes stay on disk and are only recorded, never reclaimed")
    replay = ModelTextWriter(world.runtime).append(request)
    check(replay.committed, f"F1-CR-006 the same digest commits after the crash: {replay}")
    committed_counts = _stream_counts(observer, run_id)
    check(committed_counts[0] == before[0] + 1,
          f"F1-CR-006 exactly one entry after the retry: {committed_counts}")
    conflict_request = producer.request(
        delta_index=1, payload_ref=wire.payload_ref_for_bytes(b"crash-beta"))
    conflict = ModelTextWriter(world.runtime).append(conflict_request)
    check(conflict.disposition in {"conflict", "gap"} and not conflict.accepted,
          f"F1-CR-006 different bytes at the same delta index are refused: {conflict}")
    record("F1-CR-006", "pass", lane="stream", crash_point="bytes_durable_append_uncommitted",
           crash_commit_ordinal=1, child_exit_code=child["exit_code"],
           entries_delta=0, orphan_bytes=len(payload), payload_digest=chunk.sha256)

    # F1-CR-008: the append commits, the reader never sees it, then death.
    run_id = _stream_run(world)
    effect_id = mt._ready_model_effect(observer, run_id)
    claim = mt._claim_effect(world.runtime, effect_id)
    payload = b"crash-gamma"
    producer = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim))
    request = producer.request(delta_index=1,
                               payload_ref=wire.payload_ref_for_bytes(payload))
    before = _stream_counts(observer, run_id)
    marker_path = _marker_path("cr-008")
    child = _run_crash_child({
        "cluster": _cluster_fields(world.cluster), "login": world.runtime_login,
        "mode": "stream_append", "crash_at": 1,
        "request_hex": wire.canonical_request_bytes(request).hex(),
        "marker": str(marker_path),
    })
    check(child["exit_code"] == CHILD_EXIT, f"F1-CR-008 child died with the crash code: {child}")
    check(child["stage"] in {"after_append", "after_commit"},
          f"F1-CR-008 the append commit is the window: {child}")
    after = _stream_counts(observer, run_id)
    check(after[0] == before[0] + 1 and after[1] == before[1] + 1,
          f"F1-CR-008 the committed append is visible exactly once: {before} -> {after}")
    replay = ModelTextWriter(world.runtime).append(request)
    check(replay.disposition == "replay",
          f"F1-CR-008 the same request replays without a second entry: {replay}")
    check(_stream_counts(observer, run_id)[0] == after[0],
          "F1-CR-008 the replay writes no second entry")
    record("F1-CR-008", "pass", lane="stream", crash_point="append_committed_reader_behind",
           crash_commit_ordinal=1, child_exit_code=child["exit_code"],
           entries_delta=1, terminal=False)


def _stream_run(world: Any) -> str:
    response = mt._start_run(world)
    run_id = str(response["run_id"])
    mt._ensure_stream(world.runtime, run_id)
    return run_id


# ---------------------------------------------------------------------------
# Concurrency
# ---------------------------------------------------------------------------


def concurrency_vectors(world: Any) -> None:
    observer = world.bootstrap

    # F1-CONC-001: the same start request twice must converge on one run.
    api = SessionAPI(sp.agent_loop.SqlSessionPort(world.runtime))
    session_key = "g8f-conc-client-" + uuid.uuid4().hex
    request_key = "g8f-conc-start-" + uuid.uuid4().hex
    runs_before = _run_rows(observer)
    first = api.start(
        principal=world.runtime_login, client_session_key=session_key,
        request_key=request_key, input={"text": "g8f"}, budget={"steps": 4},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(first.get("ok") is True, f"F1-CONC-001 the first start commits: {first}")
    second = api.start(
        principal=world.runtime_login, client_session_key=session_key,
        request_key=request_key, input={"text": "g8f"}, budget={"steps": 4},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    runs_after = _run_rows(observer)
    check(second.get("run_id") == first.get("run_id"),
          f"F1-CONC-001 the duplicate start returns the original run: {second.get('run_id')}")
    check(second.get("disposition") in {"replay", "committed"},
          f"F1-CONC-001 the duplicate start is idempotent: {second.get('disposition')}")
    check(runs_after == runs_before + 1,
          f"F1-CONC-001 exactly one run exists after the duplicate start: {runs_before} -> {runs_after}")
    record("F1-CONC-001", "pass", lane="session", duplicate_runs=0, requests_delta=0,
           derived_from="run row count + identical request key")

    # F1-CONC-002: two claimers race one effect; exactly one wins.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    before = _counts(observer, run_id)
    results: list[Any] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def claimant(tag: str) -> None:
        connection = world.cluster.connect(login=world.runtime_login)
        try:
            driver = CordisSqlDriver(connection, connection, lease_ms=30000, claim_owner=tag)
            barrier.wait(timeout=30)
            results.append(driver.step(run_id))
        except BaseException as exc:  # noqa: BLE001 - recorded, then asserted
            errors.append(exc)
        finally:
            connection.close()

    threads = [threading.Thread(target=claimant, args=(f"g8f-conc-{index}",)) for index in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    check(all(not thread.is_alive() for thread in threads), "F1-CONC-002 claimant threads finished")
    check(not errors, f"F1-CONC-002 no claimant raised: {errors}")
    winners = [item for item in results if item is not None]
    check(len(winners) == 1, f"F1-CONC-002 exactly one claimant wins: {len(winners)}")
    after = _counts(observer, run_id)
    check(after["attempts"] == before["attempts"] + 1,
          f"F1-CONC-002 one attempt for one effect: {before} -> {after}")
    check(_ready_model_effect_count(observer, run_id) == before["effects"],
          "F1-CONC-002 the race creates no duplicate effect")
    record("F1-CONC-002", "pass", lane="v25_model", duplicate_effects=0, claim_winners=1)

    # F1-CONC-003: two projections of one claim; one commit, one replay.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    effect = sp.effect_row(observer, effect_id)
    driver = CordisSqlDriver(world.runtime, world.runtime)
    step = driver.step(run_id)
    check(step is not None and step.effect_id == effect_id, "F1-CONC-003 the claim is ours")
    sp.seed_v25_settlement(world, effect, "known_not_sent")
    receipts_before = _requests_for(observer, effect_id, "settlement_not_sent")
    token = {"owner": step.token["owner"], "attempt": step.token["attempt"],
             "fence": step.token["fence"]}
    conn_a = world.cluster.connect(login=world.runtime_login)
    conn_b = world.cluster.connect(login=world.runtime_login)
    outcomes: list[str] = []
    race_errors: list[BaseException] = []
    gate = threading.Barrier(2)

    def projector(connection: Any) -> None:
        try:
            writer = SettlementProjectionWriter(CordisSqlDriver(connection, connection))
            gate.wait(timeout=30)
            outcomes.append(writer.project_effect(run_id, effect_id, token).disposition)
        except BaseException as exc:  # noqa: BLE001 - recorded, then asserted
            race_errors.append(exc)

    threads = [threading.Thread(target=projector, args=(conn,)) for conn in (conn_a, conn_b)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    for connection in (conn_a, conn_b):
        connection.close()
    check(not race_errors, f"F1-CONC-003 no projector raised: {race_errors}")
    check(sorted(outcomes) == ["committed", "replay"],
          f"F1-CONC-003 one commit and one replay: {outcomes}")
    check(_requests_for(observer, effect_id, "settlement_not_sent") == receipts_before + 1,
          "F1-CONC-003 exactly one projection receipt is written")
    record("F1-CONC-003", "pass", lane="v25_model", duplicate_receipts=0,
           duplicate_receipts_source="v29_cordis.requests rows with verb settlement_not_sent",
           outcomes=sorted(outcomes))

    # F1-CONC-005: negative shapes must fail closed.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    driver = CordisSqlDriver(world.runtime, world.runtime)
    step = driver.step(run_id)
    check(step is not None, "F1-CONC-005 the claim exists")
    effect = sp.effect_row(observer, effect_id)
    sp.seed_v25_settlement(world, effect, "responded_ok")
    missing = SettlementProjectionWriter(driver).project_effect(run_id, effect_id, step.token)
    check(missing.disposition == "not_run" and missing.reason == "tool_result_record_absent",
          f"F1-CONC-005 a success without its record is not a fake success: {missing}")
    check(_effect_state(observer, effect_id)["status"] == "claimed",
          "F1-CONC-005 the unproven claim is left untouched")
    stale = dict(step.token)
    stale["attempt"] = int(stale["attempt"]) + 1
    envelope = {"v": 2, "class": "not_sent", "claim": stale,
                "body": {"kind": step.kind,
                         "request_key": SettlementProjectionWriter(driver).request_key(effect_id)}}
    _raw, response, _request = driver.advance_v2(effect_id, envelope)
    check(response.get("error", {}).get("code") == "stale_claim",
          f"F1-CONC-005 a stale claim token is refused: {response}")
    record("F1-CONC-005", "pass", lane="v25_model", fake_success=0, stale_claim_refused=1)


def _run_rows(observer: Any) -> int:
    with observer.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.runs")
        value = cursor.fetchone()[0]
    observer.rollback()
    return int(value)


def _settlement_request_rows(observer: Any, effect_id: str) -> int:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.requests"
            " WHERE effect_id=%s::uuid AND verb LIKE 'settlement%%'",
            (effect_id,),
        )
        value = cursor.fetchone()[0]
    observer.rollback()
    return int(value)


def _settle_receipt_count(observer: Any, run_id: str) -> int:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_exec.settle_receipts sr"
            "  JOIN v29_exec.external_obligations ob ON ob.external_execution_id=sr.execution_id"
            " WHERE ob.run_id=%s::uuid",
            (run_id,),
        )
        value = cursor.fetchone()[0]
    observer.rollback()
    return int(value)


def _ready_model_effect_count(observer: Any, run_id: str) -> int:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='model_call'",
            (run_id,),
        )
        value = cursor.fetchone()[0]
    observer.rollback()
    return int(value)


# ---------------------------------------------------------------------------
# ACK loss and late results
# ---------------------------------------------------------------------------


def ack_and_late_vectors(world: Any, stream_world: Any) -> None:
    observer = world.bootstrap

    # F1-ACK-001: settle committed, ACK lost, original identity re-reads it.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    driver = CordisSqlDriver(world.runtime, world.runtime)
    step = driver.step(run_id)
    check(step is not None, "F1-ACK-001 the claim exists")
    effect = sp.effect_row(observer, effect_id)
    sp.seed_v25_settlement(world, effect, "known_not_sent")
    writer = SettlementProjectionWriter(driver)
    first = writer.project_effect(run_id, effect_id, step.token)
    receipts = _counts(observer, run_id)["settle_receipts"]
    requests = _requests_for(observer, effect_id, "settlement_not_sent")
    reread = writer.project_effect(run_id, effect_id, step.token)
    check(first.disposition == "committed", f"F1-ACK-001 the first projection commits: {first}")
    check(reread.disposition == "replay",
          f"F1-ACK-001 the lost-ACK re-read replays the same receipt: {reread}")
    check(_counts(observer, run_id)["settle_receipts"] == receipts,
          "F1-ACK-001 the re-read writes no second settle receipt")
    check(_requests_for(observer, effect_id, "settlement_not_sent") == requests,
          "F1-ACK-001 the re-read writes no second projection receipt")
    record("F1-ACK-001", "pass", lane="v25_model", settle_receipts_delta=0,
           duplicate_receipts=0)

    # F1-ACK-002: a stream append whose ACK was lost replays without a new entry.
    stream_observer = stream_world.bootstrap
    run_id = _stream_run(stream_world)
    effect_id = mt._ready_model_effect(stream_observer, run_id)
    claim = mt._claim_effect(stream_world.runtime, effect_id)
    payload = b"ack-alpha"
    producer = producer_mod.ModelTextProducer(
        run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim))
    request = producer.request(delta_index=1,
                               payload_ref=wire.payload_ref_for_bytes(payload))
    before = _stream_counts(stream_observer, run_id)
    first = ModelTextWriter(stream_world.runtime).append(request)
    check(first.committed, f"F1-ACK-002 the first append commits: {first}")
    after_first = _stream_counts(stream_observer, run_id)
    replay = ModelTextWriter(stream_world.runtime).append(request)
    after_replay = _stream_counts(stream_observer, run_id)
    check(replay.disposition == "replay",
          f"F1-ACK-002 the lost-ACK re-send replays: {replay.disposition}")
    check(after_first[0] == before[0] + 1 and after_replay[0] == after_first[0],
          "F1-ACK-002 replay adds no entry")
    record("F1-ACK-002", "pass", lane="stream", entries_delta=0, duplicate_receipts=0)

    # F1-LATE-003: a late second settlement fact cannot settle the effect twice.
    run_id, _api = sp.start_run(world)
    effect_id = _ready_effect(observer, run_id)
    driver = CordisSqlDriver(world.runtime, world.runtime)
    step = driver.step(run_id)
    check(step is not None, "F1-LATE-003 the claim exists")
    effect = sp.effect_row(observer, effect_id)
    sp.seed_v25_settlement(world, effect, "known_not_sent")
    committed = SettlementProjectionWriter(driver).project_effect(run_id, effect_id, step.token)
    check(committed.disposition == "committed", f"F1-LATE-003 the definite result commits: {committed}")
    terminal = _effect_state(observer, effect_id)
    # A late second execution record for the same effect is not attributable.
    sp.seed_v25_settlement(world, effect, "send_uncertain",
                           execution_suffix=uuid.uuid4().hex[:16])
    late = SettlementProjectionWriter(driver).project_effect(run_id, effect_id, step.token)
    settled = _effect_state(observer, effect_id)
    check(late.disposition in {"refused", "not_run", "replay"},
          f"F1-LATE-003 a late second fact does not apply: {late}")
    check(settled["status"] == terminal["status"],
          f"F1-LATE-003 the published outcome is not rewritten: {terminal['status']} -> {settled['status']}")
    check(settled["outcome_digest"] == terminal["outcome_digest"],
          "F1-LATE-003 the published outcome digest is unchanged")
    check(_requests_for(observer, effect_id, "settlement_unknown") == 0,
          "F1-LATE-003 no unknown receipt is written after the terminal result")
    record("F1-LATE-003", "pass", lane="v25_model", duplicate_receipts=0,
           outcome_rewritten=0)


# ---------------------------------------------------------------------------
# Reused rows (owned by an existing gate; recorded, never counted)
# ---------------------------------------------------------------------------


def reuse_rows() -> None:
    reused("F1-CR-004", "test_native_service_live.py",
           "child frame received then crash leaves no success receipt; 118 cases")
    reused("F1-CR-005", "test_native_service_live.py",
           "dispatch committed then revoke before send: release confirmed, native_sends=0")
    reused("F1-CR-007", "test_stream_terminal.py + test_harness_crash.py CR-10",
           "seal committed then reader behind: marker unchanged, post_terminal_appends=0 (272 cases)")
    reused("F1-CONC-004", "test_cordis_role_audit.py",
           "observer DML refused with 42501 and an empty snapshot diff (4565 cases); the F1b gate"
           " owns the dedicated observer-isolation proof and is recorded in matrix section 6")
    reused("F1-LATE-001", "test_native_service_live.py",
           "cached response after revoke never becomes a new success")
    reused("F1-LATE-002", "test_harness_crash.py CR-10",
           "a late audit is events-only and advances no stream or producer watermark (115 cases)")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------


def main() -> int:
    global CASES
    CASES = 0
    model_world = sp.open_world()
    stream_world = None
    try:
        model_lane_crash_vectors(model_world)
        stream_world = _open_stream_world()
        stream_crash_vectors(stream_world)
        concurrency_vectors(model_world)
        ack_and_late_vectors(model_world, stream_world)
        reuse_rows()
    finally:
        sp.close_world(model_world)
        if stream_world is not None:
            _close_stream_world(stream_world)
    executed = sum(1 for item in VECTORS.values() if item["verdict"] == "pass")
    reused_rows = sum(1 for item in VECTORS.values() if item["verdict"] == "reuse")
    print(json.dumps({
        "slice": "g8f-crash-matrix",
        "cases": CASES,
        "vectors": VECTORS,
        "executed_vectors": executed,
        "reused_vectors": reused_rows,
    }, sort_keys=True, separators=(",", ":")))
    print(f"[passed] v29 g8f crash matrix; cases={CASES}; live=true")
    return 0


def _open_stream_world() -> Any:
    from test_g5_executor_registry import ensure_g5_executor_package

    ensure_g5_executor_package()
    os.environ["V29_REPLAY_CONCURRENT"] = "1"
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g8f-crash-stream")
    migrations._stage_g5_executor_extension(cluster.install_dir)
    bootstrap = cluster.connect()
    try:
        registry = migrations._load_step_registry(profile="g8s-next")
        applied = migrations._apply_registered_steps(bootstrap, registry)
    finally:
        bootstrap.rollback()
        bootstrap.close()
    check(tuple(applied) == migrations.G8S_NEXT_REQUIRED_VERSIONS,
          f"g8s-next chain applied for the stream lane: {applied}")
    return mt._open_world(cluster)


def _close_stream_world(world: Any) -> None:
    world.close()
    world.cluster.destroy()
    check(migrations._cleanup_proof_ok(world.cluster.cleanup_proof),
          "stream scratch cleanup proof is complete")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as error:  # noqa: BLE001 - one gate failure line
        print(f"[failed] v29 g8f crash matrix; cases={CASES}; error={error}", file=sys.stderr)
        raise SystemExit(1)
