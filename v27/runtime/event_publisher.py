"""Single-writer transient event publication coordinator.

Publication state is process-local projection evidence.  It is never terminal
authority and is rebuilt after restart from authoritative QueryPort event
windows rather than from a local durable outbox.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Mapping

from v27.session.models import canonical_digest, freeze_json, thaw_json

PUBLICATION_ERRORS = frozenset({
    "invalid_publication", "writer_conflict", "stale_writer", "stream_mismatch",
    "authoritative_order_violation", "conflicting_event", "staged_delta_conflict",
})


class PublicationError(RuntimeError):
    def __init__(self, code: str):
        if code not in PUBLICATION_ERRORS:
            raise ValueError("publication error code")
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class PublicationEvent:
    seq: int
    kind: str
    payload: Mapping[str, Any] = field(default_factory=dict)
    revision: int = 0

    def __post_init__(self) -> None:
        if type(self.seq) is not int or self.seq < 0:
            raise PublicationError("invalid_publication")
        if not isinstance(self.kind, str) or not self.kind:
            raise PublicationError("invalid_publication")
        if type(self.revision) is not int or self.revision < 0:
            raise PublicationError("invalid_publication")
        object.__setattr__(self, "payload", freeze_json(self.payload))

    def to_mapping(self) -> dict[str, Any]:
        return {
            "seq": self.seq,
            "kind": self.kind,
            "payload": thaw_json(self.payload),
            "revision": self.revision,
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_mapping())


def _strict_int(value: Any) -> int:
    if type(value) is not int:
        raise PublicationError("invalid_publication")
    return value


def _strict_text(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise PublicationError("invalid_publication")
    return value


def _strict_bool(value: Any) -> bool:
    if type(value) is not bool:
        raise PublicationError("invalid_publication")
    return value


def _parse_event(item: Any) -> PublicationEvent:
    if isinstance(item, PublicationEvent):
        return item
    if not isinstance(item, Mapping):
        raise PublicationError("invalid_publication")
    try:
        seq = _strict_int(item["seq"])
        kind = _strict_text(item.get("kind", item.get("event_kind")))
        revision = _strict_int(item.get("revision", 0))
    except KeyError as exc:
        raise PublicationError("invalid_publication") from exc
    return PublicationEvent(seq, kind, item.get("payload") or {}, revision)


@dataclass(frozen=True)
class PublicationDelta:
    session_id: str
    run_id: str
    binding_generation: int
    events: tuple[PublicationEvent, ...] = ()
    terminal: bool = False
    details: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if (not isinstance(self.session_id, str) or not self.session_id
                or not isinstance(self.run_id, str) or not self.run_id
                or type(self.binding_generation) is not int or self.binding_generation < 1):
            raise PublicationError("invalid_publication")
        events = tuple(self.events)
        if any(not isinstance(item, PublicationEvent) for item in events):
            raise PublicationError("invalid_publication")
        for prior, current in zip(events, events[1:]):
            if current.seq <= prior.seq:
                raise PublicationError("authoritative_order_violation")
        object.__setattr__(self, "events", events)
        object.__setattr__(self, "details", freeze_json(self.details))
        if type(self.terminal) is not bool:
            raise PublicationError("invalid_publication")

    @property
    def stream_key(self) -> tuple[str, str]:
        return (self.session_id, self.run_id)

    def to_mapping(self) -> dict[str, Any]:
        result = thaw_json(self.details)
        result.update({
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "events": [item.to_mapping() for item in self.events],
            "terminal": self.terminal,
        })
        return result

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_mapping())

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "PublicationDelta":
        if not isinstance(value, Mapping):
            raise PublicationError("invalid_publication")
        core = {"session_id", "run_id", "binding_generation", "events", "terminal"}
        try:
            events = [_parse_event(item) for item in value.get("events") or []]
            details = {str(key): item for key, item in value.items() if key not in core}
            return cls(
                _strict_text(value["session_id"]), _strict_text(value["run_id"]),
                _strict_int(value["binding_generation"]), tuple(events),
                _strict_bool(value.get("terminal", False)), details,
            )
        except KeyError as exc:
            raise PublicationError("invalid_publication") from exc


@dataclass(frozen=True)
class PublicationWriterToken:
    stream_key: tuple[str, str]
    owner_id: str
    incarnation_id: str
    writer_seq: int


@dataclass(frozen=True)
class PublicationReceipt:
    stream_key: tuple[str, str]
    writer_seq: int
    delta_digest: str
    published_events: int
    terminal: bool
    replay: bool
    through_seq: int | None

    def to_mapping(self) -> dict[str, Any]:
        return {
            "stream_key": self.stream_key,
            "writer_seq": self.writer_seq,
            "delta_digest": self.delta_digest,
            "published_events": self.published_events,
            "terminal": self.terminal,
            "replay": self.replay,
            "through_seq": self.through_seq,
        }


@dataclass
class _StreamState:
    pending: PublicationDelta | None = None
    attempted_digest: str | None = None
    published: dict[int, str] = field(default_factory=dict)
    published_deltas: set[str] = field(default_factory=set)
    last_published_seq: int | None = None


class EventPublisher:
    """Serialize one writer per ``(session_id, run_id)`` publication stream."""

    def __init__(self, sink, *, incarnation_id: str | None = None):
        if not callable(sink) and not callable(getattr(sink, "write", None)):
            raise ValueError("publication sink")
        self.sink = sink
        self.incarnation_id = incarnation_id or uuid.uuid4().hex
        self._lock = threading.Lock()
        self._writer_seq = 0
        self._writers: dict[tuple[str, str], PublicationWriterToken] = {}
        self._streams: dict[tuple[str, str], _StreamState] = {}

    @staticmethod
    def _stream_key(session_id: str, run_id: str) -> tuple[str, str]:
        if not isinstance(session_id, str) or not session_id or not isinstance(run_id, str) or not run_id:
            raise PublicationError("invalid_publication")
        return (session_id, run_id)

    def _state(self, stream_key: tuple[str, str]) -> _StreamState:
        return self._streams.setdefault(stream_key, _StreamState())

    def claim_writer(self, session_id: str, run_id: str, owner_id: str) -> PublicationWriterToken:
        if not isinstance(owner_id, str) or not owner_id:
            raise PublicationError("writer_conflict")
        key = self._stream_key(session_id, run_id)
        with self._lock:
            current = self._writers.get(key)
            if current is not None:
                if current.owner_id == owner_id:
                    return current
                raise PublicationError("writer_conflict")
            self._writer_seq += 1
            token = PublicationWriterToken(key, owner_id, self.incarnation_id, self._writer_seq)
            self._writers[key] = token
            self._state(key)
            return token

    def release_writer(self, token: PublicationWriterToken) -> None:
        with self._lock:
            self._validate_writer_locked(token)
            del self._writers[token.stream_key]

    def _validate_writer_locked(self, token: PublicationWriterToken) -> None:
        if not isinstance(token, PublicationWriterToken) or token.incarnation_id != self.incarnation_id:
            raise PublicationError("stale_writer")
        if self._writers.get(token.stream_key) != token:
            raise PublicationError("stale_writer")

    @staticmethod
    def _same_event(left: PublicationEvent, right: PublicationEvent) -> bool:
        return left.digest == right.digest

    def _merge(self, state: _StreamState, pending: PublicationDelta | None,
               delta: PublicationDelta) -> PublicationDelta:
        if pending is None and delta.digest in state.published_deltas:
            return delta
        if pending is not None and state.attempted_digest == pending.digest and pending.digest != delta.digest:
            # Once a write has been attempted, publication success/loss is uncertain.
            # Only the identical staged delta may be retried; new events wait for
            # a later batch instead of rewriting the uncertain write.
            raise PublicationError("staged_delta_conflict")
        if pending is not None and (pending.terminal or delta.terminal) and pending.digest != delta.digest:
            # Terminal publication retries must be exactly the staged delta.
            # Event-only deltas may still coalesce; terminal projections may not
            # be rewritten while publication of an earlier terminal is pending.
            raise PublicationError("staged_delta_conflict")
        by_seq: dict[int, PublicationEvent] = {}
        if pending is not None:
            by_seq.update({item.seq: item for item in pending.events})
        for event in delta.events:
            published_digest = state.published.get(event.seq)
            if published_digest is not None:
                if published_digest != event.digest:
                    raise PublicationError("conflicting_event")
                continue
            if state.last_published_seq is not None and event.seq < state.last_published_seq:
                raise PublicationError("authoritative_order_violation")
            existing = by_seq.get(event.seq)
            if existing is not None and not self._same_event(existing, event):
                raise PublicationError("conflicting_event")
            by_seq[event.seq] = event
        events = tuple(by_seq[key] for key in sorted(by_seq))
        base = pending if pending is not None else delta
        return PublicationDelta(
            base.session_id, base.run_id, base.binding_generation,
            events, base.terminal or delta.terminal, base.details,
        )

    def stage(self, token: PublicationWriterToken, delta: PublicationDelta | Mapping[str, Any]) -> PublicationDelta:
        value = delta if isinstance(delta, PublicationDelta) else PublicationDelta.from_mapping(delta)
        if value.stream_key != token.stream_key:
            raise PublicationError("stream_mismatch")
        with self._lock:
            self._validate_writer_locked(token)
            state = self._state(token.stream_key)
            merged = self._merge(state, state.pending, value)
            state.pending = merged
            return merged

    def _write(self, delta: PublicationDelta) -> None:
        writer = getattr(self.sink, "write", None)
        if callable(writer):
            writer(delta)
        else:
            self.sink(delta)

    def publish(self, token: PublicationWriterToken) -> PublicationReceipt:
        # The stream lock serializes same-writer publication as well as writer
        # ownership.  Holding it over the sink call prevents another callback
        # from changing the staged batch while this write is in flight.
        with self._lock:
            self._validate_writer_locked(token)
            state = self._state(token.stream_key)
            pending = state.pending
            if pending is None:
                return PublicationReceipt(
                    token.stream_key, token.writer_seq, "", 0, False, True,
                    state.last_published_seq,
                )
            if pending.digest in state.published_deltas:
                state.pending = None
                return PublicationReceipt(
                    token.stream_key, token.writer_seq, pending.digest,
                    len(pending.events), pending.terminal, True, state.last_published_seq,
                )

            # If the sink raises, no publication cursor advances.  A later
            # retry uses this identical immutable delta object and canonical bytes.
            state.attempted_digest = pending.digest
            self._write(pending)
            if state.pending is not pending:
                raise PublicationError("staged_delta_conflict")
            state.attempted_digest = None
            for event in pending.events:
                state.published[event.seq] = event.digest
            if pending.events:
                state.last_published_seq = max(
                    pending.events[-1].seq,
                    -1 if state.last_published_seq is None else state.last_published_seq,
                )
            state.published_deltas.add(pending.digest)
            state.pending = None
            return PublicationReceipt(
                token.stream_key, token.writer_seq, pending.digest,
                len(pending.events), pending.terminal, False, state.last_published_seq,
            )

    def publish_delta(self, token: PublicationWriterToken,
                      delta: PublicationDelta | Mapping[str, Any]) -> PublicationReceipt:
        self.stage(token, delta)
        return self.publish(token)

    def publish_terminal_delta(self, delta: Mapping[str, Any]) -> PublicationReceipt:
        value = PublicationDelta.from_mapping(delta)
        with self._lock:
            token = self._writers.get(value.stream_key)
        if token is None:
            token = self.claim_writer(value.session_id, value.run_id, "terminal-barrier")
        elif token.owner_id != "terminal-barrier":
            raise PublicationError("writer_conflict")
        return self.publish_delta(token, value)

    def __call__(self, delta: Mapping[str, Any]) -> PublicationReceipt:
        return self.publish_terminal_delta(delta)

    def rebuild_from_query(self, token: PublicationWriterToken, evidence: Mapping[str, Any],
                           *, after_event_seq: int = 0) -> PublicationReceipt:
        """Rebuild discardable projection state from QueryPort evidence only."""
        if not isinstance(evidence, Mapping) or type(after_event_seq) is not int or after_event_seq < 0:
            raise PublicationError("invalid_publication")
        events = []
        for item in evidence.get("events") or []:
            if not isinstance(item, Mapping):
                raise PublicationError("invalid_publication")
            event = _parse_event(item)
            if event.seq > after_event_seq:
                events.append(event)
        snapshot = evidence.get("snapshot") if isinstance(evidence.get("snapshot"), Mapping) else {}
        delta = PublicationDelta(
            token.stream_key[0], token.stream_key[1],
            _strict_int(evidence.get("binding_generation", 1)),
            tuple(events), _strict_bool(evidence.get("terminal", snapshot.get("terminal", False))),
            {"rebuild": True},
        )
        self.stage(token, delta)
        return self.publish(token)

    def pending_digest(self, stream_key: tuple[str, str]) -> str | None:
        with self._lock:
            pending = self._state(stream_key).pending
            return None if pending is None else pending.digest


class InMemoryPublicationSink:
    """Idempotent in-memory sink useful for local projections and gates."""

    def __init__(self):
        self.events: dict[tuple[str, str, int], str] = {}
        self.ordered_events: list[dict[str, Any]] = []
        self.batches: list[dict[str, Any]] = []
        self.batch_digests: set[str] = set()

    def write(self, delta: PublicationDelta) -> None:
        if delta.digest in self.batch_digests:
            return
        for event in delta.events:
            key = (delta.session_id, delta.run_id, event.seq)
            prior = self.events.get(key)
            if prior is not None and prior != event.digest:
                raise PublicationError("conflicting_event")
        for event in delta.events:
            key = (delta.session_id, delta.run_id, event.seq)
            if key not in self.events:
                self.events[key] = event.digest
                self.ordered_events.append(event.to_mapping())
        self.batch_digests.add(delta.digest)
        self.batches.append(delta.to_mapping())


__all__ = [
    "PUBLICATION_ERRORS",
    "EventPublisher",
    "InMemoryPublicationSink",
    "PublicationDelta",
    "PublicationError",
    "PublicationEvent",
    "PublicationReceipt",
    "PublicationWriterToken",
]
