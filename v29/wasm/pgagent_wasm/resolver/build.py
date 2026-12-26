#!/usr/bin/env python3
"""Reproducible offline builder for the pinned V29 G5 resolver.

The resolver is a standalone Rust crate.  Its binary is reproducible on the
pinned host/toolchain when built from a clean directory with debug info off,
symbols stripped and the two build-path prefixes remapped.  This helper
implements that recipe and never uses the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

RESOLVER_DIR = Path(__file__).resolve().parent
ROOT = RESOLVER_DIR.parents[3]
DEFAULT_OUT_DIR = ROOT / "v29/.scratch/g5-resolver-pin/build"
RUST_TOOLCHAIN = "1.99.1"
BINARY_NAME = "v29-dig-surface-resolver"
PARSER_COORDINATE = "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0"
PARSER_VERSIONS = {"wasmparser": "0.263.0", "wit-parser": "0.263.0", "wasm-tools": "1.263.0"}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def wasm_tools_metadata() -> dict[str, object]:
    path = shutil.which("wasm-tools")
    if path is None:
        raise RuntimeError("toolchain_incomplete: wasm-tools not found on PATH")
    version = subprocess.run(
        [path, "--version"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    if "1.263.0" not in version:
        raise RuntimeError(f"toolchain_incomplete: wasm-tools 1.263.0 required, got {version}")
    return {
        "path": path,
        "version": version,
        "sha256": sha256_file(Path(path).resolve()),
    }


def build_inputs() -> list[str]:
    names = ["Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "build.rs"]
    names.extend(f"src/{path.name}" for path in (RESOLVER_DIR / "src").glob("*.rs"))
    return sorted(names)


def source_tree_sha256(root: Path = RESOLVER_DIR) -> str:
    """Hash sorted build-input paths and raw bytes with NUL framing.

    The algorithm is intentionally independent of mtimes, directory ordering
    and any non-build helper files.
    """
    digest = hashlib.sha256()
    for name in build_inputs():
        path = root / name
        if not path.is_file():
            raise FileNotFoundError(path)
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def source_files() -> dict[str, str]:
    return {name: sha256_file(RESOLVER_DIR / name) for name in build_inputs()}


def toolchain_metadata() -> dict[str, object]:
    cargo = shutil.which("cargo")
    rustc = shutil.which("rustc")
    if cargo is None or rustc is None:
        raise RuntimeError("toolchain_incomplete: cargo/rustc not found on PATH")
    cargo_version = subprocess.run(
        [cargo, f"+{RUST_TOOLCHAIN}", "--version"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    rustc_version = subprocess.run(
        [rustc, f"+{RUST_TOOLCHAIN}", "--version"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    verbose = subprocess.run(
        [rustc, f"+{RUST_TOOLCHAIN}", "-vV"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    host = ""
    for line in verbose.splitlines():
        if line.startswith("host: "):
            host = line.split(": ", 1)[1].strip()
            break
    if f"rustc {RUST_TOOLCHAIN}" not in rustc_version:
        raise RuntimeError(f"toolchain_incomplete: rustc {RUST_TOOLCHAIN} required, got {rustc_version}")
    if f"cargo {RUST_TOOLCHAIN}" not in cargo_version:
        raise RuntimeError(f"toolchain_incomplete: cargo {RUST_TOOLCHAIN} required, got {cargo_version}")
    if not host:
        raise RuntimeError("toolchain_incomplete: rustc host target not reported")
    return {
        "rust": RUST_TOOLCHAIN,
        "rustc": rustc_version,
        "cargo": cargo_version,
        "host": host,
        "rustup_toolchain": f"{RUST_TOOLCHAIN}-{host}",
        "cargo_path": cargo,
        "rustc_path": rustc,
    }


def cargo_home() -> Path:
    value = os.environ.get("CARGO_HOME")
    if value:
        return Path(value)
    return Path.home() / ".cargo"


def build_env(out_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    registry_src = cargo_home() / "registry" / "src"
    flags = [
        "-C",
        "debuginfo=0",
        "-C",
        "strip=symbols",
        f"--remap-path-prefix={out_dir}=resolver",
        f"--remap-path-prefix={registry_src}=registry-src",
    ]
    env["CARGO_NET_OFFLINE"] = "true"
    env["CARGO_TARGET_DIR"] = str(out_dir / "target")
    env["RUSTUP_TOOLCHAIN"] = RUST_TOOLCHAIN
    env["RUSTFLAGS"] = " ".join(flags)
    env["LC_ALL"] = "C"
    env["LANG"] = "C"
    return env


def copy_build_inputs(destination: Path) -> None:
    for name in build_inputs():
        source = RESOLVER_DIR / name
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def build_once(out_dir: Path, metadata: dict[str, object] | None = None) -> dict[str, object]:
    out_dir = out_dir.resolve()
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    copy_build_inputs(out_dir)
    meta = metadata or toolchain_metadata()
    command = [
        str(meta["cargo_path"]),
        f"+{RUST_TOOLCHAIN}",
        "build",
        "--release",
        "--locked",
        "--offline",
    ]
    completed = subprocess.run(
        command,
        cwd=out_dir,
        env=build_env(out_dir),
        check=False,
        capture_output=True,
        text=True,
    )
    binary = out_dir / "target" / "release" / BINARY_NAME
    if completed.returncode != 0 or not binary.is_file():
        raise RuntimeError(
            "resolver_build_failed: "
            f"exit={completed.returncode}\nstdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        )
    return {
        "out_dir": str(out_dir),
        "binary": str(binary),
        "binary_sha256": sha256_file(binary),
        "binary_size": binary.stat().st_size,
        "command": command,
        "cwd": str(out_dir),
        "env": {
            "CARGO_NET_OFFLINE": "true",
            "CARGO_TARGET_DIR": str(out_dir / "target"),
            "RUSTUP_TOOLCHAIN": RUST_TOOLCHAIN,
            "RUSTFLAGS": build_env(out_dir)["RUSTFLAGS"],
            "LC_ALL": "C",
            "LANG": "C",
        },
        "exit_code": completed.returncode,
        "stderr_tail": completed.stderr.splitlines()[-5:],
    }


def collect_metadata(
    builds: list[dict[str, object]],
    meta: dict[str, object],
    wasm_tools: dict[str, object],
) -> dict[str, object]:
    binary_digests = [entry["binary_sha256"] for entry in builds]
    return {
        "schema": "v29-g5-resolver-build-v1",
        "resolver": {
            "name": BINARY_NAME,
            "version": "0.1.0",
            "package": BINARY_NAME,
        },
        "parser_coordinate": PARSER_COORDINATE,
        "parser_versions": PARSER_VERSIONS,
        "wasm_tools": wasm_tools,
        "toolchain": {
            "rust": meta["rust"],
            "rustc": meta["rustc"],
            "cargo": meta["cargo"],
            "host": meta["host"],
            "rustup_toolchain": meta["rustup_toolchain"],
        },
        "cargo_lock_sha256": sha256_file(RESOLVER_DIR / "Cargo.lock"),
        "cargo_toml_sha256": sha256_file(RESOLVER_DIR / "Cargo.toml"),
        "source_tree_sha256": source_tree_sha256(),
        "source_files": source_files(),
        "builds": builds,
        "binary": builds[0]["binary"] if builds else None,
        "binary_sha256": binary_digests[0] if binary_digests else None,
        "clean_builds_equal": len(set(binary_digests)) == 1 and len(binary_digests) > 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--builds", type=int, default=1, help="number of clean builds to run (1 or 2)")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--verify-manifest")
    args = parser.parse_args(argv)
    if args.builds not in (1, 2):
        parser.error("--builds must be 1 or 2")
    out_dir = Path(args.out_dir)
    try:
        meta = toolchain_metadata()
        wasm_tools = wasm_tools_metadata()
        builds = []
        for index in range(args.builds):
            target = out_dir if args.builds == 1 else out_dir / f"clean-{index + 1}"
            builds.append(build_once(target, meta))
        metadata = collect_metadata(builds, meta, wasm_tools)
    except Exception as exc:  # noqa: BLE001 - CLI boundary
        print(f"resolver_build_error={exc}", file=sys.stderr)
        return 2
    if args.builds == 2 and not metadata["clean_builds_equal"]:
        print("resolver_binary_not_reproducible", file=sys.stderr)
        return 4
    if args.verify_manifest:
        manifest = json.loads(Path(args.verify_manifest).read_text(encoding="utf-8"))
        if manifest.get("binary", {}).get("sha256") != metadata["binary_sha256"]:
            print("resolver_binary_digest_mismatch", file=sys.stderr)
            return 3
        if manifest.get("source", {}).get("tree_sha256") != metadata["source_tree_sha256"]:
            print("resolver_source_digest_mismatch", file=sys.stderr)
            return 3
        if manifest.get("parser_coordinate") != metadata["parser_coordinate"]:
            print("resolver_parser_coordinate_mismatch", file=sys.stderr)
            return 3
    if args.json:
        print(json.dumps(metadata, indent=2, sort_keys=True))
    else:
        print(f"resolver_build=pass binary_sha256={metadata['binary_sha256']} "
              f"clean_builds={args.builds} equal={metadata['clean_builds_equal']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
