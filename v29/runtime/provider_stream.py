"""V29 G8-S S6: bridge DeepSeek streamed ``content`` deltas into the sink.

:func:`v29.runtime.deepseek_adapter.stream_complete` already emits exactly one
``on_content(delta_index, text)`` call per **non-empty** upstream ``content``
delta, with ``delta_index`` starting at 1.  This module wires that callback to a
:class:`v29.streams.sink.ModelTextSink` so each delta becomes one durable R2 byte
chunk plus exactly one independent append commit, while the model request itself
keeps running.

Frozen facts
------------

* ``message_id`` **is** the model effect id (the service-derived message
  identity), and ``delta_index`` is the adapter's 1-based index.  Neither is
  invented or renumbered here.
* Only the visible ``content`` text crosses into the sink.  The provider body
  (request, reasoning, raw SSE frames, usage) never reaches the database or the
  payload store: the database stores a ``sha256:`` reference and the store
  stores the model's visible text only.
* A sink failure freezes that producer's new-chunk eligibility; the model result
  is still returned unchanged, so a durable-prefix degradation is visible to the
  caller instead of being silently reported as an uncertain send.
* ``on_content`` never raises.  ``stream_complete`` treats an exception raised
  from the callback as an uncertain transport result, which would misreport a
  database problem as the model's; the sink converts every failure into a
  frozen state instead.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from v29.runtime.deepseek_adapter import ExecutionResult, stream_complete
from v29.streams.producer import ModelTextProducer
from v29.streams.sink import ModelTextSink, SinkEmission, SinkState


@dataclass(frozen=True)
class ProviderStreamOutcome:
    """One streamed completion plus the durable text state it produced."""

    result: ExecutionResult
    sink: SinkState

    @property
    def message_id(self) -> str:
        return self.sink.message_id

    @property
    def committed_deltas(self) -> int:
        return self.sink.committed_deltas

    @property
    def frozen_reason(self) -> str | None:
        return self.sink.frozen_reason


class ProviderTextStream:
    """One effect-bound provider stream whose visible text is sunk durably."""

    def __init__(self, *, sink: ModelTextSink, producer: ModelTextProducer) -> None:
        if not isinstance(sink, ModelTextSink):
            raise TypeError("sink must be a ModelTextSink")
        if not isinstance(producer, ModelTextProducer):
            raise TypeError("producer must be a ModelTextProducer")
        if sink.producer.effect_id != producer.effect_id or sink.producer.run_id != producer.run_id:
            raise ValueError("sink and producer must describe the same run/effect")
        self.sink = sink
        self.producer = producer

    @property
    def message_id(self) -> str:
        return self.producer.message_id

    @property
    def delta_index_from(self) -> int:
        return 1

    def on_content(self, delta_index: int, text: str) -> SinkEmission:
        """The exact callback shape ``stream_complete`` invokes; never raises."""

        return self.sink.emit(delta_index, text)

    def run(
        self,
        transport: Any,
        request: bytes,
        *,
        deadline_monotonic: float,
    ) -> ProviderStreamOutcome:
        """Drive one streamed completion and return its text-sink state.

        The transport and request are passed through unchanged; this adapter
        owns no model policy.  A sink freeze is reported through the outcome and
        never rewrites the model result.
        """

        result = stream_complete(
            transport,
            request,
            deadline_monotonic=deadline_monotonic,
            on_content=self.on_content,
        )
        return ProviderStreamOutcome(result=result, sink=self.sink.state())

    def state(self) -> SinkState:
        return self.sink.state()


def build_provider_stream(
    *,
    sink: ModelTextSink,
    producer: ModelTextProducer,
) -> ProviderTextStream:
    """Small explicit constructor mirroring the composition-root style."""

    return ProviderTextStream(sink=sink, producer=producer)


__all__ = [
    "ProviderStreamOutcome",
    "ProviderTextStream",
    "build_provider_stream",
]
