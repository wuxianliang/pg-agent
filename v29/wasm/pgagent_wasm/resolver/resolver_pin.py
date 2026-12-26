"""Shared pin helper for V29 G5 resolver integration tests.

`resolver_manifest.json` is the single pin source: binary SHA-256, source-tree
SHA-256, Cargo.lock digest, parser coordinate and build recipe.  Tests use this
helper instead of a hard-coded observation-only resolver path.

No network is used.  If no cached pinned binary exists, the helper invokes
`build.py` with `--locked --offline` and verifies the resulting digest against
the manifest.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

RESOLVER_DIR = Path(__file__).resolve().parent
ROOT = RESOLVER_DIR.parents[3]
MANIFEST_PATH = RESOLVER_DIR.parent / "resolver_manifest.json"
BUILD_PY = RESOLVER_DIR / "build.py"
CACHE_DIR = ROOT / "v29/.scratch/g5-resolver-pin/gate-build"
BINARY_NAME = "v29-dig-surface-resolver"


class ResolverPinError(Exception):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: Path = MANIFEST_PATH) -> dict:
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema") != "v29-g5-resolver-manifest-v1":
        raise ResolverPinError("manifest_schema_mismatch")
    return document


def build_inputs() -> list[str]:
    names = ["Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "build.rs"]
    names.extend(f"src/{path.name}" for path in (RESOLVER_DIR / "src").glob("*.rs"))
    return sorted(names)


def source_tree_sha256() -> str:
    digest = hashlib.sha256()
    for name in build_inputs():
        path = RESOLVER_DIR / name
        if not path.is_file():
            raise ResolverPinError(f"resolver_source_missing:{name}")
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(path.read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def verify_manifest(manifest: dict) -> None:
    resolver = manifest["resolver"]
    parser = manifest["parser"]
    binary = manifest["binary"]
    envelope = manifest["admission_envelope"]
    if parser.get("coordinate") != "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0":
        raise ResolverPinError("unsupported_parser_coordinate")
    if parser.get("wasmparser") != "0.263.0" or parser.get("wit_parser") != "0.263.0":
        raise ResolverPinError("unsupported_parser_coordinate")
    if parser.get("wasm_tools") != "1.263.0":
        raise ResolverPinError("unsupported_parser_coordinate")
    if envelope.get("required_resolver_coordinate") != parser["coordinate"]:
        raise ResolverPinError("resolver_coordinate_unsupported")
    if envelope.get("required_resolver_digest") != binary.get("sha256"):
        raise ResolverPinError("resolver_digest_manifest_mismatch")
    if source_tree_sha256() != resolver.get("source_tree_sha256"):
        raise ResolverPinError("resolver_source_digest_mismatch")
    if sha256_file(RESOLVER_DIR / "Cargo.lock") != resolver.get("cargo_lock_sha256"):
        raise ResolverPinError("resolver_cargo_lock_mismatch")
    if sha256_file(RESOLVER_DIR / "Cargo.toml") != resolver.get("cargo_toml_sha256"):
        raise ResolverPinError("resolver_cargo_toml_mismatch")
    build_recipe = resolver.get("build_recipe") or {}
    if build_recipe.get("path") != "v29/wasm/pgagent_wasm/resolver/build.py":
        raise ResolverPinError("resolver_build_recipe_mismatch")
    if sha256_file(BUILD_PY) != build_recipe.get("sha256"):
        raise ResolverPinError("resolver_build_recipe_mismatch")
    helper = resolver.get("pin_helper") or {}
    if helper.get("path") != "v29/wasm/pgagent_wasm/resolver/resolver_pin.py":
        raise ResolverPinError("resolver_pin_helper_mismatch")
    if sha256_file(Path(__file__).resolve()) != helper.get("sha256"):
        raise ResolverPinError("resolver_pin_helper_mismatch")


def verify_binary(manifest: dict, binary: Path) -> None:
    if not binary.is_file():
        raise ResolverPinError("resolver_binary_missing")
    info = manifest["binary"]
    if sha256_file(binary) != info.get("sha256"):
        raise ResolverPinError("resolver_binary_digest_mismatch")
    if binary.stat().st_size != info.get("size_bytes"):
        raise ResolverPinError("resolver_binary_size_mismatch")
    version = resolver_version(binary)
    parser = manifest["parser"]
    if version.get("parser_coordinate") != parser["coordinate"]:
        raise ResolverPinError("resolver_version_parser_coordinate_mismatch")
    if version.get("wasmparser") != parser["wasmparser"]:
        raise ResolverPinError("resolver_version_wasmparser_mismatch")
    if version.get("wit_parser") != parser["wit_parser"]:
        raise ResolverPinError("resolver_version_wit_parser_mismatch")
    if version.get("cargo_lock_sha256") != manifest["resolver"]["cargo_lock_sha256"]:
        raise ResolverPinError("resolver_version_cargo_lock_mismatch")


def resolver_version(binary: Path) -> dict:
    completed = subprocess.run(
        [str(binary), "version"],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise ResolverPinError("resolver_version_failed")
    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ResolverPinError("resolver_version_invalid_json") from exc


def _build_cached(manifest: dict) -> Path:
    CACHE_DIR.parent.mkdir(parents=True, exist_ok=True)
    lock_path = CACHE_DIR.parent / ".gate-build.lock"
    with lock_path.open("w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        cached = CACHE_DIR / "target" / "release" / BINARY_NAME
        if cached.is_file():
            try:
                verify_binary(manifest, cached)
                return cached
            except ResolverPinError:
                pass
        completed = subprocess.run(
            [
                sys.executable,
                str(BUILD_PY),
                "--out-dir",
                str(CACHE_DIR),
                "--builds",
                "1",
                "--json",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0:
            raise ResolverPinError(
                "resolver_build_failed:"
                f"exit={completed.returncode}:{completed.stderr.strip()}"
            )
        try:
            metadata = json.loads(completed.stdout)
        except json.JSONDecodeError as exc:
            raise ResolverPinError("resolver_build_metadata_invalid") from exc
        binary = Path(metadata["binary"])
        verify_binary(manifest, binary)
        return binary


def pinned_resolver_binary(manifest: dict | None = None) -> Path:
    manifest = manifest or load_manifest()
    verify_manifest(manifest)
    override = os.environ.get("V29_G5_RESOLVER")
    if override:
        binary = Path(override).resolve()
        verify_binary(manifest, binary)
        return binary
    cached = CACHE_DIR / "target" / "release" / BINARY_NAME
    if cached.is_file():
        try:
            verify_binary(manifest, cached)
            return cached
        except ResolverPinError:
            pass
    return _build_cached(manifest)


def pinned_resolver_identity(manifest: dict | None = None) -> dict:
    manifest = manifest or load_manifest()
    binary = pinned_resolver_binary(manifest)
    return {
        "binary": str(binary),
        "binary_sha256": sha256_file(binary),
        "source_tree_sha256": manifest["resolver"]["source_tree_sha256"],
        "cargo_lock_sha256": manifest["resolver"]["cargo_lock_sha256"],
        "parser_coordinate": manifest["parser"]["coordinate"],
        "manifest_sha256": sha256_file(MANIFEST_PATH),
    }


def resolve(
    binary: Path,
    component: Path,
    expected_wit: Path | None = None,
    world: str | None = None,
    *,
    mode: str = "surface",
    embedded: str = "ignore",
    parser_coordinate: str | None = None,
    out_canonical: Path | None = None,
) -> tuple[int, dict | None, subprocess.CompletedProcess]:
    with tempfile.TemporaryDirectory(prefix="v29-g5-resolver-") as tmp:
        out_json = Path(tmp) / "resolve.json"
        command = [
            str(binary),
            "resolve",
            "--input",
            str(component),
            "--mode",
            mode,
            "--embedded",
            embedded,
            "--out-json",
            str(out_json),
        ]
        if expected_wit is not None:
            command += ["--expected-wit", str(expected_wit)]
        if world is not None:
            command += ["--world", world]
        if parser_coordinate is not None:
            command += ["--parser-coordinate", parser_coordinate]
        if out_canonical is not None:
            command += ["--out-canonical", str(out_canonical)]
        completed = subprocess.run(command, check=False, capture_output=True, text=True)
        payload = None
        if out_json.is_file():
            payload = json.loads(out_json.read_text(encoding="utf-8"))
        return completed.returncode, payload, completed
