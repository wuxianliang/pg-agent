"""V29 G8-S S4 subscriptions: polling, shared poller, backpressure and wake.

The subscription surface is transport-neutral.  It provides the A1-read HTTP
adapter's bounded long poll and the full S4 manager:

* a bounded poll loop over :class:`~v29.cordis.stream_reader.StreamReader`
  pages (page count, wall-clock budget, byte/entry caps come from the reader);
* one handle per active client subscription, released on completion, timeout,
  disconnect or shutdown;
* an optional commit wake hint (:class:`PostgresWakeSource`) that is only an
  accelerator: a lost hint falls back to the poll interval, and a writer never
  waits for a listener;
* a shared poller (:class:`SharedStreamPoller`) that serves many listeners from
  one thread, with a per-listener bounded frame queue
  (:class:`BoundedFrameQueue`).  A full queue disconnects that listener instead
  of blocking the producer or silently merging control frames;
* **no cancellation**.  Dropping a subscription only releases the local handle;
  it never cancels the run, claims, or drives anything.

The wake channel is ``v29_stream_entry``; the SQL trigger publishes
``run_id:global_seq`` after an entry insert commits.  The Python side may drop
any or all notifications, so correctness always comes from the read + fallback
poll (G8-S common contract §2).
"""
from __future__ import annotations

import math
import re
import select
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable, Protocol

from v29.cordis.stream_reader import (
    DEFAULT_PAGE_ENTRIES,
    MAX_PAGE_BYTES,
    MAX_PAGE_ENTRIES,
    ReadPrincipal,
    StreamRead,
    StreamReaderError,
)

SUBSCRIPTION_SCHEMA = "v29-stream-subscription/v1"
POLL_STATUSES = frozenset(
    {"ready", "terminal", "paused", "timeout", "disconnected", "released"}
)
DEFAULT_POLL_INTERVAL_S = 0.05
DEFAULT_MAX_WAIT_S = 25.0
DEFAULT_MAX_PAGES = 8
MAX_POLL_INTERVAL_S = 5.0
MAX_WAIT_S = 300.0
MAX_PAGES = 64
MAX_ACTIVE_SUBSCRIPTIONS = 64
DEFAULT_FRAME_DEPTH = 64
MAX_FRAME_DEPTH = 64
_WAKE_CHANNEL = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")

_UUID_TEXT_LOWER_MAX = 36


class SubscriptionError(RuntimeError):
    """A local subscription misuse; never a run outcome."""

    code = "subscription_invalid"


class SubscriptionLimitError(SubscriptionError):
    code = "subscription_limit"


class SubscriptionReleasedError(SubscriptionError):
    code = "subscription_released"


def _uuid_text(value: Any, field: str) -> str:
    if type(value) is not str or len(value) != _UUID_TEXT_LOWER_MAX:
        raise SubscriptionError(field)
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError) as exc:
        raise SubscriptionError(field) from exc
    if str(parsed) != value:
        raise SubscriptionError(field)
    return value


def _duration(value: Any, field: str, *, maximum: float, allow_zero: bool = False) -> float:
    if type(value) not in (int, float) or isinstance(value, bool):
        raise SubscriptionError(field)
    number = float(value)
    if not math.isfinite(number) or number < 0 or number > maximum:
        raise SubscriptionError(field)
    if not allow_zero and number == 0:
        raise SubscriptionError(field)
    return number


