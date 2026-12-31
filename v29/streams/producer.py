"""V29 G8-S S1/S2: model-text producer identity and delta-index CAS window.

The SQL entrypoint derives the whole producer identity from the committed model
effect claim; this module derives the *same* values on the client so a caller
can build a request without ever being able to name its own stream or producer.
It also mirrors the server-side ``delta_index`` CAS (start at 1, +1 per accepted
chunk, no gaps, no duplicate writes) so a buggy caller fails locally instead of
turning a protocol error into a durable stream gap.

Nothing here performs I/O, opens a connection or stores text bytes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Mapping

from v29.streams import contracts as wire
from v29.streams.contracts import (
    AppendModelTextResult,
    ClaimToken,
    PayloadRef,
    ProducerIdentity,
)


class ModelTextProducerError(RuntimeError):
    """A producer identity or delta-index transition is not admissible."""

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        self.detail = detail
        super().__init__(reason if not detail else f"{reason}: {detail}")


REASON_RETIRED_PRODUCER = "retired_producer"
REASON_CLAIM_MISMATCH = "claim_mismatch"
REASON_DELTA_GAP = "delta_index_gap"
REASON_DELTA_DUPLICATE = "delta_index_duplicate"
REASON_DELTA_CONFLICT = "delta_index_conflict"
REASON_INVALID_PAYLOAD_REF = "invalid_payload_ref"
REASON_UNEXPECTED_RESULT = "unexpected_result"


def validate_payload_ref(value: PayloadRef | Mapping[str, Any]) -> PayloadRef:
    """Return a validated :class:`PayloadRef` (digest + exact byte length)."""

    try:
        return value if isinstance(value, PayloadRef) else PayloadRef.from_mapping(value)
    except wire.ModelTextContractError as exc:
        raise ModelTextProducerError(REASON_INVALID_PAYLOAD_REF, str(exc)) from exc


@dataclass(frozen=True)
class ModelTextProducer:
    """One model-text stream producer incantation.

    ``run_id`` and ``effect_id`` are the committed run/effect identities and
    ``claim`` is the exact committed claim token.  A producer cannot be
    constructed from a caller-invented stream id: ``stream_id``, ``producer_id``
    and ``message_id`` are always derived.
    """

    run_id: str
    effect_id: str
    claim: ClaimToken

    def __post_init__(self) -> None:
        if not isinstance(self.claim, ClaimToken):
            raise ModelTextProducerError(REASON_CLAIM_MISMATCH, "claim must be a ClaimToken")
        try:
            wire.derive_producer_identity(self.effect_id, self.claim)
            wire.derive_producer_id(self.effect_id, self.claim)
        except wire.ModelTextContractError as exc:
            raise ModelTextProducerError(REASON_CLAIM_MISMATCH, str(exc)) from exc
        if not isinstance(self.run_id, str):
            raise ModelTextProducerError(REASON_CLAIM_MISMATCH, "run_id must be text")

    @property
    def identity(self) -> ProducerIdentity:
        return wire.derive_producer_identity(self.effect_id, self.claim)

    @property
    def stream_id(self) -> str:
        return wire.derive_stream_id(self.effect_id)

    @property
    def producer_id(self) -> str:
        return wire.derive_producer_id(self.effect_id, self.claim)

    @property
    def message_id(self) -> str:
        return wire.derive_message_id(self.effect_id)

    @property
    def attempt(self) -> int:
        return self.claim.attempt

    @property
    def fence(self) -> int:
        return self.claim.fence

    def event_payload(self, *, delta_index: int, payload_ref: PayloadRef | Mapping[str, Any]) -> dict[str, Any]:
        ref = validate_payload_ref(payload_ref)
        return wire.build_event_payload(
            run_id=self.run_id,
            effect_id=self.effect_id,
            claim=self.claim,
            delta_index=delta_index,
            payload_ref=ref,
        )

    def request(self, *, delta_index: int, payload_ref: PayloadRef | Mapping[str, Any]) -> dict[str, Any]:
        ref = validate_payload_ref(payload_ref)
        try:
            return wire.build_request(
                run_id=self.run_id,
                effect_id=self.effect_id,
                claim=self.claim,
                delta_index=delta_index,
                payload_ref=ref,
            )
        except wire.ModelTextContractError as exc:
            raise ModelTextProducerError(REASON_CLAIM_MISMATCH, str(exc)) from exc

    def request_bytes(
        self, *, delta_index: int, payload_ref: PayloadRef | Mapping[str, Any]
    ) -> bytes:
        return wire.canonical_request_bytes(self.request(delta_index=delta_index, payload_ref=payload_ref))

    def require_current_claim(self, *, attempt: int, fence: int) -> None:
        """Refuse a retired producer incantation before any database traffic.

        ``attempt``/``fence`` must be the live values read from the effect row.
        A newer live incantation means this producer was retired by a re-claim;
        an older live value means the caller is ahead of the committed claim.
        """

        live = (attempt, fence)
        mine = (self.claim.attempt, self.claim.fence)
        if live > mine:
            raise ModelTextProducerError(
                REASON_RETIRED_PRODUCER, f"live claim {live} retired producer {mine}"
            )
        if live < mine:
            raise ModelTextProducerError(
                REASON_CLAIM_MISMATCH, f"live claim {live} is behind producer {mine}"
            )


@dataclass
class DeltaIndexLedger:
    """Client-side mirror of the server ``delta_index`` CAS.

    The server remains authoritative: this ledger only refuses to *send* a gap
    or a duplicate, and it advances only on an accepted (committed or replay)
    response.  A rejected response never advances ``committed``.
    """

    committed: int = 0
    _pending: int | None = None
    _history: list[tuple[int, int]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if type(self.committed) is not int or self.committed < 0:
            raise ModelTextProducerError(REASON_DELTA_GAP, "committed must be a non-negative integer")

    @property
    def next_index(self) -> int:
        """The only index this producer may send next."""

        return self._pending if self._pending is not None else self.committed + 1

    @property
    def pending(self) -> int | None:
        return self._pending

    @property
    def history(self) -> tuple[tuple[int, int], ...]:
        """``(delta_index, global_seq)`` for every durably accepted chunk."""

        return tuple(self._history)

    def plan(self, delta_index: int | None = None) -> int:
        """Reserve the next chunk index, refusing gaps and duplicates.

        Calling :meth:`plan` twice without resolving the first reservation
        returns the same pending index (an explicit retry of the same exact
        descriptor), never a new one.
        """

        if delta_index is not None and (type(delta_index) is not int or delta_index < 1):
            raise ModelTextProducerError(REASON_DELTA_GAP, "delta_index must be a positive integer")
        if self._pending is not None:
            if delta_index is None or delta_index == self._pending:
                return self._pending
            raise ModelTextProducerError(
                REASON_DELTA_CONFLICT,
                f"pending delta_index {self._pending} cannot be replaced by {delta_index}",
            )
        expected = self.committed + 1
        if delta_index is not None:
            if delta_index > expected:
                raise ModelTextProducerError(
                    REASON_DELTA_GAP, f"delta_index {delta_index} skips the next index {expected}"
                )
            if delta_index < expected:
                raise ModelTextProducerError(
                    REASON_DELTA_DUPLICATE, f"delta_index {delta_index} is already committed"
                )
        self._pending = expected
        return expected

    def record(self, result: AppendModelTextResult) -> int:
        """Apply one append result; return the committed watermark.

        Only ``committed`` and ``replay`` advance the watermark, and only for the
        exact pending index.  ``conflict``/``gap``/``sealed``/``refused`` clear
        the reservation without consuming an index.
        """

        if not isinstance(result, AppendModelTextResult):
            raise ModelTextProducerError(REASON_UNEXPECTED_RESULT, "result must be an AppendModelTextResult")
        if result.accepted:
            if self._pending is None or result.delta_index != self._pending:
                raise ModelTextProducerError(
                    REASON_UNEXPECTED_RESULT,
                    f"accepted delta_index {result.delta_index} is not the pending {self._pending}",
                )
            self.committed = result.delta_index
            self._history.append((int(result.delta_index), int(result.global_seq)))
            self._pending = None
            return self.committed
        # ``AppendModelTextResult`` already closed the disposition set, so every
        # remaining value is a rejection: drop the reservation without consuming
        # an index and leave the watermark where it was.
        self._pending = None
        return self.committed

    def abandon(self, delta_index: int | None = None) -> None:
        """Drop the current reservation (for example after a local write error)."""

        if delta_index is None or self._pending == delta_index:
            self._pending = None

    def chunks(self) -> Iterator[tuple[int, int]]:
        return iter(tuple(self._history))


__all__ = [
    "ModelTextProducerError",
    "REASON_RETIRED_PRODUCER",
    "REASON_CLAIM_MISMATCH",
    "REASON_DELTA_GAP",
    "REASON_DELTA_DUPLICATE",
    "REASON_DELTA_CONFLICT",
    "REASON_INVALID_PAYLOAD_REF",
    "REASON_UNEXPECTED_RESULT",
    "validate_payload_ref",
    "ModelTextProducer",
    "DeltaIndexLedger",
]
