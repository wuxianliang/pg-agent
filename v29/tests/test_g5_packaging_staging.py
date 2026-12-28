#!/usr/bin/env python3
"""V29 G5 packaging staging: pinned SQL/control + a freshly built library.

This gate proves the supported clean-clone path:

* a private, initially absent package directory is staged under `v29/.scratch/`;
* the package contains exactly one library, the pinned install SQL, the pinned
  control file, and a source-digest marker that binds the library to the current
  crate source;
* generated `cargo pgrx package` SQL is never used as the canonical script;
* the shared `pgembed` prefix receives no `pgagent_wasm*` write;
* the staged package installs/replays/restarts in a disposable PostgreSQL 18.4
  scratch cluster with extension version `1.0.0` and a working smoke function.

Run with `uv run --frozen python v29/tests/test_g5_packaging_staging.py`.
The default cargo target directory is the shared scratch cache
(`v29/.scratch/g5-executor-package/cargo-target`); `--fresh-target` builds in an
empty per-run directory instead.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
CRATE = ROOT / "v29" / "wasm" / "pgagent_wasm"
RUNTIME_MANIFEST = CRATE / "runtime_manifest.json"
SCRATCH = ROOT / "v29" / ".scratch" / "g5-packaging-staging"
MACHO_MAGICS = frozenset({
    b"\xcf\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
})
ELF_MAGIC = b"\x7fELF"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _package_layout(package: Path) -> tuple[list[Path], list[Path], list[Path], list[Path]]:
    libraries = sorted(
        path for path in package.rglob("*")
        if path.is_file() and path.name in migrations.G5_EXECUTOR_LIBRARY_NAMES
    )
    scripts = sorted(
        path for path in package.rglob(migrations.G5_EXECUTOR_PACKAGE_SCRIPT_NAME)
        if path.is_file()
    )
    controls = sorted(
        path for path in package.rglob(migrations.G5_EXECUTOR_PACKAGE_CONTROL_NAME)
        if path.is_file()
    )
    markers = sorted(
        path for path in package.rglob(migrations.G5_EXECUTOR_PACKAGE_MARKER_NAME)
        if path.is_file()
    )
    return libraries, scripts, controls, markers


def check_package_layout(package: Path) -> migrations.G5ExecutorPackageFiles:
    check(package.is_dir() and not package.is_symlink(), "package directory is a regular directory")
    libraries, scripts, controls, markers = _package_layout(package)
    check(len(libraries) == 1, f"package has exactly one library, got {len(libraries)}")
    check(len(scripts) == 1, f"package has exactly one install script, got {len(scripts)}")
    check(len(controls) == 1, f"package has exactly one control file, got {len(controls)}")
    check(len(markers) == 1, f"package has exactly one source marker, got {len(markers)}")
    files = migrations.g5_executor_package_files(package)
    check(files.library == libraries[0], "verified library is the single packaged library")
    check(files.script == scripts[0], "verified script is the single packaged script")
    check(files.control == controls[0], "verified control is the single packaged control")
    check(files.marker == markers[0], "verified marker is the single packaged marker")
    check(
        migrations._sha256_file(files.script) == migrations.G5_EXECUTOR_INSTALL_SQL_SHA256,
        "packaged install SQL digest is the pinned digest",
    )
    check(
        migrations._sha256_file(files.control) == migrations.G5_EXECUTOR_CONTROL_SHA256,
        "packaged control digest is the pinned digest",
    )
    check(migrations.g5_executor_package_ready(package), "package is complete, pinned, and source-fresh")
    return files


def check_marker_and_library(package: Path, files: migrations.G5ExecutorPackageFiles) -> dict[str, object]:
    marker = json.loads(files.marker.read_text(encoding="utf-8"))
    inputs = migrations.g5_executor_source_inputs()
    source_digest = migrations.g5_executor_source_digest()
    library_digest = migrations._sha256_file(files.library)
    check(marker.get("schema") == migrations.G5_EXECUTOR_PACKAGE_MARKER_SCHEMA, "marker schema is supported")
    check(marker.get("extension") == "pgagent_wasm", "marker names pgagent_wasm")
    check(marker.get("version") == "1.0.0", "marker pins extension version 1.0.0")
    check(marker.get("source_digest") == source_digest, "marker source digest matches the current source tree")
    check(marker.get("source_file_count") == len(inputs), "marker source file count matches the build inputs")
    check(marker.get("library") == files.library.name, "marker names the packaged library")
    check(marker.get("library_sha256") == library_digest, "marker library digest matches the packaged library")
    check(marker.get("library_size") == files.library.stat().st_size, "marker library size matches the packaged library")
    check(
        marker.get("install_sql_sha256") == migrations.G5_EXECUTOR_INSTALL_SQL_SHA256,
        "marker pins the canonical install SQL digest",
    )
    check(
        marker.get("control_sha256") == migrations.G5_EXECUTOR_CONTROL_SHA256,
        "marker pins the canonical control digest",
    )

    runtime = json.loads(RUNTIME_MANIFEST.read_text(encoding="utf-8"))
    parser_coordinate = str(runtime["parser_coordinate"])
    payload = files.library.read_bytes()
    check(payload[:4] in MACHO_MAGICS or payload[:4] == ELF_MAGIC, "library has a native object-file magic")
    check(len(payload) > 1_000_000, f"library size is plausible, got {len(payload)} bytes")
    check(parser_coordinate.encode("utf-8") in payload, f"library embeds parser coordinate {parser_coordinate}")
    check(b"pgagent_wasm_smoke_wrapper" in payload, "library embeds the smoke wrapper symbol")
    check(b"pgagent_wasm 1.0.0" in payload, "library embeds the smoke reply")
    return {
        "library_sha256": library_digest,
        "library_size": len(payload),
        "source_digest": source_digest,
        "source_file_count": len(inputs),
        "parser_coordinate": parser_coordinate,
    }


def check_freshness_gate(package: Path, files: migrations.G5ExecutorPackageFiles) -> None:
    original_marker = files.marker.read_bytes()
    try:
        stale = json.loads(original_marker)
        stale["source_digest"] = "0" * 64
        files.marker.write_text(json.dumps(stale, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.chmod(files.marker, 0o600)
        check(not migrations.g5_executor_package_ready(package), "a stale source digest is not ready")
    finally:
        files.marker.write_bytes(original_marker)
        os.chmod(files.marker, 0o600)
    check(migrations.g5_executor_package_ready(package), "the restored source marker is ready")

    original_library = files.library.read_bytes()
    try:
        files.library.write_bytes(original_library + b"\x00")
        check(not migrations.g5_executor_package_ready(package), "a library that differs from its marker is not ready")
    finally:
        files.library.write_bytes(original_library)
        os.chmod(files.library, 0o600)
    check(migrations.g5_executor_package_ready(package), "the restored library is ready")

    original_script = files.script.read_bytes()
    try:
        files.script.write_bytes(b"-- tampered install script\n")
        check(not migrations.g5_executor_package_ready(package), "a tampered install script is not ready")
    finally:
        files.script.write_bytes(original_script)
        os.chmod(files.script, 0o600)
    check(migrations.g5_executor_package_ready(package), "the restored install script is ready")


def _extension_snapshot(connection) -> dict[str, object]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'pgagent_wasm' ORDER BY 1")
        versions = [row[0] for row in cursor.fetchall()]
        cursor.execute("SELECT pgagent_wasm.pgagent_wasm_smoke()")
        smoke = cursor.fetchone()[0]
        cursor.execute(
            """
            SELECT p.proname
            FROM pg_depend AS dependency
            JOIN pg_extension AS extension ON extension.oid = dependency.refobjid
            JOIN pg_proc AS p ON p.oid = dependency.objid
            WHERE dependency.refclassid = 'pg_extension'::regclass
              AND dependency.classid = 'pg_proc'::regclass
              AND dependency.deptype = 'e'
              AND extension.extname = 'pgagent_wasm'
            ORDER BY p.proname
            """
        )
        members = [row[0] for row in cursor.fetchall()]
    return {"extversion": versions, "smoke": smoke, "members": members}


def _assert_snapshot(snapshot: dict[str, object], label: str) -> None:
    check(snapshot["extversion"] == ["1.0.0"], f"{label} extversion {snapshot['extversion']}")
    check(snapshot["smoke"] == "pgagent_wasm 1.0.0", f"{label} smoke {snapshot['smoke']}")
    check(
        snapshot["members"] == ["_execute_step_native", "pgagent_wasm_smoke"],
        f"{label} members {snapshot['members']}",
    )


def _restart(cluster: migrations.ScratchCluster) -> None:
    pg_ctl = str(cluster.install_dir / "bin" / "pg_ctl")
    migrations._run_copied_binary([pg_ctl, "-D", str(cluster.data_dir), "-m", "fast", "-w", "stop"], timeout=30)
    migrations._run_copied_binary(
        [
            pg_ctl,
            "-D",
            str(cluster.data_dir),
            "-l",
            str(cluster.root / "postgres.log"),
            "-o",
            f"-k {cluster.socket_dir} -c listen_addresses='' -p {cluster.port}",
            "-w",
            "start",
        ],
        timeout=90,
    )
    check((cluster.data_dir / "postmaster.pid").is_file(), "postmaster.pid is absent after restart")


def check_scratch_cluster(package: Path, files: migrations.G5ExecutorPackageFiles) -> dict[str, object]:
    registry = migrations._load_step_registry(profile="g5")
    facts: dict[str, object] = {}
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-packaging-staging") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir, package)
        staged_library = cluster.install_dir / "lib" / "postgresql" / files.library.name
        staged_script = cluster.install_dir / "share" / "postgresql" / "extension" / files.script.name
        staged_control = cluster.install_dir / "share" / "postgresql" / "extension" / files.control.name
        check(staged_library.is_file(), "staged library is present in the disposable prefix")
        check(staged_script.is_file(), "staged install script is present in the disposable prefix")
        check(staged_control.is_file(), "staged control is present in the disposable prefix")
        check(
            migrations._sha256_file(staged_library) == migrations._sha256_file(files.library),
            "staged library bytes match the package",
        )
        check(
            migrations._sha256_file(staged_script) == migrations.G5_EXECUTOR_INSTALL_SQL_SHA256,
            "staged install SQL is the pinned script",
        )
        check(
            migrations._sha256_file(staged_control) == migrations.G5_EXECUTOR_CONTROL_SHA256,
            "staged control is the pinned control",
        )
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version number {version_num}")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(migrations.G5_REQUIRED_VERSIONS), f"fresh applied chain {applied}")
            replay = migrations._apply_registered_steps(connection, registry)
            check(replay == [], f"replay applied {replay}")
            fresh = _extension_snapshot(connection)
            _assert_snapshot(fresh, "fresh")
            connection.close()
            _restart(cluster)
            connection = cluster.connect()
            restarted = _extension_snapshot(connection)
            _assert_snapshot(restarted, "restart")
            facts["applied"] = applied
            facts["replay"] = replay
            facts["fresh"] = fresh
            facts["restart"] = restarted
        finally:
            if connection.closed == 0:
                connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "scratch cluster cleanup proof is complete")
    check(not cluster.root.exists() and not cluster.socket_dir.exists(), "scratch cluster root and socket are removed")
    return facts


def run(*, fresh_target: bool, keep_package: bool) -> int:
    SCRATCH.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(SCRATCH, 0o700)
    run_dir = SCRATCH / f"run-{uuid.uuid4().hex[:12]}"
    run_dir.mkdir(mode=0o700, parents=False, exist_ok=False)
    os.chmod(run_dir, 0o700)
    package = run_dir / "package"
    target = run_dir / "cargo-target" if fresh_target else None
    check(not package.exists(), "package directory is absent before staging")
    shared_before = migrations.g5_shared_prefix_extensions()
    check(shared_before == (), "shared pgembed prefix starts free of pgagent_wasm files")
    print(
        f"[staging] package={package.relative_to(ROOT)} target={'fresh' if fresh_target else 'scratch-cache'}",
        flush=True,
    )
    try:
        evidence = migrations.prepare_g5_executor_package(package, target_dir=target)
        check(evidence["built"] is True and evidence["reused"] is False, "an absent package is built and staged")
        files = check_package_layout(package)
        details = check_marker_and_library(package, files)
        check_freshness_gate(package, files)
        reuse = migrations.prepare_g5_executor_package(package, target_dir=target)
        check(reuse["reused"] is True and reuse["built"] is False, "a fresh package is reused without rebuilding")
        migrations.assert_g5_shared_prefix_clean()
        shared_after = migrations.g5_shared_prefix_extensions()
        check(shared_after == shared_before, "shared pgembed prefix snapshot is unchanged")
        print(
            f"[package] library={files.library.name} sha256={details['library_sha256']} "
            f"size={details['library_size']}",
            flush=True,
        )
        print(
            f"[package] source_digest={details['source_digest']} files={details['source_file_count']} "
            f"parser={details['parser_coordinate']}",
            flush=True,
        )
        print(
            f"[package] install_sql_sha256={migrations.G5_EXECUTOR_INSTALL_SQL_SHA256} "
            f"control_sha256={migrations.G5_EXECUTOR_CONTROL_SHA256}",
            flush=True,
        )
        print(f"[shared] pgagent_wasm_paths={len(shared_after)}", flush=True)
        facts = check_scratch_cluster(package, files)
        print(
            f"[cluster] applied={facts['applied']} replay={facts['replay']} "
            "fresh=extversion:1.0.0 restart=extversion:1.0.0",
            flush=True,
        )
    except BaseException:
        print(f"[staging] retained_package={run_dir.relative_to(ROOT)}", file=sys.stderr, flush=True)
        raise
    if not keep_package:
        shutil.rmtree(run_dir)
    print(f"[passed] v29 g5 packaging staging; cases={CASES}; live=true")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fresh-target",
        action="store_true",
        help="build in an empty per-run cargo target directory (slower, full rebuild)",
    )
    parser.add_argument(
        "--keep-package",
        action="store_true",
        help="keep the disposable run package directory after success",
    )
    arguments = parser.parse_args()
    return run(fresh_target=arguments.fresh_target, keep_package=arguments.keep_package)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 packaging staging; cases={CASES}; error={exc}", file=sys.stderr)
        raise
