#!/usr/bin/env python3
"""V29 G5 resolver-pin gate.

This gate pins the native resolved-surface resolver and supplies independent
expected/actual semantic-resolution evidence:

- the resolver binary digest, source-tree digest, Cargo.lock digest and
  parser coordinate are bound to `resolver_manifest.json`;
- the pinned sample component is resolved by the pinned resolver and compared
  with the repository expected WIT contract;
- the independent Python component reader from the DIG-SURFACE spike is used
  as a second actual-side encoder for the pinned sample;
- signature/type/resolved-graph changes, declaration-name-only matches, the
  old/new ABI relabel boundary, and manifest/coordinate drift are negatives.

The Python oracle's expected-WIT side is header-only and its top-level
function-alias / cross-interface outer-alias coverage is limited.  It is used
here only as an independent actual-side cross-check for the pinned sample;
expected semantic resolution is performed by the pinned Rust resolver from the
repository expected.wit.  No full-oracle claim is made.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "v29/wasm/pgagent_wasm"
RESOLVER_DIR = PACKAGE / "resolver"
MANIFEST_PATH = PACKAGE / "resolver_manifest.json"
CONTRACT_DIR = PACKAGE / "contracts/pgagent-fiber-core-1.0.0-fiber"
EXPECTED_WIT = CONTRACT_DIR / "expected.wit"
CONTRACT_JSON = CONTRACT_DIR / "contract.json"
EXPECTED_CONTRACT_MANIFEST = PACKAGE / "expected_contract_manifest.json"
BUILD_PY = RESOLVER_DIR / "build.py"
CORPUS = ROOT / "v29/.scratch/g5-spikes/dig-surface/corpus"
ORACLE = ROOT / "v29/.scratch/g5-spikes/dig-surface/oracle/oracle.py"
SCRATCH = ROOT / "v29/.scratch/g5-resolver-pin"
EVIDENCE_DIR = SCRATCH / "test-evidence"

PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
SURFACE_DOMAIN = b"v29-wasm-admission-profile-v1/surface"
WIT_DOMAIN = b"v29-wasm-admission-profile-v1/expected-wit"
EXPECTED_SURFACE = "b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334"
EXPECTED_WIT_SOURCE = "88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc"
OLD_SURFACE = "71f3db4579997a4be51576aa68be334190e7b84c4bf1e937158a39c4aba75018"
OLD_RAW = "6f572861727327a9dcdf88edfaa6888b6e79a5fab723832cb48027b31e4644db"
OLD_EMBEDDED = "d9e498f6d2907531d5436d1e005fab360be39c42e35a77b9cfde32d926ef065d"
V29_EMBEDDED = "1cf86272d0cf288484015051cd95b9a10c8655e4080b98bc1397cdd953d6fd01"
PINNED_SAMPLE_ARTIFACT = "e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc"
HISTORICAL_V1_RESOLVER_DIGEST = "fc713059c8b061d7cbba5ddfbdc52fdef54e470efa247d354707ebaf96a70a78"
PINNED_SAMPLE = CORPUS / "components/v29_core_impl_b.embedded.wasm"
OLD_WIT = CORPUS / "wit/old_fiber"
RICH_WIT = CORPUS / "wit/rich"

CASES = 0


class PinError(Exception):
    pass


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_inputs() -> list[str]:
    names = ["Cargo.toml", "Cargo.lock", "rust-toolchain.toml", "build.rs"]
    names.extend(f"src/{path.name}" for path in (RESOLVER_DIR / "src").glob("*.rs"))
    return sorted(names)


def source_tree_digest() -> str:
    digest = hashlib.sha256()
    for name in build_inputs():
        digest.update(name.encode("utf-8"))
        digest.update(b"\x00")
        digest.update((RESOLVER_DIR / name).read_bytes())
        digest.update(b"\x00")
    return digest.hexdigest()


def lock_package_version(lock: str, package: str) -> str | None:
    name: str | None = None
    version: str | None = None
    for raw in lock.splitlines():
        line = raw.strip()
        if line == "[[package]]":
            if name == package:
                return version
            name = None
            version = None
            continue
        if line.startswith("name = "):
            name = line.split("=", 1)[1].strip().strip('"')
        elif line.startswith("version = "):
            version = line.split("=", 1)[1].strip().strip('"')
    if name == package:
        return version
    return None


def leb(data: bytes, index: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        byte = data[index]
        index += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, index
        shift += 7


def custom_section(component: bytes, name: bytes) -> bytes:
    if len(component) < 8 or component[:8] != b"\x00asm\x0d\x00\x01\x00":
        raise PinError("not_a_component")
    index = 8
    while index < len(component):
        section_id, index = leb(component, index)
        size, index = leb(component, index)
        payload = component[index : index + size]
        index += size
        if section_id == 0:
            name_len, cursor = leb(payload, 0)
            section_name = payload[cursor : cursor + name_len]
            data = payload[cursor + name_len :]
            if section_name == name:
                return data
    raise PinError("custom_section_missing")


def toolchain_versions() -> dict[str, str]:
    rustc = shutil.which("rustc")
    cargo = shutil.which("cargo")
    wasm_tools = shutil.which("wasm-tools")
    if rustc is None or cargo is None or wasm_tools is None:
        raise RuntimeError(
            "toolchain_incomplete: "
            f"rustc={rustc!r} cargo={cargo!r} wasm-tools={wasm_tools!r}"
        )
    rustc_version = subprocess.run(
        [rustc, "+1.99.1", "--version"], check=True, capture_output=True, text=True
    ).stdout.strip()
    cargo_version = subprocess.run(
        [cargo, "+1.99.1", "--version"], check=True, capture_output=True, text=True
    ).stdout.strip()
    wasm_tools_version = subprocess.run(
        [wasm_tools, "--version"], check=True, capture_output=True, text=True
    ).stdout.strip()
    if "rustc 1.99.1" not in rustc_version:
        raise RuntimeError(f"toolchain_incomplete: rustc 1.99.1 required, got {rustc_version}")
    if "cargo 1.99.1" not in cargo_version:
        raise RuntimeError(f"toolchain_incomplete: cargo 1.99.1 required, got {cargo_version}")
    if "1.264.0" not in wasm_tools_version:
        raise RuntimeError(f"toolchain_incomplete: wasm-tools 1.264.0 required, got {wasm_tools_version}")
    return {
        "rustc": rustc_version,
        "cargo": cargo_version,
        "wasm_tools": wasm_tools_version,
        "wasm_tools_path": wasm_tools,
    }


def verify_pin(manifest: dict, binary: Path) -> None:
    if manifest.get("schema") != "v29-g5-resolver-manifest-v1":
        raise PinError("manifest_schema_mismatch")
    resolver = manifest["resolver"]
    binary_info = manifest["binary"]
    parser = manifest["parser"]
    envelope = manifest["admission_envelope"]
    if parser.get("coordinate") != PARSER:
        raise PinError("unsupported_parser_coordinate")
    if parser.get("wasmparser") != "0.264.0" or parser.get("wit_parser") != "0.264.0":
        raise PinError("unsupported_parser_coordinate")
    if parser.get("wasm_tools") != "1.264.0":
        raise PinError("unsupported_parser_coordinate")
    if envelope.get("required_resolver_coordinate") != PARSER:
        raise PinError("resolver_coordinate_unsupported")
    if envelope.get("required_resolver_digest") != binary_info.get("sha256"):
        raise PinError("resolver_digest_manifest_mismatch")
    if source_tree_digest() != resolver.get("source_tree_sha256"):
        raise PinError("resolver_source_digest_mismatch")
    if sha256_file(RESOLVER_DIR / "Cargo.lock") != resolver.get("cargo_lock_sha256"):
        raise PinError("resolver_cargo_lock_mismatch")
    if sha256_file(RESOLVER_DIR / "Cargo.toml") != resolver.get("cargo_toml_sha256"):
        raise PinError("resolver_cargo_toml_mismatch")
    if not binary.is_file():
        raise PinError("resolver_binary_missing")
    if sha256_file(binary) != binary_info.get("sha256"):
        raise PinError("resolver_binary_digest_mismatch")
    if binary.stat().st_size != binary_info.get("size_bytes"):
        raise PinError("resolver_binary_size_mismatch")


def build_or_locate_resolver(manifest: dict) -> tuple[Path, dict]:
    override = os.environ.get("V29_G5_RESOLVER")
    if override:
        binary = Path(override).resolve()
        verify_pin(manifest, binary)
        return binary, {
            "source": "V29_G5_RESOLVER",
            "path": str(binary),
            "binary_sha256": sha256_file(binary),
        }
    out_dir = SCRATCH / "test-build"
    completed = subprocess.run(
        [sys.executable, str(BUILD_PY), "--out-dir", str(out_dir), "--builds", "1", "--json"],
        check=False,
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            "resolver_build_failed: "
            f"exit={completed.returncode} stderr={completed.stderr.strip()}"
        )
    metadata = json.loads(completed.stdout)
    binary = Path(metadata["binary"])
    verify_pin(manifest, binary)
    check(metadata["source_tree_sha256"] == manifest["resolver"]["source_tree_sha256"], "builder source digest")
    check(metadata["cargo_lock_sha256"] == manifest["resolver"]["cargo_lock_sha256"], "builder Cargo.lock digest")
    check(metadata["binary_sha256"] == manifest["binary"]["sha256"], "builder binary digest")
    return binary, {
        "source": "clean_build",
        "path": str(binary),
        "binary_sha256": sha256_file(binary),
        "build_metadata": metadata,
    }


def run_resolver(
    binary: Path,
    component: Path,
    expected_wit: Path | None,
    world: str | None,
    *,
    mode: str,
    embedded: str,
    out_name: str,
    parser_coordinate: str | None = None,
    canonical: Path | None = None,
) -> tuple[int, dict | None, subprocess.CompletedProcess]:
    out_json = EVIDENCE_DIR / f"{out_name}.json"
    if out_json.exists():
        out_json.unlink()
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
    if canonical is not None:
        command += ["--out-canonical", str(canonical)]
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    payload = read_json(out_json) if out_json.is_file() else None
    return completed.returncode, payload, completed


def run_oracle(
    component: Path,
    expected_wit: Path,
    world: str,
    out_name: str,
) -> tuple[int, dict | None, subprocess.CompletedProcess]:
    out_json = EVIDENCE_DIR / f"{out_name}.json"
    if out_json.exists():
        out_json.unlink()
    completed = subprocess.run(
        [
            sys.executable,
            str(ORACLE),
            "--input",
            str(component),
            "--expected-wit",
            str(expected_wit),
            "--world",
            world,
            "--out-json",
            str(out_json),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    payload = read_json(out_json) if out_json.is_file() else None
    return completed.returncode, payload, completed


def main() -> int:
    global CASES
    CASES = 0
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(EVIDENCE_DIR, 0o700)
    except OSError:
        pass

    manifest = read_json(MANIFEST_PATH)
    contract = read_json(CONTRACT_JSON)
    expected_manifest = read_json(EXPECTED_CONTRACT_MANIFEST)

    # --- Manifest, source, lock and toolchain pins -------------------------
    check(manifest.get("schema") == "v29-g5-resolver-manifest-v1", "manifest schema")
    check(manifest["resolver"]["name"] == "v29-dig-surface-resolver", "resolver name")
    check(manifest["resolver"]["version"] == "0.1.0", "resolver version")
    check(manifest["parser"]["coordinate"] == PARSER, "manifest parser coordinate")
    check(manifest["parser"]["coordinate"] == expected_manifest["parser_coordinate"], "parser coordinate agrees with expected-contract manifest")
    check(manifest["parser"]["wasmparser"] == "0.264.0", "manifest wasmparser version")
    check(manifest["parser"]["wit_parser"] == "0.264.0", "manifest wit-parser version")
    check(manifest["parser"]["wasm_tools"] == "1.264.0", "manifest wasm-tools version")

    inputs = build_inputs()
    check(set(manifest["resolver"]["source_files"]) == set(inputs), "manifest source file set")
    for name in inputs:
        check(
            manifest["resolver"]["source_files"][name] == sha256_file(RESOLVER_DIR / name),
            f"source file digest {name}",
        )
    check(source_tree_digest() == manifest["resolver"]["source_tree_sha256"], "source tree digest")
    check(sha256_file(RESOLVER_DIR / "Cargo.lock") == manifest["resolver"]["cargo_lock_sha256"], "Cargo.lock digest")
    check(sha256_file(RESOLVER_DIR / "Cargo.toml") == manifest["resolver"]["cargo_toml_sha256"], "Cargo.toml digest")
    check(sha256_file(BUILD_PY) == manifest["resolver"]["build_recipe"]["sha256"], "build recipe digest")
    check(
        sha256_file(RESOLVER_DIR / "resolver_pin.py") == manifest["resolver"]["pin_helper"]["sha256"],
        "resolver pin helper digest",
    )
    lock_text = (RESOLVER_DIR / "Cargo.lock").read_text(encoding="utf-8")
    check(lock_package_version(lock_text, "wasmparser") == "0.264.0", "Cargo.lock wasmparser 0.264.0")
    check(lock_package_version(lock_text, "wit-parser") == "0.264.0", "Cargo.lock wit-parser 0.264.0")

    versions = toolchain_versions()
    check(versions["rustc"] == manifest["toolchain"]["rustc"], "rustc version matches manifest")
    check(versions["cargo"] == manifest["toolchain"]["cargo"], "cargo version matches manifest")
    check(versions["wasm_tools"] == "wasm-tools 1.264.0", "wasm-tools version")
    check(
        sha256_file(Path(versions["wasm_tools_path"]).resolve()) == manifest["parser"]["wasm_tools_sha256"],
        "wasm-tools binary digest",
    )

    reproducibility = manifest["binary"]["reproducibility"]
    check(reproducibility["clean_builds"] == 2, "manifest records two clean builds")
    check(reproducibility["binary_sha256_equal"] is True, "manifest records equal clean-build binaries")
    check(reproducibility["build_1_sha256"] == manifest["binary"]["sha256"], "build 1 digest equals pinned binary")
    check(reproducibility["build_2_sha256"] == manifest["binary"]["sha256"], "build 2 digest equals pinned binary")
    build_command = manifest["binary"]["build_command"]
    check(
        "+1.99.1" in build_command and "--locked" in build_command and "--offline" in build_command,
        "manifest build command pins toolchain and offline lock",
    )

    binary, build_info = build_or_locate_resolver(manifest)
    verify_pin(manifest, binary)
    version_proc = subprocess.run([str(binary), "version"], check=False, capture_output=True, text=True)
    check(version_proc.returncode == 0, "resolver version exits zero")
    version = json.loads(version_proc.stdout)
    check(version["parser_coordinate"] == PARSER, "resolver version parser coordinate")
    check(version["wasmparser"] == "0.264.0", "resolver version wasmparser")
    check(version["wit_parser"] == "0.264.0", "resolver version wit-parser")
    check(version["cargo_lock_sha256"] == manifest["resolver"]["cargo_lock_sha256"], "resolver version Cargo.lock digest")
    check(version["resolver"] == manifest["resolver"]["name"], "resolver version name")
    check(version["resolver_version"] == manifest["resolver"]["version"], "resolver version value")

    # --- Expected contract pins and positive expected/actual resolution ----
    wit_bytes = EXPECTED_WIT.read_bytes()
    recomputed_wit_source = sha256_bytes(WIT_DOMAIN + b"\x00" + wit_bytes)
    check(recomputed_wit_source == EXPECTED_WIT_SOURCE, "recomputed expected WIT source digest")
    check(contract["expected_wit_source_digest"] == EXPECTED_WIT_SOURCE, "contract.json expected WIT source digest")
    check(
        expected_manifest["contracts"][0]["expected_wit_source_digest"] == EXPECTED_WIT_SOURCE,
        "expected-contract manifest expected WIT source digest",
    )
    check(contract["expected_surface_digest"] == EXPECTED_SURFACE, "contract.json expected surface digest")
    check(
        expected_manifest["contracts"][0]["expected_surface_digest"] == EXPECTED_SURFACE,
        "expected-contract manifest expected surface digest",
    )

    canonical_path = EVIDENCE_DIR / "positive-admit-core.payload"
    rc, positive, positive_proc = run_resolver(
        binary,
        PINNED_SAMPLE,
        EXPECTED_WIT,
        "fiber",
        mode="admit-core",
        embedded="require",
        out_name="positive-admit-core",
        canonical=canonical_path,
    )
    check(rc == 0 and positive is not None and positive["status"] == "ok", "pinned sample resolves in admit-core")
    check(positive["surface_digest"] == EXPECTED_SURFACE, "actual surface digest equals expected pin")
    check(positive["expected_contract"]["surface_digest"] == EXPECTED_SURFACE, "resolver expected surface digest equals pin")
    check(positive["expected_surface_match"] is True, "expected/actual canonical payload match")
    check(positive["embedded_surface_match"] is True, "embedded declaration names match actual")
    check(positive["binding_sufficient_for_admission"] is True, "embedded+expected binding is sufficient")
    check(positive["binding"]["source"] == "embedded+expected", "binding source")
    check(positive["binding"]["abi_version"] == "pgagent:fiber-core@1.0.0", "binding ABI")
    check(positive["binding"]["world"] == "fiber", "binding world")
    check(positive["input_sha256"] == PINNED_SAMPLE_ARTIFACT, "pinned sample artifact digest")
    payload = canonical_path.read_bytes()
    check(sha256_bytes(SURFACE_DOMAIN + b"\x00" + payload) == EXPECTED_SURFACE, "canonical payload digest framing")
    check(sha256_bytes(payload) == positive["canonical_payload_sha256"], "canonical payload sha256")
    check(len(payload) == positive["canonical_payload_len"], "canonical payload length")

    expected_only_canonical = EVIDENCE_DIR / "positive-expected-only.payload"
    rc, expected_only, expected_only_proc = run_resolver(
        binary,
        PINNED_SAMPLE,
        EXPECTED_WIT,
        "fiber",
        mode="surface",
        embedded="ignore",
        out_name="positive-expected-only",
        canonical=expected_only_canonical,
    )
    check(rc == 0 and expected_only is not None and expected_only["status"] == "ok", "expected-only resolution succeeds")
    check(expected_only["surface_digest"] == EXPECTED_SURFACE, "expected-only surface digest equals pin")
    check(expected_only["expected_surface_match"] is True, "expected-only expected/actual match")
    check(expected_only["binding_sufficient_for_admission"] is False, "expected-only binding is not sufficient")
    check(expected_only["binding"]["source"] == "expected", "expected-only binding source")
    check(expected_only_canonical.read_bytes() == payload, "actual canonical payload independent of declaration")

    oracle_rc, oracle, oracle_proc = run_oracle(PINNED_SAMPLE, EXPECTED_WIT, "fiber", "oracle-positive")
    check(oracle_rc == 0 and oracle is not None and oracle["status"] == "ok", "independent Python oracle succeeds")
    check(oracle["surface_digest"] == EXPECTED_SURFACE, "oracle surface digest equals expected pin")
    check(oracle["surface_digest"] == positive["surface_digest"], "oracle digest equals resolver digest")
    check(oracle["canonical_payload_sha256"] == positive["canonical_payload_sha256"], "oracle payload digest equals resolver")
    check(oracle["canonical_payload_len"] == positive["canonical_payload_len"], "oracle payload length equals resolver")
    check(oracle["input_sha256"] == positive["input_sha256"], "oracle artifact digest equals resolver")
    check(
        oracle["binding"]["package"] == "pgagent:fiber-core"
        and oracle["binding"]["package_version"] == "1.0.0"
        and oracle["binding"]["world"] == "fiber",
        "oracle binding identity",
    )

    negatives: list[dict[str, object]] = []

    # --- Negative: signature / type / resolved-graph differences -----------
    rc, signature_neg, _ = run_resolver(
        binary,
        CORPUS / "components/v29_core_signature_changed.embedded.wasm",
        EXPECTED_WIT,
        "fiber",
        mode="surface",
        embedded="require",
        out_name="negative-signature",
    )
    check(rc != 0 and signature_neg is not None and signature_neg["status"] == "rejected", "signature negative rejected")
    check(signature_neg["reason_code"] == "expected_contract_mismatch", "signature negative reason")
    check(signature_neg.get("surface_digest") is None, "signature negative has no surface digest")
    negatives.append({"case": "signature_changed", "reason_code": signature_neg["reason_code"], "exit_code": rc})

    rc, type_neg, _ = run_resolver(
        binary,
        CORPUS / "components/v29_core_bad_type_ref.embedded.wasm",
        EXPECTED_WIT,
        "fiber",
        mode="surface",
        embedded="require",
        out_name="negative-bad-type-ref",
    )
    check(rc != 0 and type_neg is not None and type_neg["status"] == "rejected", "bad type-ref negative rejected")
    check(type_neg["reason_code"] == "component_decode_error", "bad type-ref negative reason")
    check(type_neg.get("surface_digest") is None, "bad type-ref negative has no surface digest")
    negatives.append({"case": "bad_type_ref", "reason_code": type_neg["reason_code"], "exit_code": rc})

    # --- Negative: declaration names match, actual surface differs --------
    rich_rc, rich, _ = run_resolver(
        binary,
        CORPUS / "components/rich.embedded.wasm",
        RICH_WIT,
        "rich",
        mode="surface",
        embedded="require",
        out_name="rich-actual-baseline",
    )
    check(rich_rc == 0 and rich is not None and rich["status"] == "ok", "rich baseline resolves")
    rich_imports = [item["name"] for item in rich["surface"]["imports"]]
    rich_exports = [item["name"] for item in rich["surface"]["exports"]]
    rich_declaration = rich["embedded_declaration"]
    check(rich_declaration["imports"] == rich_imports, "rich declaration imports match actual names")
    check(rich_declaration["exports"] == rich_exports, "rich declaration exports match actual names")

    relabel_declaration = json.loads(
        custom_section((CORPUS / "components/rich_v29_metadata.wasm").read_bytes(), b"pgagent:component")
    )
    check(relabel_declaration["imports"] == rich_imports, "relabel declaration imports match actual names")
    check(relabel_declaration["exports"] == rich_exports, "relabel declaration exports match actual names")
    check(
        relabel_declaration["component"]
        == {"package": "pgagent:fiber-core", "version": "1.0.0", "world": "fiber"},
        "relabel declaration claims the core identity",
    )
    rc, name_neg, _ = run_resolver(
        binary,
        CORPUS / "components/rich_v29_metadata.wasm",
        EXPECTED_WIT,
        "fiber",
        mode="surface",
        embedded="require",
        out_name="negative-declared-names-same",
    )
    check(rc != 0 and name_neg is not None and name_neg["status"] == "rejected", "declared-names-same negative rejected")
    check(name_neg["reason_code"] == "expected_contract_mismatch", "declared-names-same negative reason")
    check(name_neg.get("surface_digest") is None, "declared-names-same negative has no surface digest")
    negatives.append({"case": "declared_names_same_surface_differs", "reason_code": name_neg["reason_code"], "exit_code": rc})

    # --- Old/new ABI provenance and declaration boundary -------------------
    old_raw = CORPUS / "components/old_fiber.wasm"
    new_raw = CORPUS / "components/v29_core.wasm"
    old_embedded = CORPUS / "components/old_fiber.embedded.wasm"
    new_embedded = CORPUS / "components/v29_core.embedded.wasm"
    old_relabel = CORPUS / "components/old_fiber_v29_metadata.wasm"
    check(sha256_file(old_raw) == OLD_RAW, "old raw digest")
    check(sha256_file(new_raw) == OLD_RAW, "new raw digest equals old raw digest")
    check(sha256_file(old_embedded) == OLD_EMBEDDED, "old embedded digest")
    check(sha256_file(new_embedded) == V29_EMBEDDED, "new embedded digest")
    check(sha256_file(old_relabel) == V29_EMBEDDED, "old bytes relabelled with V29 metadata are byte-identical to new embedded")
    check(sha256_file(old_embedded) != sha256_file(new_embedded), "old/new declarations make different artifacts")

    rc, old_expected, _ = run_resolver(
        binary,
        old_raw,
        OLD_WIT,
        "fiber",
        mode="surface",
        embedded="ignore",
        out_name="old-raw-old-expected",
    )
    check(rc == 0 and old_expected is not None and old_expected["status"] == "ok", "old raw with old expected resolves")
    check(old_expected["surface_digest"] == OLD_SURFACE, "old ABI surface digest")
    check(old_expected["binding_sufficient_for_admission"] is False, "old expected-only binding is insufficient")

    rc, old_relabel_expected, _ = run_resolver(
        binary,
        old_raw,
        EXPECTED_WIT,
        "fiber",
        mode="surface",
        embedded="ignore",
        out_name="old-raw-new-expected",
    )
    check(rc == 0 and old_relabel_expected is not None and old_relabel_expected["status"] == "ok", "old raw with new expected resolves")
    check(old_relabel_expected["surface_digest"] == EXPECTED_SURFACE, "same raw bytes relabel to the new surface under expected-only binding")
    check(old_relabel_expected["binding_sufficient_for_admission"] is False, "relabel without declaration is insufficient")

    rc, old_embedded_old, _ = run_resolver(
        binary,
        old_embedded,
        OLD_WIT,
        "fiber",
        mode="surface",
        embedded="require",
        out_name="old-embedded-old-expected",
    )
    check(rc == 0 and old_embedded_old is not None and old_embedded_old["status"] == "ok", "old embedded with old expected resolves")
    check(old_embedded_old["surface_digest"] == OLD_SURFACE, "old embedded surface digest")
    check(old_embedded_old["binding"]["abi_version"] == "pgagent:fiber@0.1.0", "old embedded ABI coordinate")
    check(old_embedded_old["binding_sufficient_for_admission"] is True, "old embedded+expected binding is internally sufficient")

    rc, old_embedded_conflict, _ = run_resolver(
        binary,
        old_embedded,
        EXPECTED_WIT,
        "fiber",
        mode="surface",
        embedded="require",
        out_name="old-embedded-new-expected",
    )
    check(rc != 0 and old_embedded_conflict is not None and old_embedded_conflict["status"] == "rejected", "old declaration vs new expected rejects")
    check(old_embedded_conflict["reason_code"] == "binding_conflict", "old declaration vs new expected reason")
    check(old_embedded_conflict.get("surface_digest") is None, "binding conflict has no surface digest")
    negatives.append({"case": "old_declaration_new_expected", "reason_code": old_embedded_conflict["reason_code"], "exit_code": rc})

    rc, old_admit_core, _ = run_resolver(
        binary,
        old_embedded,
        OLD_WIT,
        "fiber",
        mode="admit-core",
        embedded="require",
        out_name="old-embedded-admit-core",
    )
    check(rc != 0 and old_admit_core is not None and old_admit_core["status"] == "rejected", "old ABI is not admitted as core")
    check(old_admit_core["reason_code"] == "component_identity_mismatch", "old ABI admit-core reason")
    check(old_admit_core.get("surface_digest") is None, "old ABI admit-core has no surface digest")
    negatives.append({"case": "old_abi_admit_core", "reason_code": old_admit_core["reason_code"], "exit_code": rc})

    rc, relabel_admit, _ = run_resolver(
        binary,
        old_relabel,
        EXPECTED_WIT,
        "fiber",
        mode="admit-core",
        embedded="require",
        out_name="old-relabel-v29-admit-core",
    )
    check(rc == 0 and relabel_admit is not None and relabel_admit["status"] == "ok", "relabelled bytes resolve as V29 core")
    check(relabel_admit["surface_digest"] == EXPECTED_SURFACE, "relabelled surface equals V29 core")
    check(relabel_admit["binding_sufficient_for_admission"] is True, "relabelled binding is internally sufficient")
    check(sha256_file(old_relabel) == sha256_file(new_embedded), "relabel boundary: artifact bytes cannot distinguish producer")

    # --- Negative: manifest / binary / parser coordinate drift -------------
    bad_binary_manifest = copy.deepcopy(manifest)
    bad_binary_manifest["binary"]["sha256"] = "0" * 64
    try:
        verify_pin(bad_binary_manifest, binary)
        check(False, "manifest binary digest mismatch must fail closed")
    except PinError as exc:
        check(str(exc) == "resolver_digest_manifest_mismatch", "manifest binary digest mismatch reason")
    negatives.append({"case": "manifest_binary_digest_mismatch", "reason_code": "resolver_digest_manifest_mismatch"})

    bad_parser_manifest = copy.deepcopy(manifest)
    bad_parser_manifest["parser"]["coordinate"] = PARSER + "-other"
    try:
        verify_pin(bad_parser_manifest, binary)
        check(False, "manifest parser coordinate mismatch must fail closed")
    except PinError as exc:
        check(str(exc) == "unsupported_parser_coordinate", "manifest parser coordinate mismatch reason")
    negatives.append({"case": "manifest_parser_coordinate_mismatch", "reason_code": "unsupported_parser_coordinate"})

    bad_source_manifest = copy.deepcopy(manifest)
    bad_source_manifest["resolver"]["source_tree_sha256"] = "0" * 64
    try:
        verify_pin(bad_source_manifest, binary)
        check(False, "manifest source digest mismatch must fail closed")
    except PinError as exc:
        check(str(exc) == "resolver_source_digest_mismatch", "manifest source digest mismatch reason")
    negatives.append({"case": "manifest_source_digest_mismatch", "reason_code": "resolver_source_digest_mismatch"})

    tampered_binary = EVIDENCE_DIR / "tampered-resolver"
    original = binary.read_bytes()
    tampered_binary.write_bytes(original[:-1] + bytes([original[-1] ^ 0xFF]))
    check(sha256_file(tampered_binary) != manifest["binary"]["sha256"], "tampered binary digest differs")
    try:
        verify_pin(manifest, tampered_binary)
        check(False, "tampered resolver binary must fail closed")
    except PinError as exc:
        check(str(exc) == "resolver_binary_digest_mismatch", "tampered binary reason")
    negatives.append({"case": "tampered_resolver_binary", "reason_code": "resolver_binary_digest_mismatch"})

    # Same wasmparser/wit-parser generation but a wasm-tools version that is not
    # the pinned one: the coordinate is the singleton pin, so this must be refused.
    rc, coordinate_neg, _ = run_resolver(
        binary,
        PINNED_SAMPLE,
        EXPECTED_WIT,
        "fiber",
        mode="admit-core",
        embedded="require",
        out_name="negative-parser-coordinate",
        parser_coordinate="wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.263.0",
    )
    check(rc != 0 and coordinate_neg is not None and coordinate_neg["status"] == "rejected", "resolver rejects non-singleton coordinate")
    check(coordinate_neg["reason_code"] == "unsupported_parser_coordinate", "resolver non-singleton coordinate reason")
    check(coordinate_neg.get("surface_digest") is None, "resolver non-singleton coordinate has no surface digest")
    negatives.append({"case": "resolver_parser_coordinate_mismatch", "reason_code": coordinate_neg["reason_code"], "exit_code": rc})

    evidence = {
        "schema": "v29-g5-resolver-pin-evidence-v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "resolver": {
            "binary_sha256": manifest["binary"]["sha256"],
            "source_tree_sha256": manifest["resolver"]["source_tree_sha256"],
            "cargo_lock_sha256": manifest["resolver"]["cargo_lock_sha256"],
            "parser_coordinate": manifest["parser"]["coordinate"],
            "toolchain": manifest["toolchain"],
            "binary_source": build_info["source"],
        },
        "positive": {
            "pinned_sample": str(PINNED_SAMPLE.relative_to(ROOT)),
            "expected_wit": str(EXPECTED_WIT.relative_to(ROOT)),
            "expected_surface_digest": EXPECTED_SURFACE,
            "resolver_surface_digest": positive["surface_digest"],
            "resolver_expected_surface_digest": positive["expected_contract"]["surface_digest"],
            "expected_surface_match": positive["expected_surface_match"],
            "binding_sufficient_for_admission": positive["binding_sufficient_for_admission"],
            "canonical_payload_sha256": positive["canonical_payload_sha256"],
            "canonical_payload_len": positive["canonical_payload_len"],
            "expected_only_surface_digest": expected_only["surface_digest"],
            "expected_only_expected_surface_match": expected_only["expected_surface_match"],
            "expected_only_binding_sufficient": expected_only["binding_sufficient_for_admission"],
            "oracle_surface_digest": oracle["surface_digest"],
            "oracle_canonical_payload_sha256": oracle["canonical_payload_sha256"],
            "oracle_canonical_payload_len": oracle["canonical_payload_len"],
            "oracle_input_sha256": oracle["input_sha256"],
        },
        "old_new_abi": {
            "raw_bytes_sha256": OLD_RAW,
            "old_embedded_sha256": OLD_EMBEDDED,
            "v29_embedded_sha256": V29_EMBEDDED,
            "relabelled_equals_v29_embedded": sha256_file(old_relabel) == V29_EMBEDDED,
            "old_surface_digest": OLD_SURFACE,
            "new_surface_digest": EXPECTED_SURFACE,
            "old_abi_coordinate": "pgagent:fiber@0.1.0#fiber",
            "new_abi_coordinate": "pgagent:fiber-core@1.0.0#fiber",
            "provenance_claim": "none; same raw bytes can be relabelled, so digest alone cannot prove the producer. Admission binds declaration identity and expected contract identity.",
        },
        "negatives": negatives,
        "checks": CASES,
        "oracle_limitations": [
            "Python oracle expected-WIT handling is header-only; it does not resolve WIT types or functions.",
            "Top-level function aliases from component instances and cross-interface outer aliases remain primary-only in the spike oracle; this gate does not count those cases as oracle-covered.",
        ],
        "historical_observation_only_v1": {
            "digest": HISTORICAL_V1_RESOLVER_DIGEST,
            "note": (
                "The spike v1 resolver (wasmparser/wit-parser 0.264.0 build, self-reporting 0.263.0) "
                "is historical spike evidence only. All G5 gates now resolve through resolver_pin.py "
                "and resolver_manifest.json; no G5 test defaults to this binary."
            ),
        },
        "integration": {
            "helper": "v29/wasm/pgagent_wasm/resolver/resolver_pin.py",
            "tests": [
                "v29/tests/test_g5_expected_contract.py",
                "v29/tests/test_g5_admission.py",
                "v29/tests/test_g5_trust_chain_matrix.py",
                "v29/tests/test_g5_role_audit.py",
                "v29/tests/test_g5_approval.py",
                "v29/tests/test_g5_resolver_pin.py",
            ],
            "note": (
                "Expected-contract, admission, trust-chain, role-audit and approval gates use "
                "resolver_pin.py; D-G5-07 is closed."
            ),
        },
    }
    evidence_path = EVIDENCE_DIR / "resolver-pin-evidence.json"
    evidence_path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(evidence_path, 0o600)
    except OSError:
        pass

    print(
        f"[passed] v29 g5 resolver pin; cases={CASES}; "
        f"resolver_sha256={manifest['binary']['sha256']}; "
        f"expected_surface_digest={EXPECTED_SURFACE}"
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - gate boundary
        print(f"[failed] v29 g5 resolver pin; error={type(exc).__name__}: {exc}", file=sys.stderr)
        raise
