"""Candidate-local helpers for the v26-Z3 pure-C evidence harness."""
from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Iterator, Mapping

C_DIR = Path(__file__).resolve().parent
Z3_DIR = C_DIR.parent
REPO_ROOT = Z3_DIR.parents[1]
if str(Z3_DIR) not in sys.path:
    sys.path.insert(0, str(Z3_DIR))

from shared.evidence import EvidenceLog, compact_bytes, compact_text, sha256_file, write_json  # noqa: E402
from shared.pg_scratch import ScratchPostgres  # noqa: E402
from shared.pq_ctypes import CopiedLibpq, LibpqConnection, QueryResult, query_result_fields  # noqa: E402
from shared.toolchain import pg_clean_env  # noqa: E402

BUILD_DIR = C_DIR / "build"
EVIDENCE_DIR = C_DIR / "evidence"
EXT_NAME = "z3_c"
CONTROL = (C_DIR / "z3_c.control").read_text(encoding="utf-8")
EXTENSION_SQL = (C_DIR / "z3_c--0.1.sql").read_text(encoding="utf-8")
EXPECTED_LIBPQ_VERSION = 180004


class HarnessFailure(RuntimeError):
    pass


def evidence_log(name: str, metadata: Mapping[str, Any] | None = None) -> EvidenceLog:
    merged = {
        "candidate": "pure C + wasmtime-c-api",
        "postgresql_version": "18.4",
        "wasmtime_c_api_version": "51.0.0",
        "wasmtime_crate_skew_fact": "pgrx candidate lock uses wasmtime crate 44.0.0 while this candidate uses wasmtime-c-api 51.0.0",
        **dict(metadata or {}),
    }
    return EvidenceLog(name, repo_root=REPO_ROOT, metadata=merged)


def execute_record(conn: LibpqConnection, evidence: EvidenceLog, label: str, sql: str) -> QueryResult:
    result = conn.execute(sql)
    evidence.sql(label, sql, "ok" if result.ok else "error", **query_result_fields(result))
    return result


def psql_file(pg: ScratchPostgres, evidence: EvidenceLog, path: Path, *, label: str, timeout: float = 30):
    assert pg.install_bin_dir is not None and pg.socket_dir is not None and pg.port is not None
    result = evidence.run(
        [
            str(pg.install_bin_dir / "psql"),
            "-h",
            str(pg.socket_dir),
            "-p",
            str(pg.port),
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-X",
            "-q",
            "-v",
            "ON_ERROR_STOP=1",
            "-f",
            str(path),
        ],
        cwd=REPO_ROOT,
        env=pg_clean_env(),
        timeout=timeout,
    )
    evidence.sql(
        label,
        f"psql -f {path}",
        "ok" if result.exit_code == 0 else "error",
        exit_code=result.exit_code,
        stdout_preview=compact_bytes(result.stdout, 500),
        stderr_preview=compact_bytes(result.stderr, 500),
    )
    return result


