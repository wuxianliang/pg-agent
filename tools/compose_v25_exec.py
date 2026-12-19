#!/usr/bin/env python3
"""Compose the vendored V25 core for V29 G3-S2.

The vendored tree is produced, never hand-edited:

    source assets  ->  declared rewrites  ->  v29/exec/native/v25-core/**
                                             guarded_port_manifest.json
                                             docs/plans/v29-g3-port-ledger.json

`--check` recomposes in memory and fails when the tree on disk differs, so a manual
edit to a generated file is a build error rather than a silent divergence.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = (
    {
        "ports": ROOT / "tools/v25_exec_ports.json",
        "rewrites": ROOT / "v29/exec/native/adaptations/rewrites.json",
        "target_root": "v29/exec/native/v25-core",
        "manifest": ROOT / "v29/exec/native/guarded_port_manifest.json",
        "ledger": ROOT / "docs/plans/v29-g3-port-ledger.json",
        "custody_patch": True,
    },
    {
        "ports": ROOT / "tools/v25_exec_owner_ports.json",
        "rewrites": ROOT / "v29/exec/native/adaptations/owner_rewrites.json",
        "target_root": "v29/exec/native/v25-owner",
        "manifest": ROOT / "v29/exec/native/guarded_owner_manifest.json",
        "ledger": ROOT / "docs/plans/v29-g3-owner-port-ledger.json",
        "custody_patch": False,
    },
    {
        "ports": ROOT / "tools/v25_exec_process_ports.json",
        "rewrites": ROOT / "v29/exec/native/adaptations/process_rewrites.json",
        "target_root": "v29/exec/native/v25-process",
        "manifest": ROOT / "v29/exec/native/guarded_process_manifest.json",
        "ledger": ROOT / "docs/plans/v29-g3-process-port-ledger.json",
        "custody_patch": False,
    },
)


class PortError(RuntimeError):
    pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_ports() -> dict:
    return json.loads(PORTS.read_text())


def load_rewrites() -> dict:
    return json.loads(REWRITES.read_text())


def tracked_core_files(package_path: str) -> list[str]:
    result = subprocess.run(["git", "ls-files", package_path], cwd=ROOT, capture_output=True, text=True)
    if result.returncode != 0:
        raise PortError(f"git ls-files failed: {result.stderr.strip()[:200]}")
    return sorted(result.stdout.split())


def compose(package: dict) -> tuple[dict[str, bytes], dict]:
    """Return {relative target path: bytes} plus the manifest payload."""
    ports = json.loads(package["ports"].read_text())
    rewrites = json.loads(package["rewrites"].read_text())
    TARGET_ROOT = package["target_root"]
    if ports.get("schema") != "v29-g3-v25-exec-port-set-v1":
        raise PortError("port set schema id is not v1")

    assets = ports["assets"]
    declared_sources = {row["source"] for row in assets}
    package_path = ports["package"]
    tracked = set(tracked_core_files(package_path))
    missing = sorted(tracked - declared_sources)
    if missing:
        raise PortError(f"undeclared tracked source files: {missing[:3]}")
    extra = sorted(declared_sources - tracked)
    if extra:
        raise PortError(f"port set declares untracked sources: {extra[:3]}")

    files: dict[str, bytes] = {}
    ledger_rows = []
    for row in assets:
        source = row["source"]
        data = (ROOT / source).read_bytes()
        digest = sha256_bytes(data)
        if row.get("source_sha256") and row["source_sha256"] != digest:
            raise PortError(f"{source} changed since the port set was recorded")
        mode = row["mode"]
        if mode == "vendor":
            target = row["target"]
            if not target.startswith(TARGET_ROOT + "/"):
                raise PortError(f"{source} targets {target}, outside {TARGET_ROOT}")
            if target in files:
                raise PortError(f"two sources target {target}")
            files[target] = data
            ledger_rows.append({"source": source, "target": target, "mode": mode,
                                "source_sha256": digest, "target_sha256": digest})
        else:
            ledger_rows.append({"source": source, "target": None, "mode": mode,
                                "source_sha256": digest, "target_sha256": None})

    # Declared text rewrites (for example a path dependency on the vendored core).
    for rewrite in rewrites.get("file_rewrites") or []:
        target = rewrite["target"]
        data = files.get(target)
        if data is None:
            raise PortError(f"rewrite targets an absent file: {target}")
        text = data.decode()
        if rewrite["from"] not in text:
            raise PortError(f"rewrite anchor not found in {target}: {rewrite['from']}")
        files[target] = text.replace(rewrite["from"], rewrite["to"]).encode()

    if not package.get("custody_patch"):
        manifest = {
            "schema": "v29-g3-guarded-port-manifest-v1",
            "package": ports["package"],
            "target_root": TARGET_ROOT,
            "asset_count": len(assets),
            "vendored_count": sum(1 for row in ledger_rows if row["mode"] == "vendor"),
            "files": [
                {"path": path, "sha256": sha256_bytes(files[path]), "bytes": len(files[path])}
                for path in sorted(files)
            ],
            "tree_sha256": sha256_bytes(
                "\n".join(f"{path}:{sha256_bytes(files[path])}" for path in sorted(files)).encode()
            ),
        }
        return files, {"manifest": manifest, "ledger": {"schema": "v29-g3-port-ledger-v1",
                                                        "package": ports["package"], "assets": ledger_rows}}

    # The one declared patch: a feature-gated custody module.
    patch = rewrites["module"]
    custody_source = (ROOT / patch["source"]).read_bytes()
    files[f"{TARGET_ROOT}/{patch['path']}"] = custody_source

    cargo_path = f"{TARGET_ROOT}/Cargo.toml"
    cargo = files.get(cargo_path)
    if cargo is None:
        raise PortError("the vendored Cargo.toml is missing from the port set")
    cargo_text = cargo.decode()
    feature = rewrites["feature"]
    if "[features]" in cargo_text:
        raise PortError("the reference Cargo.toml already declares features; the patch must be reviewed")
    cargo_text = cargo_text.rstrip() + f"\n\n[features]\n{feature['cargo_line']}\n"
    files[cargo_path] = cargo_text.encode()

    lib_path = f"{TARGET_ROOT}/src/lib.rs"
    lib = files.get(lib_path)
    if lib is None:
        raise PortError("the vendored lib.rs is missing from the port set")
    lib_text = lib.decode().rstrip() + "\n\n" + patch["lib_rs_line"] + "\n"
    files[lib_path] = lib_text.encode()

    manifest = {
        "schema": "v29-g3-guarded-port-manifest-v1",
        "package": ports["package"],
        "target_root": TARGET_ROOT,
        "asset_count": len(assets),
        "vendored_count": sum(1 for row in ledger_rows if row["mode"] == "vendor"),
        "declared_patch": {
            "feature": feature["name"],
            "module": patch["path"],
            "module_sha256": sha256_bytes(custody_source),
            # Declared authority surface. G3 originally shipped two read-only
            # observers; closing D-G3-01 adds the mint/consume pair (four in total).
            "public_functions": 4,
            "read_only_functions": 2,
            "authority_functions": 2,
        },
        "files": [
            {"path": path, "sha256": sha256_bytes(files[path]), "bytes": len(files[path])}
            for path in sorted(files)
        ],
        "tree_sha256": sha256_bytes(
            "\n".join(f"{path}:{sha256_bytes(files[path])}" for path in sorted(files)).encode()
        ),
    }
    return files, {"manifest": manifest, "ledger": {"schema": "v29-g3-port-ledger-v1",
                                                    "package": ports["package"], "assets": ledger_rows}}


def write(files: dict[str, bytes], payload: dict, package: dict) -> None:
    for path, data in files.items():
        destination = ROOT / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
    package["manifest"].write_text(json.dumps(payload["manifest"], indent=1, sort_keys=True) + "\n")
    package["ledger"].write_text(json.dumps(payload["ledger"], indent=1, sort_keys=True) + "\n")


def check(files: dict[str, bytes], payload: dict, package: dict) -> list[str]:
    problems: list[str] = []
    for path, data in files.items():
        destination = ROOT / path
        if not destination.is_file():
            problems.append(f"missing {path}")
        elif destination.read_bytes() != data:
            problems.append(f"drifted {path}")
    if not package["manifest"].is_file():
        problems.append("missing guarded_port_manifest.json")
    elif json.loads(package["manifest"].read_text()) != payload["manifest"]:
        problems.append("manifest differs")
    if not package["ledger"].is_file():
        problems.append("missing port ledger")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    arguments = parser.parse_args()
    if not (arguments.write or arguments.check):
        parser.error("one of --write or --check is required")
    try:
        composed = [(package, *compose(package)) for package in PACKAGES]
    except PortError as exc:
        print(f"compose_v25_exec: error: {exc}", file=sys.stderr)
        return 1
    if arguments.write:
        summary = []
        for package, files, payload in composed:
            write(files, payload, package)
            summary.append({"package": payload["manifest"]["package"], "files": len(files),
                            "tree_sha256": payload["manifest"]["tree_sha256"]})
        print(json.dumps({"mode": "write", "packages": summary}))
        return 0
    problems = []
    for package, files, payload in composed:
        problems.extend(check(files, payload, package))
    if problems:
        print(f"compose_v25_exec: error: {len(problems)} problems, first {problems[:3]}", file=sys.stderr)
        return 1
    print(json.dumps({"mode": "check", "packages": [
        {"package": payload["manifest"]["package"], "files": len(files),
         "tree_sha256": payload["manifest"]["tree_sha256"]} for _, files, payload in composed]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
