"""PostgreSQL storage layer for cogcode.

The public surface is intentionally small: connection primitives, the
migration runner, append-only revision repositories and the idempotent
command store.
"""
from __future__ import annotations

from .db import (
    advisory_lock,
    connect,
    isolated,
    jsonb,
    parse_jsonb,
    set_local,
    transaction,
)
from .migrations import DEFAULT_MIGRATIONS_DIR, load_migrations
from .repository import (
    CommandOutcome,
    CommandStore,
    EventLog,
    ImmutableRevisions,
)

__all__ = [
    "DEFAULT_MIGRATIONS_DIR",
    "CommandOutcome",
    "CommandStore",
    "EventLog",
    "ImmutableRevisions",
    "advisory_lock",
    "connect",
    "isolated",
    "jsonb",
    "load_migrations",
    "parse_jsonb",
    "set_local",
    "transaction",
]
