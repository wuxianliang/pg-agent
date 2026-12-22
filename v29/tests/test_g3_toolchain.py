#!/usr/bin/env python3
"""V29 G3-S1 gate: the native toolchain is pinned, locked and buildable offline."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRATE = ROOT / "v29/exec/native"
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _cargo() -> dict[str, str]:
    environment = dict(os.environ)
    environment["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + environment.get("PATH", "")
    versions = {}
    for key in ("cargo", "rustc"):
        result = subprocess.run([key, "--version"], cwd=CRATE, capture_output=True, text=True,
                                env=environment, timeout=120)
        check(result.returncode == 0, f"{key} is runnable")
        versions[key] = result.stdout.strip()
    return versions


def main() -> int:
    global CASES
    CASES = 0
    toolchain = (CRATE / "rust-toolchain.toml").read_text()
    channel = re.search(r'channel\s*=\s*"([^"]+)"', toolchain)
    check(channel is not None, "rust-toolchain.toml pins a channel")
    locked = json.loads((CRATE / "toolchain.lock").read_text())
    check(locked["schema"] == "v29-g3-toolchain-lock-v1", "toolchain.lock carries its schema id")
    check(locked["channel"] == channel.group(1), "the pinned channel matches toolchain.lock")
    check(locked["channel"] == "1.96.0", "the channel is the version the plan probed")

    # Prescribed files exist and the crate declares a cdylib + rlib.
    for name in ("Cargo.toml", "Cargo.lock", "build.rs", "src/lib.rs", "src/ffi.rs"):
        check((CRATE / name).is_file(), f"{name} exists")
    manifest = (CRATE / "Cargo.toml").read_text()
    check('crate-type = ["cdylib", "rlib"]' in manifest, "the crate builds a cdylib")
    check('panic = "unwind"' in manifest, "panics unwind so the boundary can contain them")

    versions = _cargo()
    # `cargo --version` prefixes the binary name; compare the version payload only.
    observed_cargo = versions["cargo"].removeprefix("cargo ").strip()
    observed_rustc = versions["rustc"].removeprefix("rustc ").strip()
    check(observed_cargo == locked["cargo"], f"cargo reports the locked version, saw {observed_cargo}")
    check(observed_rustc == locked["rustc"], f"rustc reports the locked version, saw {observed_rustc}")

    # The build must be reproducible offline with the lockfile.
    environment = dict(os.environ)
    environment["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + environment.get("PATH", "")
    result = subprocess.run(["cargo", "build", "--release", "--locked", "--offline"],
                            cwd=CRATE, capture_output=True, text=True, env=environment, timeout=900)
    check(result.returncode == 0, f"cargo build --locked --offline succeeds: {result.stderr.strip()[:200]}")
    check((CRATE / "target/release/libv29_exec_native.dylib").is_file(), "the cdylib exists after the build")

    # The crate may depend on the vendored core (D-G3-01 closure) and the vendored
    # process executor (GC-06), plus their declared pure-Rust support crates. A
    # database or network crate in this list would break the single-loader rule.
    lock = (CRATE / "Cargo.lock").read_text()
    packages = set(re.findall(r'^name = "([^"]+)"', lock, re.MULTILINE))
    check("v25-core" in packages, "the probe crate depends on the vendored core")
    check("v25-process" in packages, "the probe crate depends on the vendored process executor")
    for forbidden in ("postgres", "postgresql", "sqlx", "tokio-postgres", "reqwest", "hyper"):
        check(forbidden not in packages, f"the crate has no {forbidden} dependency")
    allowed = {"v29_exec_native", "v25-core", "v25-process", "sha2", "digest", "block-buffer", "crypto-common",
               "generic-array", "typenum", "cfg-if", "cpufeatures", "libc", "version_check"}
    unexpected = sorted(packages - allowed)
    check(unexpected == [], f"no undeclared dependency appeared, saw {unexpected}")

    print(f"[passed] v29 g3 native toolchain; cases={CASES}; stage=G3-S1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
