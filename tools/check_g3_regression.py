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
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.environment_policy import child_environment  # noqa: E402

CONTRACT = ROOT / "v29/exec/g3_contract_v1.json"
TERMINAL_RE = re.compile(r"^\[(passed|not_run|failed)\][^\n]*", re.MULTILINE)
STAGE_RE = re.compile(r"^G3-S([0-8])$")


AGGREGATE_COMMANDS = (
    (
        "validate_g0",
        ["python3", "docs/designs/v29-g0/validate_g0_artifacts.py"],
        "lines",
        (r"^overall_status=pass$",),
    ),
    (
        "doctor",
        [str(ROOT / ".venv/bin/python"), "-m", "v29.cli", "doctor"],
        "lines",
        (r"^doctor=pass$",),
    ),
    (
        "contracts",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_contracts.py"],
        "lines",
        (
            r"^\[passed\] v29 contract schema static checks; cases=[1-9][0-9]*; coverage_rows=48; partition=5/8/35; vectors_pass=0$",
            r"^migration_accept=pass_green exit_code=0 vectors_pass=5$",
        ),
    ),
    ("seam", [str(ROOT / ".venv/bin/python"), "v29/tests/test_seam.py"], "passed", ()),
    ("session_g1", [str(ROOT / ".venv/bin/python"), "v29/tests/test_session.py"], "passed", ()),
    (
        "session_g1r",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_session.py", "--profile", "g1-r"],
        "passed",
        (),
    ),
    (
        "v25_port",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_v25_port_conformance.py"],
        "passed",
        (),
    ),
    (
        "evidence_store",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_evidence_store.py"],
        "passed",
        (),
    ),
    (
        "artifact_paths",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_artifact_paths.py"],
        "passed",
        (),
    ),
    (
        "g1_vector_runner",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_g1_vector_runner.py"],
        "lines",
        (
            r"^\[passed\] v29 g1 vector runner checks; cases=[1-9][0-9]*; vectors_pass=5; execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978$",
        ),
    ),
    (
        "accept_default",
        [str(ROOT / ".venv/bin/python"), "-m", "v29.migrations", "accept"],
        "lines",
        (r"^migration_accept=pass_green exit_code=0 vectors_pass=5$",),
    ),
    (
        "accept_g2",
        [str(ROOT / ".venv/bin/python"), "-m", "v29.migrations", "accept", "--profile", "g2"],
        "lines",
        (
            r"^g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=\S+$",
            r"^g2_evidence=pass run_id=\S+ gates=8 cases=2585 receipt_digest=[0-9a-f]{64} coverage_digest=[0-9a-f]{64} matrix_row_set_digest=[0-9a-f]{64}$",
        ),
    ),
    ("g2_registry", [str(ROOT / ".venv/bin/python"), "v29/tests/test_g2_registry.py"], "passed", ()),
    ("g2_advance", [str(ROOT / ".venv/bin/python"), "v29/tests/test_cordis_advance.py"], "passed", ()),
    ("g2_install", [str(ROOT / ".venv/bin/python"), "v29/tests/test_cordis_install.py"], "passed", ()),
    # G4 gates. They are not part of the G3 stage table (the G3 contract names
    # S0-S8 only), but a G3-side change must not silently break G4. The regex pins
    # the gate name and the live flag so a gate cannot be swapped for a weaker one.
    (
        "g4_agent_loop",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_agent_loop.py"],
        "lines",
        (r"^\[passed\] v29 g4 agent loop; cases=[1-9][0-9]*; live=false$",),
    ),
    (
        "g4_agent_loop_live",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_agent_loop.py", "--live"],
        "lines",
        (r"^\[passed\] v29 g4 agent loop; cases=[1-9][0-9]*; live=true$",),
    ),
    (
        "g4_terminal_barrier",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_terminal_barrier.py"],
        "lines",
        (r"^\[passed\] v29 g4 terminal barrier; cases=[1-9][0-9]*; live=false$",),
    ),
    (
        "g4_terminal_barrier_live",
        [str(ROOT / ".venv/bin/python"), "v29/tests/test_terminal_barrier.py", "--live"],
        "lines",
        (r"^\[passed\] v29 g4 terminal barrier; cases=[1-9][0-9]*; live=true$",),
    ),
)


