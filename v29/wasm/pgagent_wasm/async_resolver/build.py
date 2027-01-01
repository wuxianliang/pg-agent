#!/usr/bin/env python3
"""Reproducible offline builder for the V29 G9-1 async admission resolver.

The crate is intentionally standalone and never shares the frozen G5 resolver
tree.  Every build happens in a fresh directory outside the repository so the
repository `.cargo/config.toml` cannot redirect the dependency source; a private
`CARGO_HOME` replaces crates.io with the read-only E3 vendor directory and the
cargo invocation is always `--locked --offline`.  The helper records the source
tree, lock, vendor inventory, toolchain and binary identity, and it never uses
the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

CRATE_DIR = Path(__file__).resolve().parent
ROOT = CRATE_DIR.parents[3]
BINARY_NAME = "v29-async-dig-surface-resolver"
RUST_TOOLCHAIN = "1.99.1"
PARSER_COORDINATE = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
BUILD_INPUTS = (
    "Cargo.toml",
    "Cargo.lock",
    "rust-toolchain.toml",
    "build.py",
    "src/main.rs",
)
DEFAULT_OUT_DIR = ROOT / "v29/.scratch/g9-1/async-resolver"
ALLOWED_SCRATCH = ROOT / "v29/.scratch/g9-1"


class BuildError(Exception):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_tree_sha256() -> str:
    digest = hashlib.sha256()
    for name in BUILD_INPUTS:
        path = CRATE_DIR / name
        if not path.is_file():
            raise BuildError(f"build_input_missing:{name}")
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def source_files() -> dict[str, str]:
    return {name: sha256_file(CRATE_DIR / name) for name in BUILD_INPUTS}


def base_env() -> dict[str, str]:
    """Minimal child environment: no provider keys, PG* or registry credentials."""
    env = {
        key: os.environ[key]
        for key in ("PATH", "HOME", "TMPDIR", "USER", "LOGNAME")
        if os.environ.get(key)
    }
    env.update({"LC_ALL": "C", "LANG": "C", "PYTHONDONTWRITEBYTECODE": "1", "RUSTUP_AUTO_INSTALL": "0"})
    return env


def vendor_inventory(vendor: Path) -> dict[str, object]:
    if vendor.is_symlink():
        raise BuildError("vendor_symlink")
    if not vendor.is_dir():
        raise BuildError("vendor_missing")
    for part in vendor.parts:
        if part == ".cargo":
            raise BuildError("vendor_untrusted")
    info = vendor.stat()
    if os.access(vendor, os.W_OK) or info.st_mode & 0o222:
        raise BuildError("vendor_not_read_only")
    if info.st_uid not in (os.getuid(), 0):
        raise BuildError("vendor_untrusted_owner")
    entries: list[tuple[str, str]] = []
    files_total = 0
    for crate in sorted(vendor.iterdir(), key=lambda path: path.name):
        if not crate.is_dir():
            continue
        checksum = crate / ".cargo-checksum.json"
        if not checksum.is_file():
            raise BuildError(f"vendor_checksum_missing:{crate.name}")
        entries.append((crate.name, sha256_file(checksum)))
        try:
            listed = json.loads(checksum.read_text(encoding="utf-8")).get("files", {})
        except (json.JSONDecodeError, OSError) as exc:
            raise BuildError(f"vendor_checksum_invalid:{crate.name}") from exc
        if not isinstance(listed, dict) or not listed:
            raise BuildError(f"vendor_checksum_invalid:{crate.name}")
        for relative, expected in listed.items():
            path = crate / relative
            if path.is_symlink() or not path.is_file():
                raise BuildError(f"vendor_file_missing:{crate.name}:{relative}")
            if sha256_file(path) != expected:
                raise BuildError(f"vendor_file_mismatch:{crate.name}:{relative}")
            files_total += 1
    if not entries:
        raise BuildError("vendor_empty")
    digest = hashlib.sha256()
    for name, checksum in entries:
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(checksum.encode("utf-8"))
        digest.update(b"\x00")
    return {
        "count": len(entries),
        "inventory_sha256": digest.hexdigest(),
        "read_only": True,
        "files_verified": files_total,
    }


def run(command: list[str], cwd: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command, cwd=cwd, env=env, check=False, capture_output=True, text=True, timeout=1800
        )
    except subprocess.TimeoutExpired as exc:
        raise BuildError("build_timeout") from exc


def toolchain_metadata() -> dict[str, object]:
    cargo = shutil.which("cargo")
    rustc = shutil.which("rustc")
    wasm_tools = shutil.which("wasm-tools")
    if cargo is None or rustc is None:
        raise BuildError("toolchain_incomplete:cargo_or_rustc_missing")
    if wasm_tools is None:
        raise BuildError("toolchain_incomplete:wasm_tools_missing")
    rustc_version = run([rustc, f"+{RUST_TOOLCHAIN}", "-vV"], Path("/"), base_env())
    cargo_version = run([cargo, f"+{RUST_TOOLCHAIN}", "--version"], Path("/"), base_env())
    wasm_tools_version = run([wasm_tools, "--version"], Path("/"), base_env())
    if rustc_version.returncode != 0 or f"rustc {RUST_TOOLCHAIN}" not in rustc_version.stdout:
        raise BuildError("toolchain_incomplete:rustc_version")
    if cargo_version.returncode != 0 or f"cargo {RUST_TOOLCHAIN}" not in cargo_version.stdout:
        raise BuildError("toolchain_incomplete:cargo_version")
    if wasm_tools_version.returncode != 0 or "1.264.0" not in wasm_tools_version.stdout:
        raise BuildError("toolchain_incomplete:wasm_tools_version")
    host = ""
    for line in rustc_version.stdout.splitlines():
        if line.startswith("host: "):
            host = line.split(": ", 1)[1].strip()
            break
    if not host:
        raise BuildError("toolchain_incomplete:host_unknown")
    return {
        "rust": RUST_TOOLCHAIN,
        "rustc": rustc_version.stdout.splitlines()[0].strip(),
        "cargo": cargo_version.stdout.strip(),
        "host": host,
        "rustup_toolchain": f"{RUST_TOOLCHAIN}-{host}",
        "wasm_tools_version": wasm_tools_version.stdout.strip(),
        "wasm_tools_sha256": sha256_file(Path(wasm_tools).resolve()),
    }


def inside_repository(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
    except ValueError:
        return False
    return True


def resolve_out_dir(value: str) -> Path:
    raw = Path(value).expanduser()
    if not raw.is_absolute():
        raise BuildError("out_dir_not_absolute")
    if raw.is_symlink():
        raise BuildError("out_dir_symlink")
    if any(part == ".cargo" for part in raw.parts):
        raise BuildError("out_dir_untrusted")
    out_dir = raw.resolve()
    if inside_repository(out_dir):
        try:
            out_dir.relative_to(ALLOWED_SCRATCH.resolve())
        except ValueError as exc:
            raise BuildError("out_dir_inside_repository_outside_g9_scratch") from exc
    return out_dir


def build_env(work: Path, cargo_home: Path, vendor: Path) -> dict[str, str]:
    remaps = [
        f"--remap-path-prefix={work}=resolver",
        f"--remap-path-prefix={cargo_home / 'registry' / 'src'}=registry-src",
        f"--remap-path-prefix={vendor}=vendor",
    ]
    env = base_env()
    env.update(
        {
            "CARGO_HOME": str(cargo_home),
            "CARGO_TARGET_DIR": str(work / "target"),
            "CARGO_NET_OFFLINE": "true",
            "CARGO_INCREMENTAL": "0",
            "RUSTUP_TOOLCHAIN": RUST_TOOLCHAIN,
            "RUSTFLAGS": " ".join(["-C", "debuginfo=0", "-C", "strip=symbols", *remaps]),
            "LC_ALL": "C",
            "LANG": "C",
            "PYTHONDONTWRITEBYTECODE": "1",
            "RUSTUP_AUTO_INSTALL": "0",
        }
    )
    return env


def prepare_work(vendor: Path) -> Path:
    work = Path(tempfile.mkdtemp(prefix="v29-g9-async-resolver-")).resolve()
    try:
        if inside_repository(work):
            raise BuildError("clean_build_dir_inside_repository")
        (work / "src").mkdir(parents=True)
        cargo_home = work / "cargo-home"
        cargo_home.mkdir()
        config = cargo_home / "config.toml"
        config.write_text(
            '[source.crates-io]\nreplace-with = "g9-e3-vendor"\n\n'
            f'[source.g9-e3-vendor]\ndirectory = "{vendor}"\n',
            encoding="utf-8",
        )
        os.chmod(config, 0o600)
        for name in BUILD_INPUTS:
            source = CRATE_DIR / name
            target = work / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            os.chmod(target, 0o600)
        return work
    except BaseException as exc:
        try:
            shutil.rmtree(work)
        except OSError as cleanup_exc:
            exc.add_note(f"clean_build_dir_cleanup_failed: {cleanup_exc}")
        raise


def build_once(out_dir: Path, vendor: Path) -> dict[str, object]:
    source_before = source_tree_sha256()
    work = prepare_work(vendor)
    for name in BUILD_INPUTS:
        if sha256_file(work / name) != sha256_file(CRATE_DIR / name):
            raise BuildError(f"build_copy_mismatch:{name}")
    cargo_home = work / "cargo-home"
    command = ["cargo", f"+{RUST_TOOLCHAIN}", "build", "--release", "--locked", "--offline"]
    completed = run(command, work, build_env(work, cargo_home, vendor))
    if source_tree_sha256() != source_before:
        raise BuildError("source_changed_during_build")
    binary = work / "target" / "release" / BINARY_NAME
    if completed.returncode != 0 or not binary.is_file():
        # Keep the failed clean directory for diagnosis, but never echo raw output.
        raise BuildError(
            "resolver_build_failed:"
            f"exit={completed.returncode}:"
            f"stdout_sha256={hashlib.sha256(completed.stdout.encode()).hexdigest()}:"
            f"stderr_sha256={hashlib.sha256(completed.stderr.encode()).hexdigest()}:"
            f"work={work}"
        )
    digest = sha256_file(binary)
    destination_dir = out_dir / f"build-{uuid.uuid4().hex}"
    destination_dir.mkdir(mode=0o700)
    destination = destination_dir / BINARY_NAME
    payload = binary.read_bytes()
    descriptor = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o555)
    try:
        os.write(descriptor, payload)
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    result = {
        "binary": str(destination),
        "binary_sha256": digest,
        "binary_size_bytes": destination.stat().st_size,
        "command": command,
        "exit_code": completed.returncode,
        "stdout_sha256": hashlib.sha256(completed.stdout.encode()).hexdigest(),
        "stdout_bytes": len(completed.stdout.encode()),
        "stderr_sha256": hashlib.sha256(completed.stderr.encode()).hexdigest(),
        "stderr_bytes": len(completed.stderr.encode()),
    }
    try:
        shutil.rmtree(work)
    except OSError as exc:
        raise BuildError("clean_build_dir_cleanup_failed") from exc
    return result


def precheck_manifest(
    manifest: dict[str, object],
    vendor_info: dict[str, object],
    toolchain: dict[str, object],
) -> dict[str, object]:
    """Check recipe/source/lock/vendor/toolchain before any compilation."""
    pinned = manifest.get("resolver")
    if not isinstance(pinned, dict):
        raise BuildError("verify_manifest_pin_mismatch:resolver")
    if pinned.get("source_tree_sha256") != source_tree_sha256():
        raise BuildError("verify_manifest_pin_mismatch:source_tree")
    expected_files = pinned.get("source_files")
    if expected_files != source_files():
        raise BuildError("verify_manifest_pin_mismatch:source_files")
    if pinned.get("cargo_toml_sha256") != sha256_file(CRATE_DIR / "Cargo.toml"):
        raise BuildError("verify_manifest_pin_mismatch:cargo_toml")
    if pinned.get("cargo_lock_sha256") != sha256_file(CRATE_DIR / "Cargo.lock"):
        raise BuildError("verify_manifest_pin_mismatch:cargo_lock")
    recipe = pinned.get("build_recipe") or {}
    if recipe.get("path") != "v29/wasm/pgagent_wasm/async_resolver/build.py":
        raise BuildError("verify_manifest_pin_mismatch:build_recipe_path")
    if recipe.get("sha256") != sha256_file(CRATE_DIR / "build.py"):
        raise BuildError("verify_manifest_pin_mismatch:build_recipe")
    if pinned.get("parser_coordinate") != PARSER_COORDINATE:
        raise BuildError("verify_manifest_pin_mismatch:parser")
    vendor = pinned.get("vendor") or {}
    if vendor.get("count") != vendor_info["count"] or vendor.get("inventory_sha256") != vendor_info["inventory_sha256"]:
        raise BuildError("verify_manifest_pin_mismatch:vendor")
    tc = pinned.get("toolchain") or {}
    for field in ("rust", "rustc", "cargo", "host", "wasm_tools_version"):
        if tc.get(field) != toolchain.get(field):
            raise BuildError(f"verify_manifest_pin_mismatch:toolchain_{field}")
    binary = pinned.get("binary") or {}
    if binary.get("name") != BINARY_NAME or binary.get("target") != toolchain.get("host"):
        raise BuildError("verify_manifest_pin_mismatch:binary_identity")
    return pinned


def metadata(builds: list[dict[str, object]], vendor_info: dict[str, object], toolchain: dict[str, object]) -> dict[str, object]:
    digests = [str(build["binary_sha256"]) for build in builds]
    two_round = len(digests) >= 2 and len(set(digests)) == 1
    return {
        "schema": "v29-g9-async-resolver-build-v1",
        "resolver": {
            "name": BINARY_NAME,
            "package": "v29-async-dig-surface-resolver",
            "version": "0.1.0",
            "source_dir": "v29/wasm/pgagent_wasm/async_resolver",
            "source_tree_sha256": source_tree_sha256(),
            "source_files": source_files(),
            "cargo_toml_sha256": sha256_file(CRATE_DIR / "Cargo.toml"),
            "cargo_lock_sha256": sha256_file(CRATE_DIR / "Cargo.lock"),
            "build_recipe": {
                "path": "v29/wasm/pgagent_wasm/async_resolver/build.py",
                "sha256": sha256_file(CRATE_DIR / "build.py"),
            },
            "parser_coordinate": PARSER_COORDINATE,
        },
        "binary": {
            "name": BINARY_NAME,
            "sha256": digests[0] if digests else None,
            "size_bytes": builds[0]["binary_size_bytes"] if builds else None,
            "target": toolchain["host"],
            "profile": "release",
            "build_command": ["cargo", f"+{RUST_TOOLCHAIN}", "build", "--release", "--locked", "--offline"],
            "build_env": {
                "CARGO_NET_OFFLINE": "true",
                "CARGO_TARGET_DIR": "<clean-build-dir>/target",
                "RUSTUP_TOOLCHAIN": RUST_TOOLCHAIN,
                "RUSTFLAGS": "-C debuginfo=0 -C strip=symbols --remap-path-prefix=<clean-build-dir>=resolver "
                "--remap-path-prefix=<cargo-home>/registry/src=registry-src --remap-path-prefix=<vendor>=vendor",
                "LC_ALL": "C",
                "LANG": "C",
            },
            "reproducibility": {
                "clean_builds": len(builds),
                "binary_sha256_equal": two_round,
                "claim": "two-clean-builds-equal" if two_round else "single-build-only",
                "digests": digests,
                "scope": "same host/toolchain, fresh build directory outside the repository, "
                "read-only E3 vendor, --locked --offline; no cross-host claim",
            },
        },
        "toolchain": toolchain,
        "vendor": vendor_info,
        "builds": builds,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vendor-dir", required=True, help="read-only E3 vendor directory")
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--builds", type=int, default=1, choices=(1, 2))
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--verify-manifest", help="compare identity with an async_expected_contract_manifest.json")
    args = parser.parse_args(argv)
    try:
        vendor_raw = Path(args.vendor_dir).expanduser()
        if not vendor_raw.is_absolute():
            raise BuildError("vendor_not_absolute")
        if vendor_raw.is_symlink():
            raise BuildError("vendor_symlink")
        vendor = vendor_raw.resolve()
        out_dir = resolve_out_dir(args.out_dir)
        vendor_info = vendor_inventory(vendor)
        toolchain = toolchain_metadata()
        if out_dir.exists():
            info = out_dir.stat()
            if info.st_mode & 0o077:
                raise BuildError("out_dir_not_private")
        else:
            out_dir.mkdir(parents=True, mode=0o700)
            os.chmod(out_dir, 0o700)
        pinned = None
        if args.verify_manifest:
            manifest = json.loads(Path(args.verify_manifest).read_text(encoding="utf-8"))
            pinned = precheck_manifest(manifest, vendor_info, toolchain)
        builds = [build_once(out_dir, vendor) for _ in range(args.builds)]
        result = metadata(builds, vendor_info, toolchain)
        result["verification"] = {
            "mode": "two-round" if args.builds == 2 and result["binary"]["reproducibility"]["binary_sha256_equal"]
            else "single-build-hit",
            "builds": args.builds,
        }
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"async_resolver_build_error={exc}", file=sys.stderr)
        if str(exc).startswith("verify_manifest_"):
            return 3
        return 2
    if args.builds == 2 and not result["binary"]["reproducibility"]["binary_sha256_equal"]:
        print("async_resolver_binary_not_reproducible", file=sys.stderr)
        return 4
    if pinned is not None:
        if pinned.get("binary", {}).get("sha256") != result["binary"]["sha256"]:
            print("async_resolver_binary_digest_mismatch", file=sys.stderr)
            return 3
        result["verification"]["manifest_pin"] = "prechecked-before-compilation"
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        binary = result["binary"]
        print(
            f"async_resolver_build=pass sha256={binary['sha256']} size={binary['size_bytes']} "
            f"builds={binary['reproducibility']['clean_builds']} "
            f"equal={binary['reproducibility']['binary_sha256_equal']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
