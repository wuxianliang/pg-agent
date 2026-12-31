#!/usr/bin/env python3
"""V29 G8-S S4-full subscription/backpressure/wake gate (offline, scratch PG).

Covers the plan's 4a-4e:

* 4a bounded per-listener frame queue (64 frames; overflow disconnects, no block);
* 4b slow consumer / producer independence (synthetic writer p95, no DB writer);
* 4c one shared poller for N listeners; no listener -> poller exits;
* 4d wake hint + fallback poll (drop all hints, still catch up < 1s);
* 4e shutdown accounting (listeners, poller thread, unread frames).

The SQL wake trigger is exercised through its actual function on a temp table and
through ``accept --profile g8s-next``; the registered trigger is checked by the
migration guard.  No network, no real provider, disposable scratch PG only.
"""
from __future__ import annotations

import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import v29.migrations as migrations  # noqa: E402
from v29.cordis.stream_reader import (  # noqa: E402
    ReadPrincipal,
    StreamChunk,
    StreamRead,
)
from v29.streams.contracts import (  # noqa: E402
    AppendModelTextResult,
    ClaimToken,
)
from v29.streams.payload_store import ImmutableByteStore  # noqa: E402
from v29.streams.producer import ModelTextProducer  # noqa: E402
from v29.streams.sink import ModelTextSink  # noqa: E402
from v29.streams.subscriptions import (  # noqa: E402
    BoundedFrameQueue,
    BoundedLongPoll,
    MAX_FRAME_DEPTH,
    NullWakeSource,
    PollLimits,
    PostgresWakeSource,
    SharedStreamPoller,
    StreamFrame,
    StreamSubscriptions,
)

CASES = 0
RUN_ID = "00000000-0000-4000-8000-000000000001"
SESSION_ID = "00000000-0000-4000-8000-000000000002"
EFFECT_ID = "00000000-0000-4000-8000-000000000003"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def principal(run_id: str = RUN_ID) -> ReadPrincipal:
    return ReadPrincipal(
        principal_id="g8s-backpressure",
        session_id=SESSION_ID,
        run_id=run_id,
        binding_generation=1,
    )


def chunk(index: int, run_id: str = RUN_ID) -> StreamChunk:
    return StreamChunk(
        global_seq=index,
        message_id=EFFECT_ID,
        delta_index=index,
        effect_id=EFFECT_ID,
        attempt=1,
        fence=1,
        text=f"chunk-{index}",
        payload_sha256="a" * 64,
        byte_length=7,
        kind="model_text_chunk/v1",
    )


def page(
    p: ReadPrincipal,
    *,
    chunks: tuple[StreamChunk, ...] = (),
    after: int = 0,
    tail_state: str = "open",
    stop_reason: str | None = None,
    terminal: int | None = None,
) -> StreamRead:
    return StreamRead(
        principal=p,
        from_global_seq=after,
        after_global_seq=after + len(chunks),
        high_watermark=after + len(chunks),
        terminal_global_seq=terminal,
        run_status="terminal_success" if tail_state == "terminal" else "running",
        tail_state=tail_state,
        cleanup_status="none",
        debt_summary={},
        chunks=chunks,
        has_more=False,
        stop_reason=stop_reason,
        watermark_proven=True,
        limit=32,
        max_bytes=256 * 1024,
    )


class ScriptedReader:
    def __init__(self, pages: list[StreamRead]) -> None:
        self._pages = list(pages)
        self.calls = 0

    def read(self, principal, *, cursor=None, limit=32, max_bytes=256 * 1024):
        self.calls += 1
        if not self._pages:
            return page(principal, after=0)
        if len(self._pages) == 1:
            return self._pages[0]
        return self._pages.pop(0)