def _bounded_int(value: Any, field: str, *, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise SubscriptionError(field)
    return value


@dataclass(frozen=True)
class PollLimits:
    """One bounded long-poll budget; construction validates every bound."""

    poll_interval_s: float = DEFAULT_POLL_INTERVAL_S
    max_wait_s: float = DEFAULT_MAX_WAIT_S
    max_pages: int = DEFAULT_MAX_PAGES
    limit: int = DEFAULT_PAGE_ENTRIES
    max_bytes: int = MAX_PAGE_BYTES

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "poll_interval_s",
            _duration(self.poll_interval_s, "poll_interval_s", maximum=MAX_POLL_INTERVAL_S),
        )
        object.__setattr__(
            self,
            "max_wait_s",
            _duration(self.max_wait_s, "max_wait_s", maximum=MAX_WAIT_S, allow_zero=True),
        )
        object.__setattr__(
            self, "max_pages", _bounded_int(self.max_pages, "max_pages", minimum=1, maximum=MAX_PAGES)
        )
        object.__setattr__(
            self,
            "limit",
            _bounded_int(self.limit, "limit", minimum=1, maximum=MAX_PAGE_ENTRIES),
        )
        object.__setattr__(
            self,
            "max_bytes",
            _bounded_int(self.max_bytes, "max_bytes", minimum=1, maximum=MAX_PAGE_BYTES),
        )


class Subscription:
    """One local listener handle; holds no authority over the run."""

    __slots__ = (
        "subscription_id",
        "run_id",
        "principal",
        "queue",
        "created_at",
        "released",
        "release_reason",
        "polls",
    )

    def __init__(
        self,
        subscription_id: str,
        run_id: str,
        created_at: float,
        *,
        principal: ReadPrincipal | None = None,
        queue: "BoundedFrameQueue | None" = None,
    ) -> None:
        self.subscription_id = subscription_id
        self.run_id = run_id
        self.principal = principal
        self.queue = queue if queue is not None else BoundedFrameQueue()
        self.created_at = created_at
        self.released = False
        self.release_reason: str | None = None
        self.polls = 0

    def __repr__(self) -> str:  # pragma: no cover - diagnostics only
        return (
            f"Subscription({self.subscription_id!r}, run_id={self.run_id!r}, "
            f"released={self.released!r})"
        )


class StreamSubscriptions:
    """Thread-safe registry of local subscriptions with bounded waiting."""

    def __init__(
        self,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        max_active: int = MAX_ACTIVE_SUBSCRIPTIONS,
    ) -> None:
        self._clock = clock
        self._sleep = sleep
        self._max_active = _bounded_int(
            max_active, "max_active", minimum=1, maximum=MAX_ACTIVE_SUBSCRIPTIONS
        )
        self._lock = threading.Lock()
        self._active: dict[str, Subscription] = {}

    @property
    def active_count(self) -> int:
        with self._lock:
            return len(self._active)

    @property
    def max_active(self) -> int:
        return self._max_active

    def active_ids(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._active))

    def open(
        self,
        *,
        run_id: str,
        principal: ReadPrincipal | None = None,
        queue_depth: int = DEFAULT_FRAME_DEPTH,
    ) -> Subscription:
        run_id = _uuid_text(run_id, "run_id")
        if principal is not None:
            if not isinstance(principal, ReadPrincipal):
                raise SubscriptionError("principal")
            if principal.run_id != run_id:
                raise SubscriptionError("principal_run_mismatch")
        queue = BoundedFrameQueue(queue_depth)
        with self._lock:
            if len(self._active) >= self._max_active:
                raise SubscriptionLimitError("subscription_limit")
            handle = Subscription(
                subscription_id=uuid.uuid4().hex,
                run_id=run_id,
                created_at=self._clock(),
                principal=principal,
                queue=queue,
            )
            self._active[handle.subscription_id] = handle
            return handle

    def release(self, handle: Subscription, *, reason: str = "completed") -> None:
        """Idempotently drop one local handle; never cancels or drives."""

        if not isinstance(handle, Subscription):
            raise SubscriptionError("handle")
        if type(reason) is not str or not reason or len(reason) > 64:
            raise SubscriptionError("reason")
        with self._lock:
            if handle.released:
                return
            handle.released = True
            handle.release_reason = reason
            self._active.pop(handle.subscription_id, None)
        handle.queue.finish(reason)

    def wait(
        self,
        handle: Subscription,
        *,
        timeout_s: float,
        wake_source: "WakeSource | None" = None,
    ) -> bool:
        """Wait up to ``timeout_s``; return ``False`` once released.

        The wait is sliced so a shutdown or another thread's release is
        observed quickly.  When a wake source is supplied, a delivered hint
        returns early; a lost hint falls back to the same bounded slice.  No
        database connection or transaction is held by this method.
        """

        if not isinstance(handle, Subscription):
            raise SubscriptionError("handle")
        if wake_source is not None and not callable(getattr(wake_source, "wait_run", None)):
            raise SubscriptionError("wake_source")
        timeout = _duration(timeout_s, "timeout_s", maximum=MAX_WAIT_S, allow_zero=True)
        deadline = self._clock() + timeout
        while True:
            if handle.released:
                return False
            remaining = deadline - self._clock()
            if remaining <= 0:
                return True
            slice_s = min(0.01, remaining)
            if wake_source is not None:
                if wake_source.wait_run(handle.run_id, slice_s):
                    return True
            else:
                self._sleep(slice_s)

    def close_all(self, *, reason: str = "shutdown") -> int:
        with self._lock:
            handles = list(self._active.values())
            self._active.clear()
            for handle in handles:
                handle.released = True
                handle.release_reason = reason
                handle.queue.finish(reason)
            return len(handles)


