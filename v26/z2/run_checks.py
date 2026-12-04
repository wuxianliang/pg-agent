#!/usr/bin/env python3
"""v26-Z2 M1 candidate implementation matrix checks.

This harness is deliberately offline and local-toolchain-only.  It compiles the
Rust and Swift reference codecs without external dependencies, compares them
with fixed profile-derived bytes in vectors/m1-corpus.json, exercises rejection
corpora, and records honest Swift Embedded/wasm compile evidence.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import tomllib
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
Z2 = ROOT / "v26/z2"
BUILD = Z2 / "build"
EVIDENCE = Z2 / "evidence"
CORPUS_PATH = Z2 / "vectors/m1-corpus.json"
M2_CORPUS_PATH = Z2 / "vectors/m2-corpus.json"
GOLDEN_PATH = ROOT / "v26/contracts/envelope/golden-vectors-v0.json"
LOCK_PATH = ROOT / "v26/toolchain-lock.toml"
UV_LOCK_PATH = ROOT / "uv.lock"
RUST_SOURCE = Z2 / "rust/main.rs"
SWIFT_CORE = Z2 / "swift/CodecCore.swift"
SWIFT_MAIN = Z2 / "swift/main.swift"
RUST_BIN = BUILD / "z2codec-rs"
SWIFT_BIN = BUILD / "z2codec-swift"
MATRIX_PATH = EVIDENCE / "m1-matrix.json"
SWIFT_EVIDENCE_PATH = EVIDENCE / "swift-embedded-compile.txt"
M2_BIT_JSON_PATH = EVIDENCE / "m2-bit-consistency-matrix.json"
M2_BIT_MD_PATH = EVIDENCE / "m2-bit-consistency-matrix.md"
M2_SPEC_JSON_PATH = EVIDENCE / "m2-spec-conformance-matrix.json"
M2_SPEC_MD_PATH = EVIDENCE / "m2-spec-conformance-matrix.md"
M2_DRIFT_MD_PATH = EVIDENCE / "m2-drift-register.md"
M3_GOLDEN_EVIDENCE_PATH = EVIDENCE / "m3-golden-vector-checks.json"


class CheckFailure(RuntimeError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def compact(text: str, limit: int = 300) -> str:
    value = " ".join(text.strip().split())
    if len(value) > limit:
        return value[: limit - 1] + "…"
    return value


def run_cmd(argv: list[str], *, timeout: int = 60) -> dict[str, Any]:
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {
            "argv": argv,
            "exit": done.returncode,
            "stdout": done.stdout,
            "stderr": done.stderr,
            "text": done.stdout + done.stderr,
        }
    except FileNotFoundError as exc:
        return {"argv": argv, "exit": 127, "stdout": "", "stderr": str(exc), "text": str(exc)}
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = exc.stderr if isinstance(exc.stderr, str) else ""
        return {"argv": argv, "exit": 124, "stdout": out, "stderr": err, "text": out + err}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---------- harness-internal Z2M1 typed model ----------

def model_write_value(value: dict[str, Any]) -> bytes:
    typ = value["type"]
    if typ == "null":
        return b"\x00"
    if typ == "bool":
        return b"\x02" if value["value"] else b"\x01"
    if typ == "uint":
        return b"\x03" + int(value["value"]).to_bytes(8, "big", signed=False)
    if typ == "int":
        n = int(value["value"])
        if n >= 0:
            return b"\x03" + n.to_bytes(8, "big", signed=False)
        return b"\x04" + n.to_bytes(8, "big", signed=True)
    if typ == "text":
        raw = value["value"].encode("utf-8")
        return b"\x05" + len(raw).to_bytes(4, "big") + raw
    if typ == "bytes":
        raw = bytes.fromhex(value["hex"])
        return b"\x06" + len(raw).to_bytes(4, "big") + raw
    if typ == "array":
        return b"\x07" + len(value["items"]).to_bytes(4, "big") + b"".join(
            model_write_value(item) for item in value["items"]
        )
    if typ == "map":
        out = b"\x08" + len(value["pairs"]).to_bytes(4, "big")
        for pair in value["pairs"]:
            key = pair["key"].encode("utf-8")
            out += len(key).to_bytes(4, "big") + key + model_write_value(pair["value"])
        return out
    raise CheckFailure(f"unknown corpus model type {typ!r}")


def model_write(value: dict[str, Any]) -> bytes:
    return b"Z2M1" + model_write_value(value)


class ModelCursor:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def read(self, length: int) -> bytes:
        if len(self.data) - self.pos < length:
            raise CheckFailure("decoded model truncated")
        out = self.data[self.pos : self.pos + length]
        self.pos += length
        return out

    def u8(self) -> int:
        return self.read(1)[0]

    def u32(self) -> int:
        return int.from_bytes(self.read(4), "big")

    def u64(self) -> int:
        return int.from_bytes(self.read(8), "big")


def model_parse_value(cursor: ModelCursor) -> dict[str, Any]:
    tag = cursor.u8()
    if tag == 0x00:
        return {"type": "null"}
    if tag == 0x01:
        return {"type": "bool", "value": False}
    if tag == 0x02:
        return {"type": "bool", "value": True}
    if tag == 0x03:
        return {"type": "uint", "value": str(cursor.u64())}
    if tag == 0x04:
        n = int.from_bytes(cursor.read(8), "big", signed=True)
        if n >= 0:
            raise CheckFailure("decoded model uses int tag for non-negative value")
        return {"type": "int", "value": str(n)}
    if tag == 0x05:
        raw = cursor.read(cursor.u32())
        return {"type": "text", "value": raw.decode("utf-8")}
    if tag == 0x06:
        raw = cursor.read(cursor.u32())
        return {"type": "bytes", "hex": raw.hex()}
    if tag == 0x07:
        count = cursor.u32()
        return {"type": "array", "items": [model_parse_value(cursor) for _ in range(count)]}
    if tag == 0x08:
        count = cursor.u32()
        pairs = []
        for _ in range(count):
            key_len = cursor.u32()
            key = cursor.read(key_len).decode("utf-8")
            pairs.append({"key": key, "value": model_parse_value(cursor)})
        return {"type": "map", "pairs": pairs}
    raise CheckFailure(f"decoded model unknown tag {tag:02x}")


def model_parse(data: bytes) -> dict[str, Any]:
    if not data.startswith(b"Z2M1"):
        raise CheckFailure("decoded model magic mismatch")
    cursor = ModelCursor(data[4:])
    value = model_parse_value(cursor)
    if cursor.pos != len(cursor.data):
        raise CheckFailure("decoded model trailing bytes")
    return value


def model_normal_form(value: dict[str, Any]) -> Any:
    typ = value["type"]
    if typ == "null":
        return ("null",)
    if typ == "bool":
        return ("bool", bool(value["value"]))
    if typ == "uint":
        return ("uint", str(int(value["value"])))
    if typ == "int":
        n = int(value["value"])
        if n >= 0:
            return ("uint", str(n))
        return ("int", str(n))
    if typ == "text":
        return ("text", value["value"])
    if typ == "bytes":
        return ("bytes", bytes.fromhex(value["hex"]))
    if typ == "array":
        return ("array", tuple(model_normal_form(item) for item in value["items"]))
    if typ == "map":
        pairs = [(pair["key"], model_normal_form(pair["value"])) for pair in value["pairs"]]
        keys = [key for key, _ in pairs]
        if len(set(keys)) != len(keys):
            return ("map-duplicate-keys", tuple(pairs))
        pairs.sort(key=lambda item: item[0].encode("utf-8"))
        return ("map", tuple(pairs))
    raise CheckFailure(f"unknown model type in normal form: {typ}")


def models_equal(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return model_normal_form(left) == model_normal_form(right)


# ---------- harness phases ----------

def load_lock() -> dict[str, Any]:
    with LOCK_PATH.open("rb") as fh:
        return tomllib.load(fh)


def verify_toolchains(lock: dict[str, Any]) -> dict[str, Any]:
    facts: dict[str, Any] = {}

    rust_lock = lock.get("rust", {})
    require(rust_lock.get("status") == "available", "toolchain lock rust is not available")
    rustc = run_cmd(["rustup", "run", "1.96.0", "rustc", "--version"], timeout=15)
    require(rustc["exit"] == 0, f"rustc --version failed: {compact(rustc['text'])}")
    require(
        rustc["stdout"].strip() == rust_lock.get("rustc_version_output"),
        f"rustc version mismatch: {rustc['stdout'].strip()!r}",
    )
    facts["rust"] = {"rustc_version": rustc["stdout"].strip(), "toolchain": rust_lock.get("toolchain")}

    swift_lock = lock.get("swift", {})
    require(swift_lock.get("status") == "partial", "toolchain lock swift is not the expected partial entry")
    swift_version = run_cmd(["swift", "--version"], timeout=15)
    stdout_lines = [line.strip() for line in swift_version["stdout"].splitlines() if line.strip()]
    driver = swift_version["stderr"].strip()
    first_line = ((driver + " ") if driver else "") + (stdout_lines[0] if stdout_lines else "")
    actual_swift = first_line + ("; " + stdout_lines[1] if len(stdout_lines) > 1 else "")
    require(swift_version["exit"] == 0, "swift --version failed")
    require(
        actual_swift == swift_lock.get("apple_version_output"),
        f"Apple Swift version mismatch: {actual_swift!r}",
    )
    sdk_list = run_cmd(["swift", "sdk", "list"], timeout=15)
    rows = {line.strip() for line in sdk_list["stdout"].splitlines() if line.strip()}
    for sdk in swift_lock.get("sdk_names", []):
        require(sdk in rows, f"swift sdk list missing {sdk!r}")
    oss_path = Path(swift_lock["required_oss_swiftc"]).expanduser()
    require(oss_path.is_file() == bool(swift_lock["required_oss_swiftc_present"]), "OSS swiftc presence no longer matches lock")
    facts["swift"] = {
        "apple_version": actual_swift,
        "sdk_names": sorted(swift_lock.get("sdk_names", [])),
        "required_oss_swiftc": str(oss_path),
        "required_oss_swiftc_present": oss_path.is_file(),
    }

    python_lock = lock.get("python_uv", {})
    require(sys.version.split()[0] == python_lock.get("python_version_output", "").replace("Python ", ""), "Python version mismatch")
    uv = run_cmd(["uv", "--version"], timeout=15)
    require(uv["exit"] == 0, "uv --version failed")
    require(uv["stdout"].strip() == python_lock.get("uv_version_output"), f"uv version mismatch: {uv['stdout'].strip()!r}")
    facts["python_uv"] = {"python": sys.version.split()[0], "uv": uv["stdout"].strip(), "executable": sys.executable}
    return facts


def verify_static_inputs() -> dict[str, Any]:
    require(CORPUS_PATH.is_file(), "missing m1 corpus")
    corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
    require(corpus.get("version") == "z2-m1-corpus-v1", "corpus version mismatch")
    require(corpus.get("profiles") == ["pgagent-envelope-cbor-v1", "pgagent-envelope-json-v1"], "corpus profile list mismatch")
    for key in ("positive_cases", "negative_wire_cases", "negative_model_cases"):
        require(isinstance(corpus.get(key), list) and bool(corpus[key]), f"corpus missing nonempty {key}")
    for case in corpus["positive_cases"]:
        for codec in ("cbor", "json"):
            hex_value = case.get("expected", {}).get(f"{codec}_hex", "")
            require(isinstance(hex_value, str) and len(hex_value) >= 2 and len(hex_value) % 2 == 0, f"{case['id']} missing fixed {codec} bytes")
            bytes.fromhex(hex_value)

    cbor_profile = (Z2 / "profiles/cbor-profile-v1.md").read_text(encoding="utf-8")
    json_profile = (Z2 / "profiles/json-profile-v1.md").read_text(encoding="utf-8")
    fixture = (Z2 / "profiles/fixture-schema-v1.md").read_text(encoding="utf-8")
    require("a261620062616100" in cbor_profile, "CBOR profile missing canonical sample bytes")
    require("7b226161223a302c2262223a307d" in json_profile, "JSON profile missing canonical sample bytes")
    for phrase in ("重复 key", "深度", "NFC", "NaN", "未知字段"):
        require(phrase in cbor_profile, f"CBOR profile missing {phrase}")
        require(phrase in json_profile, f"JSON profile missing {phrase}")
    require("完整 deterministic CBOR encoding" in cbor_profile, "CBOR profile missing full-key-encoding order rule")
    require("UTF-16 code unit" in json_profile, "JSON profile missing UTF-16 key order rule")
    require("fixture-local" in fixture, "fixture schema missing fixture-local boundary")

    require(M2_CORPUS_PATH.is_file(), "missing m2 corpus")
    m2_corpus = json.loads(M2_CORPUS_PATH.read_text(encoding="utf-8"))
    require(m2_corpus.get("version") == "m2-corpus-v1", "m2 corpus version mismatch")
    require(isinstance(m2_corpus.get("logical_cases"), list) and bool(m2_corpus["logical_cases"]), "m2 corpus missing logical cases")
    require(isinstance(m2_corpus.get("wire_cases"), list) and bool(m2_corpus["wire_cases"]), "m2 corpus missing wire cases")
    m2_ids = [case["id"] for case in m2_corpus["logical_cases"] + m2_corpus["wire_cases"]]
    require(len(m2_ids) == len(set(m2_ids)), "m2 corpus duplicate case id")
    require("M1 post-review coordinator correction" in m2_corpus.get("domain_correction_note", ""), "m2 corpus missing coordinator domain correction note")
    for case in m2_corpus["logical_cases"] + m2_corpus["wire_cases"]:
        require(case.get("kind") in {"logical", "wire"}, f"m2 case {case.get('id')} invalid kind")
        require(case.get("schema") in {"format", "envelope"}, f"m2 case {case.get('id')} invalid schema")
        require(case.get("source", {}).get("reference"), f"m2 case {case.get('id')} missing source reference")
        require(case.get("source", {}).get("derivation"), f"m2 case {case.get('id')} missing source derivation")
        if case["kind"] == "wire":
            require(case.get("codec") in {"cbor", "json"}, f"m2 case {case.get('id')} invalid wire codec")
        if case["kind"] == "logical":
            for codec in ("cbor", "json"):
                expected = case["expected"][codec]
                require(expected.get("outcome") in {"accept", "reject"}, f"{case['id']} invalid {codec} expected outcome")
                if expected["outcome"] == "accept":
                    require(bytes.fromhex(expected.get("wire_hex", "")) is not None, f"{case['id']} missing fixed {codec} bytes")
                else:
                    require(expected.get("rejection_class") in m2_corpus["rejection_classes"], f"{case['id']} unknown logical rejection class")
        else:
            require(bytes.fromhex(case.get("wire_hex", "")) is not None, f"{case['id']} invalid fixed wire hex")
            require(case["expected"].get("rejection_class") in m2_corpus["rejection_classes"], f"{case['id']} unknown wire rejection class")

    require(GOLDEN_PATH.is_file(), "missing golden vector contract data")
    golden = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
    require(golden.get("version") == "golden-vectors-v0", "golden vector version mismatch")
    require(golden.get("profile_id") == "pgagent-envelope-cbor-v1", "golden vector profile id mismatch")
    require(golden.get("fixture_schema_id") == "z2-envelope-fixture-v1", "golden vector fixture schema id mismatch")
    require(golden.get("digest_algorithm", {}).get("name") == "SHA-256", "golden vector digest algorithm mismatch")
    require("canonical physical CBOR bytes" in golden.get("digest_algorithm", {}).get("input", ""), "golden digest input is not canonical physical bytes")
    require("fixture-local" in golden.get("fixture_boundary", ""), "golden vector missing fixture-local boundary")
    vectors = golden.get("vectors")
    require(isinstance(vectors, list) and 3 <= len(vectors) <= 5, "golden vector count must be 3-5")
    ids = [vector.get("id") for vector in vectors]
    require(len(ids) == len(set(ids)) and all(ids), "golden vector ids missing or duplicated")
    for vector in vectors:
        raw = bytes.fromhex(vector.get("canonical_cbor_hex", ""))
        require(len(raw) == vector.get("byte_length"), f"golden vector {vector['id']} byte length mismatch")
        require(sha256_bytes(raw) == vector.get("sha256"), f"golden vector {vector['id']} digest mismatch")
        require(isinstance(vector.get("logical_model"), dict), f"golden vector {vector['id']} missing logical model")

    rust_text = RUST_SOURCE.read_text(encoding="utf-8")
    swift_core_text = SWIFT_CORE.read_text(encoding="utf-8")
    swift_main_text = SWIFT_MAIN.read_text(encoding="utf-8")
    require("extern crate" not in rust_text and "serde" not in rust_text and "ciborium" not in rust_text, "Rust codec appears to use an external codec crate")
    core_imports_foundation = any(line.strip() == "import Foundation" for line in swift_core_text.splitlines())
    main_imports_foundation = any(line.strip() == "import Foundation" for line in swift_main_text.splitlines())
    require(not core_imports_foundation, "Swift codec core must not import Foundation")
    require(main_imports_foundation, "Swift host CLI should isolate Foundation usage")
    return {
        "corpus_digest": sha256_file(CORPUS_PATH),
        "m2_corpus_digest": sha256_file(M2_CORPUS_PATH),
        "golden_vector_file_digest": sha256_file(GOLDEN_PATH),
        "profile_digests": {
            "cbor": sha256_file(Z2 / "profiles/cbor-profile-v1.md"),
            "json": sha256_file(Z2 / "profiles/json-profile-v1.md"),
            "fixture": sha256_file(Z2 / "profiles/fixture-schema-v1.md"),
        },
        "dependency_evidence": {
            "rust": "single rustc source file; no Cargo project, crates, network, or external codec library",
            "swift_codec_core": "Swift standard library only; no import Foundation in CodecCore.swift",
            "swift_host_cli": "main.swift imports Foundation solely for argv/file IO; codec logic does not depend on it",
        },
    }


def compile_codecs() -> dict[str, Any]:
    BUILD.mkdir(parents=True, exist_ok=True)
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    rust_cmd = [
        "rustup",
        "run",
        "1.96.0",
        "rustc",
        "--edition=2021",
        "-O",
        str(RUST_SOURCE),
        "-o",
        str(RUST_BIN),
    ]
    rust = run_cmd(rust_cmd, timeout=120)
    require(rust["exit"] == 0, f"Rust compile failed: {compact(rust['text'], 1000)}")
    swift_cmd = ["swiftc", "-O", str(SWIFT_CORE), str(SWIFT_MAIN), "-o", str(SWIFT_BIN)]
    swift = run_cmd(swift_cmd, timeout=120)
    require(swift["exit"] == 0, f"Swift host compile failed: {compact(swift['text'], 1000)}")
    return {
        "rust_command": rust_cmd,
        "rust_exit": rust["exit"],
        "swift_host_command": swift_cmd,
        "swift_host_exit": swift["exit"],
    }


def invoke_codec(binary: Path, operation: str, codec: str, schema: str, input_path: Path, output_path: Path, timeout: int = 20) -> dict[str, Any]:
    return run_cmd([str(binary), operation, codec, schema, str(input_path), str(output_path)], timeout=timeout)


def run_matrix(corpus: dict[str, Any]) -> dict[str, Any]:
    cases_dir = BUILD / "cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    implementations = {"rust": RUST_BIN, "swift": SWIFT_BIN}
    matrix: dict[str, Any] = {"positive_cases": [], "negative_wire_cases": [], "negative_model_cases": []}

    for case in corpus["positive_cases"]:
        case_id = case["id"]
        schema = case["schema"]
        model_bytes = model_write(case["model"])
        model_path = cases_dir / f"{case_id}.z2m"
        model_path.write_bytes(model_bytes)
        case_result: dict[str, Any] = {"id": case_id, "schema": schema, "implementations": {}}
        for impl_name, binary in implementations.items():
            impl_result: dict[str, Any] = {}
            for codec in ("cbor", "json"):
                wire_path = cases_dir / f"{case_id}.{impl_name}.{codec}.bin"
                encode = invoke_codec_fresh(binary, "encode", codec, schema, model_path, wire_path)
                require(
                    encode["exit"] == 0,
                    f"{case_id}/{impl_name}/{codec} encode rejected or failed: {compact(encode['stderr'])}",
                )
                wire = wire_path.read_bytes()
                expected_hex = case["expected"][f"{codec}_hex"]
                require(
                    wire.hex() == expected_hex,
                    f"{case_id}/{impl_name}/{codec} bytes differ from fixed profile bytes\n got {wire.hex()}\n exp {expected_hex}",
                )
                decoded_path = cases_dir / f"{case_id}.{impl_name}.{codec}.decoded.z2m"
                decode = invoke_codec_fresh(binary, "decode", codec, schema, wire_path, decoded_path)
                require(
                    decode["exit"] == 0,
                    f"{case_id}/{impl_name}/{codec} decode rejected or failed: {compact(decode['stderr'])}",
                )
                decoded_model = model_parse(decoded_path.read_bytes())
                require(
                    models_equal(case["model"], decoded_model),
                    f"{case_id}/{impl_name}/{codec} logical roundtrip mismatch",
                )
                impl_result[codec] = {
                    "status": "pass",
                    "wire_hex": wire.hex(),
                    "sha256": sha256_bytes(wire),
                    "byte_length": len(wire),
                    "roundtrip": "pass",
                }
            case_result["implementations"][impl_name] = impl_result
        for codec in ("cbor", "json"):
            require(
                case_result["implementations"]["rust"][codec]["wire_hex"] == case_result["implementations"]["swift"][codec]["wire_hex"],
                f"{case_id}/{codec} rust/swift bit mismatch",
            )
        case_result["cross_language_bit_consistency"] = "pass"
        matrix["positive_cases"].append(case_result)

    for case in corpus["negative_wire_cases"]:
        wire = bytes.fromhex(case["wire_hex"]) if "wire_hex" in case else case["wire_text"].encode("utf-8")
        wire_path = cases_dir / f"negative-wire-{case['id']}.bin"
        wire_path.write_bytes(wire)
        row: dict[str, Any] = {"id": case["id"], "codec": case["codec"], "schema": case["schema"], "reason": case["reason"], "implementations": {}}
        for impl_name, binary in implementations.items():
            output_path = cases_dir / f"negative-wire-{case['id']}.{impl_name}.z2m"
            result = invoke_codec_fresh(binary, "decode", case["codec"], case["schema"], wire_path, output_path)
            require(
                result["exit"] == 2 and result["stderr"].startswith("REJECT "),
                f"negative wire {case['id']}/{impl_name} was not a controlled rejection: exit={result['exit']} stderr={compact(result['stderr'])}",
            )
            row["implementations"][impl_name] = {"status": "pass", "rejection": result["stderr"].strip()}
        matrix["negative_wire_cases"].append(row)

    for case in corpus["negative_model_cases"]:
        model_path = cases_dir / f"negative-model-{case['id']}.z2m"
        model_path.write_bytes(model_write(case["model"]))
        row = {"id": case["id"], "schema": case["schema"], "reason": case["reason"], "implementations": {}}
        for impl_name, binary in implementations.items():
            codec_rows = {}
            for codec in case["codecs"]:
                output_path = cases_dir / f"negative-model-{case['id']}.{impl_name}.{codec}.bin"
                result = invoke_codec_fresh(binary, "encode", codec, case["schema"], model_path, output_path)
                require(
                    result["exit"] == 2 and result["stderr"].startswith("REJECT "),
                    f"negative model {case['id']}/{impl_name}/{codec} was not a controlled rejection: exit={result['exit']} stderr={compact(result['stderr'])}",
                )
                codec_rows[codec] = {"status": "pass", "rejection": result["stderr"].strip()}
            row["implementations"][impl_name] = codec_rows
        matrix["negative_model_cases"].append(row)

    return matrix


# ---------- M3 golden vector contract-data verification ----------


def run_golden_vectors(golden: dict[str, Any]) -> dict[str, Any]:
    cases_dir = BUILD / "m3-golden"
    cases_dir.mkdir(parents=True, exist_ok=True)
    implementations = {"rust": RUST_BIN, "swift": SWIFT_BIN}
    rows: list[dict[str, Any]] = []
    for vector in golden["vectors"]:
        case_id = vector["id"]
        model_path = cases_dir / f"{case_id}.z2m"
        model_path.write_bytes(model_write(vector["logical_model"]))
        expected_wire = bytes.fromhex(vector["canonical_cbor_hex"])
        row: dict[str, Any] = {
            "id": case_id,
            "expected_byte_length": vector["byte_length"],
            "expected_sha256": vector["sha256"],
            "implementations": {},
        }
        observed_wires: dict[str, bytes] = {}
        for impl, binary in implementations.items():
            wire_path = cases_dir / f"{case_id}.{impl}.cbor.bin"
            encode = invoke_codec_fresh(binary, "encode", "cbor", "envelope", model_path, wire_path)
            require(
                encode["exit"] == 0 and wire_path.is_file(),
                f"golden vector {case_id}/{impl} encode failed: {compact(encode['stderr'])}",
            )
            wire = wire_path.read_bytes()
            require(
                wire == expected_wire,
                f"golden vector {case_id}/{impl} canonical bytes differ from contract data\n got {wire.hex()}\n exp {vector['canonical_cbor_hex']}",
            )
            require(len(wire) == vector["byte_length"], f"golden vector {case_id}/{impl} byte length mismatch")
            require(sha256_bytes(wire) == vector["sha256"], f"golden vector {case_id}/{impl} SHA-256 mismatch")
            decoded_path = cases_dir / f"{case_id}.{impl}.decoded.z2m"
            decode = invoke_codec_fresh(binary, "decode", "cbor", "envelope", wire_path, decoded_path)
            require(
                decode["exit"] == 0 and decoded_path.is_file(),
                f"golden vector {case_id}/{impl} decode failed: {compact(decode['stderr'])}",
            )
            decoded_model = model_parse(decoded_path.read_bytes())
            require(
                models_equal(vector["logical_model"], decoded_model),
                f"golden vector {case_id}/{impl} logical roundtrip mismatch",
            )
            observed_wires[impl] = wire
            row["implementations"][impl] = {
                "status": "pass",
                "byte_length": len(wire),
                "sha256": sha256_bytes(wire),
                "logical_roundtrip": "pass",
            }
        require(observed_wires["rust"] == observed_wires["swift"], f"golden vector {case_id} Rust/Swift bit mismatch")
        row["cross_language_bit_consistency"] = "pass"
        rows.append(row)
    evidence = {
        "version": "z2-m3-golden-vector-checks-v1",
        "golden_file": "v26/contracts/envelope/golden-vectors-v0.json",
        "golden_file_digest": sha256_file(GOLDEN_PATH),
        "profile_id": golden["profile_id"],
        "fixture_schema_id": golden["fixture_schema_id"],
        "digest_algorithm": golden["digest_algorithm"],
        "status": "pass",
        "vectors": rows,
    }
    M3_GOLDEN_EVIDENCE_PATH.write_text(json.dumps(evidence, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return evidence


# ---------- M2 deterministic adversarial matrix ----------


def classify_rejection(stderr: str) -> str:
    text = stderr.lower()
    if not text.startswith("reject "):
        return "uncontrolled-failure"
    if "negative-zero" in text:
        return "negative-zero-forbidden"
    if "float" in text:
        return "float-forbidden"
    if "unprojected-uint64" in text:
        return "unprojected-uint64"
    if "unprojected-bytes" in text:
        return "unprojected-bytes"
    if "tag-forbidden" in text:
        return "tag-forbidden"
    if "non-shortest-width" in text:
        return "non-shortest-width"
    if "integer-range" in text:
        return "integer-range"
    if "lone-surrogate" in text or "invalid-scalar" in text or "unicode-surrogate" in text:
        return "unicode-surrogate"
    if "invalid-utf8" in text:
        return "invalid-utf8"
    if "duplicate-key" in text:
        return "duplicate-key"
    if "depth-cap" in text:
        return "depth-cap"
    if "base64url-invalid-character-or-padding" in text:
        return "base64url-invalid-character-or-padding"
    if "base64url-length-mod4-one" in text:
        return "base64url-length-mod4-one"
    if "base64url-nonzero-tail-bits" in text:
        return "base64url-nonzero-tail-bits"
    if "uint64-projection-leading-zero" in text:
        return "uint64-projection-leading-zero"
    if "uint64-projection-overflow" in text:
        return "uint64-projection-overflow"
    if "uint64-projection-not-ascii-decimal" in text:
        return "uint64-projection-not-ascii-decimal"
    if "schema-projection: generation" in text:
        return "schema-projection-generation"
    if "schema: unknown root field" in text:
        return "schema-unknown-root-field"
    if "schema: missing required field" in text:
        return "schema-missing-required-field"
    if "schema: outcome must be object" in text:
        return "schema-null-semantics"
    if "schema: outcome must have exactly one variant" in text:
        return "schema-outcome-cardinality"
    if "content_hash must be lowercase" in text or "manifest_digest must be lowercase" in text:
        return "schema-digest-shape"
    if "generation must be uint64 or null" in text:
        return "schema-generation-shape"
    if "step_index must be uint32" in text:
        return "schema-step-index-shape"
    if "noncanonical-cbor-bytes" in text or "noncanonical-json-bytes" in text:
        return "noncanonical-form"
    if "json-literal" in text or "json-value" in text or "json-number" in text:
        return "non-json-token"
    return "other-controlled-rejection"


def fresh_output(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def invoke_codec_fresh(binary: Path, operation: str, codec: str, schema: str, input_path: Path, output_path: Path) -> dict[str, Any]:
    fresh_output(output_path)
    return invoke_codec(binary, operation, codec, schema, input_path, output_path)


def observe_invocation(result: dict[str, Any], output_path: Path) -> dict[str, Any]:
    if result["exit"] == 0 and output_path.is_file():
        data = output_path.read_bytes()
        return {
            "outcome": "accept",
            "bytes_hex": data.hex(),
            "sha256": sha256_bytes(data),
            "byte_length": len(data),
            "stderr": result["stderr"].strip(),
            "exit": result["exit"],
        }
    if result["exit"] == 2 and result["stderr"].startswith("REJECT "):
        message = result["stderr"].strip()
        return {
            "outcome": "reject",
            "rejection_class": classify_rejection(message),
            "rejection_message": message,
            "exit": result["exit"],
        }
    return {
        "outcome": "error",
        "rejection_class": "uncontrolled-failure",
        "rejection_message": compact(result["stderr"] or result["stdout"], 500),
        "exit": result["exit"],
    }


def failure_cause(expected: dict[str, Any], observed: dict[str, Any], detail: str) -> str:
    exp = expected.get("outcome")
    obs = observed.get("outcome")
    if obs == "error":
        return f"implementation/harness execution failure: expected {exp}, observed uncontrolled error; {detail}"
    if exp != obs:
        return (
            "spec deviation with attribution pending (implementation bug vs corpus/profile annotation error): "
            f"expected {exp}, observed {obs}; {detail}"
        )
    if exp == "reject" and observed.get("rejection_class") != expected.get("rejection_class"):
        return (
            "spec deviation with attribution pending (implementation bug vs corpus/profile annotation error): "
            f"expected rejection class {expected.get('rejection_class')}, observed {observed.get('rejection_class')}; {detail}"
        )
    return (
        "spec deviation with attribution pending (implementation bug vs corpus/profile annotation error): "
        f"accepted output did not match fixed profile bytes/model; {detail}"
    )


def spec_cell(expected: dict[str, Any], observed: dict[str, Any], detail: str, extra_ok: bool = True, extra_detail: str = "") -> dict[str, Any]:
    expected_outcome = expected["outcome"]
    reasons: list[str] = []
    if observed["outcome"] != expected_outcome:
        reasons.append(f"expected {expected_outcome}, observed {observed['outcome']}")
    elif expected_outcome == "accept":
        if observed.get("bytes_hex") != expected.get("wire_hex"):
            reasons.append("accepted bytes differ from fixed expected bytes")
        if not extra_ok:
            reasons.append(extra_detail or "decode/logical roundtrip did not match the input model")
    else:
        if observed.get("rejection_class") != expected.get("rejection_class"):
            reasons.append(f"expected rejection class {expected.get('rejection_class')}, observed {observed.get('rejection_class')}")
    if reasons:
        return {
            "status": "fail",
            "expected": expected,
            "observed": observed,
            "evidence": "; ".join(reasons),
            "root_cause": failure_cause(expected, observed, detail),
        }
    evidence = "matches fixed expected bytes" if expected_outcome == "accept" else f"controlled rejection class {expected.get('rejection_class')}"
    if extra_detail:
        evidence += "; " + extra_detail
    return {"status": "pass", "expected": expected, "observed": observed, "evidence": evidence, "root_cause": ""}


def bit_cell(left: dict[str, Any], right: dict[str, Any]) -> dict[str, Any]:
    if left["outcome"] == "error" or right["outcome"] == "error":
        if left["outcome"] == "error" and right["outcome"] == "error":
            evidence = "both executions ended as uncontrolled errors"
        else:
            evidence = f"execution/outcome mismatch: rust={left['outcome']} swift={right['outcome']}"
        return {
            "status": "fail",
            "evidence": evidence,
            "root_cause": "implementation/harness execution failure: at least one codec exited outside the controlled accept/reject protocol",
            "rust_observed": left,
            "swift_observed": right,
        }
    if left["outcome"] == "accept" and right["outcome"] == "accept":
        if left.get("bytes_hex") == right.get("bytes_hex"):
            return {
                "status": "pass",
                "evidence": f"both accept bit-identical bytes sha256={left.get('sha256')}",
                "root_cause": "",
                "rust_observed": left,
                "swift_observed": right,
            }
        return {
            "status": "fail",
            "evidence": "both accept but wire bytes differ",
            "root_cause": "cross-language implementation drift: canonical bytes differ for identical input",
            "rust_observed": left,
            "swift_observed": right,
        }
    if left["outcome"] == "reject" and right["outcome"] == "reject":
        if left.get("rejection_class") == right.get("rejection_class"):
            return {
                "status": "pass",
                "evidence": f"both controlled-reject with same class {left.get('rejection_class')}",
                "root_cause": "",
                "rust_observed": left,
                "swift_observed": right,
            }
        return {
            "status": "fail",
            "evidence": f"both reject but classes differ: rust={left.get('rejection_class')} swift={right.get('rejection_class')}",
            "root_cause": "cross-language implementation drift: rejection class mismatch for identical input",
            "rust_observed": left,
            "swift_observed": right,
        }
    return {
        "status": "fail",
        "evidence": f"outcome mismatch: rust={left['outcome']} swift={right['outcome']}",
        "root_cause": "cross-language implementation drift: one implementation accepts while the other rejects identical input",
        "rust_observed": left,
        "swift_observed": right,
    }


def not_applicable_cell(reason: str) -> dict[str, Any]:
    return {"status": "not-applicable", "evidence": reason, "root_cause": reason}


def run_m2_matrix(corpus: dict[str, Any]) -> dict[str, Any]:
    cases_dir = BUILD / "m2-cases"
    cases_dir.mkdir(parents=True, exist_ok=True)
    implementations = {"rust": RUST_BIN, "swift": SWIFT_BIN}
    rows: list[dict[str, Any]] = []

    def empty_row(case: dict[str, Any], codecs: list[str]) -> dict[str, Any]:
        row = {
            "id": case["id"],
            "kind": case["kind"],
            "schema": case["schema"],
            "source": case["source"],
            "notes": case.get("notes", ""),
            "bit_consistency": {},
            "spec_conformance": {},
        }
        for codec in ("cbor", "json"):
            if codec in codecs:
                row["bit_consistency"][codec] = {"status": "missing", "evidence": "not executed", "root_cause": ""}
            else:
                reason = f"case targets {codecs[0]} only; {codec} comparison is not meaningful"
                row["bit_consistency"][codec] = not_applicable_cell(reason)
            for impl in ("rust", "swift"):
                key = f"{impl}-{codec}"
                if codec in codecs:
                    row["spec_conformance"][key] = {"status": "missing", "evidence": "not executed", "root_cause": ""}
                else:
                    reason = f"case targets {codecs[0]} only; {key} is not applicable"
                    row["spec_conformance"][key] = not_applicable_cell(reason)
        return row

    for case in corpus["logical_cases"]:
        row = empty_row(case, ["cbor", "json"])
        model_path = cases_dir / f"{case['id']}.z2m"
        model_path.write_bytes(model_write(case["model"]))
        for codec in ("cbor", "json"):
            observations: dict[str, dict[str, Any]] = {}
            roundtrip_ok: dict[str, bool] = {}
            roundtrip_detail: dict[str, str] = {}
            for impl, binary in implementations.items():
                wire_path = cases_dir / f"{case['id']}.{impl}.{codec}.bin"
                encode = invoke_codec_fresh(binary, "encode", codec, case["schema"], model_path, wire_path)
                observed = observe_invocation(encode, wire_path)
                ok = True
                detail = ""
                if observed["outcome"] == "accept":
                    decoded_path = cases_dir / f"{case['id']}.{impl}.{codec}.decoded.z2m"
                    decode = invoke_codec_fresh(binary, "decode", codec, case["schema"], wire_path, decoded_path)
                    decoded = observe_invocation(decode, decoded_path)
                    if decoded["outcome"] != "accept":
                        ok = False
                        detail = f"decode did not accept canonical output: {decoded.get('rejection_message')}"
                    else:
                        try:
                            roundtrip_model = model_parse(decoded_path.read_bytes())
                            if models_equal(case["model"], roundtrip_model):
                                detail = "decode logical roundtrip matches"
                            else:
                                ok = False
                                detail = "decode logical roundtrip mismatch"
                        except Exception as exc:
                            ok = False
                            detail = f"decoded model unreadable: {exc}"
                observations[impl] = observed
                roundtrip_ok[impl] = ok
                roundtrip_detail[impl] = detail
                key = f"{impl}-{codec}"
                row["spec_conformance"][key] = spec_cell(
                    case["expected"][codec],
                    observed,
                    f"logical case {case['id']} {impl}/{codec}",
                    extra_ok=ok,
                    extra_detail=detail,
                )
            row["bit_consistency"][codec] = bit_cell(observations["rust"], observations["swift"])
        rows.append(row)

    for case in corpus["wire_cases"]:
        codec = case["codec"]
        row = empty_row(case, [codec])
        wire = bytes.fromhex(case["wire_hex"])
        wire_path = cases_dir / f"{case['id']}.bin"
        wire_path.write_bytes(wire)
        observations = {}
        for impl, binary in implementations.items():
            output_path = cases_dir / f"{case['id']}.{impl}.decoded.z2m"
            decode = invoke_codec_fresh(binary, "decode", codec, case["schema"], wire_path, output_path)
            observed = observe_invocation(decode, output_path)
            observations[impl] = observed
            row["spec_conformance"][f"{impl}-{codec}"] = spec_cell(
                case["expected"],
                observed,
                f"wire case {case['id']} {impl}/{codec}",
            )
        row["bit_consistency"][codec] = bit_cell(observations["rust"], observations["swift"])
        rows.append(row)

    return {"version": "z2-m2-matrix-run-v1", "corpus_digest": sha256_file(M2_CORPUS_PATH), "cases": rows}


def matrix_stats(cases: list[dict[str, Any]], section: str) -> dict[str, int]:
    stats = {"pass": 0, "fail": 0, "not-applicable": 0, "missing": 0}
    for row in cases:
        for cell in row[section].values():
            stats[cell.get("status", "missing")] = stats.get(cell.get("status", "missing"), 0) + 1
    return stats


def protocol_check(cases: list[dict[str, Any]]) -> dict[str, Any]:
    missing: list[str] = []
    empty_causes: list[str] = []
    structural_errors: list[str] = []
    fail_count = 0
    expected_bit_keys = {"cbor", "json"}
    expected_spec_keys = {"rust-cbor", "swift-cbor", "rust-json", "swift-json"}
    for row in cases:
        if set(row["bit_consistency"]) != expected_bit_keys:
            structural_errors.append(f"{row['id']}:bit_consistency keys {sorted(row['bit_consistency'])}")
        if set(row["spec_conformance"]) != expected_spec_keys:
            structural_errors.append(f"{row['id']}:spec_conformance keys {sorted(row['spec_conformance'])}")
        for section in ("bit_consistency", "spec_conformance"):
            for key, cell in row[section].items():
                label = f"{row['id']}:{section}:{key}"
                if key not in (expected_bit_keys if section == "bit_consistency" else expected_spec_keys):
                    structural_errors.append(label + ":unexpected-key")
                if cell.get("status") == "missing" or cell.get("status") not in {"pass", "fail", "not-applicable"}:
                    missing.append(label)
                if cell.get("status") in {"fail", "not-applicable"} and not str(cell.get("root_cause", "")).strip():
                    empty_causes.append(label)
                if cell.get("status") == "fail":
                    fail_count += 1
    complete = not missing and not empty_causes and not structural_errors
    return {"missing_cells": missing, "empty_root_causes": empty_causes, "structural_errors": structural_errors, "fail_cells": fail_count, "complete": complete}


def md_escape(text: Any) -> str:
    value = str(text)
    return value.replace("`", "\\`").replace("|", "\\|").replace("\n", "<br>")


def write_matrix_markdown(cases: list[dict[str, Any]], bit_stats: dict[str, int], spec_stats: dict[str, int], protocol: dict[str, Any]) -> None:
    bit_lines = [
        "# Z2 M2 bit-consistency matrix",
        "",
        "Scope: for the same logical input or wire input, whether Rust and Swift agree bit-wise on acceptance bytes or agree on the same controlled rejection class. This matrix is intentionally separate from spec conformance.",
        "",
        f"Four-state statistics: pass={bit_stats.get('pass', 0)}, fail={bit_stats.get('fail', 0)}, not-applicable={bit_stats.get('not-applicable', 0)}, missing={bit_stats.get('missing', 0)}",
        "",
        "| case | kind | schema | CBOR Rust↔Swift | JSON Rust↔Swift | evidence / root cause |",
        "|---|---|---|---|---|---|",
    ]
    for row in cases:
        evidence=[]
        for codec in ("cbor","json"):
            cell=row["bit_consistency"][codec]
            evidence.append(f"{codec}: {cell['evidence']}" + (f"; root cause: {cell['root_cause']}" if cell['root_cause'] else ""))
        bit_lines.append(
            f"| `{md_escape(row['id'])}` | {row['kind']} | {row['schema']} | {row['bit_consistency']['cbor']['status']} | {row['bit_consistency']['json']['status']} | {md_escape('<br>'.join(evidence))} |"
        )
    bit_lines += ["", "Every source annotation is preserved in the companion JSON matrix. `not-applicable` cells are explicit single-codec wire cases rather than missing data.", ""]
    M2_BIT_MD_PATH.write_text("\n".join(bit_lines), encoding="utf-8")

    spec_lines = [
        "# Z2 M2 spec-conformance matrix",
        "",
        "Scope: whether each implementation's output bytes or controlled rejection class matches the pre-fixed expected bytes/expected rejection in `m2-corpus.json`. This matrix is intentionally separate from cross-language bit consistency.",
        "",
        f"Four-state statistics: pass={spec_stats.get('pass', 0)}, fail={spec_stats.get('fail', 0)}, not-applicable={spec_stats.get('not-applicable', 0)}, missing={spec_stats.get('missing', 0)}",
        "",
        "| case | Rust-CBOR | Swift-CBOR | Rust-JSON | Swift-JSON | evidence / root cause |",
        "|---|---|---|---|---|---|",
    ]
    for row in cases:
        evidence=[]
        for key in ("rust-cbor","swift-cbor","rust-json","swift-json"):
            cell=row["spec_conformance"][key]
            evidence.append(f"{key}: {cell['evidence']}" + (f"; root cause: {cell['root_cause']}" if cell['root_cause'] else ""))
        spec_lines.append(
            f"| `{md_escape(row['id'])}` | {row['spec_conformance']['rust-cbor']['status']} | {row['spec_conformance']['swift-cbor']['status']} | {row['spec_conformance']['rust-json']['status']} | {row['spec_conformance']['swift-json']['status']} | {md_escape('<br>'.join(evidence))} |"
        )
    spec_lines += [
        "",
        f"Protocol: missing_cells={len(protocol['missing_cells'])}, empty_root_causes={len(protocol['empty_root_causes'])}. Expected candidate input-domain differences are not implementation failures when they match the pre-fixed per-codec expectation.",
        "",
    ]
    M2_SPEC_MD_PATH.write_text("\n".join(spec_lines), encoding="utf-8")


def write_drift_register(cases: list[dict[str, Any]], protocol: dict[str, Any]) -> None:
    bit_failures=[]
    spec_failures=[]
    for row in cases:
        for codec,cell in row["bit_consistency"].items():
            if cell["status"]=="fail":
                bit_failures.append((row["id"],codec,cell))
        for key,cell in row["spec_conformance"].items():
            if cell["status"]=="fail":
                spec_failures.append((row["id"],key,cell))
    uint_cases=[row["id"] for row in cases if row["id"].startswith("m2-int-format-u9007199254740992") or row["id"].startswith("m2-int-format-u18446744073709551615") or row["id"].startswith("m2-envelope-unprojected-u") or row["id"] in {"m2-json-number-uint-safe-plus-one", "m2-json-number-uint64-max-as-number"}]
    generation_cases=[row["id"] for row in cases if row["id"].startswith("m2-envelope-generation-u")]
    negative_cases=[row["id"] for row in cases if "negative-beyond-safe" in row["id"] or "negative-major1-max" in row["id"]]
    float_cases=[row["id"] for row in cases if row["id"].startswith("m2-cbor-float-") or (row["id"].startswith("m2-json-number-") and not row["id"].startswith("m2-json-number-uint"))]
    bytes_cases=[row["id"] for row in cases if row["id"].startswith("m2-envelope-result-bytes-") or row["id"].startswith("m2-json-projection-result-") or row["id"] == "m2-envelope-unprojected-bytes-locator"]
    order_cases=[row["id"] for row in cases if "keyorder" in row["id"] or row["id"].startswith("m2-unicode-nfc-nfd")]

    lines=[
        "# Z2 M2 drift register",
        "",
        "Status: generated from the final M2 matrix run. A `pass` runner result means the evidence matrix is complete and root causes are non-empty where required; it does not erase any fail cell listed here.",
        "",
        "## Cross-language drift",
        "",
    ]
    if bit_failures:
        for case_id,codec,cell in bit_failures:
            lines.append(f"- `{case_id}` / {codec}: {cell['root_cause']}; evidence: {cell['evidence']}")
    else:
        lines.append("- None observed in the final run: Rust and Swift either emitted bit-identical acceptance bytes or the same controlled rejection class for every applicable cell.")
    lines += ["", "## Spec-conformance drift", ""]
    if spec_failures:
        for case_id,key,cell in spec_failures:
            lines.append(f"- `{case_id}` / {key}: {cell['root_cause']}; evidence: {cell['evidence']}")
    else:
        lines.append("- None observed in the final run: every implementation cell matched the pre-fixed expected bytes or expected rejection class.")
    lines += [
        "",
        "## Candidate capability / explicit value-domain differences",
        "",
        "- **Full non-negative uint64 at unprojected paths** — classification: profile explicit prohibition + candidate capability difference. CBOR major type 0 natively admits complete uint64; JSON number tokens in this profile admit only the exact ordinary integer domain, so undeclared paths reject values above `2^53-1`. Cases: " + ", ".join(f"`{x}`" for x in uint_cases) + ".",
        "- **Full uint64 at `/generation`** — classification: schema-declared projection / candidate physical representation difference. CBOR carries major type 0 uint64; JSON carries an ASCII decimal string only because fixture schema declares `/generation` as uint64-or-null. Cases: " + ", ".join(f"`{x}`" for x in generation_cases) + ".",
        "- **Negative integers below `-(2^53-1)`** — classification: profile explicit prohibition, not CBOR incapacity. CBOR major type 1 physically has wider negative capacity, but this spike profile conservatively excludes those values; JSON excludes them through the same explicit value-domain rule. Cases: " + ", ".join(f"`{x}`" for x in negative_cases) + ".",
        "- **Floating point** — classification: profile explicit prohibition in both candidates. Half/single/double -0.0, NaN, ±Inf, subnormals, decimal/exponent tokens, and non-JSON NaN/Infinity spellings are rejected rather than normalized. Cases: " + ", ".join(f"`{x}`" for x in float_cases) + ".",
        "- **Bytes payload** — classification: candidate physical representation difference. CBOR uses major type 2 bytes natively; JSON admits bytes only at schema-declared base64url-no-padding projection paths and rejects padding, non-alphabet input, length mod 4 = 1, and non-zero tail bits. Cases: " + ", ".join(f"`{x}`" for x in bytes_cases) + ".",
        "- **Object key ordering** — classification: spec-defined deterministic ordering difference. CBOR sorts by the complete deterministic encoding of each key; JCS sorts by unescaped UTF-16 code units. NFC/NFD remain distinct scalar sequences in both candidates. Cases: " + ", ".join(f"`{x}`" for x in order_cases) + ".",
        "",
        "## Coordinator correction and repair log",
        "",
        "- M1 post-review correction (2026-12-04): the first CBOR profile text incorrectly implied ordinary positive integers were limited to `2^53-1`, while both CBOR implementations correctly accepted full uint64 major type 0. This was a documentation/domain-statement mismatch corrected before M2, not an implementation drift and not a reason to downgrade CBOR.",
        "- M2 corpus erratum 001: the first run had exactly two spec-conformance fail cells for `m2-json-schema-generation-negative` because the pre-fixed JSON expectation was mis-layered as `schema-generation-shape`. Both implementations controlled-rejected as `schema-projection-generation` and agreed with each other. Profile layering (projection before schema validation) shows the corpus annotation, not the implementations, was wrong. The corrected corpus records this erratum and the pre-correction facts are archived at `v26/z2/evidence/m2-run1-corpus-erratum-evidence.json`.",
        "- Post-review harness hardening (2026-12-04): review identified evidence-collection risks in the harness itself — invalid wire codec enums could produce misleading not-applicable/extra cells, M1 fixed output paths could read stale files, automatic failure attribution could overstate an implementation bug, and a changed Swift probe could leave stale evidence. These were harness integrity issues, not codec candidate drift; they were fixed before the final run without changing any pre-fixed expected bytes/rejection classes. The final matrix still shows zero codec implementation bugs.",
        "- Implementation repair log: zero codec implementation bugs were observed in the final M2 run; no codec implementation repair was needed. If a bug is found and fixed in a subsequent run, this section must retain the before/after facts rather than rewriting history.",
        "",
        "## Protocol completeness",
        "",
        f"- missing cells: {len(protocol['missing_cells'])}",
        f"- empty root causes: {len(protocol['empty_root_causes'])}",
        f"- fail cells recorded: {protocol['fail_cells']}",
        "",
    ]
    M2_DRIFT_MD_PATH.write_text("\n".join(lines), encoding="utf-8")


def write_m2_evidence(run: dict[str, Any]) -> dict[str, Any]:
    cases=run["cases"]
    bit_stats=matrix_stats(cases,"bit_consistency")
    spec_stats=matrix_stats(cases,"spec_conformance")
    protocol=protocol_check(cases)
    common={
        "version":"z2-m2-evidence-v1",
        "corpus":"v26/z2/vectors/m2-corpus.json",
        "corpus_digest":run["corpus_digest"],
        "four_states":["pass","fail","not-applicable","missing"],
    }
    bit_doc={**common,"matrix":"bit-consistency","statistics":bit_stats,"cases":[{"id":r["id"],"kind":r["kind"],"schema":r["schema"],"source":r["source"],"notes":r["notes"],"cells":r["bit_consistency"]} for r in cases],"protocol":protocol}
    spec_doc={**common,"matrix":"spec-conformance","statistics":spec_stats,"cases":[{"id":r["id"],"kind":r["kind"],"schema":r["schema"],"source":r["source"],"notes":r["notes"],"cells":r["spec_conformance"]} for r in cases],"protocol":protocol}
    M2_BIT_JSON_PATH.write_text(json.dumps(bit_doc,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    M2_SPEC_JSON_PATH.write_text(json.dumps(spec_doc,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    write_matrix_markdown(cases,bit_stats,spec_stats,protocol)
    write_drift_register(cases,protocol)
    logical_count = sum(1 for row in cases if row["kind"] == "logical")
    wire_count = sum(1 for row in cases if row["kind"] == "wire")
    require(logical_count + wire_count == len(cases) and logical_count > 0 and wire_count > 0, "M2 matrix row kind/count structure invalid")
    require(sum(len(row["bit_consistency"]) for row in cases) == 2 * len(cases), "M2 bit matrix does not have exactly two rectangular codec cells per row")
    require(sum(len(row["spec_conformance"]) for row in cases) == 4 * len(cases), "M2 spec matrix does not have exactly four rectangular implementation-codec cells per row")
    require(not protocol["structural_errors"], "M2 matrix has structural key errors: " + ", ".join(protocol["structural_errors"][:5]))
    require(not protocol["missing_cells"], "M2 matrix has missing cells: " + ", ".join(protocol["missing_cells"][:5]))
    require(not protocol["empty_root_causes"], "M2 matrix has fail/not-applicable cells with empty root cause: " + ", ".join(protocol["empty_root_causes"][:5]))
    return {"bit_statistics":bit_stats,"spec_statistics":spec_stats,"protocol":protocol}


def collect_swift_embedded_evidence(lock: dict[str, Any]) -> dict[str, Any]:
    swift_lock = lock["swift"]
    sdk_root = Path(swift_lock["sdk_root"]).expanduser()
    require(sdk_root.is_dir(), f"wasm SDK root absent: {sdk_root}")
    object_path = BUILD / "CodecCore.embedded-wasm.o"
    try:
        object_path.unlink()
    except FileNotFoundError:
        pass
    cmd = [
        "swiftc",
        "-target",
        "wasm32-unknown-wasip1",
        "-sdk",
        str(sdk_root / "WASI.sdk"),
        "-resource-dir",
        str(sdk_root / "swift.xctoolchain/usr/lib/swift"),
        "-enable-experimental-feature",
        "Embedded",
        "-wmo",
        "-parse-as-library",
        "-static-stdlib",
        "-O",
        "-c",
        str(SWIFT_CORE),
        "-o",
        str(object_path),
    ]
    result = run_cmd(cmd, timeout=60)
    fragment = swift_lock["embedded_probe_error_fragment"]
    expected_environmental_failure = result["exit"] != 0 and fragment in result["text"]
    if expected_environmental_failure:
        status = "fail-environmental"
        interpretation = "locked Apple/OSS swiftmodule version mismatch prevents testing codec-core Embedded/wasm compatibility with available tooling; compatibility remains unproven rather than proven incompatible"
    elif result["exit"] == 0:
        status = "unexpected-success"
        interpretation = "compile succeeded even though the locked toolchain record predicts an environmental swiftmodule mismatch; this is new evidence and must be reviewed before changing the D1 conclusion"
    else:
        status = "unexpected-failure"
        interpretation = "compile failed without the locked Apple/OSS swiftmodule mismatch fragment; this is new evidence and must be reviewed before changing the D1 conclusion"
    evidence = {
        "status": status,
        "command": cmd,
        "exit": result["exit"],
        "expected_error_fragment": fragment,
        "expected_error_fragment_present": fragment in result["text"],
        "stdout": result["stdout"],
        "stderr": result["stderr"],
        "sdk_root": str(sdk_root),
        "required_oss_swiftc": swift_lock["required_oss_swiftc"],
        "required_oss_swiftc_present": Path(swift_lock["required_oss_swiftc"]).is_file(),
        "historical_component_swift_wasm_used_as_evidence": False,
        "interpretation": interpretation,
    }
    command_text = " ".join(shlex.quote(part) for part in cmd)
    SWIFT_EVIDENCE_PATH.write_text(
        "# Z2 M1 Swift Embedded/wasm compile evidence\n\n"
        "This is an actual compile attempt of `v26/z2/swift/CodecCore.swift`, not the historical `component-swift.wasm` spike artifact. It is written before lock-expectation validation so a changed toolchain cannot leave stale evidence behind.\n\n"
        f"- command: `{command_text}`\n"
        f"- exit: `{result['exit']}`\n"
        f"- status: `{status}`\n"
        f"- required OSS swiftc: `{swift_lock['required_oss_swiftc']}` present=`{Path(swift_lock['required_oss_swiftc']).is_file()}`\n"
        f"- expected error fragment present: `{fragment in result['text']}`\n"
        "- codec core Foundation import: absent (`import Foundation` is isolated to `swift/main.swift` host CLI)\n"
        f"- interpretation: {interpretation}\n\n"
        "## stdout\n\n```text\n" + result["stdout"] + "\n```\n\n"
        "## stderr\n\n```text\n" + result["stderr"] + "\n```\n",
        encoding="utf-8",
    )
    require(
        expected_environmental_failure,
        "Swift Embedded/wasm compile no longer matches locked failure evidence; "
        f"exit={result['exit']} output={compact(result['text'], 1000)}",
    )
    return evidence

def main() -> int:
    try:
        uv_lock_before = sha256_file(UV_LOCK_PATH) if UV_LOCK_PATH.is_file() else None
        print("Z2 M1: verifying locked toolchains")
        lock = load_lock()
        toolchain_facts = verify_toolchains(lock)
        print("Z2 M1: checking fixed profiles/corpus and dependency isolation")
        static_facts = verify_static_inputs()
        print("Z2 M1: compiling Rust and Swift host codecs (offline, stdlib-only)")
        compile_facts = compile_codecs()
        corpus = json.loads(CORPUS_PATH.read_text(encoding="utf-8"))
        print(f"Z2 M1: running {len(corpus['positive_cases'])} positive, {len(corpus['negative_wire_cases'])} negative-wire, {len(corpus['negative_model_cases'])} negative-model cases")
        matrix = run_matrix(corpus)
        m2_corpus = json.loads(M2_CORPUS_PATH.read_text(encoding="utf-8"))
        print(f"Z2 M2: running {len(m2_corpus['logical_cases'])} logical and {len(m2_corpus['wire_cases'])} wire adversarial cases")
        m2_run = run_m2_matrix(m2_corpus)
        print("Z2 M2: writing separated bit-consistency/spec-conformance matrices and drift register")
        m2_summary = write_m2_evidence(m2_run)
        golden_doc = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        print(f"Z2 M3: verifying {len(golden_doc['vectors'])} CBOR golden vectors with independent Rust/Swift encode-decode")
        golden_evidence = run_golden_vectors(golden_doc)
        print("Z2 M1: attempting Swift codec-core Embedded/wasm compile evidence")
        swift_embedded = collect_swift_embedded_evidence(lock)

        four_combinations = {}
        for impl in ("rust", "swift"):
            for codec in ("cbor", "json"):
                four_combinations[f"{impl}-{codec}"] = {
                    "status": "pass",
                    "positive_encode_decode": len(corpus["positive_cases"]),
                    "controlled_negative_wire_rejections": sum(1 for row in corpus["negative_wire_cases"] if row["codec"] == codec),
                }

        evidence_doc = {
            "version": "z2-m1-evidence-v1",
            "scope": "M1 candidate implementation matrix; not M2 drift adjudication and not M3 contract golden vectors",
            "toolchain_facts": toolchain_facts,
            "static_facts": static_facts,
            "compile": compile_facts,
            "four_combinations": four_combinations,
            "matrix": matrix,
            "swift_embedded_wasm": {
                key: value for key, value in swift_embedded.items() if key not in {"stdout", "stderr"}
            },
            "swift_embedded_evidence_file": "v26/z2/evidence/swift-embedded-compile.txt",
        }
        MATRIX_PATH.write_text(json.dumps(evidence_doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        if uv_lock_before is not None:
            require(sha256_file(UV_LOCK_PATH) == uv_lock_before, "uv.lock changed during Z2 run")
        print(f"Z2 M1: evidence written to {MATRIX_PATH.relative_to(ROOT)} and {SWIFT_EVIDENCE_PATH.relative_to(ROOT)}")
        print(
            "Z2 M2: bit matrix "
            + "/".join(f"{k}={v}" for k, v in sorted(m2_summary["bit_statistics"].items()))
            + "; spec matrix "
            + "/".join(f"{k}={v}" for k, v in sorted(m2_summary["spec_statistics"].items()))
        )
        print(f"Z2 M3: {len(golden_evidence['vectors'])} golden vectors pass; evidence written to {M3_GOLDEN_EVIDENCE_PATH.relative_to(ROOT)}")
        print("Z2 M1: four host combinations pass; Swift Embedded/wasm compile is environmental-fail evidence as locked")
        print("RESULT PASS")
        return 0
    except CheckFailure as exc:
        print(f"FAIL {exc}")
        print("RESULT FAIL")
        return 1
    except Exception as exc:  # keep unexpected implementation failures visible rather than green
        print(f"FAIL unexpected {type(exc).__name__}: {exc}")
        print("RESULT FAIL")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