def test_bounded_queue() -> None:
    queue = BoundedFrameQueue(4)
    for index in range(4):
        check(queue.put(StreamFrame("chunk", chunk=chunk(index + 1))), "queue accepts frame")
    check(queue.qsize() == 4, "queue depth is bounded")
    started = time.monotonic()
    accepted = queue.put(StreamFrame("chunk", chunk=chunk(5)))
    elapsed = time.monotonic() - started
    check(accepted is False, "fifth frame overflows the 4-frame queue")
    check(elapsed < 0.05, "full queue does not block the producer")
    check(queue.overflowed is True, "overflow is visible")
    check(queue.finish_reason == "backpressure", "overflow disconnects with a backpressure reason")
    drained = queue.drain()
    check(len(drained) == 4, "already queued frames remain enumerable")
    check(queue.get(0.0) is None, "overflowed queue ends after drain")

    max_queue = BoundedFrameQueue()
    for index in range(MAX_FRAME_DEPTH):
        check(max_queue.put(StreamFrame("chunk", chunk=chunk(index + 1))), "max-depth queue accepts")
    check(not max_queue.put(StreamFrame("chunk", chunk=chunk(65))), "65th frame disconnects")


def test_slow_consumer() -> None:
    queue = BoundedFrameQueue()
    for index in range(MAX_FRAME_DEPTH):
        queue.put(StreamFrame("chunk", chunk=chunk(index + 1)))
    started = time.monotonic()
    check(not queue.put(StreamFrame("chunk", chunk=chunk(65))), "slow consumer queue overflows")
    check(time.monotonic() - started < 0.05, "slow consumer never blocks enqueue")

    # Synthetic sink p95: the listener queue is independent of the writer path.
    with tempfile.TemporaryDirectory(prefix="v29-bp-sink-") as root:
        producer = ModelTextProducer(
            run_id=RUN_ID,
            effect_id=EFFECT_ID,
            claim=ClaimToken(attempt=1, fence=1, owner="g8s-backpressure"),
        )
        store = ImmutableByteStore(root, run_id=RUN_ID)

        class Writer:
            def __init__(self) -> None:
                self.seq = 0

            def append(self, request):
                self.seq += 1
                return AppendModelTextResult(
                    "committed",
                    event_id=str(uuid.uuid4()),
                    global_seq=self.seq,
                    delta_index=request["delta_index"],
                )

        sink = ModelTextSink(store=store, writer=Writer(), producer=producer)
        baseline: list[float] = []
        for index in range(1, 41):
            started = time.monotonic()
            sink.emit(index, f"baseline-{index}")
            baseline.append((time.monotonic() - started) * 1000.0)

        slow_queue = BoundedFrameQueue()
        for index in range(MAX_FRAME_DEPTH):
            slow_queue.put(StreamFrame("chunk", chunk=chunk(index + 1)))
        # A slow consumer thread exists but never touches the sink.
        cons = threading.Thread(target=lambda: time.sleep(0.2), daemon=True)
        cons.start()
        slow: list[float] = []
        for index in range(41, 81):
            started = time.monotonic()
            sink.emit(index, f"slow-{index}")
            slow.append((time.monotonic() - started) * 1000.0)
        cons.join(timeout=1.0)

        def p95(values: list[float]) -> float:
            ordered = sorted(values)
            rank = max(1, int(round(0.95 * len(ordered))))
            return ordered[rank - 1]

        base_p95 = p95(baseline)
        slow_p95 = p95(slow)
        check(base_p95 > 0 and slow_p95 > 0, "synthetic writer timings are positive")
        check(slow_p95 <= base_p95 * 1.10 + 1.0,
              f"synthetic writer p95 regressed: {base_p95:.3f} -> {slow_p95:.3f}ms")
        check(sink.committed_count == 80, "synthetic writer committed all deltas")
        print(f"writer_p95_baseline_ms={base_p95:.3f} writer_p95_with_slow_listener_ms={slow_p95:.3f}")


