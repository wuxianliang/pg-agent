#!/usr/bin/env python3
"""V29 G8-F F2b restore matrix gate: cold-copy restore + RR-001..RR-007.

This gate consumes the G8-S vector numbering and evidence shape (it does not
renumber or rewrite ``test_stream_restore.py``).  It runs against one real
disposable scratch PostgreSQL cluster with the frozen ``g8s-next`` chain
(through step 33) and proves the restore matrix on real tables and real
counters:

* ``RR-001`` same-generation crash re-read: the restored reader returns the
  same committed entries from the same cursor with zero increment; a real
  row with no claim boundary is classified by the same-generation rule while a
  real crossed boundary is never mis-classified as ``not_sent``.
* ``RR-002`` PG restored to a point: a same-point cold copy (never PITR); the
  dispatch gate stays closed until the epoch reconciliation is recorded;
  missing rows never become ``not_sent`` claims (``not_sent_claims=0``).
* ``RR-003`` stream high-watermark gap: truncating one R2 chunk stops the
  reader before the bad entry with ``payload_unavailable``/``payload_quarantine``
  (both are frozen ``STOP_REASONS``), earlier entries stay readable, and zero
  bytes are resent or synthesised.
* ``RR-004`` CAS lost external response bytes: the published
  ``effects.outcome``/``outcome_digest`` are preserved, an open quarantine debt
  is appended, and nothing is resent.
* ``RR-005`` discontinuous owner generation: a real reclaim (claim attempt
  1 -> 2) leaves the restored stream producer at generation 1; the new
  generation may not dispatch until it explicitly takes over through the real
  append seam.
* ``RR-006`` unfinished restore epoch: the dispatch gate keeps the epoch
  closed and the operator-visible checklist names the pending items (a gate
  state machine over real observations; this is not a production restore).
* ``RR-007`` projection loss: the committed text is rebuilt from the authority
  ``events``/``entries`` plus the exact R2 bytes while the disposable
  ``v29_obs`` projections (and the final-only projection) are absent; cursor
  evidence does not move.
* ``F2-RR-POS-001`` same-generation positive re-read: ``entries_delta=0`` and
  ``new_attempts=0``.
* ``F2-RR-POS-002`` trusted root + five-item reconciliation before reopen.

No network, no real provider, no production recovery point.  ``restore_method``
is only ever ``cold_copy`` and PITR is reported as
``not_run: pitr_unavailable``.  Run as::

    uv run --frozen python v29/tests/test_restore.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

# The offline Cordis fixture reads this switch when it declares the frozen
# provider contract.  RR-005 needs exactly one *real* reclaim (claim attempt
# 1 -> 2); a reclaim is only admissible under the concurrent-replay contract,
# exactly as the S2 gate (test_stream_model_append) does.  The database still
# enforces the claim token itself.
os.environ.setdefault("V29_REPLAY_CONCURRENT", "1")

import v29.migrations as migrations  # noqa: E402
import test_stream_model_append as mt  # noqa: E402
from stream_restore_fixture import ColdCopyRestore  # noqa: E402
from v29.cordis.stream_reader import (  # noqa: E402
    SQL_STREAM_PAGE,
    STOP_REASONS,
    ReadPrincipal,
    SqlStreamPageSource,
    StreamReader,
)
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import cursor as stream_cursor  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402
from v29.streams.payload_store import ImmutableByteStore  # noqa: E402

CASES = 0
TEXT = ("restore-alpha ", "restore-beta ", "restore-gamma ")
FINAL_TEXT = "".join(TEXT)
TEXT2 = ("owner-one ", "owner-two ")
PITR_STATUS = "not_run: pitr_unavailable"
QUARANTINE_STOPS = frozenset({"payload_unavailable", "payload_quarantine"})
CHECKLIST_KEYS = (
    "pg_restore_point",
    "entry_watermark",
    "cas_manifest",
    "owner_generation",
    "dispatch_classification",
)
VECTOR_ORDER = (
    "RR-001",
    "RR-002",
    "RR-003",
    "RR-004",
    "RR-005",
    "RR-006",
    "RR-007",
    "F2-RR-POS-001",
    "F2-RR-POS-002",
)
VECTORS_BY_ID: dict[str, dict[str, object]] = {}
EXECUTED = 0


def check(value: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(label)


# ---------------------------------------------------------------------------
# Real observations (every number below comes from a SQL statement or a real
# byte read; no dead counters and no summary constants)
# ---------------------------------------------------------------------------


def _rows(connection, sql: str, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        fetched = cursor.fetchall() if cursor.description is not None else []
    connection.rollback()
    return fetched


def _scalar(connection, sql: str, params=()):
    rows = _rows(connection, sql, params)
    if not rows or not rows[0]:
        raise AssertionError("scalar query returned no row")
    return rows[0][0]


def _run_facts(connection, run_id: str) -> dict[str, object]:
    row = _rows(
        connection,
        "SELECT s.session_id::text, s.principal_id, s.binding_generation, s.closed,"
        "       s.terminal_global_seq,"
        "       (SELECT count(*) FROM v29_cordis.run_stream_entries e WHERE e.run_id=s.run_id),"
        "       (SELECT coalesce(max(e.global_seq),0) FROM v29_cordis.run_stream_entries e"
        "         WHERE e.run_id=s.run_id),"
        "       (SELECT count(*) FROM v29_cordis.events ev"
        "         WHERE ev.entity_type='run' AND ev.entity_id=s.run_id),"
        "       (SELECT count(*) FROM v29_cordis.run_stream_producers p WHERE p.run_id=s.run_id),"
        "       (SELECT coalesce(sum(p.next_seq),0) FROM v29_cordis.run_stream_producers p"
        "         WHERE p.run_id=s.run_id),"
        "       (SELECT count(*) FROM v29_cordis.run_stream_model_final f WHERE f.run_id=s.run_id),"
        "       r.status"
        "  FROM v29_cordis.run_stream_state s"
        "  JOIN v29_cordis.runs r ON r.run_id=s.run_id"
        " WHERE s.run_id=%s::uuid",
        (run_id,),
    )[0]
    return {
        "session_id": row[0],
        "principal_id": row[1],
        "binding_generation": int(row[2]),
        "closed": bool(row[3]),
        "marker": None if row[4] is None else int(row[4]),
        "entries": int(row[5]),
        "max_entry_seq": int(row[6]),
        "events": int(row[7]),
        "producers": int(row[8]),
        "producer_next_seq": int(row[9]),
        "model_final_rows": int(row[10]),
        "run_status": row[11],
    }


def _entry_facts(connection, run_id: str) -> list[dict[str, object]]:
    rows = _rows(
        connection,
        "SELECT e.global_seq, e.kind, e.payload_ref, e.byte_length, e.retention_class,"
        "       e.producer_id, e.producer_seq,"
        "       ev.payload->'payload_ref'->>'sha256',"
        "       (ev.payload->'payload_ref'->>'byte_length')::integer,"
        "       ev.payload_digest,"
        "       p.cas_digest, p.cas_offset, p.byte_length, p.visibility, p.retention_class"
        "  FROM v29_cordis.run_stream_entries e"
        "  JOIN v29_cordis.events ev ON ev.global_seq=e.global_seq"
        "  LEFT JOIN v29_cordis.run_stream_payloads p ON p.payload_ref=e.payload_ref"
        " WHERE e.run_id=%s::uuid"
        " ORDER BY e.global_seq",
        (run_id,),
    )
    entries: list[dict[str, object]] = []
    for row in rows:
        index = None
        if row[10] is not None:
            index = {
                "cas_digest": row[10],
                "cas_offset": int(row[11]),
                "byte_length": int(row[12]),
                "visibility": row[13],
                "retention_class": row[14],
            }
        entries.append(
            {
                "global_seq": int(row[0]),
                "kind": row[1],
                "payload_ref": row[2],
                "byte_length": int(row[3]),
                "retention_class": row[4],
                "producer_id": row[5],
                "producer_seq": int(row[6]),
                "digest": row[7],
                "event_byte_length": None if row[8] is None else int(row[8]),
                "event_payload_digest": row[9],
                "payload_index": index,
            }
        )
    return entries


def _effect_facts(connection, run_id: str) -> list[dict[str, object]]:
    rows = _rows(
        connection,
        "SELECT effect_id::text, kind, status, attempt, fence, outcome_digest,"
        "       outcome #>> '{body,result,text}'"
        "  FROM v29_cordis.effects"
        " WHERE run_id=%s::uuid"
        " ORDER BY created_at, effect_id",
        (run_id,),
    )
    return [
        {
            "effect_id": row[0],
            "kind": row[1],
            "status": row[2],
            "attempt": int(row[3]),
            "fence": int(row[4]),
            "outcome_digest": row[5],
            "outcome_text": row[6],
        }
        for row in rows
    ]


def _producer_facts(connection, run_id: str) -> list[dict[str, object]]:
    rows = _rows(
        connection,
        "SELECT producer_id, next_seq, last_payload_digest, claim_attempt, claim_fence"
        "  FROM v29_cordis.run_stream_producers"
        " WHERE run_id=%s::uuid ORDER BY producer_id",
        (run_id,),
    )
    return [
        {
            "producer_id": row[0],
            "next_seq": int(row[1]),
            "last_payload_digest": row[2],
            "claim_attempt": None if row[3] is None else int(row[3]),
            "claim_fence": None if row[4] is None else int(row[4]),
        }
        for row in rows
    ]


def _dispatch_counts(connection, run_id: str) -> dict[str, int]:
    row = _rows(
        connection,
        "SELECT (SELECT count(*) FROM v29_cordis.effects"
        "         WHERE run_id=%s::uuid AND status IN ('ready','claimed')),"
        "       (SELECT count(*) FROM v29_cordis.effects WHERE run_id=%s::uuid),"
        "       (SELECT coalesce(sum(attempt),0) FROM v29_cordis.effects WHERE run_id=%s::uuid),"
        "       (SELECT count(*) FROM v29_cordis.events"
        "         WHERE entity_type='run' AND entity_id=%s::uuid"
        "           AND event_kind='model_text_chunk/v1'),"
        "       (SELECT coalesce(sum(next_seq),0) FROM v29_cordis.run_stream_producers"
        "         WHERE run_id=%s::uuid)",
        (run_id,) * 5,
    )[0]
    return {
        "ready_claimed": int(row[0]),
        "effects": int(row[1]),
        "attempt_sum": int(row[2]),
        "chunk_events": int(row[3]),
        "producer_next_seq": int(row[4]),
    }


def _open_debts(connection, run_id: str | None = None) -> list[dict[str, object]]:
    if run_id is None:
        rows = _rows(
            connection,
            "SELECT debt_id::text, kind, state, reason_code, effect_id::text, run_id::text"
            "  FROM v29_cordis.debts WHERE state='open' ORDER BY created_at, debt_id",
        )
    else:
        rows = _rows(
            connection,
            "SELECT debt_id::text, kind, state, reason_code, effect_id::text, run_id::text"
            "  FROM v29_cordis.debts WHERE state='open' AND run_id=%s::uuid"
            " ORDER BY created_at, debt_id",
            (run_id,),
        )
    return [
        {
            "debt_id": row[0],
            "kind": row[1],
            "state": row[2],
            "reason_code": row[3],
            "effect_id": row[4],
            "run_id": row[5],
        }
        for row in rows
    ]


def _projection_counts(connection, run_id: str) -> dict[str, int]:
    row = _rows(
        connection,
        "SELECT (SELECT count(*) FROM v29_obs.event_projection WHERE entity_id=%s::uuid),"
        "       (SELECT count(*) FROM v29_obs.run_projection WHERE run_id=%s::uuid),"
        "       (SELECT count(*) FROM v29_obs.outbox_messages),"
        "       (SELECT count(*) FROM v29_obs.projection_checkpoints)",
        (run_id, run_id),
    )[0]
    return {
        "event_projection": int(row[0]),
        "run_projection": int(row[1]),
        "outbox_messages": int(row[2]),
        "projection_checkpoints": int(row[3]),
    }


def _session_binding_generation(connection, session_id: str) -> int:
    return int(
        _scalar(
            connection,
            "SELECT binding_generation FROM v29_cordis.session_bindings"
            " WHERE session_id=%s::uuid",
            (session_id,),
        )
    )


def _owner_generation(connection, run_id: str) -> dict[str, object]:
    """Compare the effect claim generation with the stream producer generation.

    The stream producer that wrote the latest entry records the claim attempt and
    fence it was admitted under (``run_stream_producers.claim_attempt/fence``).
    A restored effect whose current claim is ahead of that producer is a real
    owner-generation discontinuity: the new owner has claimed but has not taken
    the stream over yet, so it must not dispatch.
    """

    rows = _rows(
        connection,
        "SELECT ef.status, ef.attempt, ef.fence, ef.claim_owner,"
        "       pr.claim_attempt, pr.claim_fence, pr.producer_id"
        "  FROM v29_cordis.effects ef"
        "  LEFT JOIN LATERAL ("
        "    SELECT p.claim_attempt, p.claim_fence, p.producer_id"
        "      FROM v29_cordis.run_stream_entries en"
        "      JOIN v29_cordis.run_stream_producers p"
        "        ON p.run_id=en.run_id AND p.producer_id=en.producer_id"
        "     WHERE en.run_id=ef.run_id"
        "     ORDER BY en.global_seq DESC LIMIT 1"
        "  ) pr ON true"
        " WHERE ef.run_id=%s::uuid AND ef.kind='model_call'"
        " ORDER BY ef.created_at, ef.effect_id LIMIT 1",
        (run_id,),
    )
    if not rows:
        return {"ok": False, "effect": None, "stream": None}
    status, attempt, fence, claim_owner, stream_attempt, stream_fence, producer_id = rows[0]
    effect = {
        "status": status,
        "attempt": int(attempt),
        "fence": int(fence),
        "claim_owner": claim_owner,
    }
    stream = None
    if stream_attempt is not None:
        stream = {
            "claim_attempt": int(stream_attempt),
            "claim_fence": int(stream_fence),
            "producer_id": producer_id,
        }
    if status in {"succeeded", "failed", "unknown", "cancelled", "not_sent"}:
        ok = True
    elif status == "ready" and int(attempt) == 0:
        # No claim boundary was ever crossed: nothing external can have happened.
        ok = True
    elif stream is None:
        # A claim exists but no stream producer ever took the stream over.
        ok = False
    else:
        ok = stream["claim_attempt"] == int(attempt) and stream["claim_fence"] == int(fence)
    return {"ok": ok, "effect": effect, "stream": stream}


def _classify_effect(effect: dict[str, object], owner_ok: bool) -> str:
    """Classify one dispatch from real row facts; never emits ``not_sent``."""

    status = effect["status"]
    if status in {"succeeded", "failed", "unknown"}:
        return "outcome_preserved"
    if status == "cancelled":
        return "cancelled"
    if status == "not_sent":
        return "not_sent_claim"
    if status == "ready" and int(effect["attempt"]) == 0:
        return "same_generation_retryable" if owner_ok else "unknown_quarantine"
    if status == "claimed":
        return "same_generation_inflight" if owner_ok else "unknown_quarantine"
    return "unknown_quarantine"


def _classification_report(connection, run_ids: tuple[str, ...]) -> dict[str, object]:
    counts = {
        "outcome_preserved": 0,
        "same_generation_retryable": 0,
        "same_generation_inflight": 0,
        "unknown_quarantine": 0,
        "cancelled": 0,
        "not_sent_claim": 0,
    }
    unclassified: list[str] = []
    for run_id in run_ids:
        owner = _owner_generation(connection, run_id)
        for effect in _effect_facts(connection, run_id):
            classified = _classify_effect(effect, bool(owner["ok"]))
            counts[classified] += 1
            if classified == "unknown_quarantine" and effect["status"] == "claimed":
                recorded = _scalar(
                    connection,
                    "SELECT count(*) FROM v29_cordis.debts"
                    " WHERE effect_id=%s::uuid"
                    "   AND state IN ('open','reconciling','accepted_unknown')",
                    (effect["effect_id"],),
                )
                if int(recorded) == 0:
                    unclassified.append(str(effect["effect_id"]))
    reasonless = [debt["debt_id"] for debt in _open_debts(connection) if not debt["reason_code"]]
    return {
        "classes": counts,
        "not_sent_claims": int(counts["not_sent_claim"]),
        "unknown_quarantine": int(counts["unknown_quarantine"]),
        "unclassified": unclassified,
        "reasonless_debts": reasonless,
    }


def _verify_cas(store: ImmutableByteStore, entries: list[dict[str, object]]) -> dict[str, object]:
    """Verify every current entry's exact R2 bytes through the store seam."""

    verified = 0
    failure = None
    for entry in entries:
        index = entry["payload_index"]
        digest = str(entry["digest"] or str(entry["payload_ref"]).split(":", 1)[1])
        length = int(entry["event_byte_length"] or entry["byte_length"])
        offset = int(index["cas_offset"]) if index else 0
        try:
            data = store.read(str(entry["payload_ref"]), offset, length)
        except Exception as exc:  # noqa: BLE001 - any store refusal fails the item
            failure = f"{type(exc).__name__}"
            break
        if hashlib.sha256(data).hexdigest() != digest or len(data) != length:
            failure = "digest_or_length_mismatch"
            break
        verified += 1
    return {"ok": failure is None and verified == len(entries), "verified": verified,
            "failure": failure}


