"""The four-state lattice and structural/behavioral roll-up (§6.3, §9.2)."""
from __future__ import annotations

from enum import StrEnum
from typing import Iterable

__all__ = [
    "FourState",
    "OverallStatus",
    "merge_states",
    "overall_status",
    "is_publishable",
]


class FourState(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class OverallStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    UNKNOWN = "unknown"
    STRUCTURE_ONLY = "structure_only"
    NOT_ALIGNED = "not_aligned"
    NOT_APPLICABLE = "not_applicable"


def merge_states(states: Iterable[FourState | str]) -> FourState:
    """Merge a check set.

    Any ``fail`` wins; then any ``unknown``; all ``not_applicable`` stays
    ``not_applicable``; only an all-``pass`` set is ``pass``.  A pass/NA mix is
    ``unknown`` because it is not evidence that every declared check ran.
    """
    values = [FourState(value) for value in states]
    if not values:
        return FourState.NOT_APPLICABLE
    if any(value is FourState.FAIL for value in values):
        return FourState.FAIL
    if any(value is FourState.UNKNOWN for value in values):
        return FourState.UNKNOWN
    if all(value is FourState.NOT_APPLICABLE for value in values):
        return FourState.NOT_APPLICABLE
    if all(value is FourState.PASS for value in values):
        return FourState.PASS
    return FourState.UNKNOWN


def overall_status(structural: FourState | str,
                   behavioral: FourState | str) -> OverallStatus:
    structural = FourState(structural)
    behavioral = FourState(behavioral)
    if structural is FourState.FAIL or behavioral is FourState.FAIL:
        return OverallStatus.FAIL
    if structural is FourState.UNKNOWN or behavioral is FourState.UNKNOWN:
        return OverallStatus.UNKNOWN
    if structural is FourState.PASS and behavioral is FourState.PASS:
        return OverallStatus.PASS
    if structural is FourState.PASS and behavioral is FourState.NOT_APPLICABLE:
        return OverallStatus.STRUCTURE_ONLY
    if (structural is FourState.NOT_APPLICABLE
            and behavioral is FourState.NOT_APPLICABLE):
        return OverallStatus.NOT_APPLICABLE
    return OverallStatus.NOT_ALIGNED


def is_publishable(structural: FourState | str,
                   behavioral: FourState | str) -> bool:
    """Only a full structural+behavioral pass may be published as aligned."""
    return overall_status(structural, behavioral) is OverallStatus.PASS
