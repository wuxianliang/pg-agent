from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "specs" / "v28-deep-plan-spec.md"

REQUIRED_SECTIONS = (
    "## Overview",
    "## The Problem",
    "## Goals",
    "## Non-Goals",
    "## Open Questions",
    "## Critical User Journeys (CUJs)",
    "## Technical Plan",
    "## Alternatives Considered",
    "## Non-Functional Requirements",
    "## Additional Resources",
    "## Detailed Implementation Plan",
    "## Verification Plan",
    "## Handoff Contract",
)


class V28DeepPlanContractTest(unittest.TestCase):
    def test_spec_has_required_sections(self) -> None:
        text = SPEC.read_text(encoding="utf-8")
        for section in REQUIRED_SECTIONS:
            with self.subTest(section=section):
                self.assertIn(section, text)

    def test_handoff_is_plan_only(self) -> None:
        text = SPEC.read_text(encoding="utf-8")
        self.assertIn("Produce an implementation-ready RepoPrompt Deep Plan", text)
        self.assertIn("Risk Tier: low", text)
        self.assertIn("python3 -m unittest discover -s tests", text)
        self.assertIn("No `v28/**` implementation files.", text)

    def test_no_v28_implementation_directory(self) -> None:
        self.assertFalse((ROOT / "v28").exists())

    def test_write_scope_is_narrow(self) -> None:
        text = SPEC.read_text(encoding="utf-8")
        self.assertIn(
            "`docs/plans/v28-native-eos-deep-plan-2026-12-08.md`, "
            "`docs/reviews/v28-deep-plan-review-2026-12-08.md`, "
            "`tests/test_v28_deep_plan_contract.py`",
            text,
        )


if __name__ == "__main__":
    unittest.main()