def _trusted_root(connection, run_id: str) -> dict[str, object]:
    return {
        "facts": _run_facts(connection, run_id),
        "entries": _entry_facts(connection, run_id),
        "effects": _effect_facts(connection, run_id),
        "producers": _producer_facts(connection, run_id),
    }


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


# ---------------------------------------------------------------------------
# Gate state machine (RR-006 is explicitly a gate-internal epoch state machine;
# it never claims a production recovery point)
# ---------------------------------------------------------------------------


class RestoreGate:
    def __init__(self, epoch_id: str) -> None:
        self.epoch_id = epoch_id
        self.items = {key: False for key in CHECKLIST_KEYS}
        self.recorded = False

    def dispatch_open(self, items: dict[str, bool]) -> bool:
        return self.recorded and all(bool(items[key]) for key in CHECKLIST_KEYS)

    def pending(self, items: dict[str, bool]) -> list[str]:
        return [key for key in CHECKLIST_KEYS if not items[key]]

    def status(self, items: dict[str, bool]) -> dict[str, object]:
        return {
            "restore_epoch_id": self.epoch_id,
            "recorded": self.recorded,
            "reconciled": all(bool(items[key]) for key in CHECKLIST_KEYS),
            "items": {key: bool(items[key]) for key in CHECKLIST_KEYS},
            "pending": self.pending(items),
        }

    def record(self, items: dict[str, bool]) -> None:
        if not all(bool(items[key]) for key in CHECKLIST_KEYS):
            raise AssertionError("cannot record an incomplete restore epoch")
        self.items = {key: bool(items[key]) for key in CHECKLIST_KEYS}
        self.recorded = True


