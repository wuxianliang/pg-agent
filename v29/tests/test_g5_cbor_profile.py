#!/usr/bin/env python3
"""V29 G5 pre-step gate: frozen deterministic CBOR profile v29-cbor-profile-v1.

This gate validates the G0 CBOR profile/vector artifacts and executes the full
199-case golden corpus against two independent implementations:

  * the Python reference oracle (stdlib only), and
  * the Rust host-style implementation (std only, offline build).

It also checks the profile digest, manifest digests, corpus digest, negative
rejections, equivalence/non-equivalence groups, round-trip stability, and the
resource boundaries. No network, PostgreSQL, real provider, wasm32 target, or
production G5/G6/G7 path is used.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
G0 = ROOT / "docs/designs/v29-g0"
PROFILE_PATH = G0 / "v29-cbor-profile-v1.md"
VECTOR_DIR = G0 / "vectors/v29-cbor-profile-v1"
MANIFEST_PATH = VECTOR_DIR / "manifest.json"
CORPUS_DIR = VECTOR_DIR / "corpus"
ORACLE_PATH = VECTOR_DIR / "oracle/reference.py"
RUST_DIR = VECTOR_DIR / "rust"
FREEZE_INDEX = ROOT / "docs/reviews/v29-g0-reference-freeze.md"
SCRATCH_DIR = ROOT / "v29/.scratch/g5-cbor-freeze"
RUST_TARGET_DIR = SCRATCH_DIR / "rust-target"
TEST_DRIVER_PATH = Path(__file__).resolve()

EXPECTED_PROFILE_BYTES = 15_244
EXPECTED_PROFILE_SHA256 = "6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7"
EXPECTED_MANIFEST_SHA256 = "6029bd1e8fe1d94ed7fba238318747f6fcfc4a37e5709b8ff6a7ee38f40056a2"
EXPECTED_CORPUS_DIGEST = "2b8d46060058f2713b4fa9cbf971e0b0404f479273aa83b6d43b5549dae74b0f"
EXPECTED_SYNTHETIC_ENVELOPE_SHA256 = (
    "ecf8f3288c844913f1b02423687c0343b9f19275e059e1cd632a6e73c9bf87f2"
)
EXPECTED_MANIFEST_FILES = 15
EXPECTED_ERROR_CATEGORIES = 22
EXPECTED_RUST_TESTS = 10
EXPECTED_CASE_COUNTS = {
    "positive_profile": 57,
    "positive_envelope": 3,
    "positive_total": 60,
    "negative_profile": 106,
    "negative_envelope": 33,
    "negative_total": 139,
    "total_cases": 199,
    "manual_cases": 174,
    "constructed_cases": 25,
    "equivalent_groups": 1,
    "equivalent_members": 2,
    "non_equivalent_pairs": 1,
    "rejected_counterexamples": 3,
}
EXPECTED_RESOURCE_CASES = {
    "pos-input-size-1MiB": ("accept", 1_048_576, "f42605e85c4b6bd2cf416d972b783c4bf4affad4f080e3b728d21a376124c6f3"),
    "neg-res-input-over-1MiB": ("reject", 1_048_577, "resource_input_size"),
    "neg-env-res-input-over-1MiB": ("reject", 1_048_577, "resource_input_size"),
    "pos-depth-32-array": ("accept", 33, "ee10086ce96c112894b1a0dd4ba8a17a20c9e1d3f1f61f860d2499928b445ee7"),
    "neg-res-depth-33": ("reject", 34, "resource_depth"),
    "pos-node-array-65535": ("accept", 65_538, "6972e76e1c71ec2d832f029f2c187150942d522cf3771925d45ec980f46252b5"),
    "neg-res-node-array-65536": ("reject", 65_541, "resource_node_limit"),
    "pos-node-map-32767": ("accept", 163_838, "4c4d6c815e203be07aa4ef08d58cab05029f872db774fc4fb0a55bad84ef8a21"),
    "neg-res-node-map-32768": ("reject", 163_843, "resource_node_limit"),
    "neg-res-node-array-declared-65536-truncated": ("reject", 5, "resource_node_limit"),
    "neg-res-node-map-declared-32768-truncated": ("reject", 3, "resource_node_limit"),
}
EXPECTED_EQUIVALENCE_CANONICAL_HEX = "a1617601"
EXPECTED_EQUIVALENCE_DIGEST = "1a192210cda38666a0d04cb15e6afd2b27bc097c1bc872240329e11bbfb4c1cb"
EXPECTED_NON_EQUIVALENCE = {
    "pos-text-utf8-2byte": "701813d6d5ac9e087e4b469881bd4bf116fee5027a3b7ea436d513b0d8049737",
    "pos-text-nfd": "daf8719f463a8018c94c6e70fdef01d6358ca282c10e781a52be5923beaa8a8a",
}
EXPECTED_RUST_SOURCES = {
    "rust/src/main.rs",
    "rust/src/cbor.rs",
    "rust/src/sha256.rs",
}
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def freeze_index_rows() -> list[tuple[str, str]]:
    text = FREEZE_INDEX.read_text(encoding="utf-8")
    return re.findall(
        r"^\|\s*`([^`]+)`\s*\|\s*`([0-9a-f]{64})`\s*\|", text, re.MULTILINE
    )


def materialize_input(case: dict[str, Any]) -> bytes:
    spec = case["input"]
    if "hex" in spec:
        return bytes.fromhex(spec["hex"])
    kind = spec["construct"]
    if kind == "raw_prefix_plus_repeat":
        prefix = bytes.fromhex(spec["prefix_hex"])
        repeat = bytes.fromhex(spec["repeat_byte_hex"])
        return prefix + repeat * int(spec["repeat_count"])
    if kind == "nested_arrays":
        return b"\x81" * int(spec["depth"]) + bytes.fromhex(spec.get("leaf_hex", "00"))
    if kind == "map_ascii_keys":
        header = bytes.fromhex(spec["header_hex"])
        count = int(spec["count"])
        out = bytearray(header)
        for index in range(count):
            key = chr(ord("a") + index).encode("ascii")
            out.append(0x60 + len(key))
            out.extend(key)
            out.append(0x00)
        return bytes(out)
    if kind == "map_utf8_keys":
        header = bytes.fromhex(spec["header_hex"])
        count = int(spec["count"])
        start = int(spec.get("key_start_codepoint", 0x800))
        out = bytearray(header)
        for index in range(count):
            key = chr(start + index).encode("utf-8")
            if len(key) != 3:
                raise AssertionError("map_utf8_keys requires 3-byte UTF-8 keys")
            out.append(0x63)
            out.extend(key)
            out.append(0x00)
        return bytes(out)
    raise AssertionError(f"unknown construct: {kind}")


def load_corpus() -> dict[str, Any]:
    return {
        "positive_profile": load_json(CORPUS_DIR / "positive" / "profile.json"),
        "positive_envelope": load_json(CORPUS_DIR / "positive" / "envelope.json"),
        "negative_profile": load_json(CORPUS_DIR / "negative" / "profile.json"),
        "negative_envelope": load_json(CORPUS_DIR / "negative" / "envelope.json"),
        "equivalent": load_json(CORPUS_DIR / "equivalent" / "envelope.json"),
    }


def all_cases(corpus: dict[str, Any]) -> list[dict[str, Any]]:
    return (
        corpus["positive_profile"]["cases"]
        + corpus["positive_envelope"]["cases"]
        + corpus["negative_profile"]["cases"]
        + corpus["negative_envelope"]["cases"]
    )


def expected_canonical_bytes(case: dict[str, Any], raw: bytes) -> bytes:
    expected = case["expected_canonical"]
    if "hex" in expected:
        return bytes.fromhex(expected["hex"])
    if expected.get("equals_input") is True:
        return raw
    raise AssertionError(f"{case['id']}: unsupported expected_canonical form")


def check_static_artifacts() -> dict[str, Any]:
    check(PROFILE_PATH.is_file(), "profile contract exists")
    profile_bytes = PROFILE_PATH.read_bytes()
    profile_digest = sha256_bytes(profile_bytes)
    check(len(profile_bytes) == EXPECTED_PROFILE_BYTES, "profile byte length is frozen")
    check(profile_digest == EXPECTED_PROFILE_SHA256, "profile SHA-256 is frozen")
    check(not profile_bytes.startswith(b"\xef\xbb\xbf"), "profile has no UTF-8 BOM")
    check(b"\r" not in profile_bytes, "profile has no CR bytes")
    check(profile_bytes.endswith(b"\n"), "profile ends with a final LF")
    profile_text = profile_bytes.decode("utf-8", errors="strict")
    check("v29-cbor-profile-v1" in profile_text, "profile declares its id")
    for token in ("1,048,576", "65,536", "32"):
        check(token in profile_text, f"profile states resource limit token {token}")

    check(MANIFEST_PATH.is_file(), "vector manifest exists")
    manifest_bytes = MANIFEST_PATH.read_bytes()
    manifest = load_json(MANIFEST_PATH)
    check(sha256_bytes(manifest_bytes) == EXPECTED_MANIFEST_SHA256, "manifest SHA-256 is frozen")
    canonical_manifest = (
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    check(manifest_bytes == canonical_manifest, "manifest is deterministic pretty JSON")
    check(manifest.get("schema_id") == "v29-cbor-profile-vectors-manifest-v1", "manifest schema id")
    check(manifest.get("profile_id") == "v29-cbor-profile-v1", "manifest profile id")
    check(manifest.get("status") == "g0_candidate_frozen_not_signed", "manifest candidate-freeze status")
    check(manifest.get("test_driver") == "v29/tests/test_g5_cbor_profile.py", "manifest test driver path")
    check(TEST_DRIVER_PATH == ROOT / "v29/tests/test_g5_cbor_profile.py", "test driver is the declared file")

    contract = manifest.get("contract", {})
    check(contract.get("path") == "docs/designs/v29-g0/v29-cbor-profile-v1.md", "manifest contract path")
    check(contract.get("bytes") == EXPECTED_PROFILE_BYTES, "manifest contract bytes")
    check(contract.get("sha256") == EXPECTED_PROFILE_SHA256, "manifest contract SHA-256")
    check(
        contract.get("source_candidate_sha256") == EXPECTED_PROFILE_SHA256,
        "manifest records the original candidate digest",
    )
    check(
        contract.get("source_candidate_path")
        == "v29/.scratch/g5-spikes/cbor-golden/candidate/v29-cbor-profile-v1.md",
        "manifest records the original candidate path",
    )

    envelope = manifest.get("synthetic_envelope", {})
    envelope_path = VECTOR_DIR / "fixtures" / "synthetic-envelope-v1.md"
    check(envelope.get("path") == envelope_path.relative_to(ROOT).as_posix(), "synthetic envelope path")
    check(envelope_path.is_file(), "synthetic envelope fixture exists")
    check(sha256_file(envelope_path) == EXPECTED_SYNTHETIC_ENVELOPE_SHA256, "synthetic envelope SHA-256")
    check(envelope.get("sha256") == EXPECTED_SYNTHETIC_ENVELOPE_SHA256, "manifest synthetic envelope SHA-256")
    envelope_status = str(envelope.get("status", ""))
    check("test-only" in envelope_status, "synthetic envelope is marked test-only")
    check("not a V29 envelope definition" in envelope_status, "synthetic envelope is not called a V29 envelope")
    envelope_text = envelope_path.read_text(encoding="utf-8")
    check("test-only" in envelope_text, "fixture text marks itself test-only")
    check("not a V29 envelope definition" in envelope_text, "fixture text disclaims V29 envelope status")

    entries = manifest.get("files", [])
    check(type(entries) is list and len(entries) == EXPECTED_MANIFEST_FILES, "manifest lists 15 files")
    listed = {}
    for entry in entries:
        check(type(entry) is dict, "manifest file entry is an object")
        path = entry.get("path")
        check(type(path) is str, "manifest file path is a string")
        check(path not in listed, f"manifest file path is unique: {path}")
        listed[path] = entry
    actual_files = {
        path.relative_to(ROOT).as_posix()
        for path in VECTOR_DIR.rglob("*")
        if path.is_file() and path.name != "manifest.json"
    }
    check(set(listed) == actual_files, "manifest file set equals actual vector files")
    check(MANIFEST_PATH.relative_to(ROOT).as_posix() not in listed, "manifest does not hash itself")
    for relative, entry in sorted(listed.items()):
        path = ROOT / relative
        check(path.is_file(), f"manifest file exists: {relative}")
        check(entry.get("bytes") == path.stat().st_size, f"manifest bytes match: {relative}")
        check(entry.get("sha256") == sha256_file(path), f"manifest SHA-256 matches: {relative}")

    corpus = manifest.get("corpus", {})
    check(corpus.get("digest") == EXPECTED_CORPUS_DIGEST, "manifest corpus digest is frozen")
    check(corpus.get("source_spike_digest") == EXPECTED_CORPUS_DIGEST, "manifest preserves spike corpus digest")
    corpus_files = sorted(path for path in CORPUS_DIR.rglob("*") if path.is_file())
    corpus_rel = [path.relative_to(VECTOR_DIR).as_posix() for path in corpus_files]
    chunks = []
    for relative in corpus_rel:
        path = ROOT / VECTOR_DIR.relative_to(ROOT) / relative
        chunks.append(f"{relative}\0{sha256_file(path)}\n".encode("utf-8"))
    corpus_digest = sha256_bytes(b"".join(chunks))
    check(corpus_digest == EXPECTED_CORPUS_DIGEST, "recomputed corpus digest is frozen")
    check(len(corpus_files) == 7, "corpus has 7 files")
    corpus_entries = {entry["path"]: entry for entry in corpus.get("files", [])}
    check(set(corpus_entries) == set(corpus_rel), "manifest corpus file set matches actual corpus")
    for relative in corpus_rel:
        path = ROOT / VECTOR_DIR.relative_to(ROOT) / relative
        entry = corpus_entries[relative]
        check(entry.get("bytes") == path.stat().st_size, f"corpus manifest bytes match: {relative}")
        check(entry.get("sha256") == sha256_file(path), f"corpus manifest SHA-256 matches: {relative}")

    implementations = manifest.get("implementations", {})
    python_ref = implementations.get("python_reference", {})
    rust_impl = implementations.get("rust_host_style", {})
    check(python_ref.get("path") == "oracle/reference.py", "manifest Python oracle path")
    check(python_ref.get("sha256") == sha256_file(ORACLE_PATH), "manifest Python oracle SHA-256")
    check(rust_impl.get("crate_manifest") == "rust/Cargo.toml", "manifest Rust crate path")
    check(rust_impl.get("lockfile") == "rust/Cargo.lock", "manifest Rust lockfile path")
    check(rust_impl.get("lockfile_sha256") == sha256_file(RUST_DIR / "Cargo.lock"), "manifest Rust lock SHA-256")
    check(set(rust_impl.get("sources", [])) == EXPECTED_RUST_SOURCES, "manifest Rust source set")

    rows = freeze_index_rows()
    row_map = dict(rows)
    check(len(rows) == len(row_map), "freeze index rows are unique")
    check(row_map.get("docs/designs/v29-g0/v29-cbor-profile-v1.md") == EXPECTED_PROFILE_SHA256, "freeze index pins profile")
    check(
        row_map.get("docs/designs/v29-g0/vectors/v29-cbor-profile-v1/manifest.json")
        == EXPECTED_MANIFEST_SHA256,
        "freeze index pins manifest",
    )
    for relative in sorted(actual_files):
        check(row_map.get(relative) == sha256_file(ROOT / relative), f"freeze index pins {relative}")

    return {
        "profile_sha256": profile_digest,
        "manifest_sha256": sha256_bytes(manifest_bytes),
        "corpus_digest": corpus_digest,
        "synthetic_envelope_sha256": sha256_file(envelope_path),
        "manifest_files": len(entries),
    }


def check_corpus_structure(corpus: dict[str, Any]) -> None:
    cases = all_cases(corpus)
    ids = [case["id"] for case in cases]
    check(len(ids) == len(set(ids)) == 199, "corpus has 199 unique case ids")
    positives = {
        case["id"]
        for case in corpus["positive_profile"]["cases"] + corpus["positive_envelope"]["cases"]
    }
    negatives = {
        case["id"]
        for case in corpus["negative_profile"]["cases"] + corpus["negative_envelope"]["cases"]
    }
    check(len(positives) == 60, "corpus has 60 positive cases")
    check(len(negatives) == 139, "corpus has 139 negative cases")
    for case in cases:
        raw = materialize_input(case)
        check(len(raw) == case["input_len"], f"{case['id']}: input_len matches materialized bytes")
        check(sha256_bytes(raw) == case["input_sha256"], f"{case['id']}: input_sha256 matches materialized bytes")
        check(
            case.get("provenance") in ("manual", "constructed_independent"),
            f"{case['id']}: known provenance",
        )
        if "expected_canonical" in case:
            expected = expected_canonical_bytes(case, raw)
            check(len(expected) == case["expected_canonical_len"], f"{case['id']}: canonical_len")
            check(
                sha256_bytes(expected) == case["expected_canonical_sha256"],
                f"{case['id']}: canonical_sha256",
            )
        else:
            check("expected_error" in case, f"{case['id']}: negative has expected_error")

    equivalent = corpus["equivalent"]
    for group in equivalent["groups"]:
        canonical = bytes.fromhex(group["canonical_hex"])
        check(len(canonical) == group["canonical_len"], f"{group['id']}: canonical_len")
        check(sha256_bytes(canonical) == group["canonical_sha256"], f"{group['id']}: canonical_sha256")
        check(len(group["members"]) >= 2, f"{group['id']}: at least two members")
        for member in group["members"]:
            check(member["case_ref"] in positives, f"{group['id']}: member resolves to a positive case")
    for pair in equivalent["non_equivalent_pairs"]:
        check(pair["left"] in positives and pair["right"] in positives, f"{pair['id']}: pair resolves")
        check(pair["left"] != pair["right"], f"{pair['id']}: pair is distinct")
    for counterexample in equivalent["rejected_counterexamples"]:
        check(
            counterexample["case_ref"] in negatives,
            f"rejected counterexample resolves: {counterexample['case_ref']}",
        )

    categories = load_json(CORPUS_DIR / "error-categories.json")["categories"]
    category_codes = {category["code"] for category in categories}
    negative_codes = {
        case["expected_error"]
        for case in corpus["negative_profile"]["cases"] + corpus["negative_envelope"]["cases"]
    }
    check(len(categories) == EXPECTED_ERROR_CATEGORIES, "corpus has 22 error categories")
    check(category_codes == negative_codes, "all 22 error categories are used by negatives")

    counts = {
        "positive_profile": len(corpus["positive_profile"]["cases"]),
        "positive_envelope": len(corpus["positive_envelope"]["cases"]),
        "positive_total": len(corpus["positive_profile"]["cases"])
        + len(corpus["positive_envelope"]["cases"]),
        "negative_profile": len(corpus["negative_profile"]["cases"]),
        "negative_envelope": len(corpus["negative_envelope"]["cases"]),
        "negative_total": len(corpus["negative_profile"]["cases"])
        + len(corpus["negative_envelope"]["cases"]),
        "total_cases": len(cases),
        "manual_cases": sum(1 for case in cases if case["provenance"] == "manual"),
        "constructed_cases": sum(
            1 for case in cases if case["provenance"] == "constructed_independent"
        ),
        "equivalent_groups": len(equivalent["groups"]),
        "equivalent_members": sum(len(group["members"]) for group in equivalent["groups"]),
        "non_equivalent_pairs": len(equivalent["non_equivalent_pairs"]),
        "rejected_counterexamples": len(equivalent["rejected_counterexamples"]),
    }
    check(counts == EXPECTED_CASE_COUNTS, "corpus counts match the frozen counts")
    manifest = load_json(MANIFEST_PATH)
    check(manifest.get("case_counts") == counts, "manifest counts match the corpus")


def cargo_prefix() -> tuple[list[str], str]:
    rustup = shutil.which("rustup")
    if rustup:
        probe = subprocess.run(
            [rustup, "toolchain", "list"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if probe.returncode == 0 and "1.96.0" in probe.stdout:
            return [rustup, "run", "1.96.0"], "1.96.0"
    return [], "ambient"


def base_env() -> dict[str, str]:
    env = os.environ.copy()
    env["CARGO_NET_OFFLINE"] = "true"
    env["CARGO_TERM_COLOR"] = "never"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["LC_ALL"] = "C"
    return env


def build_rust() -> tuple[Path, dict[str, Any]]:
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    RUST_TARGET_DIR.mkdir(parents=True, exist_ok=True)
    prefix, toolchain = cargo_prefix()
    env = base_env()
    common = [
        "--offline",
        "--locked",
        "--manifest-path",
        str(RUST_DIR / "Cargo.toml"),
        "--target-dir",
        str(RUST_TARGET_DIR),
    ]
    build = subprocess.run(
        prefix + ["cargo", "build", "--release", *common],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    check(build.returncode == 0, f"Rust release build failed: {build.stderr[-2000:]}")
    test = subprocess.run(
        prefix + ["cargo", "test", *common],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    check(test.returncode == 0, f"Rust unit tests failed: {test.stderr[-2000:]}")
    match = re.search(r"test result: ok\. (\d+) passed", test.stdout)
    check(match is not None, "Rust test summary is present")
    check(int(match.group(1)) == EXPECTED_RUST_TESTS, "Rust has 10 unit tests")
    binary = RUST_TARGET_DIR / "release" / "cbor-golden"
    check(binary.is_file(), "Rust release binary exists")
    return binary, {
        "toolchain": toolchain,
        "binary_sha256": sha256_file(binary),
        "unit_tests": int(match.group(1)),
    }


def invoke_impl(
    impl: str,
    layer: str,
    raw: bytes,
    workdir: Path,
    label: str,
    rust_binary: Path,
) -> dict[str, Any]:
    input_path = workdir / f"{label}.{impl}.in.cbor"
    output_path = workdir / f"{label}.{impl}.out.cbor"
    input_path.write_bytes(raw)
    if output_path.exists():
        output_path.unlink()
    if impl == "python":
        argv = [sys.executable, str(ORACLE_PATH), layer, str(input_path), str(output_path)]
        expected_impl = "python-reference"
    elif impl == "rust":
        argv = [str(rust_binary), layer, str(input_path), str(output_path)]
        expected_impl = "rust-host"
    else:
        raise AssertionError(f"unknown implementation: {impl}")
    proc = subprocess.run(
        argv,
        cwd=ROOT,
        env=base_env(),
        capture_output=True,
        text=True,
        timeout=120,
    )
    check(proc.returncode == 0, f"{label}: {impl} exited {proc.returncode}: {proc.stderr[-1000:]}")
    lines = [line for line in proc.stdout.splitlines() if line.strip()]
    check(bool(lines), f"{label}: {impl} produced stdout")
    parsed = json.loads(lines[-1])
    check(parsed.get("implementation") == expected_impl, f"{label}: {impl} implementation id")
    check(parsed.get("layer") == layer, f"{label}: {impl} layer echo")
    check(parsed.get("input_len") == len(raw), f"{label}: {impl} input_len echo")
    check(parsed.get("input_sha256") == sha256_bytes(raw), f"{label}: {impl} input_sha256 echo")
    status = parsed.get("status")
    if status == "accept":
        check(output_path.is_file(), f"{label}: {impl} accepted and wrote canonical bytes")
        canonical = output_path.read_bytes()
        check(parsed.get("canonical_len") == len(canonical), f"{label}: {impl} canonical_len")
        check(
            parsed.get("canonical_sha256") == sha256_bytes(canonical),
            f"{label}: {impl} canonical_sha256",
        )
        return {"status": "accept", "canonical": canonical, "error": None}
    if status == "reject":
        check(not output_path.exists(), f"{label}: {impl} rejected without writing canonical bytes")
        error = parsed.get("error_category")
        check(type(error) is str and bool(error), f"{label}: {impl} rejection category")
        return {"status": "reject", "canonical": None, "error": error}
    raise AssertionError(f"{label}: {impl} returned unknown status {status!r}")


def run_corpus(
    corpus: dict[str, Any], workdir: Path, rust_binary: Path
) -> dict[str, dict[str, Any]]:
    results: dict[str, dict[str, Any]] = {}
    for case in all_cases(corpus):
        case_id = case["id"]
        raw = materialize_input(case)
        layer = case["layer"]
        per_impl = {}
        for impl in ("python", "rust"):
            per_impl[impl] = invoke_impl(
                impl, layer, raw, workdir, f"{case_id}.main", rust_binary
            )
        python_result = per_impl["python"]
        rust_result = per_impl["rust"]
        check(
            python_result["status"] == rust_result["status"],
            f"{case_id}: Python/Rust accept-reject agreement",
        )
        check(
            python_result["error"] == rust_result["error"],
            f"{case_id}: Python/Rust rejection category agreement",
        )
        check(
            python_result["canonical"] == rust_result["canonical"],
            f"{case_id}: Python/Rust canonical byte agreement",
        )
        if "expected_canonical" in case:
            expected = expected_canonical_bytes(case, raw)
            check(python_result["status"] == "accept", f"{case_id}: positive accepts")
            check(python_result["canonical"] == expected, f"{case_id}: canonical bytes equal expected")
            check(
                sha256_bytes(python_result["canonical"]) == case["expected_canonical_sha256"],
                f"{case_id}: canonical digest equals expected",
            )
            for impl in ("python", "rust"):
                roundtrip = invoke_impl(
                    impl,
                    layer,
                    python_result["canonical"],
                    workdir,
                    f"{case_id}.roundtrip",
                    rust_binary,
                )
                check(roundtrip["status"] == "accept", f"{case_id}: {impl} roundtrip accepts")
                check(
                    roundtrip["canonical"] == python_result["canonical"],
                    f"{case_id}: {impl} roundtrip is byte-stable",
                )
        else:
            check(python_result["status"] == "reject", f"{case_id}: negative rejects")
            check(
                python_result["error"] == case["expected_error"],
                f"{case_id}: rejection category equals expected",
            )
        results[case_id] = per_impl
    return results


def check_equivalence(corpus: dict[str, Any], results: dict[str, dict[str, Any]]) -> None:
    expected_bytes = bytes.fromhex(EXPECTED_EQUIVALENCE_CANONICAL_HEX)
    check(len(expected_bytes) == 4, "equivalence canonical length")
    check(sha256_bytes(expected_bytes) == EXPECTED_EQUIVALENCE_DIGEST, "equivalence canonical digest")
    equivalent = corpus["equivalent"]
    for group in equivalent["groups"]:
        group_bytes = bytes.fromhex(group["canonical_hex"])
        check(group_bytes == expected_bytes, f"{group['id']}: expected canonical bytes")
        member_bytes = []
        for member in group["members"]:
            case_id = member["case_ref"]
            for impl in ("python", "rust"):
                result = results[case_id][impl]
                check(result["status"] == "accept", f"{group['id']}: {case_id} {impl} accepts")
                check(result["canonical"] == group_bytes, f"{group['id']}: {case_id} {impl} canonical bytes")
                member_bytes.append(result["canonical"])
        check(len(set(member_bytes)) == 1, f"{group['id']}: all members share canonical bytes")

    for pair in equivalent["non_equivalent_pairs"]:
        left = results[pair["left"]]["python"]["canonical"]
        right = results[pair["right"]]["python"]["canonical"]
        check(left != right, f"{pair['id']}: non-equivalent canonical bytes differ")
        check(sha256_bytes(left) != sha256_bytes(right), f"{pair['id']}: non-equivalent digests differ")
        if pair["id"] == "neq-nfc-nfd":
            for case_id, expected_digest in EXPECTED_NON_EQUIVALENCE.items():
                check(
                    results[case_id]["python"]["canonical"] is not None,
                    f"{pair['id']}: {case_id} accepts",
                )
                check(
                    sha256_bytes(results[case_id]["python"]["canonical"]) == expected_digest,
                    f"{pair['id']}: {case_id} digest is frozen",
                )

    for counterexample in equivalent["rejected_counterexamples"]:
        case_id = counterexample["case_ref"]
        for impl in ("python", "rust"):
            check(
                results[case_id][impl]["status"] == "reject",
                f"rejected counterexample {case_id} rejects under {impl}",
            )


def check_resource_boundaries(
    corpus: dict[str, Any], results: dict[str, dict[str, Any]]
) -> None:
    cases_by_id = {case["id"]: case for case in all_cases(corpus)}
    for case_id, (expected_status, expected_len, expected_value) in EXPECTED_RESOURCE_CASES.items():
        check(case_id in cases_by_id, f"resource case present: {case_id}")
        case = cases_by_id[case_id]
        check(case["input_len"] == expected_len, f"resource case input length: {case_id}")
        for impl in ("python", "rust"):
            result = results[case_id][impl]
            check(result["status"] == expected_status, f"resource case status: {case_id} {impl}")
            if expected_status == "accept":
                check(
                    sha256_bytes(result["canonical"]) == expected_value,
                    f"resource case canonical digest: {case_id} {impl}",
                )
            else:
                check(result["error"] == expected_value, f"resource case category: {case_id} {impl}")


def main() -> int:
    global CASES
    CASES = 0
    static = check_static_artifacts()
    corpus = load_corpus()
    check_corpus_structure(corpus)
    rust_binary, rust_info = build_rust()
    with tempfile.TemporaryDirectory(prefix="run-", dir=SCRATCH_DIR) as temp_dir:
        workdir = Path(temp_dir)
        results = run_corpus(corpus, workdir, rust_binary)
        check_equivalence(corpus, results)
        check_resource_boundaries(corpus, results)
    summary = {
        "gate": "v29-g5-cbor-profile-freeze",
        "profile_id": "v29-cbor-profile-v1",
        "profile_sha256": static["profile_sha256"],
        "manifest_sha256": static["manifest_sha256"],
        "corpus_digest": static["corpus_digest"],
        "synthetic_envelope_sha256": static["synthetic_envelope_sha256"],
        "case_counts": EXPECTED_CASE_COUNTS,
        "python_rust_agreement": "199/199",
        "positive_roundtrip": "60/60",
        "negative_rejections": "139/139",
        "error_categories": EXPECTED_ERROR_CATEGORIES,
        "rust": rust_info,
        "checks": CASES,
        "verdict": "pass",
    }
    summary_path = SCRATCH_DIR / "last-test-summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(
        f"[passed] v29 g5 cbor profile; cases={CASES}; corpus_cases=199; "
        f"positive=60; negative=139; error_categories=22; "
        f"rust_toolchain={rust_info['toolchain']}; rust_unit_tests={rust_info['unit_tests']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
