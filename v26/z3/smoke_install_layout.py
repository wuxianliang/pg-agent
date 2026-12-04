#!/usr/bin/env python3
"""Smoke-test Z3's isolated PostgreSQL installation layout.

This builds a dummy one-function extension inside the scratch area, places its
control/sql files in the copied share/postgresql/extension directory, copies
its shared library into the copied pkglibdir, and proves CREATE EXTENSION plus
a real C-function call through the private scratch server.  The dummy returns
42 and is not a Z3 candidate implementation.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys

from shared.evidence import EvidenceLog
from shared.pg_scratch import ScratchPostgres, ScratchPostgresError
from shared.toolchain import ToolchainError, pg_clean_env

Z3_DIR = Path(__file__).resolve().parent
REPO_ROOT = Z3_DIR.parents[1]
PROBE_SRC_DIR = Z3_DIR / "layout_probe"
DEFAULT_EVIDENCE = Z3_DIR / "evidence" / "install-layout-smoke.json"
EXT_NAME = "z3_layout_probe"

CONTROL = """# Z3 scratch layout probe only; not a candidate extension.
comment = 'Z3 scratch installation layout probe'
default_version = '0.1'
module_pathname = '$libdir/z3_layout_probe'
relocatable = false
"""

SQL = """-- Executed inside the scratch cluster by CREATE EXTENSION.
CREATE FUNCTION z3_layout_probe_answer() RETURNS integer
AS 'MODULE_PATHNAME'
LANGUAGE C
STRICT;
"""


class SmokeFailure(RuntimeError):
    pass


def require_zero(result: object, label: str) -> None:
    exit_code = getattr(result, "exit_code")
    if exit_code != 0:
        stderr = getattr(result, "stderr_text", "")
        stdout = getattr(result, "stdout_text", "")
        raise SmokeFailure(f"{label} failed with exit {exit_code}: {(stderr or stdout).strip()[:500]!r}")


def run_smoke(evidence: EvidenceLog) -> None:
    make = shutil.which("make")
    if make is None:
        raise SmokeFailure("make is unavailable; cannot build dummy layout probe extension")

    with ScratchPostgres(evidence=evidence) as pg:
        assert pg.root is not None
        assert pg.extension_dir is not None and pg.pkglib_dir is not None

        make_version = evidence.run([make, "--version"], cwd=REPO_ROOT, env=pg_clean_env(), timeout=15)
        require_zero(make_version, "make --version")

        build_dir = pg.root / "layout-build"
        build_dir.mkdir(mode=0o700)
        shutil.copy2(PROBE_SRC_DIR / "z3_layout_probe.c", build_dir / "z3_layout_probe.c")
        shutil.copy2(PROBE_SRC_DIR / "Makefile", build_dir / "Makefile")
        pg_config = pg.install_bin_dir / "pg_config" if pg.install_bin_dir is not None else None
        if pg_config is None or not pg_config.is_file():
            raise SmokeFailure("copied pg_config is unavailable for dummy layout probe build")

        build = evidence.run(
            [make, f"PG_CONFIG={pg_config}"],
            cwd=build_dir,
            env=pg_clean_env(),
            timeout=120,
        )
        require_zero(build, "dummy layout probe PGXS build")

        library_candidates = sorted(
            path for path in build_dir.iterdir() if path.name in {"z3_layout_probe.dylib", "z3_layout_probe.so"}
        )
        if len(library_candidates) != 1:
            raise SmokeFailure(
                "expected exactly one built dummy shared library in scratch build dir; "
                f"got {[path.name for path in library_candidates]!r}"
            )
        library = library_candidates[0]
        evidence.artifact(library, role="dummy-layout-probe-shared-library", repo_root=REPO_ROOT)
        installed_library = pg.install_shared_library(library)
        evidence.artifact(installed_library, role="installed-dummy-layout-probe-shared-library", repo_root=REPO_ROOT)

        installed_files = pg.install_extension_files(
            EXT_NAME,
            control=CONTROL,
            sql_files={f"{EXT_NAME}--0.1.sql": SQL},
        )
        evidence.event(
            "layout-probe-installation-paths",
            extension_dir=str(pg.extension_dir),
            pkglib_dir=str(pg.pkglib_dir),
            installed_files=installed_files,
            installed_library=str(installed_library),
        )

        create = pg.psql(f"CREATE EXTENSION {EXT_NAME};", label="create-dummy-layout-extension")
        require_zero(create, "CREATE EXTENSION dummy layout probe")
        answer = pg.psql("SELECT z3_layout_probe_answer();", label="call-dummy-layout-c-function")
        require_zero(answer, "call dummy layout probe C function")
        answer_lines = [line.strip() for line in answer.stdout_text.splitlines() if line.strip()]
        if answer_lines != ["42"]:
            raise SmokeFailure(f"dummy layout probe answer mismatch: expected ['42'], got {answer_lines!r}")

        drop = pg.psql(f"DROP EXTENSION {EXT_NAME};", label="drop-dummy-layout-extension")
        require_zero(drop, "DROP EXTENSION dummy layout probe")
        evidence.event(
            "install-layout-smoke-passed",
            copied_install_dir=str(pg.install_dir),
            copy_mode=pg.copy_mode,
            pg_config_paths=pg.layout_facts.get("pg_config_paths", {}),
            create_extension_exit_code=create.exit_code,
            create_extension_stdout=create.stdout_text.strip(),
            probe_function_exit_code=answer.exit_code,
            probe_function_result=answer_lines[0],
            drop_extension_exit_code=drop.exit_code,
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-output", type=Path, default=DEFAULT_EVIDENCE)
    args = parser.parse_args()

    evidence = EvidenceLog(
        "z3-install-layout-smoke",
        repo_root=REPO_ROOT,
        metadata={
            "purpose": "verify copied PostgreSQL installation relocation plus extension control/sql/pkglib discovery",
            "dummy_extension": EXT_NAME,
        },
    )
    try:
        run_smoke(evidence)
    except (SmokeFailure, ScratchPostgresError, ToolchainError, OSError) as exc:
        evidence.data["pass"] = False
        evidence.event("install-layout-smoke-failed", error=str(exc), error_type=type(exc).__name__)
        evidence.write(args.evidence_output)
        print(f"RESULT FAIL: {exc}", file=sys.stderr)
        return 1

    evidence.data["pass"] = True
    evidence.write(args.evidence_output)
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