# ---------------------------------------------------------------------------
# Evidence
# ---------------------------------------------------------------------------


def _record_vector(vector_id: str, *, run_label: str, restore_method: str, epoch_id: str,
                   entries_before: int, entries_after: int, marker_before, marker_after,
                   dispatch_open: bool, not_sent_claims: int, new_dispatches: int,
                   quarantine_count: int, debt_ids: list[str], resends: int,
                   checklist: dict[str, bool], append_delta: int = 0,
                   stop_reason: str | None = None, note: str = "",
                   extra: dict[str, object] | None = None) -> None:
    global EXECUTED
    EXECUTED += 1
    VECTORS_BY_ID[vector_id] = (
        {
            "execution_order": EXECUTED,
            "vector_id": vector_id,
            "verdict": "pass",
            "restore_method": restore_method,
            "restore_epoch_id": epoch_id,
            "run": run_label,
            "entries_before": entries_before,
            "entries_after": entries_after,
            "marker_unchanged": marker_before == marker_after,
            "dispatch_open": dispatch_open,
            "not_sent_claims": not_sent_claims,
            "new_dispatches": new_dispatches,
            "quarantine_count": quarantine_count,
            "debt_ids": debt_ids,
            "resends": resends,
            "append_delta": append_delta,
            "stop_reason": stop_reason,
            "checklist_items": {key: bool(checklist[key]) for key in CHECKLIST_KEYS},
            "note": note,
            **(extra or {}),
        }
    )