class WakeSource(Protocol):
    """A lossy wake hint source; never an authority over committed entries."""

    def wait_any(self, timeout_s: float) -> bool:
        ...

    def wait_run(self, run_id: str, timeout_s: float) -> bool:
        ...

    def close(self) -> None:
        ...


class NullWakeSource:
    """Fallback-only wake source: no hint, bounded sleep, never raises."""

    def __init__(self, *, sleep: Callable[[float], None] = time.sleep) -> None:
        self._sleep = sleep

    def wait_any(self, timeout_s: float) -> bool:
        _duration(timeout_s, "timeout_s", maximum=MAX_WAIT_S, allow_zero=True)
        self._sleep(timeout_s)
        return False

    def wait_run(self, run_id: str, timeout_s: float) -> bool:
        _uuid_text(run_id, "run_id")
        return self.wait_any(timeout_s)

    def close(self) -> None:
        return None


@dataclass(frozen=True)
class StreamFrame:
    """One queued listener frame: a verified chunk or one control/page frame."""

    kind: str
    chunk: Any = None
    page: Any = None

    def __post_init__(self) -> None:
        if self.kind not in {"chunk", "control"}:
            raise SubscriptionError("frame_kind")
        if self.kind == "chunk" and self.chunk is None:
            raise SubscriptionError("frame_chunk")
        if self.kind == "control" and self.page is None:
            raise SubscriptionError("frame_page")

    def to_wire(self) -> dict[str, Any]:
        if self.kind == "chunk":
            return {"kind": "chunk", "chunk": self.chunk.to_wire()}
        return {"kind": "control", "read": self.page.to_wire()}


