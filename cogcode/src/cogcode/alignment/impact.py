"""Bounded direct/strong-relation impact propagation (blueprint §12.2)."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from ..domain.errors import CogcodeError, ErrorCode

__all__ = [
    "ImpactBudget",
    "ImpactSet",
    "PROPAGATING_KINDS",
    "compute_impact",
]

PROPAGATING_KINDS = frozenset({"read_with", "depends_on"})


@dataclass(frozen=True)
class ImpactBudget:
    max_depth: int = 3
    max_nodes: int = 128

    def __post_init__(self) -> None:
        if self.max_depth < 1 or self.max_depth > 16:
            raise ValueError("max_depth")
        if self.max_nodes < 1 or self.max_nodes > 4096:
            raise ValueError("max_nodes")


@dataclass(frozen=True)
class ImpactSet:
    concepts: tuple[str, ...]
    reason_paths: dict[str, tuple[str, ...]] = field(default_factory=dict)
    truncated: bool = False
    diagnostics: tuple[dict[str, Any], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {"concepts": list(self.concepts),
                "reason_paths": {key: list(value)
                                 for key, value in self.reason_paths.items()},
                "truncated": self.truncated,
                "diagnostics": list(self.diagnostics)}


def _strong_edges(edges: Iterable[Mapping[str, Any]]
                  ) -> dict[str, list[Mapping[str, Any]]]:
    adjacency: dict[str, list[Mapping[str, Any]]] = {}
    for edge in edges:
        if edge.get("strength") != "strong":
            continue
        if edge.get("kind") not in PROPAGATING_KINDS:
            continue
        adjacency.setdefault(edge.get("from"), []).append(edge)
        adjacency.setdefault(edge.get("to"), []).append(edge)
    for key in adjacency:
        adjacency[key].sort(key=lambda item: (item.get("to"),
                                              item.get("from"),
                                              item.get("kind")))
    return adjacency


def compute_impact(direct: Iterable[str], edges: Iterable[Mapping[str, Any]],
                   budget: ImpactBudget = ImpactBudget()) -> ImpactSet:
    direct_set = {str(key) for key in direct if key}
    adjacency = _strong_edges(edges)
    seen: set[str] = set(direct_set)
    reason_paths: dict[str, tuple[str, ...]] = {
        key: (key,) for key in sorted(direct_set)
    }
    queue = deque((key, 0) for key in sorted(direct_set))
    truncated = False
    diagnostics: list[dict[str, Any]] = []
    while queue:
        key, depth = queue.popleft()
        if depth >= budget.max_depth:
            continue
        for edge in adjacency.get(key, ()):
            other = edge.get("to") if edge.get("from") == key else edge.get("from")
            if other in seen:
                continue
            if len(seen) >= budget.max_nodes:
                truncated = True
                diagnostics.append({"code": "impact_truncated",
                                    "max_nodes": budget.max_nodes})
                queue.clear()
                break
            seen.add(other)
            edge_id = edge.get("edge_id") or f"{edge.get('from')}->{edge.get('to')}:{edge.get('kind')}"
            reason_paths[other] = reason_paths[key] + (edge_id, other)
            queue.append((other, depth + 1))
    return ImpactSet(tuple(sorted(seen)), reason_paths, truncated,
                     tuple(diagnostics))


def require_untruncated(impact: ImpactSet) -> None:
    if impact.truncated:
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "impact set is truncated; automatic publication is forbidden",
            path="$.impact",
        )
