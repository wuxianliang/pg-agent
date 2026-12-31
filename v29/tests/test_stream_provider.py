#!/usr/bin/env python3
"""V29 G8-S S6 gate: provider stream deltas sink into the durable text stream.

This gate wires the real :func:`v29.runtime.deepseek_adapter.stream_complete`
callback to the S6 sink through :mod:`v29.runtime.provider_stream`.  A fake
transport supplies deterministic SSE bytes (no network), and the durable side is
the real ``g8s-next`` chain on a disposable PostgreSQL cluster.

What is proven
--------------

* the provider callback shape is exactly ``on_content(delta_index, text)`` with
  ``delta_index`` starting at 1 and one call per non-empty ``content`` delta;
  ``message_id`` is the model effect id and only visible text crosses the sink;
* each delta commits in its own transaction **before the model completes**: an
  observer sees the first committed entry while the stream is still open, then
  two entries before the finish frame, without the stream being done;
* a multi-byte UTF-8 character split across transport chunks is reassembled and
  stored byte-exactly;
* re-delivering the same deltas produces local replays and no second fact (the
  sink never resends committed text);
* a sink failure (store or append) is reported as a frozen producer with the
  committed prefix intact, and the model result is still a normal success rather
  than a fabricated uncertain send;
* a degraded run (delta 2's sink append fails) still settles the real final
  text; the step-33 deferred terminal trigger writes exactly one replacement
  descriptor and the reader projects ``model_text_final/v1`` with
  ``render=replace``.  A normal complete prefix writes no replacement row.

Exit 0 on success.  Run as ``uv run --frozen python v29/tests/test_stream_provider.py``.
"""
from __future__ import annotations

import contextlib
import json
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import cordis_b5_fixture as fx  # noqa: E402
import v29.migrations as migrations  # noqa: E402
import test_stream_model_append as mt  # noqa: E402
from v29.cordis.stream_reader import (  # noqa: E402
    ReadPrincipal,
    SqlStreamPageSource,
    StreamReader,
)
from v29.cordis.stream_writer import ModelTextWriter  # noqa: E402
from v29.runtime.deepseek_adapter import PROVIDER_MODEL  # noqa: E402
from v29.runtime.provider_stream import ProviderStreamOutcome, ProviderTextStream, build_provider_stream  # noqa: E402
from v29.streams import contracts as wire  # noqa: E402
from v29.streams import cursor as stream_cursor  # noqa: E402
from v29.streams import producer as producer_mod  # noqa: E402
from v29.streams.payload_store import ImmutableByteStore  # noqa: E402
from v29.streams.sink import (  # noqa: E402
    ChunkLatch,
    DISPOSITION_COMMITTED,
    DISPOSITION_REFUSED,
    DISPOSITION_REPLAY,
    ModelTextSink,
    REASON_WRITE,
)

CASES = 0
TEXT_ONE = "provider delta one ✓"
TEXT_TWO = "provider delta two 世界"
REASONING_SECRET = "reasoning-secret-must-never-reach-r2"