class BoundedFrameQueue:
    """Per-listener bounded frame buffer; overflow disconnects, never blocks."""

    def __init__(self, max_depth: int = DEFAULT_FRAME_DEPTH) -> None:
        self._max_depth = _bounded_int(
            max_depth, "max_depth", minimum=1, maximum=MAX_FRAME_DEPTH
        )
        self._frames: deque[StreamFrame] = deque()
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._finished = False
        self._finish_reason: str | None = None
        self._overflowed = False

    @property
    def max_depth(self) -> int:
        return self._max_depth

    @property
    def overflowed(self) -> bool:
        return self._overflowed

    @property
    def finished(self) -> bool:
        return self._finished

    @property
    def finish_reason(self) -> str | None:
        return self._finish_reason

    def qsize(self) -> int:
        with self._lock:
            return len(self._frames)

    def put(self, frame: StreamFrame) -> bool:
        """Append one frame without blocking.

        Returns ``False`` when the queue is full (or already finished).  A full
        queue marks the listener as overflowed and finished with
        ``reason="backpressure"``; it never drops a frame while the listener is
        still considered connected.
        """

        if not isinstance(frame, StreamFrame):
            raise SubscriptionError("frame")
        with self._condition:
            if self._finished:
                return False
            if len(self._frames) >= self._max_depth:
                self._overflowed = True
                self._finished = True
                self._finish_reason = "backpressure"
                self._condition.notify_all()
                return False
            self._frames.append(frame)
            self._condition.notify_all()
            return True

    def get(self, timeout_s: float) -> StreamFrame | None:
        """Pop one frame; ``None`` means finished and drained."""

        timeout = _duration(timeout_s, "timeout_s", maximum=MAX_WAIT_S, allow_zero=True)
        deadline = time.monotonic() + timeout
        with self._condition:
            while not self._frames and not self._finished:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(remaining)
            if self._frames:
                return self._frames.popleft()
            return None

    def drain(self) -> tuple[StreamFrame, ...]:
        with self._lock:
            frames = tuple(self._frames)
            self._frames.clear()
            return frames

    def finish(self, reason: str = "completed") -> None:
        if type(reason) is not str or not reason or len(reason) > 64:
            raise SubscriptionError("reason")
        with self._condition:
            if self._finished:
                return
            self._finished = True
            self._finish_reason = reason
            self._condition.notify_all()

    def close(self, reason: str = "closed") -> None:
        self.finish(reason)


class PostgresWakeSource:
    """One LISTEN connection and one thread for the v29_stream_entry hint.

    The source owns a dedicated connection.  It never participates in a
    transaction with the writer and never claims to have delivered a fact; a
    missed notification is indistinguishable from a dropped hint and the
    caller's poll fallback remains authoritative.
    """

    def __init__(
        self,
        connection: Any,
        *,
        channel: str = "v29_stream_entry",
        own_connection: bool = False,
        select_timeout_s: float = 0.05,
    ) -> None:
        if type(channel) is not str or not _WAKE_CHANNEL.fullmatch(channel):
            raise SubscriptionError("channel")
        self._connection = connection
        self._channel = channel
        self._own_connection = bool(own_connection)
        self._select_timeout_s = _duration(
            select_timeout_s, "select_timeout_s", maximum=MAX_POLL_INTERVAL_S
        )
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._run_counts: dict[str, int] = {}
        self._consumed_runs: dict[str, int] = {}
        self._total = 0
        self._consumed_total = 0
        self._closed = False
        self._error: str | None = None
        self._stop = threading.Event()
        try:
            with connection.cursor() as cursor:
                cursor.execute('LISTEN "' + channel + '"')
            connection.commit()
        except Exception as exc:  # noqa: BLE001 - fail closed at construction
            raise SubscriptionError("listen_failed") from exc
        self._thread = threading.Thread(
            target=self._listen, name="v29-stream-wake", daemon=True
        )
        self._thread.start()

    def _listen(self) -> None:
        try:
            while not self._stop.is_set():
                try:
                    ready, _, _ = select.select(
                        [self._connection], [], [], self._select_timeout_s
                    )
                except (OSError, ValueError) as exc:
                    self._fail(str(exc))
                    return
                if not ready:
                    continue
                try:
                    self._connection.poll()
                    notifications = list(self._connection.notifies)
                    self._connection.notifies.clear()
                except Exception as exc:  # noqa: BLE001 - a broken LISTEN connection is fatal
                    self._fail(str(exc))
                    return
                if not notifications:
                    continue
                with self._condition:
                    for notification in notifications:
                        payload = notification.payload
                        run_id, _, seq_text = payload.partition(":")
                        if len(run_id) != 36 or not seq_text.isdigit():
                            continue
                        self._run_counts[run_id] = self._run_counts.get(run_id, 0) + 1
                        self._total += 1
                    self._condition.notify_all()
        finally:
            with self._condition:
                self._condition.notify_all()

    def _fail(self, detail: str) -> None:
        with self._condition:
            self._error = detail
            self._closed = True
            self._condition.notify_all()

    def wait_any(self, timeout_s: float) -> bool:
        timeout = _duration(timeout_s, "timeout_s", maximum=MAX_WAIT_S, allow_zero=True)
        with self._condition:
            if self._error is not None:
                raise SubscriptionError("wake_failed")
            if self._closed:
                return False
            if self._total > self._consumed_total:
                self._consumed_total = self._total
                return True
            self._condition.wait(timeout)
            if self._total > self._consumed_total:
                self._consumed_total = self._total
                return True
            return False

    def wait_run(self, run_id: str, timeout_s: float) -> bool:
        run_id = _uuid_text(run_id, "run_id")
        timeout = _duration(timeout_s, "timeout_s", maximum=MAX_WAIT_S, allow_zero=True)
        with self._condition:
            if self._error is not None:
                raise SubscriptionError("wake_failed")
            if self._closed:
                return False
            if self._run_counts.get(run_id, 0) > self._consumed_runs.get(run_id, 0):
                self._consumed_runs[run_id] = self._run_counts[run_id]
                return True
            self._condition.wait(timeout)
            if self._run_counts.get(run_id, 0) > self._consumed_runs.get(run_id, 0):
                self._consumed_runs[run_id] = self._run_counts[run_id]
                return True
            return False

    def stats(self) -> dict[str, Any]:
        with self._condition:
            return {
                "notifications": self._total,
                "runs": len(self._run_counts),
                "closed": self._closed,
                "error": self._error,
            }

    def close(self) -> None:
        self._stop.set()
        with self._condition:
            self._closed = True
            self._condition.notify_all()
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)
        try:
            with self._connection.cursor() as cursor:
                cursor.execute('UNLISTEN "' + self._channel + '"')
            self._connection.commit()
        except Exception:  # noqa: BLE001 - closing must never hide the original state
            pass
        if self._own_connection:
            try:
                self._connection.close()
            except Exception:  # noqa: BLE001
                pass


