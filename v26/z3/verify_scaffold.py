#!/usr/bin/env python3
"""Z3 WI1 shared-scaffold verification gate.

This verifies only shared scaffold behavior.  It does not build, install, or
invoke either implementation-language candidate extension.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

from shared.evidence import EvidenceLog
from shared.toolchain import offline_env

Z3_DIR = Path(__file__).resolve().parent
REPO_ROOT = Z3_DIR.parents[1]
DEFAULT_EVIDENCE = Z3_DIR / "evidence" / "scaffold-verify.json"


def command_failed(result: Any) -> str | None:
    if result.exit_code == 0:
        return None
    return f"exit {result.exit_code}; stderr={result.stderr_text.strip()[:400]!r}; stdout={result.stdout_text.strip()[:400]!r}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-output", type=Path, default=DEFAULT_EVIDENCE)
    parser.add_argument("--skip-error-round", action="store_true", help="skip the generic SQL-error E4 observer self-test")
    args = parser.parse_args()

    evidence = EvidenceLog(
        "z3-shared-scaffold-verify",
        repo_root=REPO_ROOT,
        metadata={"scope": "WI1 shared scaffold only; no candidate extension implementation"},
    )
    evidence_dir = Z3_DIR / "evidence"
    steps: list[tuple[str, list[str]]] = [
        (
            "fixed-component-check",
            [
                sys.executable,
                str(Z3_DIR / "build_component.py"),
                "--check",
                "--evidence-output",
                str(evidence_dir / "component-build-check.json"),
            ],
        ),
        (
            "isolated-install-layout-smoke",
            [
                sys.executable,
                str(Z3_DIR / "smoke_install_layout.py"),
                "--evidence-output",
                str(evidence_dir / "install-layout-smoke.json"),
            ],
        ),
        (
            "e4-noop-selftest",
            [
                sys.executable,
                str(Z3_DIR / "e4_observe.py"),
                "--round-sql-file",
                str(Z3_DIR / "sql" / "e4_selftest_round.sql"),
                "--evidence-output",
                str(evidence_dir / "e4-selftest.json"),
                "--label",
                "noop-selftest",
            ],
        ),
    ]
    if not args.skip_error_round:
        steps.append(
            (
                "e4-sql-error-selftest",
                [
                    sys.executable,
                    str(Z3_DIR / "e4_observe.py"),
                    "--round-sql-file",
                    str(Z3_DIR / "sql" / "e4_error_round_example.sql"),
                    "--evidence-output",
                    str(evidence_dir / "e4-error-selftest.json"),
                    "--label",
                    "sql-error-selftest",
                ],
            )
        )

    failures: dict[str, str] = {}
    step_summary: dict[str, Any] = {}
    env = offline_env()
    for label, argv in steps:
        result = evidence.run(argv, cwd=REPO_ROOT, env=env, timeout=300)
        failure = command_failed(result)
        step_summary[label] = {
            "exit_code": result.exit_code,
            "stdout_preview": result.record["stdout_preview"],
            "stderr_preview": result.record["stderr_preview"],
        }
        if failure is not None:
            failures[label] = failure
            break

    evidence.data["steps"] = step_summary
    evidence.data["pass"] = not failures
    if failures:
        evidence.event("shared-scaffold-verify-failed", failures=failures)
    else:
        evidence.event("shared-scaffold-verify-passed", steps=list(step_summary))
    evidence.write(args.evidence_output)

    if failures:
        print("RESULT FAIL: " + json.dumps(failures, ensure_ascii=False, sort_keys=True), file=sys.stderr)
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
