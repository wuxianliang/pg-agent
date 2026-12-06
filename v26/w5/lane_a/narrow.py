"""Shared narrow-test reporting helpers for W5 Lane A.

These scripts are deliberately non-authoritative: they write no evidence or
handoff files and never claim gate passage.  A zero process exit means only
that the script's local assertions held in its disposable scratch cluster.
"""
from __future__ import annotations

import json
import sys
import traceback
from typing import Any


def compact_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


class NarrowTest:
    def __init__(self, name: str) -> None:
        self.name = name
        self.failures: list[dict[str, Any]] = []
        self.check_count = 0
        print(f"NON_AUTHORITATIVE_NARROW_TEST script={name} boundary=spike_only_not_production status=started")

    def check(self, case: str, assertion: str, condition: bool, **details: Any) -> None:
        self.check_count += 1
        status = "pass" if condition else "fail"
        print(
            "NON_AUTHORITATIVE_NARROW_TEST "
            + compact_json({"script": self.name, "case": case, "assertion": assertion, "status": status, "details": details})
        )
        if not condition:
            self.failures.append({"case": case, "assertion": assertion, "details": details})

    def finish(self) -> int:
        status = "pass" if not self.failures else "fail"
        print(
            "NON_AUTHORITATIVE_NARROW_TEST "
            + compact_json(
                {
                    "script": self.name,
                    "status": status,
                    "checks": self.check_count,
                    "failures": self.failures,
                    "boundary": "spike_only_not_production",
                    "not_a_gate": True,
                    "authoritative_evidence_written": False,
                }
            )
        )
        return 0 if not self.failures else 1


def run_narrow(name: str, main) -> int:
    test = NarrowTest(name)
    try:
        main(test)
    except Exception as exc:  # noqa: BLE001 - narrow scripts must report infra/assertion failure honestly
        test.check(
            "script_infrastructure",
            "no unhandled exception",
            False,
            exception_type=type(exc).__name__,
            exception=str(exc),
            traceback=traceback.format_exc(limit=8),
        )
    return test.finish()
