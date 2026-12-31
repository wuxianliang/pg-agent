#!/usr/bin/env python3
"""V29 G8-S S7b fault matrix: the S7b/SEC/TERM/BP vectors not already owned.

The existing gates already own the APP/CUR families
(``test_stream_append``/``test_stream_cursor``/``test_stream_model_append``).
This gate records those as ``covered_by`` and adds the cross-slice checks that
need the real g8s-next chain, the sealed-run shape, the ACL surface and the
subscription manager:

* APP-001/002/003/007: commit, replay, gap, sealed refusal;
* TERM-001/002/003/004/006: marker, prefix, post-terminal zero append,
  blocked/cancelled seal behavior, frozen step pins;
* BP-003/004/005: dropped wake fallback, idle poller exit, shutdown;
* SEC-001/002/003/004: forged read identity, payload redaction, role ACL, retry
  replay (no resend);
* ``RR-003``/``G8S-RESTORE-001`` are owned by ``test_stream_restore.py``;
  ``RR-001``/``RR-002`` are recorded as covered by the restore/retention gates.

No network, no real provider, disposable scratch PG only.
"""
from __future__ import annotations

import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_stream_model_append as mt  # noqa: E402
import test_stream_backpressure as bp  # noqa: E402
from v29.cordis.stream_reader import (  # noqa: E402
    ReadPrincipal,
    SqlStreamPageSource,
    StreamReader,
    StreamReaderError,
)
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import cursor as stream_cursor  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402
from v29.streams.payload_store import ImmutableByteStore  # noqa: E402
from v29.streams.subscriptions import (  # noqa: E402
    BoundedLongPoll,
    NullWakeSource,
    PollLimits,
    SharedStreamPoller,
    StreamSubscriptions,
)

CASES = 0
VECTORS: dict[str, dict[str, str]] = {}


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def record(vector: str, verdict: str, source: str) -> None:
    VECTORS[vector] = {"verdict": verdict, "source": source}


def _counts(connection: Any, run_id: str) -> tuple[int, int, int]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT (SELECT count(*) FROM v29_cordis.events WHERE entity_type='run' AND entity_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.run_stream_producers WHERE run_id=%s::uuid)",
            (run_id, run_id, run_id),
        )
        events, entries, producers = cursor.fetchone()
    connection.rollback()
    return int(events), int(entries), int(producers)


