"""V29 G8-S S4-min subscriptions: bounded polling, pagination, release.

The first-version subscription surface is deliberately minimal.  It provides
exactly what the A1-read HTTP adapter needs and nothing that would make a
listener part of the write path:

* a bounded poll loop over :class:`~v29.cordis.stream_reader.StreamReader`
  pages (page count, wall-clock budget, byte/entry caps come from the reader);
* one handle per active client subscription, released on completion, timeout,
  disconnect or shutdown;
* **no commit wake-up**.  There is no ``NOTIFY``/``LISTEN``, no writer hook, no
  callback registry, and no ``notify`` method.  A writer never waits for a
  listener and a listener never observes uncommitted state: the read itself is
  the fact, a wake-up would only be a hint that may be dropped.
* **no cancellation**.  Dropping a subscription only releases the local handle;
  it never cancels the run, claims, or drives anything.

Full S4 (commit wake-up, shared poller, backpressure, shutdown resource matrix)
stays out of scope; the bounded loop here is what the delivery plan calls
S4-min.
"""
from __future__ import annotations

import math
import threading
import time
import uuid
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

    __slots__ = ("subscription_id", "run_id", "created_at", "released", "release_reason", "polls")

    def __init__(self, subscription_id: str, run_id: str, created_at: float) -> None:
        self.subscription_id = subscription_id
        self.run_id = run_id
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

    def open(self, *, run_id: str) -> Subscription:
        run_id = _uuid_text(run_id, "run_id")
        with self._lock:
            if len(self._active) >= self._max_active:
                raise SubscriptionLimitError("subscription_limit")
            handle = Subscription(
                subscription_id=uuid.uuid4().hex,
                run_id=run_id,
                created_at=self._clock(),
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

    def wait(self, handle: Subscription, *, timeout_s: float) -> bool:
        """Sleep up to ``timeout_s``; return ``False`` once released.

        The wait is sliced so a shutdown or another thread's release is
        observed quickly.  No database connection or transaction is involved.
        """

        if not isinstance(handle, Subscription):
            raise SubscriptionError("handle")
        timeout = _duration(timeout_s, "timeout_s", maximum=MAX_WAIT_S, allow_zero=True)
        deadline = self._clock() + timeout
        while True:
            if handle.released:
                return False
            remaining = deadline - self._clock()
            if remaining <= 0:
                return True
            self._sleep(min(0.01, remaining))

    def close_all(self, *, reason: str = "shutdown") -> int:
        with self._lock:
            handles = list(self._active.values())
            self._active.clear()
            for handle in handles:
                handle.released = True
                handle.release_reason = reason
            return len(handles)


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
    """S4-min bounded poll loop over reader pages plus a local subscription."""

    def __init__(
        self,
        subscriptions: StreamSubscriptions,
        reader: ReadPort,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.subscriptions = subscriptions
        self.reader = reader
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
        handle = self.subscriptions.open(run_id=principal.run_id)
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
                    handle, timeout_s=min(budget.poll_interval_s, remaining)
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
    "BoundedLongPoll",
    "DEFAULT_MAX_PAGES",
    "DEFAULT_MAX_WAIT_S",
    "DEFAULT_POLL_INTERVAL_S",
    "MAX_ACTIVE_SUBSCRIPTIONS",
    "MAX_PAGES",
    "MAX_POLL_INTERVAL_S",
    "MAX_WAIT_S",
    "POLL_STATUSES",
    "PollLimits",
    "PollResult",
    "SUBSCRIPTION_SCHEMA",
    "StreamSubscriptions",
    "Subscription",
    "SubscriptionError",
    "SubscriptionLimitError",
    "SubscriptionReleasedError",
]
