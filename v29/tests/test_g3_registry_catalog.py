#!/usr/bin/env python3
"""V29 G3-S8 gate: registered migration versions cannot be unknown-version probes."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.migrations import MIGRATION_CATALOG  # noqa: E402

CASES = 0
UNKNOWN_VERSION_RE = re.compile(r"unknown\s+version\s+(\d+)\b", re.IGNORECASE)
UNKNOWN_STEP_RE = re.compile(r"(?<!\d)0*(\d+)_unknown\b")
SCAN_ROOTS = (Path("v29/tests"), Path("tools"))


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _line_number(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def scan_text(text: str, registered: frozenset[int], path: Path) -> list[tuple[str, int, str, int, str]]:
    violations: list[tuple[str, int, str, int, str]] = []
    for kind, pattern in (("unknown_version", UNKNOWN_VERSION_RE), ("unknown_step", UNKNOWN_STEP_RE)):
        for match in pattern.finditer(text):
            version = int(match.group(1))
            if version in registered:
                violations.append((str(path), _line_number(text, match.start()), kind, version, match.group(0)))
    return violations


def scan_files(paths: list[Path], registered: frozenset[int]) -> list[tuple[str, int, str, int, str]]:
    violations: list[tuple[str, int, str, int, str]] = []
    for path in paths:
        violations.extend(scan_text(path.read_text(encoding="utf-8"), registered, path))
    return violations


def tracked_scan_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "--", "v29/tests", "tools"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode != 0:
        raise AssertionError("git ls-files failed for the registry-catalog scan")
    paths = {
        ROOT / line
        for line in result.stdout.splitlines()
        if line.endswith(".py") and (ROOT / line).is_file()
    }
    tests_root = ROOT / "v29/tests"
    tools_root = ROOT / "tools"
    if tests_root.is_dir():
        paths.update(path for path in tests_root.rglob("test_*.py") if path.is_file())
    if tools_root.is_dir():
        paths.update(path for path in tools_root.rglob("*.py") if path.is_file())
    return sorted(paths)


def filesystem_scan_files(scan_root: Path) -> list[Path]:
    paths: list[Path] = []
    for relative in SCAN_ROOTS:
        base = scan_root / relative
        if base.is_dir():
            paths.extend(path for path in base.rglob("*.py") if path.is_file())
    return sorted(paths)


def _has_violation(text: str, registered: frozenset[int], kind: str) -> bool:
    return any(row[2] == kind for row in scan_text(text, registered, Path("synthetic.py")))


def main() -> int:
    global CASES
    CASES = 0
    parser = argparse.ArgumentParser()
    parser.add_argument("--scan-root", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()

    registered = frozenset(MIGRATION_CATALOG)
    check(bool(registered), "the migration catalog is not empty")
    check(all(type(version) is int and version > 0 for version in registered), "catalog versions are positive integers")
    check(8 in registered, "the G3 migration version remains registered")

    paths = filesystem_scan_files(args.scan_root) if args.scan_root is not None else tracked_scan_files()
    check(bool(paths), "the registry-catalog scan corpus is not empty")
    names = {path.name for path in paths}
    check("test_contracts.py" in names or args.scan_root is not None, "the scan covers the contracts probes")
    check("check_g3_regression.py" in names or args.scan_root is not None, "the scan covers the regression tool")

    violations = scan_files(paths, registered)
    check(not violations, "registered versions used as unknown probes: " + "; ".join(
        f"{path}:{line} {kind} version={version} token={token}"
        for path, line, kind, version, token in violations[:8]
    ))

    probe_version = max(registered)
    explicit = "unknown" + " version " + str(probe_version)
    check(_has_violation(explicit, registered, "unknown_version"), "an explicit registered-version probe is detected")
    step_probe = "(" + str(probe_version) + ", \"" + format(probe_version, "04d") + "_unknown\")"
    check(_has_violation(step_probe, registered, "unknown_step"), "a paired registered-step probe is detected")

    escaped_explicit = "\\n" + explicit
    check(_has_violation(escaped_explicit, registered, "unknown_version"), "an escaped-prefix explicit probe is detected")
    escaped_step = "\\b" + format(probe_version, "04d") + "_unknown"
    check(_has_violation(escaped_step, registered, "unknown_step"), "an escaped-prefix step probe is detected")

    unregistered = max(registered) + 1
    clean_explicit = "unknown" + " version " + str(unregistered)
    check(not scan_text(clean_explicit, registered, Path("synthetic.py")), "an unregistered explicit probe remains allowed")
    clean_step = "(" + str(unregistered) + ", \"" + format(unregistered, "04d") + "_unknown\")"
    check(not scan_text(clean_step, registered, Path("synthetic.py")), "an unregistered step probe remains allowed")

    print(f"[passed] v29 g3 registry catalog; cases={CASES}; stage=G3-S8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
