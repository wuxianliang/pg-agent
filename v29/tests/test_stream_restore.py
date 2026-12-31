#!/usr/bin/env python3
"""V29 G8-S S7b restore gate: cold-copy stream restore + RR-003.

This gate uses the W2b :class:`stream_restore_fixture.ColdCopyRestore` primitive
on a real ``g8s-next`` scratch cluster with a committed model-text stream:

* committed entries, terminal marker, run state and (empty) final-only fact are
  unchanged after ``stop -> copy datadir -> start``;
* a reader with the original cursor reconnects and reads the same committed
  text; no new start/attempt/send occurs;
* truncating one R2 chunk makes the reader stop at that entry with
  ``payload_quarantine`` while earlier entries remain readable, with zero
  resends and zero synthetic text (``G8S-RR-003``);
* the ``G8S-RESTORE-001`` receipt records method/elapsed/entries/marker.

No network, no real provider, disposable scratch PG only.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
import test_stream_model_append as mt  # noqa: E402
from stream_restore_fixture import ColdCopyRestore  # noqa: E402
from v29.cordis.stream_reader import ReadPrincipal, SqlStreamPageSource, StreamReader  # noqa: E402
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import cursor as stream_cursor  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402
from v29.streams.payload_store import ImmutableByteStore  # noqa: E402

CASES = 0
TEXT = ("restore-alpha ", "restore-beta ", "restore-gamma ")


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _read_state(connection, run_id: str):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT (SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.events WHERE entity_type='run' AND entity_id=%s::uuid),"
            "       (SELECT terminal_global_seq FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid),"
            "       (SELECT closed FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid),"
            "       (SELECT count(*) FROM v29_cordis.run_stream_model_final WHERE run_id=%s::uuid),"
            "       (SELECT outcome_digest FROM v29_cordis.effects WHERE run_id=%s::uuid AND kind='model_call'"
            "         ORDER BY settled_at DESC NULLS LAST, effect_id DESC LIMIT 1)",
            (run_id, run_id, run_id, run_id, run_id, run_id),
        )
        row = cursor.fetchone()
    connection.rollback()
    return {
        "entries": int(row[0]),
        "events": int(row[1]),
        "marker": int(row[2]),
        "closed": bool(row[3]),
        "final_rows": int(row[4]),
        "outcome_digest": row[5],
    }


def main() -> int:
    store_root = Path(tempfile.mkdtemp(prefix="v29-stream-restore-"))
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-stream-restore") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        registry = migrations._load_step_registry(profile="g8s-next")
        bootstrap = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied[-1] == 33, "g8s-next applies through step 33")
        finally:
            bootstrap.close()

        world = mt._open_world(cluster)
        run_id = ""
        marker = 0
        session_id = ""
        binding_generation = 0
        paths: list[Path] = []
        try:
            started = mt._start_run(world)
            run_id = started["run_id"]
            mt._ensure_stream(world.runtime, run_id)
            effect_id = mt._ready_model_effect(world.bootstrap, run_id)
            claim = mt._claim_effect(world.runtime, effect_id)
            producer = producer_mod.ModelTextProducer(
                run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim)
            )
            store = ImmutableByteStore(str(store_root), run_id=run_id)
            writer = mt._append
            for index, text in enumerate(TEXT, start=1):
                stored = store.put(text, run_id=run_id)
                paths.append(Path(stored.path))
                result = writer(
                    world.runtime,
                    producer.request(delta_index=index, payload_ref={
                        "sha256": stored.sha256, "byte_length": stored.byte_length,
                    }),
                )
                check(result.committed, f"restore chunk {index} committed")
            final_text = "".join(TEXT)
            _raw, settlement, _request = mt.fx.advance(
                world.runtime, effect_id,
                mt.fx.success({"kind": "model_call",
                               "result": {"text": final_text, "tool_calls": [],
                                          "interaction": None, "final": True, "usage": None}},
                              claim),
                label="restore settle",
            )
            check(settlement.get("disposition") in {"committed", "replay"},
                  "restore model settlement committed")
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT session_id::text, binding_generation, terminal_global_seq"
                    "  FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
                    (run_id,),
                )
                session_id, binding_generation, marker = cursor.fetchone()
            world.bootstrap.rollback()
            before = _read_state(world.bootstrap, run_id)
            check(before["entries"] == 3, "three stream entries committed")
            check(before["closed"] is True and before["marker"] == marker, "stream sealed at marker")
            check(before["final_rows"] == 0, "complete prefix writes no final-only fact")
        finally:
            world.close()

        drill = ColdCopyRestore(cluster)
        receipt = drill.drill()
        check(receipt["restore_method"] == "cold_copy", "restore method is cold_copy")
        check(receipt["restore_elapsed_ms"] > 0, "restore elapsed time recorded")

        bootstrap = cluster.connect()
        runtime = cluster.connect(login=world.runtime_login)
        try:
            after = _read_state(bootstrap, run_id)
            check(after["entries"] == before["entries"], "entries unchanged after restore")
            check(after["events"] == before["events"], "events unchanged after restore")
            check(after["marker"] == before["marker"], "terminal marker unchanged after restore")
            check(after["closed"] is True, "stream stays sealed after restore")
            check(after["final_rows"] == 0, "final-only fact stays absent after restore")
            check(after["outcome_digest"] == before["outcome_digest"],
                  "settled outcome digest unchanged after restore")

            page_source = SqlStreamPageSource(
                lambda: cluster.connect(login=world.runtime_login)
            )
            reader = StreamReader(page_source, store)
            principal = ReadPrincipal(
                principal_id=world.runtime_login,
                session_id=session_id,
                run_id=run_id,
                binding_generation=binding_generation,
            )
            page = reader.read(principal, limit=64)
            check([chunk.text for chunk in page.chunks] == list(TEXT),
                  "original cursor reads the same committed text after restore")
            terminal = reader.read(
                principal,
                cursor=stream_cursor.StreamCursor(
                    session_id=session_id, run_id=run_id,
                    binding_generation=binding_generation,
                    after_global_seq=page.after_global_seq,
                ),
            )
            check(terminal.tail_state == "terminal", "reader reaches terminal after restore")
            check(terminal.terminal_global_seq == marker, "reader terminal marker unchanged")
            check(terminal.final is None, "normal stream has no final-only frame")

            # RR-003: truncate one committed R2 chunk.  The reader must stop at
            # that entry; earlier entries stay readable and nothing is resent.
            paths[1].write_bytes(paths[1].read_bytes()[:2])
            partial = reader.read(principal, limit=64)
            check([chunk.text for chunk in partial.chunks] == [TEXT[0]],
                  "quarantine returns only the prefix before the bad entry")
            check(partial.stop_reason in {"payload_unavailable", "payload_quarantine"},
                  f"short R2 bytes stop as quarantine: {partial.stop_reason}")
            check(partial.tail_state == "paused", "quarantine is never terminal")
            check(partial.final is None, "quarantine does not fabricate a final frame")
            check(partial.after_global_seq == partial.chunks[-1].global_seq,
                  "quarantine cursor stops at the last good entry")
            check(_read_state(bootstrap, run_id)["entries"] == before["entries"],
                  "quarantine performs zero appends")
        finally:
            runtime.close()
            bootstrap.close()
        print(
            f"restore_method={receipt['restore_method']} restore_elapsed_ms={receipt['restore_elapsed_ms']} "
            f"entries_before={before['entries']} entries_after={after['entries']} "
            f"marker_unchanged={before['marker'] == after['marker']} "
            f"quarantine={partial.stop_reason}"
        )
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof),
          "restore scratch cleanup proof")
    shutil.rmtree(store_root, ignore_errors=True)
    check(not store_root.exists(), "restore payload store removed")
    print(f"[passed] v29 g8s stream restore; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
