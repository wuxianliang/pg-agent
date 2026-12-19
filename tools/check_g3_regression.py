#!/usr/bin/env python3
"""G3 regression runner.

`--through G3-Sn` runs every gate the frozen contract declares up to and including
stage Sn, plus the frozen G1/G2 evidence, and refuses any result that is not
positively evidenced.

The runner never infers success from an exit code alone: each gate must print exactly
one terminal `[passed]` / `[passed] ...` line carrying a case count, and the frozen
G1/G2 commands must print their declared pass lines.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "v29/exec/g3_contract_v1.json"
PASSED_RE = re.compile(r"^\[passed\][^\n]*cases=(\d+)", re.MULTILINE)
STAGE_RE = re.compile(r"^G3-S([0-8])$")


class RegressionFailure(RuntimeError):
    pass


def _contract() -> dict:
    return json.loads(CONTRACT.read_text())


def _run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=1800)


def _python(script: str) -> list[str]:
    return [str(ROOT / ".venv/bin/python"), script]


def _terminal_cases(output: str) -> int:
    matches = PASSED_RE.findall(output)
    if not matches:
        raise RegressionFailure("no terminal [passed] line with a case count")
    if len(matches) != 1:
        raise RegressionFailure(f"{len(matches)} terminal [passed] lines; the gate contract allows exactly one")
    count = int(matches[0])
    if count <= 0:
        raise RegressionFailure("a gate reported zero cases")
    return count


def _gate(script: str) -> int:
    if not (ROOT / script).is_file():
        raise RegressionFailure(f"declared gate {script} does not exist")
    result = _run(_python(script))
    if result.returncode != 0:
        raise RegressionFailure(f"{script} exited {result.returncode}: {result.stderr.strip()[:200]}")
    return _terminal_cases(result.stdout)


def _frozen() -> None:
    contract = _contract()
    g1 = contract["frozen_evidence"]["g1"]
    parts = g1["command"].split()[1:]
    result = _run([str(ROOT / ".venv/bin/python")] + parts)
    if result.returncode != 0 or g1["required_line"] not in result.stdout:
        raise RegressionFailure("the frozen G1 acceptance line is missing")
    vectors = _run(_python(g1["vectors"].split()[-1]))
    if g1["execution_sha256"] not in vectors.stdout:
        raise RegressionFailure("the frozen G1 execution_sha256 changed")
    g2 = contract["frozen_evidence"]["g2"]
    parts = g2["command"].split()[1:]
    result = _run([str(ROOT / ".venv/bin/python")] + parts)
    if result.returncode != 0:
        raise RegressionFailure("the frozen G2 acceptance command failed")
    for line in g2["required_lines"]:
        if line not in result.stdout:
            raise RegressionFailure(f"the frozen G2 line {line!r} is missing")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--through", required=True, help="stage id, e.g. G3-S0")
    parser.add_argument("--skip-frozen", action="store_true", help="skip the G1/G2 re-check (S0 development only)")
    arguments = parser.parse_args()

    match = STAGE_RE.match(arguments.through)
    if match is None:
        print(f"g3_regression=fail reason=unknown_stage detail={arguments.through}", file=sys.stderr)
        return 2
    target = int(match.group(1))

    try:
        contract = _contract()
        sequence = contract["gate_sequence"]
        if len(sequence) != 9:
            raise RegressionFailure("the contract gate sequence is not S0..S8")
        selected = [row for row in sequence if int(row["stage"].split("-S")[1]) <= target]
        if not selected:
            raise RegressionFailure("the selected prefix is empty")
        if len(selected) != target + 1:
            raise RegressionFailure("the selected prefix is incomplete")

        total = 0
        for row in selected:
            for gate in row["gates"]:
                total += _gate(gate)
            print(f"g3_stage={row['stage']} gates={len(row['gates'])} cases_so_far={total}")

        if not arguments.skip_frozen:
            _frozen()
            print("g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true")
        else:
            print("g3_frozen=skipped")

        print(f"g3_regression=pass through={arguments.through} gates={sum(len(r['gates']) for r in selected)} cases={total}")
        return 0
    except RegressionFailure as exc:
        print(f"g3_regression=fail through={arguments.through} reason={exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