def test_shared_poller() -> None:
    subs = StreamSubscriptions()
    p1 = principal("00000000-0000-4000-8000-000000000011")
    p2 = principal("00000000-0000-4000-8000-000000000012")
    h1 = subs.open(run_id=p1.run_id, principal=p1)
    h2 = subs.open(run_id=p2.run_id, principal=p2)
    reader = ScriptedReader([
        page(p1, chunks=(chunk(1, p1.run_id),), after=0),
        page(p2, chunks=(chunk(2, p2.run_id),), after=0),
        page(p1, after=1, tail_state="terminal", terminal=2),
        page(p2, after=1, tail_state="terminal", terminal=3),
    ])
    poller = SharedStreamPoller(subs, reader, poll_interval_s=0.01)
    poller.register(h1)
    poller.register(h2)
    frames = poller.tick()
    check(frames == 2, f"one shared tick serves both listeners, saw {frames}")
    check(h1.queue.qsize() == 1 and h2.queue.qsize() == 1, "each listener got its own chunk")
    poller.tick()
    check(h1.queue.qsize() == 2 and h2.queue.qsize() == 2, "terminal control frames are queued")
    check(subs.active_count == 0, "terminal listeners are released after the control frame")
    check(h1.queue.finished and h2.queue.finished, "released queues are finished, not cleared")
    poller.stop()
    check(poller.threads_after_close() == 0, "shared poller has no residual thread")

    empty = StreamSubscriptions()
    idle = SharedStreamPoller(empty, ScriptedReader([]), poll_interval_s=0.01)
    idle.start()
    time.sleep(0.1)
    idle.stop()
    check(empty.active_count == 0, "no listeners remains zero")
    check(idle.threads_after_close() == 0, "poller without listeners exits")
    check(idle.stats()["poller_threads"] == 0, "poller stats report zero threads")


def test_fallback_and_wake() -> None:
    subs = StreamSubscriptions()
    p = principal()
    reader = ScriptedReader([
        page(p, after=0),
        page(p, after=0),
        page(p, chunks=(chunk(1),), after=0),
    ])
    poll = BoundedLongPoll(subs, reader, wake_source=NullWakeSource(sleep=lambda _s: time.sleep(0.01)))
    started = time.monotonic()
    result = poll.run(
        p,
        limits=PollLimits(poll_interval_s=0.01, max_wait_s=1.0, max_pages=8),
    )
    elapsed = time.monotonic() - started
    check(result.status == "ready", "fallback poll reaches the committed chunk")
    check(elapsed < 1.0, f"fallback recovered in {elapsed:.3f}s, expected <1s")

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-bp-wake") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        registry = migrations._load_step_registry(profile="g8s-next")
        writer = cluster.connect()
        listener = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(writer, registry)
            check(applied[-1] == 33, "g8s-next applies the final-only step last")
            wake = PostgresWakeSource(listener)
            try:
                run_id = str(uuid.uuid4())
                with writer.cursor() as cursor:
                    cursor.execute(
                        "CREATE TEMP TABLE wake_probe (run_id uuid, global_seq bigint)"
                    )
                    cursor.execute(
                        """
                        CREATE TRIGGER wake_probe_after_insert
                        AFTER INSERT ON wake_probe
                        FOR EACH ROW EXECUTE FUNCTION v29_cordis.run_stream_entry_wake()
                        """
                    )
                writer.commit()
                with writer.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO wake_probe(run_id, global_seq) VALUES (%s, 7)",
                        (run_id,),
                    )
                writer.commit()
                check(wake.wait_run(run_id, 2.0), "actual wake trigger delivers a hint")
                check(wake.stats()["notifications"] >= 1, "wake source counted the hint")
                check(not wake.wait_run(str(uuid.uuid4()), 0.05), "unrelated run does not wake")
            finally:
                wake.close()
        finally:
            writer.close()
            listener.close()
    check(cluster.cleanup_proof["destroyed"] is True, "wake scratch cleanup proof")


def test_shutdown() -> None:
    subs = StreamSubscriptions()
    p = principal()
    h = subs.open(run_id=p.run_id, principal=p)
    h.queue.put(StreamFrame("chunk", chunk=chunk(1)))
    h.queue.put(StreamFrame("chunk", chunk=chunk(2)))
    released = subs.close_all(reason="shutdown")
    check(released == 1, "close_all releases one listener")
    check(subs.active_count == 0, "close_all zeroes listener count")
    check(h.released and h.release_reason == "shutdown", "handle records the shutdown reason")
    check(h.queue.finished, "shutdown finishes the queue")
    check(len(h.queue.drain()) == 2, "unread frames remain enumerable after shutdown")


def main() -> int:
    test_bounded_queue()
    test_slow_consumer()
    test_shared_poller()
    test_fallback_and_wake()
    test_shutdown()
    print(f"[passed] v29 g8s stream backpressure; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
