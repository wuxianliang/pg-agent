"""Deterministic fixtures for EGM ports (no model, no network)."""
from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable

from ..domain.canonical import content_hash
from .ports import (
    PINNED_GOLDFISH_PERSONA, ReviewerCapabilities, persona_hash,
)

__all__ = [
    "FixtureSemanticEngine",
    "FixtureReviewerContext",
    "FixtureReviewerFactory",
    "fixture_report",
]


def fixture_report(packet: dict[str, Any], *,
                   context_id: str = "ctx-goldfish",
                   decision: str = "APPROVE",
                   findings: tuple[dict[str, Any], ...] = ()) -> dict[str, Any]:
    findings_list = [dict(item) for item in findings]
    return {
        "candidate_hash": packet["candidate_hash"],
        "reviewer_context_id": context_id,
        "persona_hash": packet["persona_hash"],
        "prompt_hash": hashlib.sha256(b"cogcode-fixture-review-prompt").hexdigest(),
        "input_hash": content_hash(packet),
        "decision": decision,
        "findings": findings_list,
        "output_hash": content_hash({"decision": decision,
                                     "findings": findings_list}),
    }


@dataclass
class FixtureReviewerContext:
    capabilities: ReviewerCapabilities
    builder: Callable[[dict[str, Any]], dict[str, Any]]

    def review(self, packet: dict[str, Any]) -> dict[str, Any]:
        return self.builder(packet)


@dataclass
class FixtureReviewerFactory:
    """A reviewer whose independence can be disabled for negative tests."""

    independent: bool = True
    context_id: str = "ctx-goldfish"
    decision: str = "APPROVE"
    findings: tuple[dict[str, Any], ...] = ()
    builder: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def new_independent_context(self, *, persona: str,
                                input_hash: str) -> FixtureReviewerContext:
        self.calls.append({"persona": persona, "input_hash": input_hash})
        builder = self.builder or (lambda packet: fixture_report(
            packet, context_id=self.context_id, decision=self.decision,
            findings=self.findings))
        return FixtureReviewerContext(
            capabilities=ReviewerCapabilities(
                independent_context=self.independent,
                context_id=self.context_id),
            builder=builder,
        )


@dataclass
class FixtureSemanticEngine:
    cognition: dict[str, Any] | None = None
    design: dict[str, Any] | None = None
    skeleton: dict[str, Any] | None = None
    code: dict[str, Any] | None = None
    calls: list[str] = field(default_factory=list)

    def _return(self, value: dict[str, Any] | None, name: str) -> dict[str, Any]:
        if value is None:
            raise AssertionError(f"fixture has no {name}")
        self.calls.append(name)
        return copy.deepcopy(value)

    def draft_cognition(self, packet: dict[str, Any]) -> dict[str, Any]:
        return self._return(self.cognition, "cognition")

    def draft_design(self, packet: dict[str, Any]) -> dict[str, Any]:
        return self._return(self.design, "design")

    def draft_skeleton(self, packet: dict[str, Any]) -> dict[str, Any]:
        return self._return(self.skeleton, "skeleton")

    def code_candidate(self, packet: dict[str, Any],
                       diagnostics: tuple[dict[str, Any], ...],
                       attempt: int) -> dict[str, Any]:
        self.calls.append(f"code:{attempt}")
        return self._return(self.code, "code")