def main() -> int:
    store_root = Path(tempfile.mkdtemp(prefix="v29-g8f-restore-"))
    epoch_id = str(uuid.uuid4())
    gate = RestoreGate(epoch_id)
    trusted: dict[str, dict[str, object]] = {}
    trusted_digest = ""
    restore_method = ""
    restore_ms = 0.0
    observations: dict[str, dict[str, object]] = {}
    reopen_epoch_id = ""

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8f-restore") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        registry = migrations._load_step_registry(profile="g8s-next")
        bootstrap = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied[-1] == 33, "the g8s-next chain applies through step 33")
            check(applied.count(33) == 1, "step 33 is applied exactly once")
            check(applied.count(29) == 1, "step 29 is applied exactly once")
        finally:
            bootstrap.close()

        world = mt._open_world(cluster)
        run_a = ""
        run_2 = ""
        run_b = ""
        effect_a = ""
        effect_2 = ""
        claim_2a: dict[str, object] = {}
        claim_2b: dict[str, object] = {}
        producer_2a = None
        producer_2b = None
        store_a = None
        store_2 = None
        store_b = None
        paths_a: list[Path] = []
        try:
            # ---- run A: the stream that gets restored ---------------------
            run_a = mt._start_run(world)["run_id"]
            mt._ensure_stream(world.runtime, run_a)
            effect_a = mt._ready_model_effect(world.bootstrap, run_a)
            claim_a = mt._claim_effect(world.runtime, effect_a)
            producer_a = producer_mod.ModelTextProducer(
                run_id=run_a, effect_id=effect_a, claim=wire.ClaimToken.from_mapping(claim_a)
            )
            store_a = ImmutableByteStore(str(store_root), run_id=run_a)
            for index, text in enumerate(TEXT, start=1):
                stored = store_a.put(text, run_id=run_a)
                paths_a.append(Path(stored.path))
                result = mt._append(
                    world.runtime,
                    producer_a.request(
                        delta_index=index,
                        payload_ref={"sha256": stored.sha256, "byte_length": stored.byte_length},
                    ),
                )
                check(result.committed, f"run a chunk {index} commits")
            _raw, settlement, _request = mt.fx.advance(
                world.runtime,
                effect_a,
                mt.fx.success(
                    {
                        "kind": "model_call",
                        "result": {"text": FINAL_TEXT, "tool_calls": [], "interaction": None,
                                   "final": True, "usage": None},
                    },
                    claim_a,
                ),
                label="restore settle",
            )
            check(settlement.get("disposition") in {"committed", "replay"},
                  "the restored model settlement commits")

            # ---- run 2: a real owner-generation discontinuity -------------
            run_2 = mt._start_run(world)["run_id"]
            mt._ensure_stream(world.runtime, run_2)
            effect_2 = mt._ready_model_effect(world.bootstrap, run_2)
            claim_2a = mt._claim_effect(world.runtime, effect_2, lease_ms=900)
            check(claim_2a["attempt"] == 1 and claim_2a["fence"] == 1,
                  "run 2 first claim is attempt 1 fence 1")
            producer_2a = producer_mod.ModelTextProducer(
                run_id=run_2, effect_id=effect_2, claim=wire.ClaimToken.from_mapping(claim_2a)
            )
            store_2 = ImmutableByteStore(str(store_root), run_id=run_2)
            stored_2a = store_2.put(TEXT2[0], run_id=run_2)
            first_owner = mt._append(
                world.runtime,
                producer_2a.request(
                    delta_index=1,
                    payload_ref={"sha256": stored_2a.sha256,
                                 "byte_length": stored_2a.byte_length},
                ),
            )
            check(first_owner.committed, "the first owner generation appends one entry")
            time.sleep(1.2)
            claim_2b = mt._claim_effect(world.runtime, effect_2, lease_ms=60000)
            check(claim_2b["attempt"] == 2 and claim_2b["fence"] == 2,
                  "a real reclaim advances the owner generation to attempt 2")
            producer_2b = producer_mod.ModelTextProducer(
                run_id=run_2, effect_id=effect_2, claim=wire.ClaimToken.from_mapping(claim_2b)
            )

            # ---- run B: a real dispatch with no claim boundary ------------
            run_b = mt._start_run(world)["run_id"]
            mt._ensure_stream(world.runtime, run_b)
            mt._ready_model_effect(world.bootstrap, run_b)
            store_b = ImmutableByteStore(str(store_root), run_id=run_b)

            # ---- trusted root, captured before the cold copy --------------
            trusted = {
                run: _trusted_root(world.bootstrap, run) for run in (run_a, run_2, run_b)
            }
            trusted_digest = _digest(trusted)
            check(len(trusted[run_a]["entries"]) == 3, "the trusted root has three entries")
            check(trusted[run_a]["facts"]["marker"] is not None,
                  "the trusted root records the terminal marker")
            check(trusted[run_a]["facts"]["closed"] is True, "the trusted root stream is sealed")
            check(trusted[run_a]["effects"][0]["status"] == "succeeded",
                  "the trusted root records the published outcome")
            check(trusted[run_a]["effects"][0]["outcome_text"] == FINAL_TEXT,
                  "the trusted root records the exact published text")
            check(trusted[run_2]["facts"]["entries"] == 1,
                  "the trusted root keeps run 2 at one entry")
            check(trusted[run_b]["effects"][0]["attempt"] == 0,
                  "the trusted root keeps run b at an unclaimed dispatch")
            check(trusted_digest and len(trusted_digest) == 64,
                  "the trusted root digest is a real sha256")
            pre_restore_counts = {
                run: _dispatch_counts(world.bootstrap, run) for run in (run_a, run_2, run_b)
            }
            check(pre_restore_counts[run_a]["ready_claimed"] == 0,
                  "the pre-restore run has no undetermined ready/claimed dispatch")
        finally:
            world.close()

        # ---- the restore itself: cold copy, never PITR -------------------
        drill = ColdCopyRestore(cluster)
        receipt = drill.drill()
        restore_method = receipt["restore_method"]
        restore_ms = float(receipt["restore_elapsed_ms"])
        check(restore_method == "cold_copy", "the restore method is cold_copy")
        check(restore_ms > 0, "the restore records a real elapsed time")
        check(Path(receipt["copy_dir"]).name == "data-restore",
              "the restore starts the copied data directory")
        check(str(cluster.data_dir) == str(drill.copy_dir),
              "the cluster now runs the copied data directory")
        check(str(drill.active_data_dir) == str(drill.copy_dir),
              "the drill points the cluster at the copied data directory")

        bootstrap = cluster.connect()
        runtime = cluster.connect(login=world.runtime_login)
        try:
            check(_scalar(bootstrap, "SELECT pg_is_in_recovery()") is False,
                  "the restored server is a cold copy, not a recovery target")
            check(restore_method == "cold_copy" and PITR_STATUS == "not_run: pitr_unavailable",
                  "the gate never claims PITR")

            reader = StreamReader(
                SqlStreamPageSource(lambda: cluster.connect(login=world.runtime_login)),
                store_a,
            )
            facts_a = _run_facts(bootstrap, run_a)
            principal = ReadPrincipal(
                principal_id=world.runtime_login,
                session_id=facts_a["session_id"],
                run_id=run_a,
                binding_generation=facts_a["binding_generation"],
            )
            runs = (run_a, run_2, run_b)

            def observe() -> dict[str, object]:
                facts = _run_facts(bootstrap, run_a)
                entries = _entry_facts(bootstrap, run_a)
                effects = _effect_facts(bootstrap, run_a)
                producers = _producer_facts(bootstrap, run_a)
                page = reader.read(principal, limit=64)
                cas = {"ok": True, "verified": 0, "failure": None}
                for run, run_store in ((run_a, store_a), (run_2, store_2), (run_b, store_b)):
                    verified = _verify_cas(run_store, _entry_facts(bootstrap, run))
                    cas["verified"] += int(verified["verified"])
                    if not verified["ok"]:
                        cas["ok"] = False
                        cas["failure"] = verified["failure"]
                entry_total = sum(
                    len(_entry_facts(bootstrap, run)) for run in (run_a, run_2, run_b)
                )
                owners = {run: _owner_generation(bootstrap, run) for run in runs}
                report = _classification_report(bootstrap, runs)
                items = {
                    "pg_restore_point": (
                        facts == trusted[run_a]["facts"]
                        and entries == trusted[run_a]["entries"]
                        and effects == trusted[run_a]["effects"]
                        and producers == trusted[run_a]["producers"]
                        and _scalar(bootstrap, "SELECT pg_is_in_recovery()") is False
                    ),
                    "entry_watermark": (
                        facts["marker"] is not None
                        and page.terminal_global_seq == facts["marker"]
                        and page.high_watermark == facts["marker"]
                        and page.watermark_proven is True
                        and facts["max_entry_seq"] <= facts["marker"]
                    ),
                    "cas_manifest": bool(cas["ok"]),
                    "owner_generation": (
                        all(bool(owners[run]["ok"]) for run in runs)
                        and facts["binding_generation"]
                        == trusted[run_a]["facts"]["binding_generation"]
                        and _session_binding_generation(bootstrap, facts["session_id"])
                        == facts["binding_generation"]
                    ),
                    "dispatch_classification": (
                        int(report["not_sent_claims"]) == 0
                        and not report["unclassified"]
                        and not report["reasonless_debts"]
                    ),
                }
                return {
                    "items": items,
                    "page": page,
                    "cas": cas,
                    "owners": owners,
                    "report": report,
                    "facts": facts,
                    "entries": entries,
                    "debts": _open_debts(bootstrap, run_a),
                }

            def now_open(observation: dict[str, object]) -> bool:
                return gate.dispatch_open(observation["items"])

            def quarantine_count(observation: dict[str, object], stop_reason) -> int:
                debts = [d for d in observation["debts"]
                         if d["reason_code"] in {"payload_unavailable", "payload_quarantine"}]
                return len(debts) + (1 if stop_reason in QUARANTINE_STOPS else 0)

            # ---------------------------------------------------------------
            # RR-002: PG restored to a point; dispatch closed, absence safe
            # ---------------------------------------------------------------
            obs = observe()
            counts_a0 = _dispatch_counts(bootstrap, run_a)
            check(_trusted_root(bootstrap, run_a) == trusted[run_a],
                  "RR-002 every restored run-A fact equals the trusted root")
            check(_trusted_root(bootstrap, run_2) == trusted[run_2],
                  "RR-002 run 2's restored facts equal the trusted root")
            check(_trusted_root(bootstrap, run_b) == trusted[run_b],
                  "RR-002 run b's restored facts equal the trusted root")
            check(obs["facts"]["entries"] == 3, "RR-002 all three entries survive the restore")
            check(obs["facts"]["marker"] == trusted[run_a]["facts"]["marker"],
                  "RR-002 the terminal marker survives the restore")
            check(obs["facts"]["run_status"] == "terminal_success",
                  "RR-002 the settled run status survives the restore")
            check(obs["cas"]["ok"] is True and obs["cas"]["verified"] == 3 + 1,
                  "RR-002 every exact R2 chunk of the restored runs verifies")
            missing = {
                e["effect_id"] for e in trusted[run_a]["effects"]
            } - {
                e["effect_id"] for e in _effect_facts(bootstrap, run_a)
            }
            check(missing == set(), "RR-002 the same-point restore loses no effect row")
            check(int(obs["report"]["not_sent_claims"]) == 0,
                  "RR-002 no row is judged not-sent (not_sent_claims=0)")
            check(all(_classify_effect(e, True) != "not_sent_claim"
                      for e in _effect_facts(bootstrap, run_a)),
                  "RR-002 restored dispatches are never re-classified as not-sent")
            check(now_open(obs) is False,
                  "RR-002 dispatch stays closed until the five-item reconciliation is recorded")
            check(counts_a0["ready_claimed"] == 0,
                  "RR-002 the restored run has no undetermined ready/claimed dispatch")
            _record_vector(
                "RR-002", run_label="run_a", restore_method=restore_method, epoch_id=epoch_id,
                entries_before=3, entries_after=int(obs["facts"]["entries"]),
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=obs["facts"]["marker"],
                dispatch_open=now_open(obs), not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=(
                    counts_a0["ready_claimed"] - pre_restore_counts[run_a]["ready_claimed"]
                ),
                quarantine_count=quarantine_count(obs, None),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_a0["attempt_sum"] - pre_restore_counts[run_a]["attempt_sum"],
                checklist=obs["items"],
                note="same-point cold copy; no PITR; absence is never not-sent",
                extra={
                    "scope": "same_point_cold_copy",
                    "older_point_restore": "not_run: pitr_unavailable",
                    "missing_row_scenario": (
                        "not_run: no_missing_row_constructed "
                        "(a same-point copy loses no row; the boundary classifier never emits not_sent"
                        " for the restored rows)"
                    ),
                },
            )

            # ---------------------------------------------------------------
            # RR-001: same-generation crash re-read + boundary classification
            # ---------------------------------------------------------------
            obs = observe()
            page1 = obs["page"]
            check([chunk.text for chunk in page1.chunks] == list(TEXT),
                  "RR-001 the restored reader returns the same committed text")
            check([chunk.global_seq for chunk in page1.chunks]
                  == [e["global_seq"] for e in trusted[run_a]["entries"]],
                  "RR-001 the restored reader returns the same entry sequence")
            check(page1.terminal_global_seq == obs["facts"]["marker"],
                  "RR-001 the reader sees the restored terminal marker")
            page_receipt = page1.to_wire()
            reread = reader.read(principal, cursor=stream_cursor.decode_cursor(page1.cursor_token))
            check(reread.chunks == (), "RR-001 the same cursor re-reads zero entries")
            check(reread.tail_state == "terminal",
                  "RR-001 the same cursor reaches the terminal tail")
            check(reread.terminal_global_seq == obs["facts"]["marker"],
                  "RR-001 the re-read terminal marker is unchanged")
            check(reread.after_global_seq == reread.high_watermark,
                  "RR-001 the empty re-read advances only to the proven high watermark")
            check(reread.after_global_seq == page_receipt["high_watermark"],
                  "RR-001 the re-read never passes the restored high watermark")
            check(reread.after_global_seq == obs["facts"]["marker"],
                  "RR-001 the re-read lands exactly on the restored terminal marker")
            counts_a1 = _dispatch_counts(bootstrap, run_a)
            check(counts_a1["chunk_events"] == 3, "RR-001 the restored run still has three chunks")
            check(counts_a1["attempt_sum"] == 1, "RR-001 the restored run keeps one claim attempt")
            check(counts_a1["producer_next_seq"] == 4,
                  "RR-001 the restored producer watermark is unchanged")
            ready_b = _effect_facts(bootstrap, run_b)[0]
            claimed_2 = _effect_facts(bootstrap, run_2)[0]
            owner_b = obs["owners"][run_b]
            owner_2 = obs["owners"][run_2]
            check(ready_b["status"] == "ready" and ready_b["attempt"] == 0,
                  "RR-001 run b is a real dispatch with no claim boundary")
            check(bool(owner_b["ok"]) is True and owner_b["stream"] is None,
                  "RR-001 run b has no stream producer boundary at all")
            check(_classify_effect(ready_b, bool(owner_b["ok"])) == "same_generation_retryable",
                  "RR-001 a no-boundary dispatch follows the same-generation rule")
            check(claimed_2["status"] == "claimed" and claimed_2["attempt"] == 2,
                  "RR-001 run 2 carries a real crossed claim boundary")
            check(bool(owner_2["ok"]) is False,
                  "RR-001 the restored ledger shows the discontinuous owner generation")
            check(_classify_effect(claimed_2, bool(owner_2["ok"])) == "unknown_quarantine",
                  "RR-001 a crossed boundary is quarantined, never not-sent")
            check(_classify_effect(claimed_2, bool(owner_2["ok"])) != "not_sent_claim",
                  "RR-001 no classification emits a not-sent claim")
            _record_vector(
                "RR-001", run_label="run_a", restore_method=restore_method, epoch_id=epoch_id,
                entries_before=3, entries_after=int(obs["facts"]["entries"]),
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=obs["facts"]["marker"],
                dispatch_open=now_open(obs), not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=counts_a1["ready_claimed"] - counts_a0["ready_claimed"],
                quarantine_count=quarantine_count(obs, None),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_a1["attempt_sum"] - counts_a0["attempt_sum"],
                checklist=obs["items"],
                note="same-generation re-read; no-boundary retryable; crossed boundary quarantined",
            )

            # ---------------------------------------------------------------
            # F2-RR-POS-001: same-generation positive re-read
            # ---------------------------------------------------------------
            obs = observe()
            counts_before_pos = _dispatch_counts(bootstrap, run_a)
            again = reader.read(principal, limit=64)
            counts_after_pos = _dispatch_counts(bootstrap, run_a)
            check([chunk.text for chunk in again.chunks] == list(TEXT),
                  "POS-001 the same generation re-read returns the same text")
            check([chunk.global_seq for chunk in again.chunks]
                  == [chunk.global_seq for chunk in obs["page"].chunks],
                  "POS-001 the same generation re-read returns the same entries")
            check(counts_after_pos["chunk_events"] - counts_before_pos["chunk_events"] == 0,
                  "POS-001 entries_delta is zero")
            check(counts_after_pos["attempt_sum"] - counts_before_pos["attempt_sum"] == 0,
                  "POS-001 new_attempts is zero")
            check(counts_after_pos["producer_next_seq"]
                  - counts_before_pos["producer_next_seq"] == 0,
                  "POS-001 the producer watermark does not move")
            check(again.cursor_token == obs["page"].cursor_token,
                  "POS-001 the receipt cursor is byte-identical")
            _record_vector(
                "F2-RR-POS-001", run_label="run_a", restore_method=restore_method,
                epoch_id=epoch_id, entries_before=counts_before_pos["chunk_events"],
                entries_after=counts_after_pos["chunk_events"],
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=obs["facts"]["marker"],
                dispatch_open=now_open(obs), not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=(
                    counts_after_pos["ready_claimed"] - counts_before_pos["ready_claimed"]
                ),
                quarantine_count=quarantine_count(obs, None),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_after_pos["attempt_sum"] - counts_before_pos["attempt_sum"],
                checklist=obs["items"], note="positive same-generation re-read",
            )

            # ---------------------------------------------------------------
            # RR-007: projection loss does not move authority or cursor
            # ---------------------------------------------------------------
            obs = observe()
            projections = _projection_counts(bootstrap, run_a)
            check(projections["run_projection"] == 0,
                  "RR-007 the disposable run projection is absent after restore")
            check(projections["event_projection"] == 0,
                  "RR-007 the disposable event projection is absent after restore")
            check(projections["outbox_messages"] == 0
                  and projections["projection_checkpoints"] == 0,
                  "RR-007 the disposable projection surfaces hold no restore evidence")
            check(obs["facts"]["model_final_rows"] == 0,
                  "RR-007 no final-only projection row exists for the complete prefix")
            check("v29_obs" not in SQL_STREAM_PAGE,
                  "RR-007 the reader never reads the disposable projection schema")
            rebuilt = []
            for entry in obs["entries"]:
                rebuilt.append(
                    store_a.read(
                        str(entry["payload_ref"]),
                        int(entry["payload_index"]["cas_offset"]) if entry["payload_index"] else 0,
                        int(entry["event_byte_length"] or entry["byte_length"]),
                    )
                )
            check(b"".join(rebuilt).decode("utf-8") == FINAL_TEXT,
                  "RR-007 the authority events/entries rebuild the exact text")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM v29_obs.event_projection WHERE entity_id=%s::uuid", (run_a,)
                )
                deleted_events = cursor.rowcount
                cursor.execute(
                    "DELETE FROM v29_obs.run_projection WHERE run_id=%s::uuid", (run_a,)
                )
                deleted_runs = cursor.rowcount
            bootstrap.commit()
            check(deleted_events == 0 and deleted_runs == 0,
                  "RR-007 deleting the absent projection removes no authority row")
            counts_7_before = _dispatch_counts(bootstrap, run_a)
            after_delete = reader.read(principal, limit=64)
            counts_7_after = _dispatch_counts(bootstrap, run_a)
            check([chunk.text for chunk in after_delete.chunks] == list(TEXT),
                  "RR-007 projection loss leaves the committed text unchanged")
            check(after_delete.cursor_token == obs["page"].cursor_token,
                  "RR-007 projection loss leaves the cursor evidence unchanged")
            check(after_delete.terminal_global_seq == obs["facts"]["marker"],
                  "RR-007 projection loss leaves the terminal marker unchanged")
            _record_vector(
                "RR-007", run_label="run_a", restore_method=restore_method, epoch_id=epoch_id,
                entries_before=3, entries_after=int(obs["facts"]["entries"]),
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=obs["facts"]["marker"],
                dispatch_open=now_open(obs), not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=counts_7_after["ready_claimed"] - counts_7_before["ready_claimed"],
                quarantine_count=quarantine_count(obs, None),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_7_after["attempt_sum"] - counts_7_before["attempt_sum"],
                checklist=obs["items"],
                note="R4 projection absent; events/entries + exact R2 bytes are the only source",
            )

            # ---------------------------------------------------------------
            # RR-006: an unfinished restore epoch keeps dispatch closed
            # ---------------------------------------------------------------
            obs = observe()
            counts_6_before = _dispatch_counts(bootstrap, run_a)
            pending = gate.pending(obs["items"])
            check(gate.recorded is False,
                  "RR-006 no epoch reconciliation has been recorded yet")
            check(now_open(obs) is False,
                  "RR-006 dispatch stays closed for the unfinished epoch")
            check(gate.dispatch_open(obs["items"]) is False,
                  "RR-006 an unfinished checklist cannot open dispatch")
            check(pending == ["owner_generation", "dispatch_classification"],
                  "RR-006 the operator-visible checklist names the pending items")
            check(obs["items"]["owner_generation"] is False,
                  "RR-006 the owner generation is really unreconciled")
            check(obs["owners"][run_2]["ok"] is False
                  and obs["owners"][run_2]["stream"]["claim_attempt"] == 1,
                  "RR-006 the new claim generation has not taken the stream over")
            check(obs["items"]["dispatch_classification"] is False,
                  "RR-006 the new claim is really unclassified")
            check(len(obs["report"]["unclassified"]) == 1,
                  "RR-006 exactly one dispatch is unclassified")
            check(obs["items"]["pg_restore_point"] is True
                  and obs["items"]["entry_watermark"] is True
                  and obs["items"]["cas_manifest"] is True,
                  "RR-006 the restored PG/watermark/CAS items really are satisfied")
            status = gate.status(obs["items"])
            check(status["reconciled"] is False and status["recorded"] is False,
                  "RR-006 the operator-visible epoch status is unreconciled")
            check(status["pending"] == pending,
                  "RR-006 the epoch status exposes the pending checklist items")
            check(status["restore_epoch_id"] == epoch_id,
                  "RR-006 the epoch status carries the real restore epoch id")
            counts_6_after = _dispatch_counts(bootstrap, run_a)
            _record_vector(
                "RR-006", run_label="run_a", restore_method=restore_method, epoch_id=epoch_id,
                entries_before=counts_6_before["chunk_events"],
                entries_after=counts_6_after["chunk_events"],
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=obs["facts"]["marker"],
                dispatch_open=now_open(obs),
                not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=counts_6_after["ready_claimed"] - counts_6_before["ready_claimed"],
                quarantine_count=quarantine_count(obs, None),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_6_after["attempt_sum"] - counts_6_before["attempt_sum"],
                checklist=obs["items"],
                note="unfinished epoch over real observations; gate state machine, not production",
            )

            # ---------------------------------------------------------------
            # RR-005: discontinuous owner generation must not dispatch
            # ---------------------------------------------------------------
            obs = observe()
            counts_2_before = _dispatch_counts(bootstrap, run_2)
            check(bool(obs["owners"][run_2]["ok"]) is False,
                  "RR-005 the restored owner generation is discontinuous")
            check(obs["owners"][run_2]["effect"]["attempt"] == 2,
                  "RR-005 the restored effect carries the new claim generation")
            check(obs["owners"][run_2]["stream"]["claim_attempt"] == 1,
                  "RR-005 the restored stream producer still records generation 1")
            check(now_open(obs) is False,
                  "RR-005 dispatch is closed while the owner generation is discontinuous")
            stored_2b = store_2.put(TEXT2[1], run_id=run_2)
            ref_2b = {"sha256": stored_2b.sha256, "byte_length": stored_2b.byte_length}
            refused = mt._append(
                runtime, producer_2a.request(delta_index=2, payload_ref=ref_2b)
            )
            check(refused.conflict,
                  "RR-005 the old owner generation is refused by the append seam: "
                  f"{refused.disposition}")
            counts_2_refused = _dispatch_counts(bootstrap, run_2)
            check(counts_2_refused["chunk_events"] == counts_2_before["chunk_events"],
                  "RR-005 the refused dispatch appends no entry")
            check(counts_2_refused["producer_next_seq"] == counts_2_before["producer_next_seq"],
                  "RR-005 the refused dispatch does not move the producer watermark")
            check(now_open(observe()) is False,
                  "RR-005 the refusal does not open dispatch")
            # A new claim generation opens its own producer incantation; the
            # real seam starts every new producer at sequence 1 (step 29's
            # producer-scoped gap rule) and records the generation on the row.
            takeover = mt._append(
                runtime, producer_2b.request(delta_index=1, payload_ref=ref_2b)
            )
            check(takeover.committed,
                  f"RR-005 the new owner generation takes the stream over: {takeover.disposition}")
            counts_2_after = _dispatch_counts(bootstrap, run_2)
            owner_after = _owner_generation(bootstrap, run_2)
            obs = observe()
            check(owner_after["ok"] is True, "RR-005 the takeover reconciles the owner generation")
            check(owner_after["stream"]["claim_attempt"] == 2
                  and owner_after["stream"]["claim_fence"] == 2,
                  "RR-005 the stream producer now records generation 2")
            check(counts_2_after["chunk_events"] - counts_2_before["chunk_events"] == 1,
                  "RR-005 the takeover appends exactly one entry")
            check(_effect_facts(bootstrap, run_2)[0]["attempt"] == 2,
                  "RR-005 the takeover does not re-claim the effect")
            check(gate.pending(obs["items"]) == [],
                  "RR-005 the takeover clears the epoch's pending owner/classification items")
            check(now_open(obs) is False,
                  "RR-005 the cleared items alone cannot open an unrecorded epoch")
            _record_vector(
                "RR-005", run_label="run_2", restore_method=restore_method, epoch_id=epoch_id,
                entries_before=counts_2_before["chunk_events"],
                entries_after=counts_2_after["chunk_events"],
                marker_before=trusted[run_2]["facts"]["marker"],
                marker_after=_run_facts(bootstrap, run_2)["marker"],
                dispatch_open=now_open(obs), not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=counts_2_after["ready_claimed"] - counts_2_before["ready_claimed"],
                quarantine_count=quarantine_count(obs, None),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_2_after["attempt_sum"] - counts_2_before["attempt_sum"],
                append_delta=counts_2_after["chunk_events"] - counts_2_before["chunk_events"],
                checklist=obs["items"],
                note="claim attempt 1->2; the old generation is refused until explicit takeover",
            )

            # ---------------------------------------------------------------
            # F2-RR-POS-002: trusted root + five-item reconciliation reopens
            # ---------------------------------------------------------------
            obs = observe()
            counts_8_before = _dispatch_counts(bootstrap, run_a)
            check(_trusted_root(bootstrap, run_a) == trusted[run_a],
                  "POS-002 the trusted root still matches the restored ledger")
            check(len(obs["items"]) == 5 and all(obs["items"].values()),
                  "POS-002 all five reconciliation items are satisfied")
            check(obs["cas"]["ok"] is True and obs["cas"]["verified"] == 5,
                  "POS-002 the CAS manifest verifies every current chunk")
            check(obs["owners"][run_a]["ok"] is True
                  and obs["owners"][run_2]["ok"] is True
                  and obs["owners"][run_b]["ok"] is True,
                  "POS-002 every owner generation is continuous or explicitly taken over")
            check(int(obs["report"]["not_sent_claims"]) == 0,
                  "POS-002 no dispatch is classified not-sent")
            check(now_open(obs) is False,
                  "POS-002 dispatch is still closed before the reconciliation is recorded")
            gate.record(obs["items"])
            reopen_epoch_id = gate.epoch_id
            check(gate.dispatch_open(obs["items"]) is True,
                  "POS-002 dispatch opens only after the five items are recorded")
            check(gate.recorded is True and gate.status(obs["items"])["reconciled"] is True,
                  "POS-002 the epoch is recorded as reconciled")
            check(_digest(_trusted_root(bootstrap, run_a)) ==
                  _digest(trusted[run_a]), "POS-002 the trusted root digest is stable")
            counts_8_after = _dispatch_counts(bootstrap, run_a)
            _record_vector(
                "F2-RR-POS-002", run_label="run_a", restore_method=restore_method,
                epoch_id=epoch_id, entries_before=3, entries_after=int(obs["facts"]["entries"]),
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=obs["facts"]["marker"],
                dispatch_open=True, not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=counts_8_after["ready_claimed"] - counts_8_before["ready_claimed"],
                quarantine_count=quarantine_count(obs, None),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_8_after["attempt_sum"] - counts_8_before["attempt_sum"],
                checklist=gate.items,
                note="trusted root + five-item reconciliation recorded before reopen",
            )

            # ---------------------------------------------------------------
            # RR-003: high-watermark gap (truncated R2 bytes)
            # ---------------------------------------------------------------
            obs = observe()
            counts_3_before = _dispatch_counts(bootstrap, run_a)
            original_2 = paths_a[1].read_bytes()
            check(len(original_2) > 2, "RR-003 the chunk under test has real bytes")
            paths_a[1].write_bytes(original_2[:2])
            gap = reader.read(principal, limit=64)
            check([chunk.text for chunk in gap.chunks] == [TEXT[0]],
                  "RR-003 only the prefix before the bad entry is readable")
            check(gap.stop_reason in {"payload_unavailable", "payload_quarantine"},
                  "RR-003 the short R2 bytes stop the page")
            check(gap.stop_reason in STOP_REASONS,
                  "RR-003 the stop reason is a frozen STOP_REASONS member")
            check({"payload_unavailable", "payload_quarantine"} <= STOP_REASONS,
                  "RR-003 both quarantine reasons are frozen STOP_REASONS members")
            check(gap.tail_state == "paused", "RR-003 a quarantine stop is never terminal")
            check(gap.final is None, "RR-003 no synthetic final frame is fabricated")
            check(gap.after_global_seq == gap.chunks[-1].global_seq,
                  "RR-003 the cursor stops at the last good entry")
            check("".join(chunk.text for chunk in gap.chunks) != FINAL_TEXT,
                  "RR-003 no missing bytes are synthesised")
            counts_3_after = _dispatch_counts(bootstrap, run_a)
            check(counts_3_after["chunk_events"] == counts_3_before["chunk_events"],
                  "RR-003 the quarantine performs zero appends")
            check(counts_3_after["attempt_sum"] == counts_3_before["attempt_sum"],
                  "RR-003 the quarantine performs zero resend attempts")
            check(counts_3_after["producer_next_seq"] == counts_3_before["producer_next_seq"],
                  "RR-003 the producer watermark does not move")
            obs = observe()
            check(obs["items"]["cas_manifest"] is False,
                  "RR-003 the CAS manifest no longer reconciles")
            check(now_open(obs) is False,
                  "RR-003 a damaged CAS manifest re-closes dispatch")
            paths_a[1].write_bytes(original_2)
            check(hashlib.sha256(paths_a[1].read_bytes()).hexdigest()
                  == str(trusted[run_a]["entries"][1]["digest"]),
                  "RR-003 the operator repair restores the exact chunk bytes")
            repaired = reader.read(principal, limit=64)
            check([chunk.text for chunk in repaired.chunks] == list(TEXT),
                  "RR-003 the repaired bytes read back exactly")
            check(obs["items"]["entry_watermark"] is True,
                  "RR-003 the entry watermark evidence was never rewritten")
            _record_vector(
                "RR-003", run_label="run_a", restore_method=restore_method, epoch_id=epoch_id,
                entries_before=counts_3_before["chunk_events"],
                entries_after=counts_3_after["chunk_events"],
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=_run_facts(bootstrap, run_a)["marker"],
                dispatch_open=now_open(obs),
                not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=counts_3_after["ready_claimed"] - counts_3_before["ready_claimed"],
                quarantine_count=quarantine_count(obs, gap.stop_reason),
                debt_ids=[d["debt_id"] for d in obs["debts"]],
                resends=counts_3_after["attempt_sum"] - counts_3_before["attempt_sum"],
                stop_reason=gap.stop_reason,
                checklist=obs["items"],
                note="truncated R2 chunk; fail-closed prefix; zero resend",
                extra={
                    "cas_surface": "run_stream_payloads R2 text chunk (stream lane)",
                    "external_response_cas": "not_run: external_response_cas_not_exercised",
                    "debt_source": (
                        "restore-drill operator INSERT into v29_cordis.debts; no production"
                        " delivery-debt writer seam exists in this profile"
                    ),
                },
            )

            # ---------------------------------------------------------------
            # RR-004: lost external response bytes keep the published outcome
            # ---------------------------------------------------------------
            obs = observe()
            effects_before = _effect_facts(bootstrap, run_a)
            counts_4_before = _dispatch_counts(bootstrap, run_a)
            missing_digest = str(trusted[run_a]["entries"][2]["digest"])
            paths_a[2].unlink()
            check(not paths_a[2].exists(), "RR-004 the third R2 chunk is really gone")
            lost = reader.read(principal, limit=64)
            check([chunk.text for chunk in lost.chunks] == [TEXT[0], TEXT[1]],
                  "RR-004 the reader stops before the entry whose bytes are gone")
            check(lost.stop_reason in {"payload_unavailable", "payload_quarantine"},
                  "RR-004 the missing bytes stop the page")
            check(lost.final is None, "RR-004 the missing bytes fabricate no final frame")
            effects_after = _effect_facts(bootstrap, run_a)
            check(effects_after == effects_before,
                  "RR-004 the published outcome rows are unchanged")
            check(effects_after[0]["status"] == "succeeded",
                  "RR-004 the settled effect stays succeeded")
            check(effects_after[0]["outcome_digest"]
                  == trusted[run_a]["effects"][0]["outcome_digest"],
                  "RR-004 the published outcome digest is preserved")
            check(effects_after[0]["outcome_text"] == FINAL_TEXT,
                  "RR-004 the published outcome keeps the exact external text")
            # The restore drill records the quarantine in the existing debt
            # ledger as the operator.  No delivery-debt writer seam exists
            # (step 20 only records cleanup debt for an episode-owned effect),
            # and design §6 requires the operator to record the quarantine/debt
            # list before a restore can be called complete.
            quarantine_debt = str(uuid.uuid4())
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_cordis.debts(debt_id,kind,state,principal,run_id,effect_id,"
                    "evidence_ref,reason_code) VALUES "
                    "(%s::uuid,'delivery','open',%s,%s::uuid,%s::uuid,%s,'payload_unavailable')",
                    (
                        quarantine_debt,
                        world.runtime_login,
                        run_a,
                        effects_after[0]["effect_id"],
                        "sha256:" + missing_digest,
                    ),
                )
            bootstrap.commit()
            debts_after = _open_debts(bootstrap, run_a)
            check(any(debt["debt_id"] == quarantine_debt for debt in debts_after),
                  "RR-004 an open quarantine debt is appended")
            check([debt["reason_code"] for debt in debts_after
                   if debt["debt_id"] == quarantine_debt] == ["payload_unavailable"],
                  "RR-004 the quarantine debt records the payload reason")
            check([debt["effect_id"] for debt in debts_after
                   if debt["debt_id"] == quarantine_debt] == [effects_after[0]["effect_id"]],
                  "RR-004 the quarantine debt is bound to the published effect")
            quarantined = reader.read(principal, limit=64)
            check(quarantined.tail_state == "paused",
                  "RR-004 the quarantined stream stays paused")
            check(quarantined.debt_summary.get("delivery") == 1,
                  "RR-004 the reader reports the open delivery debt")
            check([chunk.text for chunk in quarantined.chunks] == [TEXT[0], TEXT[1]],
                  "RR-004 the debt does not fabricate the missing text")
            counts_4_after = _dispatch_counts(bootstrap, run_a)
            check(counts_4_after["chunk_events"] == counts_4_before["chunk_events"],
                  "RR-004 the missing bytes cause zero resends")
            check(counts_4_after["attempt_sum"] == counts_4_before["attempt_sum"],
                  "RR-004 the missing bytes cause zero new attempts")
            check(counts_4_after["effects"] == counts_4_before["effects"],
                  "RR-004 the missing bytes create no replacement dispatch")
            obs = observe()
            check(obs["items"]["cas_manifest"] is False,
                  "RR-004 the CAS manifest is honestly unreconciled")
            check(now_open(obs) is False,
                  "RR-004 a lost external byte keeps a new dispatch closed")
            _record_vector(
                "RR-004", run_label="run_a", restore_method=restore_method, epoch_id=epoch_id,
                entries_before=counts_4_before["chunk_events"],
                entries_after=counts_4_after["chunk_events"],
                marker_before=trusted[run_a]["facts"]["marker"],
                marker_after=_run_facts(bootstrap, run_a)["marker"],
                dispatch_open=now_open(obs),
                not_sent_claims=int(obs["report"]["not_sent_claims"]),
                new_dispatches=counts_4_after["ready_claimed"] - counts_4_before["ready_claimed"],
                quarantine_count=quarantine_count(obs, lost.stop_reason),
                debt_ids=[d["debt_id"] for d in debts_after],
                resends=counts_4_after["attempt_sum"] - counts_4_before["attempt_sum"],
                stop_reason=lost.stop_reason,
                checklist=obs["items"],
                note="published outcome preserved; debt/quarantine appended; zero resend",
            )

            observations["final"] = {
                "dispatch_counts": {
                    label: _dispatch_counts(bootstrap, run)
                    for label, run in (("run_a", run_a), ("run_2", run_2), ("run_b", run_b))
                },
                "items": {key: bool(obs["items"][key]) for key in CHECKLIST_KEYS},
                "pending": gate.pending(obs["items"]),
                "cas_failure": obs["cas"]["failure"],
                "quarantine_debt_ids": [d["debt_id"] for d in debts_after
                                        if d["reason_code"] == "payload_unavailable"],
            }
        finally:
            runtime.close()
            bootstrap.close()

    check(migrations._cleanup_proof_ok(cluster.cleanup_proof),
          "the restore scratch cluster cleanup proof")

    shutil.rmtree(store_root, ignore_errors=True)
    check(not store_root.exists(), "the restore payload store is removed")

    ordered = [VECTORS_BY_ID[key] for key in VECTOR_ORDER if key in VECTORS_BY_ID]
    for key in VECTOR_ORDER:
        check(key in VECTORS_BY_ID, f"vector {key} produced evidence")
    check(len(ordered) == 9, "the matrix covers nine vectors")
    check(all(vector["restore_method"] == "cold_copy" for vector in ordered),
          "every vector reports restore_method=cold_copy")
    check(all(vector["verdict"] == "pass" for vector in ordered),
          "every vector records a pass verdict")
    summary = {
        "schema": "v29-g8f-restore-matrix/v1",
        "restore_method": restore_method,
        "pitr": PITR_STATUS,
        "restore_epoch_id": epoch_id,
        "reopened_epoch_id": reopen_epoch_id,
        "trusted_root_digest": trusted_digest,
        "vector_count": len(ordered),
        "cases": CASES,
        "final_epoch": observations.get("final", {}),
        "quarantine_count_rule": (
            "open debts for the vector's run with a quarantine reason_code "
            "plus one when that vector's read stops in {payload_unavailable,payload_quarantine}"
        ),
        "vectors": ordered,
    }
    final_items = observations.get("final", {}).get("items", {})
    summary["dispatch_open_at_reopen"] = bool(
        VECTORS_BY_ID["F2-RR-POS-002"]["dispatch_open"]
    )
    summary["dispatch_open_final"] = bool(
        gate.recorded and all(bool(final_items.get(key)) for key in CHECKLIST_KEYS)
    )
    summary["dispatch_open_final_reason"] = (
        "RR-003/RR-004 intentionally damage R2 bytes after the positive reopen, so a "
        "fresh epoch correctly keeps dispatch closed until the CAS manifest reconciles"
    )
    print(f"restore_method={restore_method} pitr={PITR_STATUS} "
          f"vectors={len(ordered)} cases={CASES}")
    print(json.dumps(summary, sort_keys=True, separators=(",", ":")))
    print(f"[passed] v29 g8f restore matrix; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g8f restore matrix; cases={CASES}; live=true", file=sys.stderr)
        raise
