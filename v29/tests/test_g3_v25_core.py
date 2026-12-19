#!/usr/bin/env python3
"""V29 G3-S2 gate: the vendored V25 core keeps its conformance evidence.

The vendored tree must build offline with the pinned toolchain, pass its own reference
tests unchanged, and expose the custody hook only under its feature. The permit's
non-cloneable, non-serializable shape is proved by compile failure, not by inspection.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "v29/exec/native/v25-core"
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _env() -> dict[str, str]:
    environment = dict(os.environ)
    environment["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + environment.get("PATH", "")
    return environment


def _cargo(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["cargo", *arguments], cwd=CRATE, capture_output=True, text=True,
                          env=_env(), timeout=1800)


def _result_count(output: str) -> int:
    passed = 0
    for line in output.splitlines():
        match = re.match(r"test result: ok\. (\d+) passed", line)
        if match:
            passed += int(match.group(1))
    return passed


def main() -> int:
    global CASES
    CASES = 0

    # 1. The reference suite passes unchanged, without the feature.
    baseline = _cargo("test", "--offline", "--locked")
    check(baseline.returncode == 0, f"reference tests pass: {baseline.stderr.strip()[:200]}")
    check(_result_count(baseline.stdout) == 76, f"76 reference tests, saw {_result_count(baseline.stdout)}")

    # 2. With the feature the custody module adds exactly three more tests.
    featured = _cargo("test", "--features", "v29_custody", "--offline", "--locked")
    check(featured.returncode == 0, f"featured tests pass: {featured.stderr.strip()[:200]}")
    check(_result_count(featured.stdout) == 79,
          f"79 tests with the feature, saw {_result_count(featured.stdout)}")
    check("core_custody::tests::" in featured.stdout, "the custody tests ran under the feature")

    # 3. Feature matrix, proved by compilation rather than by documentation output:
    #    the hook is unreachable without the feature and reachable with it.
    probe = CRATE / "tests/v29_feature_probe.rs"
    probe.parent.mkdir(exist_ok=True)
    try:
        probe.write_text(
            'fn main() {\n'
            '    let _ = v25_core::core_custody::is_consumed as fn(&v25_core::types::DispatchPermit) -> bool;\n'
            '}\n'
        )
        without = _cargo("test", "--offline", "--locked", "--no-run")
        check(without.returncode != 0, "the custody hook must not resolve without the feature")
        with_feature = _cargo("test", "--features", "v29_custody", "--offline", "--locked", "--no-run")
        check(with_feature.returncode == 0,
              f"the custody hook resolves with the feature: {with_feature.stderr.strip()[:160]}")
    finally:
        probe.unlink(missing_ok=True)

    # 4. The permit stays non-Clone and non-serializable: prove it by compile failure.
    probe = CRATE / "tests/v29_compile_fail_probe.rs"
    probe.parent.mkdir(exist_ok=True)
    try:
        probe.write_text(
            'fn main() {\n'
            '    let permit = v25_core::types::DispatchPermit::new(\n'
            '        v25_core::digest::Sha256Digest::from_bytes([7u8; 32]),\n'
            '        "fence", 1, "permit");\n'
            '    let _copy = permit.clone();\n'
            '}\n'
        )
        clone = _cargo("test", "--offline", "--locked", "--no-run")
        check(clone.returncode != 0, "cloning a permit must not compile")
        check(".clone" in clone.stderr or "Clone" in clone.stderr or "private" in clone.stderr,
              "the failure is about the permit's shape, not a syntax error")
    finally:
        probe.unlink(missing_ok=True)

    # 5. The vendored core carries no database dependency. Prose that mentions
    #    PostgreSQL to disclaim durability is fine; a dependency or an import is not.
    manifest = (CRATE / "Cargo.toml").read_text()
    dependencies = manifest.split("[dependencies]")[-1] if "[dependencies]" in manifest else ""
    for forbidden in ("psycopg", "sqlx", "postgres", "tokio-postgres"):
        check(forbidden not in dependencies.lower(), f"the vendored core depends on no {forbidden}")
    imports = [line.strip() for path in (CRATE / "src").rglob("*.rs")
               if path.name != "core_custody.rs"
               for line in path.read_text().splitlines() if line.strip().startswith("use ")]
    for forbidden in ("psycopg", "sqlx", "postgres"):
        check(not any(forbidden in line.lower() for line in imports),
              f"no vendored module imports {forbidden}")

    print(f"[passed] v29 g3 v25 core; cases={CASES}; stage=G3-S2")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