def write_raw_output(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def build_extension(
    pg: ScratchPostgres,
    evidence: EvidenceLog,
    *,
    mode: str,
    timeout: float = 240,
) -> dict[str, Any]:
    """Build z3_c in the scratch area with the copied tree's pg_config/PGXS."""
    if mode not in {"dynamic", "static"}:
        raise ValueError(f"unsupported link mode {mode!r}")
    assert pg.root is not None and pg.install_bin_dir is not None
    build_dir = pg.root / f"z3-c-build-{mode}"
    build_dir.mkdir(mode=0o700)
    for name in ("z3_c.c", "component_bytes.c", "component_bytes.h", "Makefile"):
        shutil.copy2(C_DIR / name, build_dir / name)

    make = shutil.which("make")
    if make is None:
        raise HarnessFailure("make is unavailable")
    argv = [
        make,
        f"PG_CONFIG={pg.install_bin_dir / 'pg_config'}",
        f"WASMTIME_LINK_MODE={mode}",
    ]
    result = evidence.run(argv, cwd=build_dir, env=pg_clean_env(), timeout=timeout)
    stdout_path = EVIDENCE_DIR / f"build-{mode}.stdout.txt"
    stderr_path = EVIDENCE_DIR / f"build-{mode}.stderr.txt"
    write_raw_output(stdout_path, result.stdout)
    write_raw_output(stderr_path, result.stderr)
    evidence.artifact(stdout_path, role=f"{mode}-extension-build-stdout", repo_root=REPO_ROOT)
    evidence.artifact(stderr_path, role=f"{mode}-extension-build-stderr", repo_root=REPO_ROOT)

    built = build_dir / "z3_c.dylib"
    preserved = BUILD_DIR / f"z3_c-{mode}.dylib"
    facts: dict[str, Any] = {
        "mode": mode,
        "exit_code": result.exit_code,
        "build_dir": str(build_dir),
        "built_library": str(built),
        "preserved_library": str(preserved),
        "stderr_sha256": result.record["stderr_sha256"],
        "stdout_sha256": result.record["stdout_sha256"],
    }
    if result.exit_code == 0 and built.is_file():
        preserved.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(built, preserved)
        facts["preserved_sha256"] = sha256_file(preserved)
        facts["preserved_bytes"] = preserved.stat().st_size
        evidence.artifact(preserved, role=f"preserved-{mode}-z3-c-extension-library", repo_root=REPO_ROOT)
    evidence.event("z3-c-extension-build", **facts)
    if result.exit_code != 0:
        raise HarnessFailure(f"{mode} extension build failed with exit {result.exit_code}; see {stderr_path}")
    if not built.is_file():
        raise HarnessFailure(f"{mode} extension build exited zero but z3_c.dylib is missing")
    return facts


def install_candidate(pg: ScratchPostgres, evidence: EvidenceLog, library_path: Path) -> Path:
    installed_library = pg.install_shared_library(library_path, dest_name="z3_c.dylib")
    evidence.artifact(installed_library, role="installed-z3-c-extension-library", repo_root=REPO_ROOT)
    pg.install_extension_files(
        EXT_NAME,
        control=CONTROL,
        sql_files={"z3_c--0.1.sql": EXTENSION_SQL},
    )
    return installed_library


@contextmanager
def scratch_candidate(
    evidence: EvidenceLog,
    library_path: Path,
    *,
    prefix: str,
    create_extension: bool = True,
) -> Iterator[ScratchPostgres]:
    with ScratchPostgres(evidence=evidence, prefix=prefix) as pg:
        install_candidate(pg, evidence, library_path)
        if create_extension:
            create = pg.psql("CREATE EXTENSION z3_c;", label="create-z3-c-extension")
            if create.exit_code != 0:
                raise HarnessFailure(
                    "CREATE EXTENSION z3_c failed: "
                    + compact_text(create.stderr_text or create.stdout_text, 400)
                )
        yield pg


def copied_libpq(pg: ScratchPostgres, evidence: EvidenceLog) -> CopiedLibpq:
    assert pg.install_dir is not None
    path = pg.install_dir / "lib" / "libpq.5.dylib"
    evidence.artifact(path, role="scratch-copied-postgresql-libpq", repo_root=REPO_ROOT)
    libpq = CopiedLibpq(path)
    version = libpq.version()
    evidence.event("copied-libpq-loaded", path=str(path), sha256=sha256_file(path), libpq_version=version)
    if version != EXPECTED_LIBPQ_VERSION:
        raise HarnessFailure(f"copied libpq version {version}, expected {EXPECTED_LIBPQ_VERSION}")
    return libpq


def copy_postgres_log(pg: ScratchPostgres, evidence: EvidenceLog, destination: Path, *, role: str) -> dict[str, Any] | None:
    if pg.log_path is None or not pg.log_path.is_file():
        evidence.event("postgres-log-missing", destination=str(destination))
        return None
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pg.log_path, destination)
    return evidence.artifact(destination, role=role, repo_root=REPO_ROOT)


def log_text(path: Path) -> str:
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def log_delta(path: Path, start_offset: int) -> str:
    if not path.is_file():
        return ""
    with path.open("rb") as handle:
        handle.seek(start_offset)
        return handle.read().decode("utf-8", errors="replace")


def log_size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0


def scan_log(text: str) -> dict[str, Any]:
    needles = {
        "transaction_left_non_empty_spi_stack": "transaction left non-empty SPI stack",
        "subtransaction_left_non_empty_spi_stack": "subtransaction left non-empty SPI stack",
        "warning": "WARNING:",
        "fatal": "FATAL:",
        "panic": "PANIC:",
        "terminating_connection": "terminating connection",
        "database_system_not_recovered": "database system was not properly shut down",
        "server_process_exited": "server process",
    }
    return {
        key: {"present": needle in text, "count": text.count(needle)}
        for key, needle in needles.items()
    }


def query_json_rows(result: QueryResult, label: str) -> Any:
    if not result.ok or not result.rows or not result.rows[0] or result.rows[0][0] is None:
        raise HarnessFailure(f"{label} did not return one JSON text value: {result.rows!r} error={result.error_message[:240]!r}")
    return json.loads(result.rows[0][0])


def write_matrix(path: Path, matrix: Mapping[str, Any]) -> None:
    write_json(path, dict(matrix))


def require_file(path: Path, label: str) -> None:
    if not path.is_file():
        raise HarnessFailure(f"required {label} missing: {path}")
