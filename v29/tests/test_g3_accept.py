#!/usr/bin/env python3
"""V29 G3-S8 gate (4/4): the G3 acceptance profile is honest.

It must run its own gates, refuse missing evidence lines, and write a private pair
that re-validates. It must never delegate to the frozen G2 runner.
"""
from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29 import g3_evidence  # noqa: E402
from v29.exec import accept  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def main() -> int:
    global CASES
    CASES = 0

    # 1. Every stage in the G3 plan has at least one gate, and S0..S8 are all present.
    check(sorted(accept.GATES) == list(g3_evidence.STAGES),
          f"the profile covers every stage, saw {sorted(accept.GATES)}")
    for stage, gates in accept.GATES.items():
        check(len(gates) >= 1, f"{stage} names at least one gate")
        for gate in gates:
            check((ROOT / gate).is_file(), f"{stage} gate exists: {gate}")
    total = sum(len(gates) for gates in accept.GATES.values())
    check(total == 21, f"21 gates across the profile, saw {total}")
    check("v29/tests/test_g3_registry_catalog.py" in accept.GATES["G3-S8"],
          "S8 includes the registry-catalog anti-drift gate")

    # 2. No gate is declared by two stages.
    flat = [gate for gates in accept.GATES.values() for gate in gates]
    check(len(flat) == len(set(flat)), "no gate is declared twice")

    # 3. The profile does not delegate to the frozen G2 runner.
    source = (ROOT / "v29/exec/accept.py").read_text()
    check("accept --profile g2" not in source, "the profile never invokes the G2 runner")
    check("v29/g2_evidence" not in source, "the profile never imports the G2 evidence module")

    # 4. A missing gate is an error, not a silent skip.
    try:
        accept.run_gate("v29/tests/test_g3_missing_gate.py")
        check(False, "a missing gate must raise")
    except accept.AcceptanceError as exc:
        check("does not exist" in str(exc), "the error names the missing gate")

    # 5. A gate that prints no evidence line is refused even when it exits 0.
    probe = ROOT / "v29/tests/.g3_accept_probe.py"
    probe.write_text("print('no evidence here')\nraise SystemExit(0)\n")
    try:
        try:
            accept.run_gate("v29/tests/.g3_accept_probe.py")
            check(False, "a gate without an evidence line must be refused")
        except accept.AcceptanceError as exc:
            check("terminal evidence" in str(exc), "the refusal names the missing evidence")
    finally:
        probe.unlink(missing_ok=True)

    # 6. A gate that prints two evidence lines is refused: one terminal line only.
    probe.write_text("print('[passed] a cases=1')\nprint('[passed] b cases=2')\n")
    try:
        try:
            accept.run_gate("v29/tests/.g3_accept_probe.py")
            check(False, "two evidence lines must be refused")
        except accept.AcceptanceError:
            check(True, "two terminal evidence lines are refused")
    finally:
        probe.unlink(missing_ok=True)

    # 7. A run over a single fast gate writes a private, re-validating pair. The full
    #    profile is deliberately not invoked here: this gate would then re-run every
    #    other gate, and the stage acceptance already runs the profile directly.
    receipts = ROOT / "v29/.scratch/receipts"
    before = set(receipts.glob("*g3-receipt.json")) if receipts.is_dir() else set()
    original_gates = dict(accept.GATES)
    for stage in accept.GATES:
        accept.GATES[stage] = []
    accept.GATES["G3-S8"] = ["v29/tests/.g3_accept_probe.py"]
    probe = ROOT / "v29/tests/.g3_accept_probe.py"
    probe.write_text("print('[passed] probe cases=3')\n")
    try:
        code = accept.main()
    finally:
        accept.GATES.clear()
        accept.GATES.update(original_gates)
        probe.unlink(missing_ok=True)
    check(code == 0, "the profile runs to completion over its declared gates")
    after = set(receipts.glob("*g3-receipt.json"))
    check(len(after) > len(before), "the profile wrote a new receipt")
    latest = max(after, key=lambda path: path.stat().st_mtime)
    payload = json.loads(latest.read_text())
    g3_evidence.validate_receipt(payload)
    check(payload["verdict"] == "pass", "the receipt verdict is pass")
    check(stat.S_IMODE(latest.stat().st_mode) == 0o600, "the receipt is private (0600)")
    coverage_path = latest.with_name(latest.name.replace("g3-receipt", "g3-coverage"))
    check(coverage_path.is_file(), "the matching coverage exists")
    g3_evidence.validate_coverage(json.loads(coverage_path.read_text()))
    check(stat.S_IMODE(coverage_path.stat().st_mode) == 0o600, "the coverage is private (0600)")
    check(str(latest.relative_to(ROOT)).startswith("v29/.scratch/"),
          "the pair is written outside version control")
    check(payload["stages"][-1]["cases"] == 3, "the receipt records the observed case count")

    print(f"[passed] v29 g3 accept; cases={CASES}; stage=G3-S8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