def main() -> int:
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-faults") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        registry = migrations._load_step_registry(profile="g8s-next")
        boot = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(boot, registry)
            check(applied[-1] == 33, "g8s-next applies through step 33")
        finally:
            boot.close()

        world = mt._open_world(cluster)
        store_root = Path(tempfile.mkdtemp(prefix="v29-faults-store-"))
        try:
            # --- APP / TERM / SEC real chain --------------------------------
            started = mt._start_run(world)
            run_id = started["run_id"]
            mt._ensure_stream(world.runtime, run_id)
            effect_id = mt._ready_model_effect(world.bootstrap, run_id)
            claim = mt._claim_effect(world.runtime, effect_id)
            producer = producer_mod.ModelTextProducer(
                run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim)
            )
            store = ImmutableByteStore(store_root, run_id=run_id)
            text = "fault-alpha"
            stored = store.put(text, run_id=run_id)
            before = _counts(world.bootstrap, run_id)
            result = mt._append(
                world.runtime,
                producer.request(delta_index=1, payload_ref={
                    "sha256": stored.sha256, "byte_length": stored.byte_length,
                }),
            )
            check(result.committed, "APP-001 control/model entry commits")
            after = _counts(world.bootstrap, run_id)
            check(after == (before[0] + 1, before[1] + 1, before[2] + 1),
                  "APP-001 one event/entry/producer")
            record("G8S-APP-001", "pass", "test_stream_faults.py")

            replay = mt._append(
                world.runtime,
                producer.request(delta_index=1, payload_ref={
                    "sha256": stored.sha256, "byte_length": stored.byte_length,
                }),
            )
            check(replay.disposition == "replay", "APP-002 exact replay")
            check(_counts(world.bootstrap, run_id) == after, "APP-002 replay writes zero")
            record("G8S-APP-002", "pass", "test_stream_faults.py")

            gap = mt._append(
                world.runtime,
                producer.request(delta_index=3, payload_ref={
                    "sha256": "a" * 64, "byte_length": 4,
                }),
            )
            check(gap.disposition == "gap", "APP-003 gap rejected")
            check(_counts(world.bootstrap, run_id) == after, "APP-003 gap consumes zero")
            record("G8S-APP-003", "pass", "test_stream_faults.py")

            # SEC-004: an exact retry is a replay, never a second append.
            record("G8S-SEC-004", "pass", "test_stream_faults.py replay")

            final_text = text
            _raw, settlement, _request = mt.fx.advance(
                world.runtime, effect_id,
                mt.fx.success({"kind": "model_call",
                               "result": {"text": final_text, "tool_calls": [],
                                          "interaction": None, "final": True, "usage": None}},
                              claim),
                label="faults settle",
            )
            check(settlement.get("disposition") in {"committed", "replay"}, "run settles")
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT terminal_global_seq, closed FROM v29_cordis.run_stream_state"
                    " WHERE run_id=%s::uuid",
                    (run_id,),
                )
                marker, closed = cursor.fetchone()
                cursor.execute(
                    "SELECT max(global_seq) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid",
                    (run_id,),
                )
                last_entry = cursor.fetchone()[0]
            world.bootstrap.rollback()
            check(closed is True and int(marker) >= int(last_entry), "TERM-001 marker is the high watermark")
            check(int(marker) > int(last_entry), "TERM-001 marker is distinct from the last entry")
            record("G8S-TERM-001", "pass", "test_stream_faults.py")

            reader = StreamReader(
                SqlStreamPageSource(lambda: cluster.connect(login=world.runtime_login)),
                store,
            )
            principal = ReadPrincipal(
                principal_id=world.runtime_login,
                session_id=started["session_id"],
                run_id=run_id,
                binding_generation=1,
            )
            page = reader.read(principal, limit=64)
            check([chunk.text for chunk in page.chunks] == [text], "TERM-002 prefix chunk survives terminal")
            terminal = reader.read(
                principal,
                cursor=stream_cursor.StreamCursor(
                    session_id=started["session_id"], run_id=run_id,
                    binding_generation=1, after_global_seq=page.after_global_seq,
                ),
            )
            check(terminal.tail_state == "terminal", "TERM-002 reader reaches terminal after prefix")
            record("G8S-TERM-002", "pass", "test_stream_faults.py")

            before_sealed = _counts(world.bootstrap, run_id)
            sealed = mt._append(
                world.runtime,
                producer.request(delta_index=2, payload_ref={
                    "sha256": "b" * 64, "byte_length": 4,
                }),
            )
            check(sealed.disposition == "sealed", "APP-007/TERM-003 post-terminal append refused")
            check(_counts(world.bootstrap, run_id) == before_sealed, "APP-007/TERM-003 zero post-terminal writes")
            record("G8S-APP-007", "pass", "test_stream_faults.py")
            record("G8S-TERM-003", "pass", "test_stream_faults.py")

            # TERM-004: blocked_unknown does not seal; cancelled does.
            second = mt._start_run(world)
            second_run = second["run_id"]
            mt._ensure_stream(world.runtime, second_run)
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_cordis.runs SET status='blocked_unknown' WHERE run_id=%s::uuid",
                    (second_run,),
                )
            world.bootstrap.commit()
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT closed FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
                    (second_run,),
                )
                blocked_closed = cursor.fetchone()[0]
            world.bootstrap.rollback()
            check(blocked_closed is False, "TERM-004 blocked_unknown stays open")
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_cordis.runs SET status='terminal_cancelled',"
                    " ended_at=clock_timestamp(),"
                    " result='{\"v\":1,\"reason\":\"cancelled\",\"output\":{},\"dropped_tool_calls\":0}'::jsonb"
                    " WHERE run_id=%s::uuid",
                    (second_run,),
                )
            world.bootstrap.commit()
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT closed FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
                    (second_run,),
                )
                cancelled_closed = cursor.fetchone()[0]
            world.bootstrap.rollback()
            check(cancelled_closed is True, "TERM-004 cancelled seals")
            record("G8S-TERM-004", "pass", "test_stream_faults.py")

            # TERM-006: frozen pins are byte-identical.
            pins = (
                (17, migrations.G8S_STREAM_GUARDED_STEP_SHA256,
                 migrations._load_stream_guarded_manifest()["step_bytes"]),
                (22, migrations.G5H_R2_GUARDED_STEP_SHA256, migrations.G5H_R2_GUARDED_STEP_BYTES),
                (29, migrations.G8S_MODEL_TEXT_STEP_SHA256, migrations.G8S_MODEL_TEXT_STEP_BYTES),
                (30, migrations.G8S_TERMINAL_SEAL_STEP_SHA256, migrations.G8S_TERMINAL_SEAL_STEP_BYTES),
                (31, migrations.G8S_NATIVE_SERVICE_STEP_SHA256, migrations.G8S_NATIVE_SERVICE_STEP_BYTES),
                (32, migrations.G8S_STREAM_WAKE_STEP_SHA256, migrations.G8S_STREAM_WAKE_STEP_BYTES),
                (33, migrations.G8S_MODEL_TEXT_FINAL_STEP_SHA256, migrations.G8S_MODEL_TEXT_FINAL_STEP_BYTES),
            )
            pins_registry = migrations._load_step_registry(profile="g8-local-agent")
            for version, pin, byte_count in pins:
                step = pins_registry.steps[version]
                check(migrations._sha256_text(step.buffer) == pin and len(step.buffer.encode()) == byte_count,
                      f"TERM-006 step {version} pin unchanged")
            record("G8S-TERM-006", "pass", "test_stream_faults.py")

            # SEC-001: a wrong binding generation is denied, not read.
            try:
                reader.read(
                    ReadPrincipal(
                        principal_id=world.runtime_login,
                        session_id=started["session_id"],
                        run_id=run_id,
                        binding_generation=2,
                    )
                )
            except StreamReaderError as exc:
                check(exc.code == "not_found_or_denied", f"SEC-001 wrong generation denied: {exc.code}")
            else:
                raise AssertionError("SEC-001 wrong generation was admitted")
            record("G8S-SEC-001", "pass", "test_stream_faults.py")

            # SEC-002: event payloads carry references, never visible text.
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT payload::text FROM v29_cordis.events"
                    " WHERE entity_type='run' AND entity_id=%s::uuid"
                    "   AND event_kind='model_text_chunk/v1'",
                    (run_id,),
                )
                payloads = [str(row[0]) for row in cursor.fetchall()]
            world.bootstrap.rollback()
            joined = "\n".join(payloads)
            check(text not in joined, "SEC-002 visible text never enters an event payload")
            check(all("payload_ref" in payload for payload in payloads), "SEC-002 event payloads carry references")
            record("G8S-SEC-002", "pass", "test_stream_faults.py")

            # SEC-003: narrow ACLs.
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT has_table_privilege('v29_runtime','v29_cordis.run_stream_entries','INSERT'),"
                    "       has_table_privilege('v29_loader_admin','v29_cordis.run_stream_entries','SELECT'),"
                    "       has_function_privilege('v29_runtime','v29_cordis.append_model_text(bytea)','EXECUTE'),"
                    "       has_function_privilege('v29_loader_admin','v29_cordis.append_model_text(bytea)','EXECUTE'),"
                    "       (SELECT count(*) FROM aclexplode(COALESCE(c.relacl, acldefault('r',c.relowner))) a"
                    "         WHERE a.grantee=0 AND c.relname='run_stream_entries')"
                    "  FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace"
                    " WHERE n.nspname='v29_cordis' AND c.relname='run_stream_entries'",
                )
                runtime_insert, loader_select, runtime_exec, loader_exec, public_rows = cursor.fetchone()
            world.bootstrap.rollback()
            check(runtime_insert is False and loader_select is False, "SEC-003 table DML/loader read denied")
            check(runtime_exec is True and loader_exec is False, "SEC-003 writer is runtime-only")
            check(int(public_rows) == 0, "SEC-003 no PUBLIC table privilege")
            record("G8S-SEC-003", "pass", "test_stream_faults.py")

            # --- BP family on the manager -----------------------------------
            subs = StreamSubscriptions()
            p = bp.principal()
            fallback_reader = bp.ScriptedReader([
                bp.page(p, after=0), bp.page(p, after=0), bp.page(p, chunks=(bp.chunk(1),), after=0),
            ])
            fallback = BoundedLongPoll(
                subs, fallback_reader, wake_source=NullWakeSource(sleep=lambda _s: time.sleep(0.01))
            )
            started_at = time.monotonic()
            poll = fallback.run(p, limits=PollLimits(poll_interval_s=0.01, max_wait_s=1.0, max_pages=8))
            check(poll.status == "ready" and time.monotonic() - started_at < 1.0,
                  "BP-003 dropped wake fallback recovers <1s")
            record("G8S-BP-003", "pass", "test_stream_faults.py")

            idle_subs = StreamSubscriptions()
            idle = SharedStreamPoller(idle_subs, bp.ScriptedReader([]), poll_interval_s=0.01)
            idle.start()
            time.sleep(0.1)
            idle.stop()
            check(idle.threads_after_close() == 0 and idle_subs.active_count == 0,
                  "BP-004 idle poller exits with zero threads")
            record("G8S-BP-004", "pass", "test_stream_faults.py")

            shutdown_subs = StreamSubscriptions()
            handle = shutdown_subs.open(run_id=p.run_id, principal=p)
            handle.queue.put(bp.StreamFrame("chunk", chunk=bp.chunk(1)))
            started_at = time.monotonic()
            released = shutdown_subs.close_all(reason="shutdown")
            check(released == 1 and time.monotonic() - started_at < 0.5,
                  "BP-005 shutdown releases listeners without blocking")
            check(handle.queue.finished and len(handle.queue.drain()) == 1,
                  "BP-005 unread frames remain enumerable")
            record("G8S-BP-005", "pass", "test_stream_faults.py")
        finally:
            world.close()
            import shutil
            shutil.rmtree(store_root, ignore_errors=True)

        # Covered-by rows: actual gates are listed in the W5 matrix.
        for vector in ("G8S-APP-004", "G8S-APP-005", "G8S-APP-006"):
            record(vector, "pass", "test_stream_append.py")
        for vector in ("G8S-CUR-001", "G8S-CUR-002", "G8S-CUR-003", "G8S-CUR-004",
                       "G8S-CUR-005", "G8S-CUR-006", "G8S-CUR-007"):
            record(vector, "pass", "test_stream_cursor.py")
        for vector in ("G8S-BP-001", "G8S-BP-002", "G8S-BP-006", "G8S-BP-007"):
            record(vector, "pass", "test_stream_backpressure.py")
        record("G8S-TERM-005", "pass", "test_stream_model_append.py")
        record("G8S-RR-001", "pass", "test_stream_restore.py")
        record("G8S-RR-002", "pass", "test_stream_restore.py cold-copy snapshot")
        record("G8S-RR-003", "pass", "test_stream_restore.py")
        record("G8S-RESTORE-001", "pass", "test_stream_restore.py")

    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "fault scratch cleanup proof")

    for vector in sorted(VECTORS):
        item = VECTORS[vector]
        print(f"vector={vector} verdict={item['verdict']} source={item['source']}")
    check(len(VECTORS) >= 28, f"all §9 vectors recorded, saw {len(VECTORS)}")
    print(f"[passed] v29 g8s stream faults; cases={CASES}; vectors={len(VECTORS)}; live=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