def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _sse(event: Mapping[str, Any]) -> bytes:
    return b"data: " + json.dumps(event, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n\n"


def _event(**kwargs: Any) -> dict[str, Any]:
    payload = {"model": PROVIDER_MODEL}
    payload.update(kwargs)
    return payload


class FakeResponse:
    def __init__(self, chunks: Iterable[bytes], hook) -> None:
        self.status_code = 200
        self._chunks = chunks
        self._hook = hook

    def iter_bytes(self) -> Iterable[bytes]:
        for index, chunk in enumerate(self._chunks):
            if self._hook is not None:
                self._hook(index, chunk)
            yield chunk


class FakeTransport:
    """Deterministic SSE transport; it owns no socket and no provider object."""

    def __init__(self, chunks: Iterable[bytes], hook=None) -> None:
        self.chunks = list(chunks)
        self.hook = hook
        self.requests: list[bytes] = []

    def post_stream(self, *, body: bytes, deadline_monotonic: float):
        self.requests.append(bytes(body))
        return contextlib.nullcontext(FakeResponse(self.chunks, self.hook))


def _stream_chunks(
    deltas: list[str],
    *,
    reasoning: str = REASONING_SECRET,
    split_multibyte: bool = False,
) -> list[bytes]:
    events: list[bytes] = []
    for text in deltas:
        events.append(_sse(_event(choices=[{"index": 0, "delta": {"content": text}}])))
    events.append(_sse(_event(choices=[{"index": 0, "delta": {"reasoning_content": reasoning}}])))
    events.append(_sse(_event(choices=[{"index": 0, "finish_reason": "stop"}])))
    events.append(_sse(_event(choices=[], usage={"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7})))
    events.append(b"data: [DONE]\n\n")
    if not split_multibyte:
        return events
    # Split the multi-byte delta's bytes across two transport chunks so the SSE
    # decoder must reassemble one UTF-8 code point from two byte fragments.
    target = events[1]
    marker = TEXT_TWO.encode("utf-8")
    offset = target.index(marker)
    cut = offset + 1  # inside the first three-byte character of the delta
    events[1:2] = [target[:cut], target[cut:]]
    return events


class CountingWriter:
    """Offline append surface used for the degradation/dedupe proofs."""

    def __init__(self, *, fail_at: int | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.fail_at = fail_at
        self.sequence = 900

    def append(self, request: Mapping[str, Any]) -> wire.AppendModelTextResult:
        self.calls.append(dict(request))
        if self.fail_at is not None and len(self.calls) == self.fail_at:
            raise RuntimeError("scripted append failure")
        self.sequence += 1
        return wire.AppendModelTextResult(
            "committed",
            event_id=str(uuid.uuid4()),
            global_seq=self.sequence,
            delta_index=int(request["delta_index"]),
        )


def _producer() -> producer_mod.ModelTextProducer:
    return producer_mod.ModelTextProducer(
        run_id=str(uuid.uuid4()),
        effect_id=str(uuid.uuid4()),
        claim=wire.ClaimToken(attempt=1, fence=1, owner="g8s-provider-test"),
    )


# ---------------------------------------------------------------------------
# Offline: callback wiring, duplicate delivery, degradation
# ---------------------------------------------------------------------------


def check_offline_contract(root: Path) -> None:
    producer = _producer()
    store = ImmutableByteStore(root, run_id=producer.run_id)
    writer = CountingWriter()
    sink = ModelTextSink(store=store, writer=writer, producer=producer)
    stream = build_provider_stream(sink=sink, producer=producer)
    check(stream.message_id == producer.effect_id, "provider stream message id is the effect id")
    check(stream.delta_index_from == 1, "provider delta indexes start at 1")
    check(not sink.latch.enabled, "provider wiring leaves the latch disabled by default")
    try:
        build_provider_stream(sink=sink, producer=_producer())
    except ValueError as exc:
        check("same run/effect" in str(exc), "provider stream refuses a mismatched sink")
    else:
        raise AssertionError("a mismatched sink was accepted")

    transport = FakeTransport(_stream_chunks([TEXT_ONE, TEXT_TWO]))
    outcome = stream.run(transport, b'{"request":"synthetic"}', deadline_monotonic=time.monotonic() + 30)
    check(isinstance(outcome, ProviderStreamOutcome), "run returns the closed outcome")
    check(outcome.result.disposition == "responded_ok", f"fake stream succeeds: {outcome.result.disposition}")
    check(outcome.result.value["text"] == TEXT_ONE + TEXT_TWO, "adapter reassembles the same visible text")
    check(outcome.result.value["final"] is True, "finish_reason stop is final")
    check(outcome.frozen_reason is None and outcome.committed_deltas == 2, "two deltas committed, none frozen")
    check(len(writer.calls) == 2, "each provider delta is one append")
    check([call["delta_index"] for call in writer.calls] == [1, 2], "provider delta indexes 1, 2")
    check(all(call["message_id"] == producer.effect_id for call in writer.calls), "every append names the effect message")
    check(store.read(writer.calls[0]["payload_ref"]["sha256"] and
                     "sha256:" + writer.calls[0]["payload_ref"]["sha256"]) == TEXT_ONE.encode("utf-8"),
          "first delta bytes are exact")
    check(store.read("sha256:" + writer.calls[1]["payload_ref"]["sha256"]) == TEXT_TWO.encode("utf-8"),
          "second delta bytes are exact")
    check(REASONING_SECRET not in "".join(call["payload_ref"]["sha256"] for call in writer.calls),
          "reasoning text never becomes a payload reference")

    # Re-delivering both deltas is a local replay and issues no second append.
    replay_one = stream.on_content(1, TEXT_ONE)
    replay_two = stream.on_content(2, TEXT_TWO)
    check(replay_one.disposition == DISPOSITION_REPLAY and replay_two.disposition == DISPOSITION_REPLAY,
          "duplicate delivery is a replay")
    check(len(writer.calls) == 2, "duplicate delivery never resends")
    check(store.usage() == len(TEXT_ONE.encode()) + len(TEXT_TWO.encode()), "duplicate delivery stores no bytes")

    # A different text on an already committed index freezes instead of rewriting.
    conflict = stream.on_content(2, "different")
    check(conflict.disposition == DISPOSITION_REFUSED, "conflicting duplicate is refused")
    check(sink.frozen_reason is not None, "conflicting duplicate freezes the producer")

    # Sink failure: the model result is still a normal success, the committed
    # prefix stays and nothing is resent.
    fail_producer = _producer()
    fail_store = ImmutableByteStore(root, run_id=fail_producer.run_id)
    fail_writer = CountingWriter(fail_at=2)
    fail_sink = ModelTextSink(store=fail_store, writer=fail_writer, producer=fail_producer)
    fail_stream = build_provider_stream(sink=fail_sink, producer=fail_producer)
    fail_transport = FakeTransport(_stream_chunks([TEXT_ONE, TEXT_TWO]))
    failed = fail_stream.run(fail_transport, b"{}", deadline_monotonic=time.monotonic() + 30)
    check(failed.result.disposition == "responded_ok", "a sink failure is not reported as an uncertain send")
    check(failed.result.value["text"] == TEXT_ONE + TEXT_TWO, "the model result keeps its visible text")
    check(failed.committed_deltas == 1, "only the committed prefix remains")
    check(failed.frozen_reason is not None and failed.frozen_reason.startswith(REASON_WRITE),
          f"sink failure freezes with {failed.frozen_reason}")
    check(len(fail_writer.calls) == 2, "the failing append was attempted exactly once")
    check(len(fail_store.orphans()) == 1, "the rejected delta's durable bytes are recorded as an orphan")
    check(fail_stream.on_content(3, "after failure").disposition == DISPOSITION_REFUSED,
          "a frozen provider stream appends nothing further")
    check(len(fail_writer.calls) == 2, "a frozen provider stream never retries")

    check(not hasattr(fail_sink, "replace_final") and not hasattr(stream, "replace_final"),
          "no fabricated final-only replacement API is exposed")


# ---------------------------------------------------------------------------
# Live: real chain, independent commits before completion, exact bytes
# ---------------------------------------------------------------------------


def _entry_count(observer: Any, run_id: str) -> int:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id=%s::uuid",
            (run_id,),
        )
        count = int(cursor.fetchone()[0])
    observer.rollback()
    return count


def _entry_texts(observer: Any, store: ImmutableByteStore, run_id: str) -> list[str]:
    with observer.cursor() as cursor:
        cursor.execute(
            "SELECT payload_ref, byte_length FROM v29_cordis.run_stream_entries"
            " WHERE run_id=%s::uuid ORDER BY global_seq",
            (run_id,),
        )
        rows = cursor.fetchall()
    observer.rollback()
    texts = []
    for payload_ref, byte_length in rows:
        check(str(payload_ref).startswith("sha256:"), "entry reference is a sha256 reference")
        data = store.read(str(payload_ref), 0, int(byte_length))
        texts.append(data.decode("utf-8"))
    return texts


def check_live_provider_stream() -> None:
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g8s-next")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-provider-stream") as cluster:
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
        root = Path(tempfile.mkdtemp(prefix="v29-r2-provider-"))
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
            observations: dict[int, int] = {}
            latch_order: list[int] = []

            def hook(index: int, chunk: bytes) -> None:
                # Fires before the transport hands the frame to the adapter.
                observations[index] = _entry_count(world.bootstrap, run_id)

            sink.latch = ChunkLatch(after_commit=lambda index, result: latch_order.append(index))
            stream = ProviderTextStream(sink=sink, producer=producer)
            transport = FakeTransport(_stream_chunks([TEXT_ONE, TEXT_TWO], split_multibyte=True), hook=hook)
            outcome = stream.run(transport, b'{"synthetic":true}', deadline_monotonic=time.monotonic() + 60)

            check(transport.requests == [b'{"synthetic":true}'], "the provider request is passed through unchanged")
            check(outcome.result.disposition == "responded_ok", f"streamed model result ok: {outcome.result.disposition}")
            check(outcome.result.value["text"] == TEXT_ONE + TEXT_TWO, "multi-byte split text is reassembled")
            check(outcome.committed_deltas == 2 and outcome.frozen_reason is None, "both deltas committed, none frozen")
            check(outcome.message_id == effect_id, "outcome message id is the effect id")
            check(latch_order == [1, 2], "after_commit fired once per committed delta")
            check(observations.get(0) == 0, "nothing was committed before the first delta")
            check(observations.get(1) == 1, "delta 1 was committed before delta 2 was delivered")
            check(observations.get(2) == 1, "delta 2 stays uncommitted while its split bytes are incomplete")
            check(observations.get(4) == 2, "both deltas were committed before the finish frame")
            check(_entry_texts(world.bootstrap, store, run_id) == [TEXT_ONE, TEXT_TWO],
                  "the durable entries hold the exact provider text")
            check(_entry_count(world.bootstrap, run_id) == 2, "two deltas produced exactly two entries")
            check(store.usage() == len(TEXT_ONE.encode()) + len(TEXT_TWO.encode()),
                  "store holds exactly the two visible deltas")

            # Reasoning / request / raw frames never enter the database.
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT payload::text FROM v29_cordis.events"
                    " WHERE effect_id=%s::uuid",
                    (effect_id,),
                )
                payloads = [str(row[0]) for row in cursor.fetchall()]
            world.bootstrap.rollback()
            joined = "\n".join(payloads)
            check(REASONING_SECRET not in joined, "reasoning content never reaches an event payload")
            check(TEXT_ONE not in joined and TEXT_TWO not in joined, "visible text never reaches an event payload")
            check("synthetic" not in joined, "the provider request body never reaches an event payload")
            check(all("payload_ref" in payload for payload in payloads), "event payloads carry only references")

            # A fresh sink for the same effect sees the server replay, not a
            # resend, and no entry/byte is added.
            restarted = ModelTextSink(
                store=store,
                writer=ModelTextWriter(world.runtime),
                producer=producer,
            )
            server_replay = restarted.emit(1, TEXT_ONE)
            check(server_replay.disposition == DISPOSITION_REPLAY, "a restarted sink receives the server replay")
            check(_entry_count(world.bootstrap, run_id) == 2, "a restarted sink adds no entry")
            check(store.usage() == len(TEXT_ONE.encode()) + len(TEXT_TWO.encode()), "a restarted sink adds no bytes")

            # Settle the normal run: the committed prefix is complete, so the
            # final-only trigger must write no replacement fact.
            normal_text = TEXT_ONE + TEXT_TWO
            _raw, normal_settle, _request = fx.advance(
                world.runtime, effect_id,
                fx.success({"kind": "model_call",
                            "result": {"text": normal_text, "tool_calls": [], "interaction": None,
                                       "final": True, "usage": None}}, claim),
                label="provider normal settle",
            )
            check(normal_settle.get("disposition") in {"committed", "replay"},
                  f"normal model settlement committed: {normal_settle}")
            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_model_final WHERE run_id=%s::uuid",
                    (run_id,),
                )
                normal_final_rows = int(cursor.fetchone()[0])
            world.bootstrap.rollback()
            check(normal_final_rows == 0, "a complete committed prefix writes no final-only fact")

            # Degraded run: delta 1 commits, delta 2's sink append fails, and the
            # model still settles the real final text.  The deferred terminal
            # trigger writes one replacement descriptor in the terminal commit.
            degraded = mt._start_run(world)
            degraded_run = degraded["run_id"]
            mt._ensure_stream(world.runtime, degraded_run)
            degraded_effect = mt._ready_model_effect(world.bootstrap, degraded_run)
            degraded_claim = mt._claim_effect(world.runtime, degraded_effect)
            degraded_producer = producer_mod.ModelTextProducer(
                run_id=degraded_run, effect_id=degraded_effect,
                claim=wire.ClaimToken.from_mapping(degraded_claim),
            )
            degraded_store = ImmutableByteStore(root, run_id=degraded_run)

            class FailSecondWriter:
                def __init__(self, writer: Any) -> None:
                    self.writer = writer
                    self.calls = 0

                def append(self, request: Mapping[str, Any]):
                    self.calls += 1
                    if self.calls == 2:
                        raise RuntimeError("injected sink append failure")
                    return self.writer.append(request)

            degraded_real_writer = ModelTextWriter(world.runtime)
            fail_writer = FailSecondWriter(degraded_real_writer)
            degraded_sink = ModelTextSink(
                store=degraded_store, writer=fail_writer, producer=degraded_producer,
            )
            first_emission = degraded_sink.emit(1, TEXT_ONE)
            check(first_emission.disposition == DISPOSITION_COMMITTED, "degraded run commits delta 1")
            second_emission = degraded_sink.emit(2, TEXT_TWO)
            check(second_emission.disposition == DISPOSITION_REFUSED, "degraded run refuses delta 2")
            check(degraded_sink.frozen_reason is not None
                  and degraded_sink.frozen_reason.startswith(REASON_WRITE),
                  "degraded run freezes on the injected append failure")
            check(fail_writer.calls == 2, "the failed append is attempted exactly once")
            degraded_final_text = TEXT_ONE + TEXT_TWO
            _raw, degraded_settle, _request = fx.advance(
                world.runtime, degraded_effect,
                fx.success({"kind": "model_call",
                            "result": {"text": degraded_final_text, "tool_calls": [],
                                       "interaction": None, "final": True, "usage": None}},
                           degraded_claim),
                label="provider degraded settle",
            )
            check(degraded_settle.get("disposition") in {"committed", "replay"},
                  f"degraded model settlement committed: {degraded_settle}")

            with world.bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT message_id::text, settled_model_effect::text, replaces_through_seq,"
                    "       outcome_digest, terminal_global_seq"
                    "  FROM v29_cordis.run_stream_model_final WHERE run_id=%s::uuid",
                    (degraded_run,),
                )
                final_rows = cursor.fetchall()
                cursor.execute(
                    "SELECT session_id::text, binding_generation, terminal_global_seq"
                    "  FROM v29_cordis.run_stream_state WHERE run_id=%s::uuid",
                    (degraded_run,),
                )
                session_id, binding_generation, degraded_marker = cursor.fetchone()
                cursor.execute(
                    "SELECT outcome_digest FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                    (degraded_effect,),
                )
                effect_digest = cursor.fetchone()[0]
            world.bootstrap.rollback()
            check(len(final_rows) == 1, f"degraded run writes exactly one final-only fact: {final_rows}")
            message_id, settled_effect, replaces_seq, outcome_digest, final_marker = final_rows[0]
            check(message_id == degraded_effect and settled_effect == degraded_effect,
                  "final-only fact names the degraded model effect/message")
            check(replaces_seq == 1, "final-only fact replaces the one committed chunk")
            check(outcome_digest == effect_digest, "final-only fact binds the settled outcome digest")
            check(final_marker == degraded_marker, "final-only fact uses the terminal marker")

            page_source = SqlStreamPageSource(
                lambda: cluster.connect(login=world.runtime_login)
            )
            reader = StreamReader(page_source, degraded_store)
            principal = ReadPrincipal(
                principal_id=world.runtime_login,
                session_id=session_id,
                run_id=degraded_run,
                binding_generation=binding_generation,
            )
            cursor = stream_cursor.StreamCursor(
                session_id=session_id, run_id=degraded_run,
                binding_generation=binding_generation,
                after_global_seq=degraded_marker,
            )
            final_page = reader.read(principal, cursor=cursor)
            check(final_page.tail_state == "terminal", "degraded read reaches the terminal marker")
            check(final_page.final is not None, "degraded read projects the final-only frame")
            assert final_page.final is not None
            check(final_page.final["kind"] == "model_text_final/v1"
                  and final_page.final["render"] == "replace",
                  "final-only projection is model_text_final/v1 replace")
            check(final_page.final["message_id"] == degraded_effect,
                  "final-only projection keeps the same message id")
            check(final_page.final["text"] == degraded_final_text,
                  "final-only projection reads the real final text")
            check(final_page.final["replaces_through_seq"] == 1,
                  "final-only projection replaces through the committed prefix")
            wire_final = final_page.to_wire()["final"]
            check(wire_final["render"] == "replace" and wire_final["terminal_global_seq"] == degraded_marker,
                  "final-only wire frame carries the marker")
            reread = reader.read(principal, cursor=cursor)
            check(reread.final == final_page.final, "re-reading the same cursor returns the same final frame")
        finally:
            world.close()
            shutil.rmtree(root, ignore_errors=True)
        check(not root.exists(), "provider scratch store removed")
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "provider stream scratch cleanup proof")


def main() -> int:
    root = Path(tempfile.mkdtemp(prefix="v29-r2-provider-offline-"))
    try:
        check_offline_contract(root)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    check(not root.exists(), "offline provider scratch store removed")
    check_live_provider_stream()
    print(f"[passed] v29 g8s provider stream; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(f"[failed] v29 g8s provider stream; cases={CASES}", file=sys.stderr)
        raise
