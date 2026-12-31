"""V29 G8-S S6: model-text delta sink (durable bytes + one append per delta).

The sink is the single bridge between an upstream model stream and the durable
text stream.  For every **non-empty** ``content`` delta it:

1. persists the exact delta text in the run-scoped immutable byte store
   (outside any database transaction),
2. optionally waits on an injected :class:`ChunkLatch` hook *before* any
   transaction is opened,
3. calls :meth:`v29.cordis.stream_writer.ModelTextWriter.append` exactly once,
   which owns exactly one transaction and one commit.

It never merges deltas, never splits a delta, never re-sends a delta that is
already committed, and never stores body text in the database.  A failed store
or append freezes that producer's *new-chunk* eligibility: the committed prefix
stays readable and later deltas are refused locally instead of being retried or
renumbered.

Waiting for a latch never holds a database transaction: ``before_append`` runs
before the writer is called (the writer requires an idle connection) and
``after_commit`` runs after the writer has committed.  Both hooks default to
``None`` (disabled), so production behaviour is unchanged; tests and the A3
orchestration can inject them.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from v29.streams import contracts as wire
from v29.streams.contracts import AppendModelTextResult
from v29.streams.payload_store import (
    ImmutableByteStore,
    PayloadStoreError,
    StoredChunk,
)
from v29.streams.producer import ModelTextProducer

REASON_EMPTY = "empty_delta"
REASON_FROZEN = "sink_frozen"
REASON_STORE = "payload_store_failed"
REASON_WRITE = "append_failed"
REASON_REJECTED = "append_rejected"
REASON_INDEX = "delta_index_out_of_order"
REASON_DUPLICATE = "delta_index_conflict"
REASON_LATCH = "chunk_latch_failed"

DISPOSITION_COMMITTED = "committed"
DISPOSITION_REPLAY = "replay"
DISPOSITION_SKIPPED = "skipped"
DISPOSITION_REFUSED = "refused"


@dataclass
class ChunkLatch:
    """Optional ordering hooks used by the A3 orchestration; default disabled.

    ``before_append(delta_index, text)`` runs after the bytes are durable and
    before the append transaction starts.  ``after_commit(delta_index, result)``
    runs after the append committed.  Raising from either hook freezes the sink;
    it never changes the delta boundary or the stored bytes.
    """

    after_commit: Callable[[int, AppendModelTextResult], None] | None = None
    before_append: Callable[[int, str], None] | None = None

    @property
    def enabled(self) -> bool:
        return self.after_commit is not None or self.before_append is not None

    def wait_before_append(self, delta_index: int, text: str) -> None:
        if self.before_append is not None:
            self.before_append(delta_index, text)

    def notify_after_commit(self, delta_index: int, result: AppendModelTextResult) -> None:
        if self.after_commit is not None:
            self.after_commit(delta_index, result)


@dataclass(frozen=True)
class SinkEmission:
    """One delta outcome; ``reason`` is set for every non-accepted emission."""

    delta_index: int
    disposition: str
    reason: str | None = None
    event_id: str | None = None
    global_seq: int | None = None
    payload_ref: str | None = None
    byte_length: int = 0

    @property
    def accepted(self) -> bool:
        return self.disposition in (DISPOSITION_COMMITTED, DISPOSITION_REPLAY)

    def as_mapping(self) -> dict[str, Any]:
        return {
            "delta_index": self.delta_index,
            "disposition": self.disposition,
            "reason": self.reason,
            "event_id": self.event_id,
            "global_seq": self.global_seq,
            "payload_ref": self.payload_ref,
            "byte_length": self.byte_length,
        }


@dataclass(frozen=True)
class SinkState:
    """Immutable snapshot of one sink's committed prefix and freeze reason."""

    effect_id: str
    message_id: str
    committed_deltas: int
    replay_deltas: int
    frozen_reason: str | None
    emissions: tuple[SinkEmission, ...]

    @property
    def frozen(self) -> bool:
        return self.frozen_reason is not None