class SharedStreamPoller:
    """One thread serving N local listeners with bounded per-listener queues."""

    def __init__(
        self,
        subscriptions: StreamSubscriptions,
        reader: "ReadPort",
        *,
        wake_source: WakeSource | None = None,
        poll_interval_s: float = DEFAULT_POLL_INTERVAL_S,
        limit: int = DEFAULT_PAGE_ENTRIES,
        max_bytes: int = MAX_PAGE_BYTES,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not isinstance(subscriptions, StreamSubscriptions):
            raise SubscriptionError("subscriptions")
        if not callable(getattr(reader, "read", None)):
            raise SubscriptionError("reader")
        if wake_source is not None and not callable(getattr(wake_source, "wait_any", None)):
            raise SubscriptionError("wake_source")
        self.subscriptions = subscriptions
        self.reader = reader
        self.wake_source = wake_source
        self._poll_interval_s = _duration(
            poll_interval_s, "poll_interval_s", maximum=MAX_POLL_INTERVAL_S
        )
        self._limit = _bounded_int(limit, "limit", minimum=1, maximum=MAX_PAGE_ENTRIES)
        self._max_bytes = _bounded_int(max_bytes, "max_bytes", minimum=1, maximum=MAX_PAGE_BYTES)
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._handles: dict[str, Subscription] = {}
        self._cursors: dict[str, str | None] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._stats = {
            "frames_enqueued": 0,
            "overflow_disconnects": 0,
            "reader_errors": 0,
            "ticks": 0,
            "released": 0,
        }

    def register(self, handle: Subscription) -> None:
        if not isinstance(handle, Subscription):
            raise SubscriptionError("handle")
        if handle.principal is None:
            raise SubscriptionError("principal_required")
        with self._lock:
            self._handles[handle.subscription_id] = handle
            self._cursors.setdefault(handle.subscription_id, None)

    def unregister(self, handle: Subscription) -> None:
        if not isinstance(handle, Subscription):
            raise SubscriptionError("handle")
        with self._lock:
            self._handles.pop(handle.subscription_id, None)
            self._cursors.pop(handle.subscription_id, None)

    def tick(self) -> int:
        """Read one page per active listener; never blocks on a slow consumer."""

        with self._lock:
            handles = list(self._handles.values())
            self._stats["ticks"] += 1
        frames = 0
        for handle in handles:
            if handle.released:
                self.unregister(handle)
                continue
            if handle.principal is None:
                self.subscriptions.release(handle, reason="principal_missing")
                self.unregister(handle)
                continue
            with self._lock:
                cursor = self._cursors.get(handle.subscription_id)
            try:
                page = self.reader.read(
                    handle.principal,
                    cursor=cursor,
                    limit=self._limit,
                    max_bytes=self._max_bytes,
                )
            except StreamReaderError:
                with self._lock:
                    self._stats["reader_errors"] += 1
                self.subscriptions.release(handle, reason="reader_error")
                self.unregister(handle)
                continue
            handle.polls += 1
            with self._lock:
                self._cursors[handle.subscription_id] = page.cursor_token
            for chunk in page.chunks:
                if not handle.queue.put(StreamFrame("chunk", chunk=chunk, page=page)):
                    with self._lock:
                        self._stats["overflow_disconnects"] += 1
                    self.subscriptions.release(handle, reason="backpressure")
                    self.unregister(handle)
                    break
                frames += 1
            else:
                if page.terminal or page.paused or page.stop_reason is not None:
                    if not handle.queue.put(StreamFrame("control", page=page)):
                        with self._lock:
                            self._stats["overflow_disconnects"] += 1
                        self.subscriptions.release(handle, reason="backpressure")
                    else:
                        frames += 1
                        self.subscriptions.release(
                            handle, reason=page.tail_state or page.stop_reason or "terminal"
                        )
                    self.unregister(handle)
        with self._lock:
            self._stats["frames_enqueued"] += frames
        return frames

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name="v29-stream-poller", daemon=True
        )
        self._thread.start()

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                self.tick()
                if self.subscriptions.active_count == 0:
                    break
                if self.wake_source is not None:
                    try:
                        self.wake_source.wait_any(self._poll_interval_s)
                    except SubscriptionError:
                        self._sleep(self._poll_interval_s)
                else:
                    self._sleep(self._poll_interval_s)
        finally:
            with self._lock:
                self._stats["poller_threads"] = 0

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
        self._thread = None

    def close(self) -> None:
        self.stop()

    def threads_after_close(self) -> int:
        return int(self._thread is not None and self._thread.is_alive())

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active_listeners": self.subscriptions.active_count,
                "poller_threads": int(self._thread is not None and self._thread.is_alive()),
                "frames_enqueued": self._stats["frames_enqueued"],
                "overflow_disconnects": self._stats["overflow_disconnects"],
                "reader_errors": self._stats["reader_errors"],
                "ticks": self._stats["ticks"],
                "released": self._stats["released"],
            }


