from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "specs" / "v28-deep-plan-spec.md"
PLAN = ROOT / "docs" / "plans" / "v28-native-eos-deep-plan-2026-12-08.md"
REVIEW = ROOT / "docs" / "reviews" / "v28-deep-plan-review-2026-12-08.md"

REQUIRED_PLAN_CHAPTERS = (
    "## 1. Scope and authority",
    "## 2. PostgreSQL schema and migration",
    "## 3. Command contracts",
    "## 4. Domain transactions",
    "## 5. Dispatch and V27 N1 adapter",
    "## 6. Scratch fixture and static inventory",
    "## 7. Verification and milestones",
    "## 8. Export and closeout",
)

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
        review = REVIEW.read_text(encoding="utf-8")
        if "Implementation authorization: granted" in review:
            self.skipTest("implementation authorized after accepted Deep Plan review")
        self.assertFalse((ROOT / "v28").exists())

    def test_implementation_is_backed_by_accepted_review(self) -> None:
        review = REVIEW.read_text(encoding="utf-8")
        if "Implementation authorization: granted" not in review:
            self.skipTest("implementation not authorized yet")
        self.assertTrue((ROOT / "v28").is_dir())
        import hashlib
        plan_hash = hashlib.sha256(PLAN.read_bytes()).hexdigest()
        self.assertIn(plan_hash, review)
        self.assertIn("- Verdict: accept", review)

    def test_plan_has_required_chapters(self) -> None:
        text = PLAN.read_text(encoding="utf-8")
        for chapter in REQUIRED_PLAN_CHAPTERS:
            with self.subTest(chapter=chapter):
                self.assertIn(chapter, text)

    def test_plan_freezes_implementation_contracts(self) -> None:
        text = PLAN.read_text(encoding="utf-8")
        for marker in (
            "CREATE TABLE v28.",
            "## 2. PostgreSQL schema",
            "## 3. Command contracts",
            "## 4. Domain transactions",
            "## 5. Dispatch and V27 N1 adapter",
            "## 6. Scratch fixture",
            "## 7. Verification",
            "## 8. Export and closeout",
            "spec_approvals",
            "dispatch_start",
            "chr(92)",
            "pg_advisory_xact_lock",
            "Base64",
            "card_reclaim_begin",
            "config_unknown",
            "waiting",
            "HostDB",
            "M1",
            "M2",
            "M3",
            "quiescence",
            "submitting",
            "api.worker.max_steps == 16",
        ):
            with self.subTest(marker=marker):
                self.assertIn(marker, text)

    def test_review_is_bound_to_plan_when_present(self) -> None:
        if not REVIEW.exists():
            self.skipTest("independent Deep Plan review not written yet")
        import hashlib
        plan_hash = hashlib.sha256(PLAN.read_bytes()).hexdigest()
        review = REVIEW.read_text(encoding="utf-8")
        if plan_hash not in review:
            self.skipTest("independent Deep Plan review not appended yet")
        self.assertIn("- Verdict: accept", review)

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