class ModelTextSink:
    """One producer's delta sink: store bytes, append once, freeze on failure."""

    def __init__(
        self,
        *,
        store: ImmutableByteStore,
        writer: Any,
        producer: ModelTextProducer,
        latch: ChunkLatch | None = None,
    ) -> None:
        if not isinstance(store, ImmutableByteStore):
            raise TypeError("store must be an ImmutableByteStore")
        if not isinstance(producer, ModelTextProducer):
            raise TypeError("producer must be a ModelTextProducer")
        if not callable(getattr(writer, "append", None)):
            raise TypeError("writer must expose append(request)")
        if latch is not None and not isinstance(latch, ChunkLatch):
            raise TypeError("latch must be a ChunkLatch")
        if store.run_id is not None and store.run_id != producer.run_id:
            raise ValueError("store run scope does not match the producer run")
        self.store = store
        self.writer = writer
        self.producer = producer
        self.latch = latch if latch is not None else ChunkLatch()
        self._committed: dict[int, SinkEmission] = {}
        self._replay = 0
        self._next_index = 1
        self._frozen_reason: str | None = None
        self._emissions: list[SinkEmission] = []

    # -- state -----------------------------------------------------------

    @property
    def frozen(self) -> bool:
        return self._frozen_reason is not None

    @property
    def frozen_reason(self) -> str | None:
        return self._frozen_reason

    @property
    def next_index(self) -> int:
        return self._next_index

    @property
    def committed_count(self) -> int:
        return len(self._committed)

    def state(self) -> SinkState:
        return SinkState(
            effect_id=self.producer.effect_id,
            message_id=self.producer.message_id,
            committed_deltas=len(self._committed),
            replay_deltas=self._replay,
            frozen_reason=self._frozen_reason,
            emissions=tuple(self._emissions),
        )

    def freeze(self, reason: str) -> None:
        """Freeze new-chunk eligibility; the first reason wins."""

        if self._frozen_reason is None:
            self._frozen_reason = reason if reason else REASON_FROZEN

    # -- emit ------------------------------------------------------------

    def emit(self, delta_index: Any, text: Any) -> SinkEmission:
        """Handle exactly one upstream delta; never raises.

        A non-accepted emission freezes the sink.  The method deliberately
        catches every failure: a sink problem must degrade the stream (unreadable
        tail, frozen producer) instead of being reported as an uncertain model
        send by the streaming adapter.
        """

        if self._frozen_reason is not None:
            return self._record(SinkEmission(int_or_zero(delta_index), DISPOSITION_REFUSED, REASON_FROZEN))
        if type(delta_index) is not int or delta_index < 1:
            self.freeze(REASON_INDEX)
            return self._record(SinkEmission(int_or_zero(delta_index), DISPOSITION_REFUSED, REASON_INDEX))
        if not isinstance(text, str):
            self.freeze(REASON_STORE)
            return self._record(SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_STORE))
        if not text:
            # Provider callbacks are already non-empty; an empty value is never a
            # chunk and never advances the index.
            return self._record(SinkEmission(delta_index, DISPOSITION_SKIPPED, REASON_EMPTY))

        known = self._committed.get(delta_index)
        if known is not None:
            try:
                ref = wire.payload_ref_for_bytes(text.encode("utf-8"))
            except wire.ModelTextContractError:
                self.freeze(REASON_STORE)
                return self._record(SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_STORE))
            if ref.r2_ref == known.payload_ref and ref.byte_length == known.byte_length:
                # Already committed: no second store write, no second append.
                self._replay += 1
                return self._record(
                    SinkEmission(
                        delta_index,
                        DISPOSITION_REPLAY,
                        None,
                        known.event_id,
                        known.global_seq,
                        known.payload_ref,
                        known.byte_length,
                    )
                )
            self.freeze(REASON_DUPLICATE)
            return self._record(SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_DUPLICATE))

        if delta_index != self._next_index:
            self.freeze(REASON_INDEX)
            return self._record(SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_INDEX))

        try:
            stored = self.store.put(text, run_id=self.producer.run_id)
        except PayloadStoreError as exc:
            self.freeze(REASON_STORE + ":" + exc.reason)
            return self._record(SinkEmission(delta_index, DISPOSITION_REFUSED, exc.reason))
        except Exception:  # noqa: BLE001 - a sink failure must degrade, not raise
            self.freeze(REASON_STORE)
            return self._record(SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_STORE))

        try:
            # Runs with no open transaction: the writer requires an idle
            # connection and the latch must not overlap the append transaction.
            self.latch.wait_before_append(delta_index, text)
        except Exception:  # noqa: BLE001 - hook failure freezes the sink
            self._note_orphan(stored, REASON_LATCH)
            self.freeze(REASON_LATCH)
            return self._record(
                SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_LATCH, None, None, stored.payload_ref, stored.byte_length)
            )

        request = self.producer.request(delta_index=delta_index, payload_ref={
            "sha256": stored.sha256,
            "byte_length": stored.byte_length,
        })
        try:
            result = self.writer.append(request)
        except Exception:  # noqa: BLE001 - typed writer failure or a lost connection
            self._note_orphan(stored, REASON_WRITE)
            self.freeze(REASON_WRITE)
            return self._record(
                SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_WRITE, None, None, stored.payload_ref, stored.byte_length)
            )

        if not isinstance(result, AppendModelTextResult):
            self._note_orphan(stored, REASON_WRITE)
            self.freeze(REASON_WRITE)
            return self._record(
                SinkEmission(delta_index, DISPOSITION_REFUSED, REASON_WRITE, None, None, stored.payload_ref, stored.byte_length)
            )

        if not result.accepted:
            # A rejected append left no fact: the durable bytes are an orphan.
            self._note_orphan(stored, result.disposition or REASON_REJECTED)
            self.freeze(REASON_REJECTED + ":" + result.disposition)
            return self._record(
                SinkEmission(delta_index, DISPOSITION_REFUSED, result.disposition, None, None, stored.payload_ref, stored.byte_length)
            )

        emission = SinkEmission(
            delta_index,
            DISPOSITION_COMMITTED if result.committed else DISPOSITION_REPLAY,
            None,
            result.event_id,
            result.global_seq,
            stored.payload_ref,
            stored.byte_length,
        )
        self._committed[delta_index] = emission
        self._next_index = delta_index + 1
        if result.replay:
            self._replay += 1
        try:
            self.latch.notify_after_commit(delta_index, result)
        except Exception:  # noqa: BLE001 - the fact is already committed
            self.freeze(REASON_LATCH)
        return self._record(emission)

    # -- helpers ---------------------------------------------------------

    def _note_orphan(self, stored: StoredChunk, reason: str) -> None:
        try:
            self.store.note_orphan(stored, reason=reason)
        except Exception:  # noqa: BLE001 - recording must not hide the freeze
            pass

    def _record(self, emission: SinkEmission) -> SinkEmission:
        self._emissions.append(emission)
        return emission


def int_or_zero(value: Any) -> int:
    return value if type(value) is int and value >= 0 else 0


__all__ = [
    "ChunkLatch",
    "DISPOSITION_COMMITTED",
    "DISPOSITION_REFUSED",
    "DISPOSITION_REPLAY",
    "DISPOSITION_SKIPPED",
    "ModelTextSink",
    "REASON_DUPLICATE",
    "REASON_EMPTY",
    "REASON_FROZEN",
    "REASON_INDEX",
    "REASON_LATCH",
    "REASON_REJECTED",
    "REASON_STORE",
    "REASON_WRITE",
    "SinkEmission",
    "SinkState",
]
