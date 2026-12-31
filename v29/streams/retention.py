"""V29 G8-S read-side retention classification and payload visibility.

First version: **nothing is deleted**.  This module only answers the read-side
questions the client stream reader needs:

* is a stream entry's retention class readable at all (R1 authority is; R4
  projections are not a read authority; unknown classes fail closed)?
* does a durable payload index row's ``visibility`` authorize one run?
* would any first-version reclaim be permitted (never, for now)?

The classification mirrors the frozen decision in the G8-S deep plan §16.1:
event, entry/index, producer, state/watermark and the payload reference stay in
the R1 retention class and are not cleaned up with R4 projections; exact text
bytes live in the controlled R2 immutable byte store.  Real deletion needs a
successor retention contract, a reference-closure/restore proof, and marker
windows, so this module intentionally exposes no delete path and no background
reclaimer.  It also owns no database connection: callers pass already-read
values.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any

#: Retention class written by migration 17 for every authoritative entry.
R1_AUTHORITY = "R1 authority"
#: Exact display bytes (R2 content-addressed store); never an entry class.
R2_TEXT_BYTES = "R2 text bytes"
#: Derived projections that may be reclaimed under a later contract.
R4_PROJECTION = "R4 projection"

KNOWN_RETENTION_CLASSES = frozenset({R1_AUTHORITY, R2_TEXT_BYTES, R4_PROJECTION})
#: Entry classes the first-version reader is allowed to project.
READABLE_ENTRY_CLASSES = frozenset({R1_AUTHORITY})

#: First version never deletes.  Kept as an explicit constant so a caller
#: cannot infer deletion support from a function's mere existence.
DELETION_ENABLED = False

_UUID_TEXT_LOWER = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


class RetentionError(ValueError):
    """A local retention/visibility rejection."""

    code = "retention_invalid"


@dataclass(frozen=True)
class RetentionDecision:
    """Read-side decision for one retention class; contains no authority."""

    retention_class: str
    readable: bool
    reclaimable: bool
    reason: str | None


def classify_entry(retention_class: Any) -> RetentionDecision:
    """Classify one stream entry's retention class (fail closed)."""

    if type(retention_class) is not str or not retention_class:
        return RetentionDecision("", False, False, "retention_class_missing")
    if retention_class == R1_AUTHORITY:
        return RetentionDecision(retention_class, True, False, None)
    if retention_class == R4_PROJECTION:
        return RetentionDecision(retention_class, False, False, "projection_not_read_authority")
    if retention_class == R2_TEXT_BYTES:
        # R2 is the byte store, not an entry/index class.
        return RetentionDecision(retention_class, False, False, "bytes_are_not_entries")
    return RetentionDecision(retention_class, False, False, "unknown_retention_class")


def classify_payload(retention_class: Any) -> RetentionDecision:
    """Classify the payload index row's retention class (fail closed)."""

    if type(retention_class) is not str or not retention_class:
        return RetentionDecision("", False, False, "retention_class_missing")
    if retention_class in {R1_AUTHORITY, R2_TEXT_BYTES}:
        return RetentionDecision(retention_class, True, False, None)
    if retention_class == R4_PROJECTION:
        return RetentionDecision(retention_class, False, False, "projection_not_read_authority")
    return RetentionDecision(retention_class, False, False, "unknown_retention_class")


def is_readable_entry_class(retention_class: Any) -> bool:
    return classify_entry(retention_class).readable


def payload_visibility_scope(run_id: str) -> str:
    """Canonical visibility scope for one run's text payload index rows.

    ``run:<lowercase uuid>`` is the first-version spelling.  It is deliberately
    narrow: a payload reference is readable only while authorizing exactly one
    run, so a leaked reference cannot be replayed against another run.
    """

    if type(run_id) is not str or _UUID_TEXT_LOWER.fullmatch(run_id) is None:
        raise RetentionError("run_id")
    if str(uuid.UUID(run_id)) != run_id:
        raise RetentionError("run_id")
    return f"run:{run_id}"


def visibility_allows(visibility: Any, run_id: str) -> bool:
    """True only for the exact per-run scope; every other spelling is denied."""

    if type(visibility) is not str or not visibility:
        return False
    try:
        scope = payload_visibility_scope(run_id)
    except RetentionError:
        return False
    return visibility == scope


def deletion_enabled() -> bool:
    """First version never deletes committed stream state or payload bytes."""

    return DELETION_ENABLED


def reclaimable_entries(*, entries: Any = None, sealed: bool | None = None) -> tuple[()]:
    """Return no reclaim decisions.

    The signature accepts caller context so a later frozen contract can grow
    the same call site, but the first version always returns an empty tuple and
    never touches storage.
    """

    del entries, sealed
    return ()


__all__ = [
    "DELETION_ENABLED",
    "KNOWN_RETENTION_CLASSES",
    "READABLE_ENTRY_CLASSES",
    "R1_AUTHORITY",
    "R2_TEXT_BYTES",
    "R4_PROJECTION",
    "RetentionDecision",
    "RetentionError",
    "classify_entry",
    "classify_payload",
    "deletion_enabled",
    "is_readable_entry_class",
    "payload_visibility_scope",
    "reclaimable_entries",
    "visibility_allows",
]