class ReadPort(Protocol):
    def read(
        self,
        principal: ReadPrincipal,
        *,
        cursor: Any = None,
        limit: int = DEFAULT_PAGE_ENTRIES,
        max_bytes: int = MAX_PAGE_BYTES,
    ) -> StreamRead:
        ...


@dataclass(frozen=True)
class PollResult:
    """Outcome of one bounded long poll.

    ``status`` is the *poll* outcome.  The page's ``tail_state`` remains the
    authoritative stream tail: entries may be returned together with
    ``paused`` or ``terminal``.
    """

    status: str
    page: StreamRead | None
    pages: int
    elapsed_s: float
    limits: PollLimits

    def __post_init__(self) -> None:
        if self.status not in POLL_STATUSES:
            raise SubscriptionError("status")

    def to_wire(self) -> dict[str, Any]:
        return {
            "schema": SUBSCRIPTION_SCHEMA,
            "status": self.status,
            "pages": self.pages,
            "elapsed_ms": max(0, int(round(self.elapsed_s * 1000.0))),
            "poll_interval_ms": int(round(self.limits.poll_interval_s * 1000.0)),
            "max_pages": self.limits.max_pages,
        }


class BoundedLongPoll:
    """S4 bounded poll loop over reader pages plus a local subscription."""

    def __init__(
        self,
        subscriptions: StreamSubscriptions,
        reader: ReadPort,
        *,
        wake_source: WakeSource | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if wake_source is not None and not callable(getattr(wake_source, "wait_run", None)):
            raise SubscriptionError("wake_source")
        self.subscriptions = subscriptions
        self.reader = reader
        self.wake_source = wake_source
        self._clock = clock

    def run(
        self,
        principal: ReadPrincipal,
        *,
        cursor: str | None = None,
        limits: PollLimits | None = None,
        is_disconnected: Callable[[], bool] | None = None,
    ) -> PollResult:
        if not isinstance(principal, ReadPrincipal):
            raise SubscriptionError("principal")
        budget = PollLimits() if limits is None else limits
        if not isinstance(budget, PollLimits):
            raise SubscriptionError("limits")
        if is_disconnected is not None and not callable(is_disconnected):
            raise SubscriptionError("is_disconnected")

        started = self._clock()
        deadline = started + budget.max_wait_s
        handle = self.subscriptions.open(run_id=principal.run_id, principal=principal)
        release_reason = "completed"
        current = cursor
        pages = 0
        page: StreamRead | None = None
        try:
            while True:
                if is_disconnected is not None and is_disconnected():
                    release_reason = "disconnect"
                    return self._result("disconnected", page, pages, started, budget)
                page = self.reader.read(
                    principal,
                    cursor=current,
                    limit=budget.limit,
                    max_bytes=budget.max_bytes,
                )
                pages += 1
                handle.polls = pages
                if page.chunks:
                    release_reason = "delivered"
                    return self._result("ready", page, pages, started, budget)
                if page.tail_state in {"terminal", "paused"}:
                    release_reason = page.tail_state
                    return self._result(page.tail_state, page, pages, started, budget)
                current = page.cursor_token
                now = self._clock()
                if pages >= budget.max_pages or now >= deadline:
                    release_reason = "timeout"
                    return self._result("timeout", page, pages, started, budget)
                remaining = deadline - now
                if not self.subscriptions.wait(
                    handle,
                    timeout_s=min(budget.poll_interval_s, remaining),
                    wake_source=self.wake_source,
                ):
                    release_reason = "released"
                    return self._result("released", page, pages, started, budget)
        except StreamReaderError:
            release_reason = "error"
            raise
        finally:
            self.subscriptions.release(handle, reason=release_reason)

    def _result(
        self,
        status: str,
        page: StreamRead | None,
        pages: int,
        started: float,
        limits: PollLimits,
    ) -> PollResult:
        return PollResult(
            status=status,
            page=page,
            pages=pages,
            elapsed_s=max(0.0, self._clock() - started),
            limits=limits,
        )


__all__ = [
    "BoundedFrameQueue",
    "BoundedLongPoll",
    "DEFAULT_FRAME_DEPTH",
    "DEFAULT_MAX_PAGES",
    "DEFAULT_MAX_WAIT_S",
    "DEFAULT_POLL_INTERVAL_S",
    "MAX_ACTIVE_SUBSCRIPTIONS",
    "MAX_FRAME_DEPTH",
    "MAX_PAGES",
    "MAX_POLL_INTERVAL_S",
    "MAX_WAIT_S",
    "NullWakeSource",
    "POLL_STATUSES",
    "PollLimits",
    "PollResult",
    "PostgresWakeSource",
    "SUBSCRIPTION_SCHEMA",
    "SharedStreamPoller",
    "StreamFrame",
    "StreamSubscriptions",
    "Subscription",
    "SubscriptionError",
    "SubscriptionLimitError",
    "SubscriptionReleasedError",
    "WakeSource",
]