class RegressionFailure(RuntimeError):
    pass


def _contract() -> dict:
    return json.loads(CONTRACT.read_text())


def _run(command: list[str], extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env, _proof = child_environment(os.environ)
    # The mutation audit refuses to fall back to an ambient interpreter, so the runner
    # pins it explicitly; every other gate ignores the variable.
    env.update(extra_env or {})
    return subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=3600)


def _python(script: str) -> list[str]:
    return [str(ROOT / ".venv/bin/python"), script]


def _terminal_cases(output: str) -> int:
    matches = list(TERMINAL_RE.finditer(output))
    if not matches:
        raise RegressionFailure("no terminal evidence line")
    if len(matches) != 1:
        raise RegressionFailure(f"{len(matches)} terminal evidence lines; the gate contract allows exactly one")
    line = matches[0].group(0)
    if not line.startswith("[passed]"):
        raise RegressionFailure("the sole terminal evidence line is not [passed]")
    match = re.search(r"cases=(\d+)", line)
    if match is None:
        raise RegressionFailure("the terminal [passed] line has no case count")
    count = int(match.group(1))
    if count <= 0:
        raise RegressionFailure("a gate reported zero cases")
    return count


def _evidence_line_count(output: str, pattern: str) -> int:
    return len(re.findall(re.compile(pattern, re.MULTILINE), output))


def _status_pattern(evidence_pattern: str) -> str:
    if evidence_pattern.startswith(r"^\[passed\]"):
        return r"^\[(?:passed|not_run|failed)\]"
    return evidence_pattern.split("=", 1)[0] + "="


def _classify_aggregate(label: str, kind: str, evidence: tuple[str, ...], output: str) -> str:
    if kind == "passed":
        return f"cases={_terminal_cases(output)}"
    if kind != "lines":
        raise RegressionFailure(f"aggregate {label} has unknown classifier {kind}")
    for pattern in evidence:
        status_pattern = _status_pattern(pattern)
        status_lines = _evidence_line_count(output, status_pattern)
        if status_lines != 1:
            raise RegressionFailure(
                f"aggregate {label} printed {status_lines} terminal status lines for {status_pattern!r}"
            )
        matches = _evidence_line_count(output, pattern)
        if matches != 1:
            raise RegressionFailure(
                f"aggregate {label} printed {matches} copies of required terminal evidence {pattern!r}"
            )
    return f"evidence_lines={len(evidence)}"


def _aggregate() -> None:
    labels: list[str] = []
    for label, command, kind, evidence in AGGREGATE_COMMANDS:
        result = _run(command)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip().replace("\n", " ")[:240]
            raise RegressionFailure(f"aggregate {label} exited {result.returncode}: {detail}")
        detail = _classify_aggregate(label, kind, evidence, result.stdout)
        labels.append(label)
        print(f"g3_aggregate_command={label} classification=pass {detail}")
    print(
        "g3_aggregate=pass commands={count} {labels}".format(
            count=len(labels),
            labels=" ".join(f"{label}=pass" for label in labels),
        )
    )


def _gate(script: str) -> int:
    if not (ROOT / script).is_file():
        raise RegressionFailure(f"declared gate {script} does not exist")
    result = _run(_python(script), extra_env={"G3_AUDIT_PYTHON": str(ROOT / ".venv/bin/python")})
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
    parser.add_argument("--full", action="store_true", help="also run the repository-wide aggregate suite")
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

        if arguments.full:
            if arguments.skip_frozen:
                raise RegressionFailure("--full requires the frozen G1/G2 evidence block")
            _aggregate()

        print(f"g3_regression=pass through={arguments.through} gates={sum(len(r['gates']) for r in selected)} cases={total}")
        return 0
    except RegressionFailure as exc:
        print(f"g3_regression=fail through={arguments.through} reason={exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
