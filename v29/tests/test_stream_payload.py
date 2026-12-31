#!/usr/bin/env python3
"""V29 G8-S S6 gate: immutable R2 byte store, delta sink and reader seam.

This gate covers the payload/sink half of S6: the run-scoped immutable byte
store, the per-delta sink (one store write plus one independent append commit),
and the real end-to-end seam where S5's sealed read surface resolves
``sha256:`` references through the store.  Provider wiring is covered by
``test_stream_provider.py``.

What is proven
--------------

* the store writes exact canonical UTF-8 bytes with ``O_EXCL``, ``0700``/``0600``
  modes and file+directory ``fsync`` before returning a reference; a second put
  of the same digest verifies instead of overwriting; a different digest cannot
  replace an existing file;
* one chunk is capped at 16 KiB (including a chunk whose last character is a
  multi-byte code point) and one run at 256 KiB; an over-budget put creates no
  file and does not touch the existing text;
* ``read(ref, offset, length)`` re-verifies digest, length and strict UTF-8 and
  is run-authorized: another run's reference, a missing file, a truncated file
  and a corrupted file all fail closed;
* orphan bytes (durable bytes whose database append did not commit) are recorded
  once and never reclaimed;
* the sink appends each non-empty delta exactly once (no merge, no split, no
  resend), defaults both latch hooks to disabled, waits for ``before_append``
  outside any database transaction, reports ``after_commit`` only after the
  commit, and freezes the producer on a store/append failure while keeping the
  committed prefix;
* on a real scratch PostgreSQL ``g8s-next`` chain the sink writes two chunks
  through step 29, and the real S3 reader reads both by their ``sha256:``
  reference; after a real terminal settlement the same reader reports the S5
  terminal watermark and the exact same text with zero duplicates.

The S5 final-only replacement marker is not part of this slice.  The provider
gate records that behaviour as ``not_run`` instead of fabricating it.

Exit 0 on success.  Run as ``uv run --frozen python v29/tests/test_stream_payload.py``.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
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
import test_stream_model_append as mt  # noqa: E402
from v29.cordis.stream_reader import (  # noqa: E402
    MAX_CHUNK_BYTES,
    ReadPrincipal,
    SqlStreamPageSource,
    StreamReader,
)
from v29.cordis.stream_writer import ModelTextWriter  # noqa: E402
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402
from v29.streams.payload_store import (  # noqa: E402
    FILE_MODE,
    RUN_DIR_MODE,
    ImmutableByteStore,
    PayloadBudgetExceeded,
    PayloadIntegrityError,
    PayloadRefused,
    PayloadUnavailable,
    StoredChunk,
    canonical_text_bytes,
)
from v29.streams.sink import (  # noqa: E402
    ChunkLatch,
    DISPOSITION_COMMITTED,
    DISPOSITION_REFUSED,
    DISPOSITION_REPLAY,
    ModelTextSink,
)

CASES = 0
TEXT_ONE = "Chunk one with a non-ASCII tail é"
TEXT_TWO = "第二块：多字节边界 ✓"
# 16382 ASCII bytes plus the two bytes of "é" is exactly the 16 KiB chunk cap.
BOUNDARY_TEXT = "a" * (MAX_CHUNK_BYTES - 2) + "é"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _expect(label: str, exc_type: type[BaseException], fn, *, reason: str | None = None) -> None:
    try:
        fn()
    except exc_type as exc:
        if reason is not None:
            check(getattr(exc, "reason", None) == reason, f"{label}: reason {getattr(exc, 'reason', None)} != {reason}")
    else:
        raise AssertionError(label + " was not refused")


# ---------------------------------------------------------------------------
# Static shape: pure filesystem store, no SQL in the sink path
# ---------------------------------------------------------------------------


def check_static() -> None:
    store_source = (ROOT / "v29/streams/payload_store.py").read_text(encoding="utf-8")
    sink_source = (ROOT / "v29/streams/sink.py").read_text(encoding="utf-8")
    provider_source = (ROOT / "v29/runtime/provider_stream.py").read_text(encoding="utf-8")
    for source, label in ((store_source, "payload store"), (sink_source, "sink"), (provider_source, "provider stream")):
        check("psycopg2" not in source, f"{label} imports no database driver")
        check("INSERT INTO" not in source.upper(), f"{label} performs no database insert")
        check("SELECT " not in source.upper(), f"{label} executes no SQL")
        check(".commit()" not in source and "connection.commit" not in source, f"{label} owns no database commit")
    check("os.O_EXCL" in store_source, "store uses O_EXCL creation")
    check("os.fsync" in store_source, "store fsyncs before publishing")
    check(FILE_MODE == 0o600 and RUN_DIR_MODE == 0o700, "store modes are private")
    check(wire.MAX_CHUNK_BYTES == MAX_CHUNK_BYTES == 16384, "chunk cap matches the frozen contract")
    check("Path(root)" in store_source, "store root is a filesystem path, never a CAS URL")
    check("run_id" in store_source and "runs" in store_source, "store is run-scoped on disk")
    check(sink_source.count("self.writer.append(request)") == 1, "sink appends exactly once per delta")
    check(sink_source.count("store.put(text") == 1, "sink stores each delta exactly once")
    check("stream_complete(" in provider_source and "on_content=self.on_content" in provider_source,
          "provider stream wires the adapter callback to the sink")
    check(provider_source.count("self.sink.emit(delta_index, text)") == 1,
          "provider stream forwards only the visible delta text")


# ---------------------------------------------------------------------------
# Offline store matrix
# ---------------------------------------------------------------------------


def check_store_offline(root: Path) -> None:
    run = str(uuid.uuid4())
    store = ImmutableByteStore(root, run_id=run)
    first = store.put(TEXT_ONE)
    check(isinstance(first, StoredChunk) and first.created is True, "first put creates the chunk")
    check(first.payload_ref == "sha256:" + first.sha256, "reference is sha256-prefixed")
    check(first.byte_length == len(TEXT_ONE.encode("utf-8")), "reference length is exact bytes")
    path = Path(first.path)
    check(path.is_file(), "chunk file exists")
    check(oct(os.stat(path).st_mode & 0o777) == oct(FILE_MODE), "chunk file mode is 0600")
    run_dir = path.parent
    check(oct(os.stat(run_dir).st_mode & 0o777) == oct(RUN_DIR_MODE), "run directory mode is 0700")
    check(path.read_bytes() == TEXT_ONE.encode("utf-8"), "stored bytes are the exact UTF-8 text")
    check(store.usage() == first.byte_length, "usage counts the chunk")
    check(store.refs() == (first.payload_ref,), "refs lists the chunk reference")

    inode = os.stat(path).st_ino
    again = store.put(TEXT_ONE)
    check(again.created is False and again.sha256 == first.sha256, "same digest dedupes")
    check(os.stat(path).st_ino == inode, "dedupe does not replace the file")
    check(store.usage() == first.byte_length, "dedupe does not grow the run budget")

    check(store.read(first.payload_ref, 0, first.byte_length) == TEXT_ONE.encode("utf-8"), "read returns exact bytes")
    check(store.read(first.payload_ref) == TEXT_ONE.encode("utf-8"), "read without a length verifies the whole chunk")
    _expect("wrong length", PayloadIntegrityError, lambda: store.read(first.payload_ref, 0, first.byte_length + 1))
    _expect("bad ref", PayloadRefused, lambda: store.read("sha256:nothex", 0, 1))
    _expect("unknown ref", PayloadUnavailable, lambda: store.read("sha256:" + "0" * 64, 0, 1))
    _expect("negative offset", PayloadRefused, lambda: store.read(first.payload_ref, -1, 1))

    other = ImmutableByteStore(root, run_id=str(uuid.uuid4()))
    _expect("cross-run read", PayloadUnavailable, lambda: other.read(first.payload_ref, 0, first.byte_length))
    _expect("cross-run put", PayloadRefused, lambda: other.put("x", run_id=run))

    # A chunk with a multi-byte final character fits exactly at the cap; one byte
    # more is refused before any file is created.
    boundary = store.put(BOUNDARY_TEXT)
    check(boundary.byte_length == MAX_CHUNK_BYTES, "boundary chunk is exactly 16 KiB")
    check(store.read(boundary.payload_ref, 0, boundary.byte_length).decode("utf-8") == BOUNDARY_TEXT,
          "boundary chunk reads back exactly")
    too_big = "a" * (MAX_CHUNK_BYTES + 1)
    _expect("oversized chunk", PayloadRefused, lambda: store.put(too_big))
    _expect("empty chunk", PayloadRefused, lambda: store.put(""))
    _expect("invalid utf-8", PayloadRefused, lambda: store.put(b"\xff\xfe"))
    _expect("non-canonical text type", PayloadRefused, lambda: store.put(123))

    # Corruption fails closed: a flipped byte and a truncation are both refused.
    corrupt_path = root / "runs" / run / (first.sha256 + ".bin")
    original = corrupt_path.read_bytes()
    corrupt_path.write_bytes(original[:-1] + bytes([original[-1] ^ 0x01]))
    _expect("corrupted digest", PayloadIntegrityError,
            lambda: store.read(first.payload_ref, 0, first.byte_length))
    corrupt_path.write_bytes(original[:-1])
    _expect("truncated chunk", PayloadIntegrityError,
            lambda: store.read(first.payload_ref, 0, first.byte_length))
    corrupt_path.write_bytes(original)
    check(store.read(first.payload_ref, 0, first.byte_length) == original, "restored file reads again")

    # The per-run budget is enforced on durable bytes, and a duplicate never
    # consumes budget.
    budget_run = str(uuid.uuid4())
    budget_store = ImmutableByteStore(root, run_id=budget_run)
    chunks = [f"{index:04d}" + "x" * (MAX_CHUNK_BYTES - 4) for index in range(16)]
    for chunk in chunks:
        budget_store.put(chunk)
    check(len(budget_store.refs()) == 16, "16 distinct full chunks fill the 256 KiB run budget")
    check(budget_store.usage() == 256 * 1024, "run budget is exactly 256 KiB")
    _expect("over-budget chunk", PayloadBudgetExceeded, lambda: budget_store.put("y"))
    check(budget_store.usage() == 256 * 1024, "refused chunk adds no bytes")
    check(len(budget_store.refs()) == 16, "refused chunk creates no file")
    check(budget_store.put(chunks[0]).created is False, "a duplicate still dedupes at full budget")

    # Orphan bytes are recorded and kept.
    orphan_root = Path(tempfile.mkdtemp(prefix="v29-r2-orphan-"))
    try:
        orphan_store = ImmutableByteStore(orphan_root, run_id=run)
        orphan = orphan_store.put(TEXT_ONE)
        orphan_store.note_orphan(orphan, reason="append_rolled_back")
        records = orphan_store.orphans()
        check(len(records) == 1 and records[0]["payload_ref"] == orphan.payload_ref,
              "orphan record names the durable bytes")
        check(records[0]["reason"] == "append_rolled_back", "orphan record keeps the reason")
        check(Path(orphan.path).is_file(), "orphan bytes are never reclaimed")
        check(oct(os.stat(orphan_root / "orphans.jsonl").st_mode & 0o777) == oct(FILE_MODE),
              "orphan log is private")
    finally:
        shutil.rmtree(orphan_root)
    check(not Path(orphan_root).exists(), "orphan scratch directory removed")

    canonical = canonical_text_bytes(TEXT_TWO)
    check(canonical == TEXT_TWO.encode("utf-8"), "canonical text helper returns exact bytes")


# ---------------------------------------------------------------------------
# Offline sink matrix
# ---------------------------------------------------------------------------


class FakeWriter:
    """Deterministic append surface: records requests, no database."""

    def __init__(self, *, fail_at: int | None = None, disposition: str = "committed") -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_at = fail_at
        self.disposition = disposition
        self.sequence = 500

    def append(self, request: Mapping[str, Any]) -> wire.AppendModelTextResult:
        self.calls.append(dict(request))
        if self.fail_at is not None and len(self.calls) == self.fail_at:
            raise RuntimeError("scripted append failure")
        if self.disposition != "committed":
            return wire.parse_response(_canonical({
                "v": 1, "disposition": self.disposition,
                "event_id": None, "global_seq": None, "delta_index": None,
            }))
        self.sequence += 1
        return wire.AppendModelTextResult(
            "committed",
            event_id=str(uuid.uuid4()),
            global_seq=self.sequence,
            delta_index=int(request["delta_index"]),
        )


def _producer(run_id: str | None = None, effect_id: str | None = None) -> producer_mod.ModelTextProducer:
    return producer_mod.ModelTextProducer(
        run_id=run_id or str(uuid.uuid4()),
        effect_id=effect_id or str(uuid.uuid4()),
        claim=wire.ClaimToken(attempt=1, fence=1, owner="g8s-sink-test"),
    )


def check_sink_offline(root: Path) -> None:
    producer = _producer()
    store = ImmutableByteStore(root, run_id=producer.run_id)
    writer = FakeWriter()
    sink = ModelTextSink(store=store, writer=writer, producer=producer)
    check(not sink.latch.enabled, "latch hooks default to disabled")

    one = sink.emit(1, TEXT_ONE)
    two = sink.emit(2, TEXT_TWO)
    check(one.disposition == DISPOSITION_COMMITTED and two.disposition == DISPOSITION_COMMITTED, "two deltas commit")
    check(len(writer.calls) == 2, "each delta is one append")
    check([request["delta_index"] for request in writer.calls] == [1, 2], "delta indexes are forwarded exactly")
    check(all(request["message_id"] == producer.effect_id for request in writer.calls),
          "message_id is the effect id")
    refs = [request["payload_ref"] for request in writer.calls]
    check(refs[0]["sha256"] == one.payload_ref[len("sha256:"):] and refs[1]["sha256"] == two.payload_ref[len("sha256:"):],
          "appended refs are the stored digests")
    check(store.read(one.payload_ref) == TEXT_ONE.encode(), "first chunk bytes read back")
    check(store.read(two.payload_ref) == TEXT_TWO.encode(), "second chunk bytes read back")
    check(sink.committed_count == 2 and sink.next_index == 3, "sink tracks the committed prefix")

    # Re-emitting an already committed delta never resends.
    replay = sink.emit(1, TEXT_ONE)
    check(replay.disposition == DISPOSITION_REPLAY, "re-emitted delta is a local replay")
    check(len(writer.calls) == 2, "re-emitted delta issues no second append")
    check(sink.state().replay_deltas == 1, "replay is counted")

    # A different text at a committed index freezes instead of rewriting.
    conflict = sink.emit(1, "different")
    check(conflict.disposition == DISPOSITION_REFUSED, "conflicting text at a committed index is refused")
    check(sink.frozen_reason is not None, "conflicting text freezes the sink")
    after_freeze = sink.emit(3, "never")
    check(after_freeze.disposition == DISPOSITION_REFUSED and len(writer.calls) == 2,
          "a frozen sink emits nothing further")

    # Empty deltas are skipped and never advance the index.
    empty_producer = _producer()
    empty_store = ImmutableByteStore(root, run_id=empty_producer.run_id)
    empty_writer = FakeWriter()
    empty_sink = ModelTextSink(store=empty_store, writer=empty_writer, producer=empty_producer)
    skipped = empty_sink.emit(1, "")
    check(skipped.disposition == "skipped" and not empty_writer.calls and empty_store.usage() == 0,
          "an empty delta writes neither bytes nor a fact")
    check(empty_sink.next_index == 1, "an empty delta does not advance the index")

    # A writer rejection freezes the producer and records the durable bytes as an
    # orphan; the committed prefix stays readable.
    reject_producer = _producer()
    reject_store = ImmutableByteStore(root, run_id=reject_producer.run_id)
    reject_writer = FakeWriter(disposition="sealed")
    reject_sink = ModelTextSink(store=reject_store, writer=reject_writer, producer=reject_producer)
    rejected = reject_sink.emit(1, TEXT_ONE)
    check(rejected.disposition == DISPOSITION_REFUSED and rejected.reason == "sealed", "rejected append is reported")
    check(reject_sink.frozen and reject_sink.committed_count == 0, "rejected append freezes the producer")
    check(len(reject_store.refs()) == 1, "rejected append leaves the durable bytes in place")
    check(len(reject_store.orphans()) == 1, "rejected append records one orphan")
    retry = reject_sink.emit(1, TEXT_ONE)
    check(retry.disposition == DISPOSITION_REFUSED and len(reject_writer.calls) == 1, "a frozen producer never retries")

    # A raising writer is the same degradation, not an exception.
    raise_producer = _producer()
    raise_store = ImmutableByteStore(root, run_id=raise_producer.run_id)
    raise_writer = FakeWriter(fail_at=1)
    raise_sink = ModelTextSink(store=raise_store, writer=raise_writer, producer=raise_producer)
    raised = raise_sink.emit(1, TEXT_ONE)
    check(raised.disposition == DISPOSITION_REFUSED, "a raising writer is converted to a refusal")
    check(raise_sink.frozen and len(raise_store.orphans()) == 1, "a raising writer freezes and records the orphan")

    # Over-budget degradation: the chunk is refused, the sink freezes and no
    # append happens.  There is no silent truncation and no final-only marker in
    # this slice (see test_stream_provider.py, not_run).
    limit_producer = _producer()
    limit_store = ImmutableByteStore(
        root, run_id=limit_producer.run_id, max_chunk_bytes=64, max_run_bytes=128
    )
    limit_writer = FakeWriter()
    limit_sink = ModelTextSink(store=limit_store, writer=limit_writer, producer=limit_producer)
    check(limit_sink.emit(1, "a" * 64).disposition == DISPOSITION_COMMITTED, "first budget chunk commits")
    check(limit_sink.emit(2, "b" * 64).disposition == DISPOSITION_COMMITTED, "second budget chunk commits")
    over = limit_sink.emit(3, "c" * 64)
    check(over.disposition == DISPOSITION_REFUSED and over.reason == "payload_budget_exceeded",
          f"over-budget chunk is refused: {over.reason}")
    check(limit_sink.frozen and len(limit_writer.calls) == 2, "over-budget chunk freezes before any append")
    check(limit_store.usage() == 128, "over-budget chunk adds no bytes")
    check(limit_sink.emit(4, "d").disposition == DISPOSITION_REFUSED, "a frozen over-budget sink stops")

    # A store failure freezes before any append.
    store_producer = _producer()
    broken_store = ImmutableByteStore(root, run_id=store_producer.run_id)
    broken_store.put = lambda *args, **kwargs: (_ for _ in ()).throw(PayloadUnavailable("scripted"))  # type: ignore[assignment]
    store_writer = FakeWriter()
    broken_sink = ModelTextSink(store=broken_store, writer=store_writer, producer=store_producer)
    broken = broken_sink.emit(1, TEXT_ONE)
    check(broken.disposition == DISPOSITION_REFUSED and broken.reason.startswith("payload_unavailable"),
          "store failure is reported")
    check(broken_sink.frozen and not store_writer.calls, "store failure freezes before any append")


def check_latch_ordering(root: Path) -> None:
    producer = _producer()
    store = ImmutableByteStore(root, run_id=producer.run_id)
    writer = FakeWriter()
    entered = threading.Event()
    release = threading.Event()
    order: list[tuple[str, int, int]] = []

    def before_append(index: int, text: str) -> None:
        # No database is open while a latch waits (the fake writer is not a DB).
        order.append(("before", index, len(writer.calls)))
        if index == 2:
            entered.set()
            if not release.wait(5):
                raise AssertionError("latch release timed out")

    def after_commit(index: int, result: wire.AppendModelTextResult) -> None:
        order.append(("after", index, len(writer.calls)))

    sink = ModelTextSink(
        store=store,
        writer=writer,
        producer=producer,
        latch=ChunkLatch(before_append=before_append, after_commit=after_commit),
    )
    first = sink.emit(1, TEXT_ONE)
    check(first.disposition == DISPOSITION_COMMITTED, "delta 1 commits before the latch blocks")
    emissions: list[Any] = []

    def second() -> None:
        emissions.append(sink.emit(2, TEXT_TWO))

    thread = threading.Thread(target=second)
    thread.start()
    check(entered.wait(5), "delta 2 reaches the before_append latch")
    check(len(writer.calls) == 1, "delta 2 has not been appended while the latch waits")
    check(store.usage() == len(TEXT_ONE.encode()) + len(TEXT_TWO.encode()),
          "delta 2 bytes are durable before its append")
    check(sink.committed_count == 1, "only delta 1 is committed while delta 2 waits")
    release.set()
    thread.join(10)
    check(not thread.is_alive() and emissions and emissions[0].accepted, "delta 2 commits after release")
    check(len(writer.calls) == 2, "delta 2 appended exactly once")
    check(order == [("before", 1, 0), ("after", 1, 1), ("before", 2, 1), ("after", 2, 2)],
          f"latch order is before/after around each commit, saw {order}")


# ---------------------------------------------------------------------------
# Real seam: sink -> step 29 append -> S3 reader by sha256 reference
# ---------------------------------------------------------------------------


def _settle_success(world: Any, effect_id: str, claim: Mapping[str, Any]) -> None:
    outcome = {
        "v": 1,
        "class": "success",
        "claim": dict(claim),
        "body": {
            "kind": "model_call",
            "result": {"text": "final", "tool_calls": [], "interaction": None, "final": True, "usage": None},
        },
    }
    _raw, response, _request = fx.advance(world.runtime, effect_id, outcome, label="payload terminal seal")
    check(response.get("disposition") == "committed", f"terminal settlement committed: {response}")


def _stream_binding(observer: Any, run_id: str) -> dict[str, Any]:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT principal_id, session_id, binding_generation, closed, terminal_global_seq"
            "  FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
            (run_id,),
        )
        row = cursor.fetchone()
    observer.rollback()
    check(row is not None, "stream state exists")
    return {
        "principal_id": row[0],
        "session_id": str(row[1]),
        "binding_generation": int(row[2]),
        "closed": bool(row[3]),
        "terminal_global_seq": int(row[4]) if row[4] is not None else None,
    }


def check_live_payload_seam() -> None:
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g8s-next")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-payload-seam") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(bootstrap)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied[-1] == 33, "g8s-next chain applies through step 33")
            migrations._assert_model_text_contract_loaded(bootstrap)
        finally:
            bootstrap.close()

        world = mt._open_world(cluster)
        root = tempfile.mkdtemp(prefix="v29-r2-seam-")
        try:
            started = mt._start_run(world)
            run_id = started["run_id"]
            mt._ensure_stream(world.runtime, run_id)
            effect_id = mt._ready_model_effect(world.bootstrap, run_id)
            claim = mt._claim_effect(world.runtime, effect_id)
            producer = producer_mod.ModelTextProducer(
                run_id=run_id, effect_id=effect_id, claim=wire.ClaimToken.from_mapping(claim)
            )
            store = ImmutableByteStore(root, run_id=run_id)
            sink = ModelTextSink(
                store=store,
                writer=ModelTextWriter(world.runtime),
                producer=producer,
            )
            first = sink.emit(1, TEXT_ONE)
            second = sink.emit(2, TEXT_TWO)
            check(first.accepted and second.accepted and first.disposition == second.disposition == DISPOSITION_COMMITTED,
                  "sink commits two chunks through step 29")

            binding = _stream_binding(world.bootstrap, run_id)
            check(binding["closed"] is False, "stream is open before the terminal")
            principal = ReadPrincipal(
                principal_id=binding["principal_id"],
                session_id=binding["session_id"],
                run_id=run_id,
                binding_generation=binding["binding_generation"],
            )
            connect = lambda: fx.open_login(cluster, "v29_readonly").connection  # noqa: E731
            reader = StreamReader(
                SqlStreamPageSource(connect),
                ImmutableByteStore(root, run_id=run_id),
            )
            page = reader.read(principal)
            check(page.stop_reason is None and not page.paused, f"first page is clean: {page.stop_reason}")
            check([chunk.text for chunk in page.chunks] == [TEXT_ONE, TEXT_TWO],
                  "reader returns the exact sink text by sha256 reference")
            check([chunk.payload_sha256 for chunk in page.chunks] == [
                first.payload_ref[len("sha256:"):], second.payload_ref[len("sha256:"):],
            ], "reader chunk digests are the stored digests")
            check([chunk.delta_index for chunk in page.chunks] == [1, 2], "reader delta indexes are 1 and 2")
            check(all(chunk.message_id == effect_id for chunk in page.chunks), "reader message id is the effect id")
            check(page.chunks[0].global_seq < page.chunks[1].global_seq, "reader keeps commit order")

            # The store itself satisfies the reader seam with exact bytes.
            check(store.read(first.payload_ref, 0, first.byte_length) == TEXT_ONE.encode("utf-8"),
                  "store read matches the sink payload reference")
            check(len(store.refs()) == 2 and store.usage() == first.byte_length + second.byte_length,
                  "store accounting matches the two committed chunks")

            # No resend: the same sink replays locally, and a fresh sink (a
            # restarted process) gets the server's replay without a new fact.
            replay = sink.emit(1, TEXT_ONE)
            check(replay.disposition == DISPOSITION_REPLAY and len(store.refs()) == 2,
                  "re-delivering delta 1 is a local replay with no new bytes")
            restarted = ModelTextSink(
                store=store, writer=ModelTextWriter(world.runtime), producer=producer
            )
            server_replay = restarted.emit(1, TEXT_ONE)
            check(server_replay.disposition == DISPOSITION_REPLAY and server_replay.global_seq == first.global_seq,
                  "a restarted sink gets the server replay for the same delta")
            check(len(store.refs()) == 2, "the server replay stores no new bytes")
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid",
                    (run_id,),
                )
                entries_before_seal = int(cursor.fetchone()[0])
            world.bootstrap.rollback()
            check(entries_before_seal == 2, "two deltas produced exactly two durable entries before the seal")

            # A durable fsync followed by a rolled-back append is an orphan only.
            before_refs = store.refs()
            _settle_success(world, effect_id, claim)
            sealed = sink.emit(3, "after seal")
            check(sealed.disposition == DISPOSITION_REFUSED and sealed.reason == "sealed",
                  "a sink append after the terminal seal is refused")
            check(store.refs() != before_refs, "the refused append still persisted its bytes first")
            check(len(store.orphans()) == 1, "the refused append records one orphan")
            check(len(store.refs()) == 3, "orphan bytes remain readable evidence, never indexed")

            binding = _stream_binding(world.bootstrap, run_id)
            check(binding["closed"] is True, "terminal settlement sealed the stream")
            reader_after = StreamReader(
                SqlStreamPageSource(lambda: fx.open_login(cluster, "v29_readonly").connection),
                ImmutableByteStore(root, run_id=run_id),
            )
            terminal_page = reader_after.read(principal)
            check(terminal_page.run_status == "terminal_success", "the sealed page reports the terminal run status")
            check(terminal_page.high_watermark == terminal_page.terminal_global_seq == binding["terminal_global_seq"],
                  "the read watermark is the S5 terminal marker")
            check(terminal_page.high_watermark > page.chunks[-1].global_seq, "terminal marker sits above the chunks")
            check([chunk.text for chunk in terminal_page.chunks] == [TEXT_ONE, TEXT_TWO],
                  "the terminal read returns the same two chunks with no duplicate")
            tail = reader_after.read(principal, cursor=terminal_page.cursor_token)
            check(tail.terminal, "the cursor read reaches the terminal tail")
            check(tail.chunks == () and tail.has_more is False, "the terminal tail page is empty and complete")
            check(tail.after_global_seq == binding["terminal_global_seq"], "the terminal cursor sits on the marker")

            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid",
                    (run_id,),
                )
                entries = int(cursor.fetchone()[0])
            world.bootstrap.rollback()
            check(entries == 2, "two deltas produced exactly two durable entries")
        finally:
            world.close()
            shutil.rmtree(root, ignore_errors=True)
        check(not Path(root).exists(), "payload seam scratch store removed")
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "payload seam scratch cleanup proof")


def main() -> int:
    check_static()
    for name in ("store", "sink", "latch"):
        root = tempfile.mkdtemp(prefix=f"v29-r2-{name}-")
        try:
            if name == "store":
                check_store_offline(Path(root))
            elif name == "sink":
                check_sink_offline(Path(root))
            else:
                check_latch_ordering(Path(root))
        finally:
            shutil.rmtree(root, ignore_errors=True)
        check(not Path(root).exists(), f"{name} scratch store removed")
    check_live_payload_seam()
    print(f"[passed] v29 g8s payload store/sink; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g8s payload store/sink; cases={CASES}", file=sys.stderr)
        raise
