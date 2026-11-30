"""Semantic and independent-review ports (blueprint §2.2, §5.2)."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

__all__ = [
    "PINNED_GOLDFISH_PERSONA",
    "SemanticEngine",
    "ReviewerCapabilities",
    "ReviewerContext",
    "GoldfishReviewerFactory",
    "persona_hash",
]

#: Immutable persona text; changing it is a semantic config change.
PINNED_GOLDFISH_PERSONA = (
    "You are Goldfish, an independent reviewer of a cognition candidate. "
    "You receive only the candidate, its evidence, the review rules and the "
    "fixed vocabulary. You never receive the author's conversation, drafts or "
    "reasoning. You must report findings using CONTEST, ESCALATE, PROPOSE_FIX "
    "or DECLINE; you cannot approve, publish or modify the candidate."
)


def persona_hash(persona: str = PINNED_GOLDFISH_PERSONA) -> str:
    return hashlib.sha256(persona.encode("utf-8")).hexdigest()


@runtime_checkable
class SemanticEngine(Protocol):
    """A model-backed proposer.  It never touches storage, patches or network."""

    def draft_cognition(self, packet: dict[str, Any]) -> dict[str, Any]: ...

    def draft_design(self, packet: dict[str, Any]) -> dict[str, Any]: ...

    def draft_skeleton(self, packet: dict[str, Any]) -> dict[str, Any]: ...

    def code_candidate(self, packet: dict[str, Any],
                       diagnostics: tuple[dict[str, Any], ...],
                       attempt: int) -> dict[str, Any]: ...


@dataclass(frozen=True)
class ReviewerCapabilities:
    """Facts reported by the actual agent runtime, not by the caller."""

    independent_context: bool
    context_id: str

    def __post_init__(self) -> None:
        if not isinstance(self.independent_context, bool):
            raise TypeError("independent_context must be bool")
        if not isinstance(self.context_id, str) or not self.context_id:
            raise ValueError("context_id must be non-empty")


@runtime_checkable
class ReviewerContext(Protocol):
    capabilities: ReviewerCapabilities

    def review(self, packet: dict[str, Any]) -> dict[str, Any]: ...


@runtime_checkable
class GoldfishReviewerFactory(Protocol):
    def new_independent_context(
            self, *, persona: str, input_hash: str) -> ReviewerContext: ...
