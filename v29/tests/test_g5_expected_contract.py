#!/usr/bin/env python3
"""V29 G5-S1 gate: expected WIT contract package and pin manifest.

The surface digest is produced by the locked dig-surface resolver. A missing
resolver or a coordinate other than the singleton fails closed.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "v29/wasm/pgagent_wasm"
CONTRACT_DIR = PACKAGE / "contracts/pgagent-fiber-core-1.0.0-fiber"
MANIFEST_PATH = PACKAGE / "expected_contract_manifest.json"
LIMITS_PATH = ROOT / "docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md"
PARSER = "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0"
CONTRACT_ID = "pgagent:fiber-core@1.0.0#fiber"
SOURCE_DOMAIN = b"v29-wasm-admission-profile-v1/expected-wit"
SOURCE_DIGEST = "88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc"
LIMITS_DIGEST = "64caeed6600d237afb298d411434683550df55d6a476b1387630fc377359b592"
RESOLVER_DIR = PACKAGE / "resolver"
sys.path.insert(0, str(RESOLVER_DIR))
import resolver_pin  # noqa: E402

CASES = 0


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def source_digest(raw: bytes) -> str:
    return sha256_bytes(SOURCE_DOMAIN + b"\x00" + raw)


def wit_shapes(text: str) -> tuple[list[str], list[str]]:
    packages = re.findall(r"(?m)^package\s+(\S+);", text)
    worlds = re.findall(r"(?m)^world\s+([A-Za-z0-9-]+)\s*\{", text)
    return packages, worlds


def contract_ok(document: dict, wit_text: str) -> bool:
    packages, worlds = wit_shapes(wit_text)
    if len(packages) != 1 or len(worlds) != 1:
        return False
    package_token = packages[0]
    if "@" not in package_token:
        return False
    package_name, version = package_token.rsplit("@", 1)
    world = worlds[0]
    if document.get("package") != package_name or document.get("version") != version or document.get("world") != world:
        return False
    if document.get("package") != "pgagent:fiber-core" or document.get("version") != "1.0.0" or document.get("world") != "fiber":
        return False
    if document.get("contract_id") != CONTRACT_ID or document.get("abi_coordinate") != CONTRACT_ID:
        return False
    if document.get("parser_coordinate") != PARSER:
        return False
    if document.get("profile_id") != "v29-wasm-admission-profile-v1" or document.get("surface_model_version") != 1:
        return False
    if document.get("expected_wit_source_digest") != source_digest(wit_text.encode()):
        return False
    if document.get("limits_profile_digest") != LIMITS_DIGEST:
        return False
    surface = document.get("expected_surface_digest")
    return isinstance(surface, str) and re.fullmatch(r"[0-9a-f]{64}", surface) is not None


def manifest_files_ok(manifest: dict, files: dict[str, bytes]) -> bool:
    if manifest.get("parser_coordinate") != PARSER:
        return False
    contracts = manifest.get("contracts")
    if not isinstance(contracts, list) or len(contracts) != 1:
        return False
    entry = contracts[0]
    if entry.get("contract_id") != CONTRACT_ID:
        return False
    recorded = entry.get("files")
    if not isinstance(recorded, dict) or set(recorded) != set(files):
        return False
    return all(recorded[name] == sha256_bytes(payload) for name, payload in files.items())


def resolve_surface(wit_path: Path, resolver: str) -> str:
    component = os.environ.get("V29_G5_RESOLVER_INPUT") or str(
        ROOT / "v29/.scratch/g5-spikes/dig-surface/corpus/components/v29_core_impl_b.wasm"
    )
    if not Path(resolver).is_file() or not Path(component).is_file():
        print("[failed] v29 g5 expected contract; reason=resolver_unavailable; cases=0")
        raise SystemExit(1)
    version = subprocess.run(
        [resolver, "version"],
        check=False,
        capture_output=True,
        text=True,
    )
    if version.returncode != 0:
        print("[failed] v29 g5 expected contract; reason=resolver_unavailable; cases=0")
        raise SystemExit(1)
    try:
        identity = json.loads(version.stdout)
    except json.JSONDecodeError:
        print("[failed] v29 g5 expected contract; reason=resolver_unavailable; cases=0")
        raise SystemExit(1)
    if identity.get("parser_coordinate") != PARSER:
        print("[failed] v29 g5 expected contract; reason=unsupported_parser_coordinate; cases=0")
        raise SystemExit(1)
    if identity.get("wasmparser") != "0.263.0" or identity.get("wit_parser") != "0.263.0":
        print("[failed] v29 g5 expected contract; reason=unsupported_parser_coordinate; cases=0")
        raise SystemExit(1)
    if identity.get("surface_model_version") != 1:
        print("[failed] v29 g5 expected contract; reason=unsupported_surface_model_version; cases=0")
        raise SystemExit(1)
    with tempfile.TemporaryDirectory(prefix="g5-expected-") as tmp:
        out = Path(tmp) / "resolve.json"
        completed = subprocess.run(
            [
                resolver,
                "resolve",
                "--input",
                component,
                "--embedded",
                "ignore",
                "--expected-wit",
                str(wit_path),
                "--mode",
                "surface",
                "--out-json",
                str(out),
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        if completed.returncode != 0 or not out.is_file():
            print("[failed] v29 g5 expected contract; reason=resolver_rejected; cases=0")
            raise SystemExit(1)
        payload = json.loads(out.read_text(encoding="utf-8"))
    expected = payload.get("expected_contract") or {}
    digest = expected.get("surface_digest")
    if payload.get("status") != "ok" or not isinstance(digest, str):
        print("[failed] v29 g5 expected contract; reason=resolver_rejected; cases=0")
        raise SystemExit(1)
    if expected.get("package") != "pgagent:fiber-core" or expected.get("package_version") != "1.0.0" or expected.get("world") != "fiber":
        print("[failed] v29 g5 expected contract; reason=expected_contract_mismatch; cases=0")
        raise SystemExit(1)
    return digest


def main() -> int:
    wit_path = CONTRACT_DIR / "expected.wit"
    contract_path = CONTRACT_DIR / "contract.json"
    provenance_path = CONTRACT_DIR / "provenance.md"
    wit = wit_path.read_bytes()
    contract_bytes = contract_path.read_bytes()
    provenance = provenance_path.read_bytes()
    contract = json.loads(contract_bytes)
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    files = {
        "expected.wit": wit,
        "contract.json": contract_bytes,
        "provenance.md": provenance,
    }

    check(len(wit) == 117 and not wit.startswith(b"\xef\xbb\xbf"), "expected.wit is the 117-byte LF document")
    check(source_digest(wit) == SOURCE_DIGEST, "recomputed expected WIT source digest")
    check(contract.get("expected_wit_source_digest") == SOURCE_DIGEST, "contract.json pins the recomputed source digest")
    check(
        manifest["contracts"][0]["expected_wit_source_digest"] == SOURCE_DIGEST,
        "manifest pins the recomputed source digest",
    )
    check(sha256_bytes(LIMITS_PATH.read_bytes()) == LIMITS_DIGEST, "limits profile digest matches the freeze")
    check(contract_ok(contract, wit.decode()), "checked-in contract matches the design world")
    check(manifest_files_ok(manifest, files), "manifest file digests match the repository bytes")

    mutated_world = dict(contract)
    mutated_world["world"] = "other"
    check(not contract_ok(mutated_world, wit.decode()), "a world that differs from the design is refused")
    second_world = wit.decode() + "\nworld other {\n  export step: func(input: list<u8>) -> result<list<u8>, string>;\n}\n"
    check(not contract_ok(contract, second_world), "a second world is refused")
    second_package = "package pgagent:other@1.0.0;\n\n" + wit.decode()
    check(not contract_ok(contract, second_package), "a second package is refused")

    bad_coordinate = dict(contract)
    bad_coordinate["parser_coordinate"] = PARSER + "-other"
    check(not contract_ok(bad_coordinate, wit.decode()), "contract.json refuses a non-singleton parser coordinate")
    bad_manifest = json.loads(json.dumps(manifest))
    bad_manifest["parser_coordinate"] = PARSER + "-other"
    check(not manifest_files_ok(bad_manifest, files), "manifest refuses a non-singleton parser coordinate")
    drifted = json.loads(json.dumps(manifest))
    drifted["contracts"][0]["files"]["expected.wit"] = "0" * 64
    check(not manifest_files_ok(drifted, files), "manifest refuses a file digest that does not match the bytes")

    try:
        resolver_path = resolver_pin.pinned_resolver_binary()
    except resolver_pin.ResolverPinError as exc:
        print(f"[failed] v29 g5 expected contract; reason=resolver_pin_error; detail={exc}; cases=0")
        raise SystemExit(1)
    resolver_manifest = resolver_pin.load_manifest()
    check(resolver_path.is_file(), "pinned resolver binary is present")
    check(
        sha256_bytes(resolver_path.read_bytes()) == resolver_manifest["binary"]["sha256"],
        "pinned resolver binary digest matches manifest",
    )
    check(
        resolver_pin.source_tree_sha256() == resolver_manifest["resolver"]["source_tree_sha256"],
        "pinned resolver source digest matches manifest",
    )
    check(resolver_manifest["parser"]["coordinate"] == PARSER, "pinned resolver manifest parser coordinate")
    check(
        resolver_manifest["admission_envelope"]["required_resolver_digest"] == resolver_manifest["binary"]["sha256"],
        "manifest envelope binds resolver digest",
    )

    surface = resolve_surface(wit_path, str(resolver_path))
    check(surface == contract["expected_surface_digest"], "resolver surface digest matches contract.json")
    check(surface == manifest["contracts"][0]["expected_surface_digest"], "resolver surface digest matches the manifest pin")

    print(f"[passed] v29 g5 expected contract; cases={CASES}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 expected contract; error={exc}", file=sys.stderr)
        raise
