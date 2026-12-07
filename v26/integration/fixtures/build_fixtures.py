#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path, PurePosixPath
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path("v26/integration/fixtures")
FIXTURES_ABS = ROOT / FIXTURES
ARTIFACT_REL = FIXTURES / "artifacts" / "freshness-c17-linear-memory"
ARTIFACT_ABS = ROOT / ARTIFACT_REL
BODY_REL = FIXTURES / "bodies" / "freshness.c"
GLUE_REL = Path("v26/w6/bodies/c17/glue.c")
WIT_REL = Path("v26/contracts/wit/fiber.wit")
EXPECTED_ABI_REL = Path("v26/w6/abi/expected_abi.json")
W6_IDENTITIES_REL = Path("v26/w6/fixtures/identities.json")
W6_MANIFEST_REL = Path("v26/w6/fixtures/manifest.json")
W6_CWASM_COMPILE_REL = Path("v26/w6/host/target/debug/w6_cwasm_compile")
W6_HOST_REL = Path("v26/w6/host/target/debug/w6_host")
REGISTRY_REL = FIXTURES / "registry.json"

CLANG = Path("/opt/homebrew/opt/llvm/bin/clang")
WASM_LD = Path("/opt/homebrew/bin/wasm-ld")
WASM_TOOLS = Path("/opt/homebrew/bin/wasm-tools")
EXPECTED_VERSIONS = {
    "clang": (CLANG, "Homebrew clang version 23.1.6"),
    "wasm-ld": (WASM_LD, "Homebrew LLD 23.1.6"),
    "wasm-tools": (WASM_TOOLS, "wasm-tools 1.263.0"),
}

COMMON_COMPILE_FLAGS = [
    "--target=wasm32-unknown-unknown",
    "-x",
    "c",
    "-std=c17",
    "-O2",
    "-ffreestanding",
    "-nostdlib",
    "-fno-stack-protector",
    "-g0",
    f"-ffile-prefix-map={ROOT}=.",
    "-Wall",
    "-Wextra",
    "-Werror",
]
LINK_FLAGS = [
    "--no-entry",
    "--export-memory=cm32p2_memory",
    "--strip-all",
    "--initial-heap=16777216",
]
FIXTURE_ID = "freshness-c17-linear-memory"
ABI_VERSION = "w6-pgagent-fiber-step-result-v1"
PROFILE = "standard32/cm32p2"
SOURCE_DIGEST_DOMAIN = b"v26-w6-spike-source-digest-v1\0"
ARTIFACT_DIGEST_DOMAIN = b"v26-w6-spike-artifact-digest-v1\0"
APPROVAL_UUID_DOMAIN = "v26-w6-spike-approval-id-v1"
ATTESTATION_UUID_DOMAIN = "v26-w6-spike-attestation-id-v1"
MEASURE_INPUT_HEX = "6d"
TRAP_INPUT_HEX = "74"
INITIAL_MEASURE_OUTPUT_HEX = "4652533100000000577ec151010100006d"

W6_POSITIVES = {
    "c17-positive": {
        "case_kind": "w6_positive_c17",
        "matrix_rows": ["P01", "P03", "P04", "P05", "P06", "P07", "P08", "P09", "P10", "P16", "B07"],
        "note": "existing C17 positive; 496-byte input yields 512 output bytes because the body returns 16 + input.len() bytes",
    },
    "cpp20-positive": {
        "case_kind": "w6_positive_cpp20",
        "matrix_rows": ["P02"],
        "note": "existing C++20 positive; shared LLVM/Clang family evidence only",
    },
}
W6_NEGATIVES = {
    "V01": ("component_surface_validate", "missing_step_export", ["L06"], "component export name STEP leaves required step missing"),
    "V02": ("component_surface_validate", "unknown_export", ["L06"], "extra component export step2"),
    "V03": ("component_surface_validate", "param_name", ["L07"], "wrong parameter name"),
    "V04": ("component_surface_validate", "param_type", ["L07"], "wrong parameter element type"),
    "V05": ("core_abi_inspect", "core_export_kind_or_type_mismatch", ["L07"], "mandatory core signature consequence of an added parameter"),
    "V06": ("component_surface_validate", "result_ok_type", ["L07"], "wrong result ok type"),
    "V07": ("component_surface_validate", "result_err_type", ["L07"], "wrong result error type"),
    "V10": ("component_surface_validate", "result_shape", ["L07"], "older non-result W2 shape"),
    "V11": ("component_byte_parse", "step_async", ["L07"], "async export parser negative with null cwasm coordinate"),
    "V12": ("component_surface_validate", "nonzero_imports", ["L05"], "one WASI-profile component import"),
    "V13": ("descriptor_check", "abi_version_mismatch", ["L11"], "descriptor ABI mismatch"),
    "V14": ("component_byte_parse", "not_a_component", ["L03"], "core module bytes presented as a component with null cwasm coordinate"),
    "XP01": ("core_abi_inspect", "legacy_export", ["L06"], "legacy core export names"),
}


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_json_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return sha256_bytes(canonical_json_bytes(value))


def file_entry(path: Path) -> dict[str, Any]:
    return {"path": rel(path), "sha256": sha256_file(path), "size_bytes": path.stat().st_size}


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(canonical_json_bytes(value))


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def deterministic_uuid(domain: str, parts: list[str]) -> str:
    preimage = domain.encode("utf-8") + b"\0" + b"\0".join(part.encode("utf-8") for part in parts)
    digest = bytearray(hashlib.sha256(preimage).digest()[:16])
    digest[6] = (digest[6] & 0x0F) | 0x50
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))


def expected_uuid_pair(record: dict[str, Any]) -> tuple[str, str]:
    frontend = record["frontend"]
    approval_parts = [
        "approval",
        record["fixture_id"],
        record["artifact_role"],
        frontend["lang"],
        frontend["driver"],
        frontend["driver_version"],
        frontend["flags_sha256"],
        record["source_digest"],
        record["descriptor_digest"],
        record["component_sha256"],
        record["cwasm_digest"] if record["cwasm_digest"] is not None else "<null>",
        record["presentation_lane"],
        record["source_lane"],
    ]
    attestation_parts = [
        "attestation",
        record["fixture_id"],
        record["artifact_digest"],
        record["expected_runtime_result"],
        record["abi_version"],
        record["profile"],
    ]
    return deterministic_uuid(APPROVAL_UUID_DOMAIN, approval_parts), deterministic_uuid(ATTESTATION_UUID_DOMAIN, attestation_parts)


def derive_artifact_digest(source_digest: str, descriptor_digest: str, role: str) -> str:
    return sha256_bytes(
        ARTIFACT_DIGEST_DOMAIN
        + bytes.fromhex(source_digest)
        + b"\0"
        + bytes.fromhex(descriptor_digest)
        + b"\0"
        + role.encode("utf-8")
    )


def derive_source_digest(source_coordinate: dict[str, Any]) -> str:
    return sha256_bytes(SOURCE_DIGEST_DOMAIN + canonical_json_bytes(source_coordinate))


def child_env(scratch: Path) -> dict[str, str]:
    tmp = scratch / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    return {"LC_ALL": "C", "PATH": "/opt/homebrew/bin:/usr/bin:/bin", "TMPDIR": str(tmp)}


def run_cmd(records: list[dict[str, Any]], command_id: str, argv: list[str], env: dict[str, str], stdout_path: Path | None = None, stderr_path: Path | None = None, timeout: int = 30) -> dict[str, Any]:
    proc = subprocess.run(argv, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)
    if stdout_path is not None:
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        stdout_path.write_bytes(proc.stdout)
    if stderr_path is not None:
        stderr_path.parent.mkdir(parents=True, exist_ok=True)
        stderr_path.write_bytes(proc.stderr)
    record = {
        "id": command_id,
        "argv": argv,
        "cwd": ".",
        "exit_code": proc.returncode,
        "stdout_sha256": sha256_bytes(proc.stdout),
        "stderr_sha256": sha256_bytes(proc.stderr),
    }
    records.append(record)
    if proc.returncode != 0:
        raise RuntimeError(f"{command_id} exited {proc.returncode}: {proc.stderr.decode('utf-8', errors='replace')[:500]}")
    return record


def tool_provenance(records: list[dict[str, Any]], env: dict[str, str]) -> dict[str, Any]:
    tools: dict[str, Any] = {}
    for name, (path, expected) in EXPECTED_VERSIONS.items():
        if not path.is_file():
            raise RuntimeError(f"required offline tool missing: {path}")
        proc = subprocess.run([str(path), "--version"], cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"{name} --version exited {proc.returncode}")
        first = proc.stdout.decode("utf-8", errors="replace").splitlines()[0]
        if first != expected and not first.startswith(expected + " "):
            raise RuntimeError(f"{name} version mismatch: {first!r}")
        records.append({"id": f"tool-version.{name}", "argv": [str(path), "--version"], "cwd": ".", "exit_code": proc.returncode, "stdout_sha256": sha256_bytes(proc.stdout), "stderr_sha256": sha256_bytes(proc.stderr)})
        tools[name] = {
            "exact_version_observed": True,
            "expected_version_first_line": expected,
            "executable_sha256": sha256_file(path),
            "path_redacted": "<abs-path>",
            "path_sha256": sha256_bytes(str(path).encode("utf-8")),
            "resolved_executable_sha256": sha256_file(path.resolve()),
            "resolved_path_redacted": "<abs-path>",
            "resolved_path_sha256": sha256_bytes(str(path.resolve()).encode("utf-8")),
            "version_first_line": first,
            "version_stderr_sha256": sha256_bytes(proc.stderr),
            "version_stdout_sha256": sha256_bytes(proc.stdout),
        }
    compiler = ROOT / W6_CWASM_COMPILE_REL
    if not compiler.is_file():
        raise RuntimeError(f"W6 cwasm compiler missing: {W6_CWASM_COMPILE_REL}")
    tools["w6_cwasm_compile"] = {
        "exact_version_observed": False,
        "executable_sha256": sha256_file(compiler),
        "path": W6_CWASM_COMPILE_REL.as_posix(),
        "resolved_executable_sha256": sha256_file(compiler.resolve()),
    }
    return tools


def compile_one(records: list[dict[str, Any]], env: dict[str, str], scratch: Path, pass_name: str) -> dict[str, Path]:
    base = scratch / pass_name
    base.mkdir(parents=True, exist_ok=True)
    paths = {
        "glue_object": base / "glue.o",
        "body_object": base / "freshness.o",
        "core": base / "freshness.core.wasm",
        "embedded": base / "freshness.embedded.wasm",
        "component": base / "freshness.component.wasm",
        "core_print": base / "freshness.core.print.txt",
        "component_print": base / "freshness.component.print.txt",
        "component_wit_txt": base / "freshness.component-wit.txt",
        "component_wit_json": base / "freshness.component-wit.json",
    }
    for stem, source, output in [
        ("glue", GLUE_REL, paths["glue_object"]),
        ("body", BODY_REL, paths["body_object"]),
    ]:
        argv = [str(CLANG)] + COMMON_COMPILE_FLAGS + ["-c", source.as_posix(), "-o", rel(output)]
        run_cmd(records, f"freshness.{pass_name}.compile.{stem}", argv, env)
    argv = [str(WASM_LD)] + LINK_FLAGS + [rel(paths["glue_object"]), rel(paths["body_object"]), "-o", rel(paths["core"])]
    run_cmd(records, f"freshness.{pass_name}.link.core", argv, env)
    steps = [
        ("validate.core", [str(WASM_TOOLS), "validate", rel(paths["core"])]),
        ("component.embed", [str(WASM_TOOLS), "component", "embed", WIT_REL.as_posix(), rel(paths["core"]), "-o", rel(paths["embedded"])]),
        ("validate.embedded", [str(WASM_TOOLS), "validate", rel(paths["embedded"])]),
        ("component.new", [str(WASM_TOOLS), "component", "new", "--reject-legacy-names", rel(paths["embedded"]), "-o", rel(paths["component"])]),
        ("validate.component", [str(WASM_TOOLS), "validate", rel(paths["component"])]),
    ]
    for step, argv in steps:
        run_cmd(records, f"freshness.{pass_name}.{step}", argv, env)
    run_cmd(records, f"freshness.{pass_name}.print.core", [str(WASM_TOOLS), "print", rel(paths["core"])], env, stdout_path=paths["core_print"])
    run_cmd(records, f"freshness.{pass_name}.print.component", [str(WASM_TOOLS), "print", rel(paths["component"])], env, stdout_path=paths["component_print"])
    run_cmd(records, f"freshness.{pass_name}.component.wit.text", [str(WASM_TOOLS), "component", "wit", rel(paths["component"])], env, stdout_path=paths["component_wit_txt"])
    run_cmd(records, f"freshness.{pass_name}.component.wit.json", [str(WASM_TOOLS), "component", "wit", "--json", rel(paths["component"])], env, stdout_path=paths["component_wit_json"])
    return paths


def compile_cwasm(records: list[dict[str, Any]], env: dict[str, str], component: Path, output: Path, stdout_path: Path | None, stderr_path: Path | None) -> None:
    compiler = ROOT / W6_CWASM_COMPILE_REL
    if not compiler.is_file():
        raise RuntimeError(f"W6 cwasm compiler missing: {W6_CWASM_COMPILE_REL}")
    argv = [W6_CWASM_COMPILE_REL.as_posix(), "--component", rel(component), "--output", rel(output)]
    run_cmd(records, f"freshness.cwasm-compile.{output.parent.name}.{output.name}", argv, env, stdout_path=stdout_path, stderr_path=stderr_path, timeout=60)


def compare_passes(pass1: dict[str, Path], pass2: dict[str, Path]) -> dict[str, Any]:
    rows = {}
    for key in ["glue_object", "body_object", "core", "embedded", "component", "core_print", "component_print", "component_wit_txt", "component_wit_json"]:
        h1 = sha256_file(pass1[key])
        h2 = sha256_file(pass2[key])
        rows[key] = {"pass1_sha256": h1, "pass2_sha256": h2, "byte_equal": h1 == h2}
    return {"all_compared_outputs_byte_equal": all(row["byte_equal"] for row in rows.values()), "items": rows, "schema_version": "v26-integration-freshness-reproducibility-v1"}


def install_bytes(source: Path, target: Path) -> None:
    data = source.read_bytes()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.read_bytes() == data:
            return
        raise RuntimeError(f"refusing to replace differing prebuilt artifact: {rel(target)}")
    target.write_bytes(data)


def freshness_probe_metadata() -> dict[str, Any]:
    initial = bytes.fromhex(INITIAL_MEASURE_OUTPUT_HEX)
    return {
        "schema_version": "v26-integration-freshness-probe-v1",
        "measure_input_hex": MEASURE_INPUT_HEX,
        "trap_input_hex": TRAP_INPUT_HEX,
        "measure_output_length_bytes": len(initial),
        "initial_measure_output_hex": INITIAL_MEASURE_OUTPUT_HEX,
        "initial_measure_output_sha256": sha256_bytes(initial),
        "state_semantics": {
            "counter": {"initial_u32": 0, "little_endian_output_offset": 4, "update": "increment by one after the previous value is copied to output"},
            "sentinel": {"initial_u32_hex": "51c17e57", "little_endian_output_offset": 8, "update": "rotate-left-5 then xor 5a5a5a5a after the previous value is copied to output"},
        },
        "output_layout": {
            "bytes_0_to_3": "ASCII FRS1",
            "bytes_4_to_7": "previous counter, little-endian u32",
            "bytes_8_to_11": "previous sentinel, little-endian u32",
            "byte_12": "command class: 0 unknown, 1 measure, 2 trap",
            "byte_13": "layout version 1",
            "bytes_14_to_15": "zero",
            "bytes_16_forward": "exact input bytes echoed; the one-byte measure input yields a 17-byte output through the stock glue 16+input.len() rule",
        },
        "trap_rule": "the 0x74 one-byte command mutates both slots before executing __builtin_trap",
    }


def build_and_write() -> dict[str, Any]:
    scratch = Path(tempfile.mkdtemp(prefix=".build-scratch-", dir=FIXTURES_ABS))
    records: list[dict[str, Any]] = []
    try:
        env = child_env(scratch)
        tools = tool_provenance(records, env)
        pass1 = compile_one(records, env, scratch, "pass1")
        pass2 = compile_one(records, env, scratch, "pass2")
        repro = compare_passes(pass1, pass2)
        if not repro["all_compared_outputs_byte_equal"]:
            raise RuntimeError("freshness double-build outputs differ")
        scratch_cwasm1 = scratch / "pass1" / "freshness.cwasm"
        scratch_cwasm2 = scratch / "pass2" / "freshness.cwasm"
        compile_cwasm(records, env, pass1["component"], scratch_cwasm1, scratch / "pass1" / "cwasm.stdout.json", scratch / "pass1" / "cwasm.stderr")
        compile_cwasm(records, env, pass2["component"], scratch_cwasm2, scratch / "pass2" / "cwasm.stdout.json", scratch / "pass2" / "cwasm.stderr")
        if scratch_cwasm1.read_bytes() != scratch_cwasm2.read_bytes():
            raise RuntimeError("independent cwasm compilations differ")
        ARTIFACT_ABS.mkdir(parents=True, exist_ok=True)
        for key, name in {
            "core": "freshness.core.wasm",
            "embedded": "freshness.embedded.wasm",
            "component": "freshness.component.wasm",
            "core_print": "freshness.core.print.txt",
            "component_print": "freshness.component.print.txt",
            "component_wit_txt": "freshness.component-wit.txt",
            "component_wit_json": "freshness.component-wit.json",
        }.items():
            install_bytes(pass1[key], ARTIFACT_ABS / name)
        descriptor_bytes = (ROOT / EXPECTED_ABI_REL).read_bytes()
        descriptor_target = ARTIFACT_ABS / "descriptor.json"
        if descriptor_target.exists() and descriptor_target.read_bytes() != descriptor_bytes:
            raise RuntimeError("refusing to replace differing freshness descriptor")
        if not descriptor_target.exists():
            descriptor_target.write_bytes(descriptor_bytes)
        final_cwasm = ARTIFACT_ABS / "freshness.cwasm"
        if final_cwasm.exists():
            if final_cwasm.read_bytes() != scratch_cwasm1.read_bytes():
                raise RuntimeError("prebuilt freshness cwasm differs from reproducible output")
        else:
            compile_cwasm(records, env, ARTIFACT_ABS / "freshness.component.wasm", final_cwasm, ARTIFACT_ABS / "freshness.cwasm-compile.stdout.json", ARTIFACT_ABS / "freshness.cwasm-compile.stderr")
        if not (ARTIFACT_ABS / "freshness.cwasm-compile.stdout.json").exists():
            (ARTIFACT_ABS / "freshness.cwasm-compile.stdout.json").write_bytes((scratch / "pass1" / "cwasm.stdout.json").read_bytes())
        if not (ARTIFACT_ABS / "freshness.cwasm-compile.stderr").exists():
            (ARTIFACT_ABS / "freshness.cwasm-compile.stderr").write_bytes((scratch / "pass1" / "cwasm.stderr").read_bytes())

        repro["committed_component_matches_pass1"] = sha256_file(ARTIFACT_ABS / "freshness.component.wasm") == sha256_file(pass1["component"])
        repro["independent_cwasm_compilations_byte_equal"] = True
        repro["committed_cwasm_sha256"] = sha256_file(final_cwasm)
        repro_path = ARTIFACT_ABS / "reproducibility.json"
        write_json(repro_path, repro)
        toolchain = {
            "schema_version": "v26-integration-freshness-toolchain-v1",
            "boundary": "offline fixture provenance only; no network, installation, or authoritative gate result",
            "contract_wit": file_entry(ROOT / WIT_REL),
            "expected_abi": file_entry(ROOT / EXPECTED_ABI_REL),
            "offline": True,
            "network_used": False,
            "tool_install_or_upgrade": False,
            "tools": tools,
        }
        toolchain_path = ARTIFACT_ABS / "toolchain.json"
        write_json(toolchain_path, toolchain)

        compile_flags_sha256 = canonical_sha256(COMMON_COMPILE_FLAGS)
        link_flags_sha256 = canonical_sha256(LINK_FLAGS)
        frontend = {"lang": "c17", "driver": "clang", "driver_version": "23.1.6", "flags_sha256": compile_flags_sha256}
        probe = freshness_probe_metadata()
        source_coordinate = {
            "schema_version": "w6-source-coordinate-v1",
            "coordinate_kind": "integration-freshness-control",
            "fixture_id": FIXTURE_ID,
            "artifact_role": "control",
            "source_lane": "c17",
            "presentation_lane": "neutral",
            "frontend": frontend,
            "sources": [
                {"role": "body", **file_entry(ROOT / BODY_REL)},
                {"role": "glue", **file_entry(ROOT / GLUE_REL), "read_only_w6_source_reused_unchanged": True},
            ],
            "compile_flags_sha256": compile_flags_sha256,
            "compile_flags_redacted": [item.replace(str(ROOT), "<repo>") for item in COMMON_COMPILE_FLAGS],
            "compile_flags_digest_formula": "sha256(canonical_json_bytes(exact compile flag array)); canonical JSON is UTF-8, sorted keys, no whitespace, trailing LF",
            "link_flags_sha256": link_flags_sha256,
            "link_flags_redacted": LINK_FLAGS,
            "contract_wit": file_entry(ROOT / WIT_REL),
            "build_provenance": {
                "projection_schema_version": "w6-build-provenance-projection-v1",
                "tools": tools,
                "toolchain_json_file": file_entry(toolchain_path),
                "env": {"LC_ALL": "C", "env_allowlist": ["LC_ALL", "PATH", "TMPDIR"]},
                "compile_flags_sha256": compile_flags_sha256,
                "link_flags_sha256": link_flags_sha256,
                "source_artifact_digests": {
                    "core": file_entry(ARTIFACT_ABS / "freshness.core.wasm"),
                    "embedded": file_entry(ARTIFACT_ABS / "freshness.embedded.wasm"),
                    "component": file_entry(ARTIFACT_ABS / "freshness.component.wasm"),
                },
                "reproducibility": {"file": file_entry(repro_path), "all_compared_outputs_byte_equal": True, "double_build_byte_equal": True},
                "safety_facts": {"component_new_reject_legacy_names_used": True, "allow_undefined_used": False},
                "mutable_build_provenance_file_digest_is_source_input": False,
            },
            "cwasm_provenance": {"path": rel(final_cwasm), "sha256": sha256_file(final_cwasm), "double_compile_byte_equal": True},
            "integration_freshness_probe": probe,
        }
        source_coordinate_path = ARTIFACT_ABS / "source-coordinate.json"
        write_json(source_coordinate_path, source_coordinate)
        source_digest = derive_source_digest(source_coordinate)
        descriptor = load_json(ARTIFACT_ABS / "descriptor.json")
        descriptor_digest = canonical_sha256(descriptor)
        component_sha256 = sha256_file(ARTIFACT_ABS / "freshness.component.wasm")
        cwasm_digest = sha256_file(final_cwasm)
        artifact_digest = derive_artifact_digest(source_digest, descriptor_digest, "control")
        record_without_ids = {
            "fixture_id": FIXTURE_ID,
            "artifact_role": "control",
            "frontend": frontend,
            "source_digest": source_digest,
            "descriptor_digest": descriptor_digest,
            "artifact_digest": artifact_digest,
            "component_sha256": component_sha256,
            "cwasm_digest": cwasm_digest,
            "abi_version": ABI_VERSION,
            "profile": PROFILE,
            "presentation_lane": "neutral",
            "source_lane": "c17",
            "expected_runtime_result": "accept",
        }
        approval_parts = [
            "approval", FIXTURE_ID, "control", frontend["lang"], frontend["driver"], frontend["driver_version"], frontend["flags_sha256"], source_digest, descriptor_digest, component_sha256, cwasm_digest, "neutral", "c17",
        ]
        attestation_parts = ["attestation", FIXTURE_ID, artifact_digest, "accept", ABI_VERSION, PROFILE]
        record = dict(record_without_ids)
        record["approval_id"] = deterministic_uuid(APPROVAL_UUID_DOMAIN, approval_parts)
        record["attestation_id"] = deterministic_uuid(ATTESTATION_UUID_DOMAIN, attestation_parts)
        identities = {"schema_version": "w6-identities-v1", "records": [record]}
        identities_path = ARTIFACT_ABS / "identities.json"
        write_json(identities_path, identities)
        build_provenance = {
            "schema_version": "v26-integration-freshness-build-provenance-v1",
            "authorization_boundary": "offline_adapter_spike_only_not_production",
            "offline": True,
            "network_used": False,
            "tool_install_or_upgrade": False,
            "build_script": file_entry(ROOT / FIXTURES / "build_fixtures.py"),
            "command_records": records,
            "source_coordinate_file": file_entry(source_coordinate_path),
            "identity_file": file_entry(identities_path),
            "descriptor_file": file_entry(ARTIFACT_ABS / "descriptor.json"),
            "expected_abi_file": file_entry(ROOT / EXPECTED_ABI_REL),
            "component_file": file_entry(ARTIFACT_ABS / "freshness.component.wasm"),
            "cwasm_file": file_entry(final_cwasm),
            "reproducibility_file": file_entry(repro_path),
            "toolchain_file": file_entry(toolchain_path),
            "identity_record": record,
            "freshness_probe": probe,
        }
        build_provenance_path = ARTIFACT_ABS / "build-provenance.json"
        write_json(build_provenance_path, build_provenance)
        registry = make_registry(record, source_digest, canonical_sha256(source_coordinate), build_provenance_path)
        write_json(ROOT / REGISTRY_REL, registry)
        return {"status": "built", "fixture_id": FIXTURE_ID, "artifact_digest": artifact_digest, "component_sha256": component_sha256, "cwasm_sha256": cwasm_digest, "source_digest": source_digest, "registry_path": REGISTRY_REL.as_posix()}
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def file_coordinate_for_rel(path_text: str) -> dict[str, Any]:
    return file_entry(ROOT / path_text)


def w6_entry(fixture_id: str, identity: dict[str, Any], row: dict[str, Any], identities_file: dict[str, Any], manifest_file: dict[str, Any], expected_abi_file: dict[str, Any]) -> dict[str, Any]:
    positive = fixture_id in W6_POSITIVES
    semantic = fixture_id == "W6-SEM-01"
    if positive:
        info = W6_POSITIVES[fixture_id]
        case_kind = info["case_kind"]
        expected = {"plane": "ok", "stage": "guest_call", "class": None, "matrix_rows": info["matrix_rows"], "note": info["note"]}
    elif semantic:
        case_kind = "w6_semantic_control"
        expected = {"plane": "ok", "stage": "guest_call", "class": None, "comparator_expectation": "semantic_mismatch_detected", "matrix_rows": ["P17"], "note": "comparator self-test control; not a production semantic oracle or language credit"}
    else:
        stage, class_name, rows, note = W6_NEGATIVES[fixture_id]
        case_kind = "w6_directional_negative"
        expected = {"plane": "load_reject", "stage": stage, "class": class_name, "matrix_rows": rows, "note": note}
        if fixture_id == "V10":
            expected["legacy_w2_shape"] = True
    entry = {
        "artifact_digest": identity["artifact_digest"],
        "fixture_id": fixture_id,
        "case_kind": case_kind,
        "artifact_role": identity["artifact_role"],
        "identity_fixture_id": fixture_id,
        "identities_path": W6_IDENTITIES_REL.as_posix(),
        "descriptor_path": row["descriptor_path"],
        "expected_abi_path": EXPECTED_ABI_REL.as_posix(),
        "component_path": row["component_path"],
        "cwasm_path": row["cwasm_path"],
        "source_coordinate": {
            "kind": "w6_readonly_fixture_manifest_coordinate",
            "manifest_path": W6_MANIFEST_REL.as_posix(),
            "manifest_file_sha256": manifest_file["sha256"],
            "fixture_id": fixture_id,
            "source_coordinate_sha256": row["source_coordinate_sha256"],
            "source_digest": identity["source_digest"],
        },
        "consumed_coordinates": {
            "identity_record": identity,
            "descriptor_canonical_sha256": identity["descriptor_digest"],
            "files": {
                "identities": identities_file,
                "descriptor": file_coordinate_for_rel(row["descriptor_path"]),
                "expected_abi": expected_abi_file,
                "component": file_coordinate_for_rel(row["component_path"]),
                "cwasm": file_coordinate_for_rel(row["cwasm_path"]) if row["cwasm_path"] else None,
            },
        },
        "expected_gate": expected,
    }
    if fixture_id == "c17-positive":
        entry["positive_output_contract"] = {
            "output_length_rule": "16 + input_length_bytes",
            "wide_output_probe": {
                "input_constructor": "496 repetitions of byte 0x00",
                "input_length_bytes": 496,
                "output_length_bytes": 512,
                "observed_output_sha256": "63b45f289504e3eaf74610e734266b5f8d32c1a9028835432236c7a692585d39",
                "requires_new_fixture": False,
                "note": "the input is run/vector data, not a new component fixture; W6's non-authoritative host confirms output_len=512 but truncates inline output display, so full-byte capture remains the integration adapter's responsibility",
            },
            "ordinary_corpus_manifest": file_coordinate_for_rel("v26/w6/corpus/manifest.json"),
        }
    return entry


def freshness_entry(record: dict[str, Any], source_digest: str, source_coordinate_sha256: str, build_provenance_path: Path) -> dict[str, Any]:
    probe = freshness_probe_metadata()
    return {
        "artifact_digest": record["artifact_digest"],
        "fixture_id": FIXTURE_ID,
        "case_kind": "integration_freshness_control",
        "artifact_role": "control",
        "identity_fixture_id": FIXTURE_ID,
        "identities_path": (ARTIFACT_REL / "identities.json").as_posix(),
        "descriptor_path": (ARTIFACT_REL / "descriptor.json").as_posix(),
        "expected_abi_path": EXPECTED_ABI_REL.as_posix(),
        "component_path": (ARTIFACT_REL / "freshness.component.wasm").as_posix(),
        "cwasm_path": (ARTIFACT_REL / "freshness.cwasm").as_posix(),
        "source_coordinate": {
            "kind": "integration_local_build_provenance",
            "source_coordinate_path": (ARTIFACT_REL / "source-coordinate.json").as_posix(),
            "source_coordinate_sha256": source_coordinate_sha256,
            "source_digest": source_digest,
            "build_provenance_path": build_provenance_path.relative_to(ROOT).as_posix(),
            "build_provenance_file_sha256": sha256_file(build_provenance_path),
        },
        "consumed_coordinates": {
            "identity_record": record,
            "descriptor_canonical_sha256": record["descriptor_digest"],
            "files": {
                "identities": file_entry(ROOT / ARTIFACT_REL / "identities.json"),
                "descriptor": file_entry(ROOT / ARTIFACT_REL / "descriptor.json"),
                "expected_abi": file_entry(ROOT / EXPECTED_ABI_REL),
                "component": file_entry(ROOT / ARTIFACT_REL / "freshness.component.wasm"),
                "cwasm": file_entry(ROOT / ARTIFACT_REL / "freshness.cwasm"),
            },
        },
        "expected_gate": {"plane": "ok", "stage": "guest_call", "class": None, "matrix_rows": ["P11", "P12", "P13", "P14", "P15", "B13"], "note": "measure input must return identical initial-state bytes on every fresh attempt; trap input mutates then traps"},
        "freshness_probe": probe,
    }


def make_registry(freshness_record: dict[str, Any], freshness_source_digest: str, freshness_source_coordinate_sha256: str, build_provenance_path: Path) -> dict[str, Any]:
    identities_doc = load_json(ROOT / W6_IDENTITIES_REL)
    manifest = load_json(ROOT / W6_MANIFEST_REL)
    identities = {row["fixture_id"]: row for row in identities_doc["records"]}
    rows = {row["fixture_id"]: row for row in manifest["fixtures"]}
    identities_file = file_entry(ROOT / W6_IDENTITIES_REL)
    manifest_file = file_entry(ROOT / W6_MANIFEST_REL)
    expected_abi_file = file_entry(ROOT / EXPECTED_ABI_REL)
    selected = ["c17-positive", "cpp20-positive"] + list(W6_NEGATIVES) + ["W6-SEM-01"]
    entries = [w6_entry(fid, identities[fid], rows[fid], identities_file, manifest_file, expected_abi_file) for fid in selected]
    entries.append(freshness_entry(freshness_record, freshness_source_digest, freshness_source_coordinate_sha256, build_provenance_path))
    return {
        "schema_version": "v26-integration-offline-fixture-registry-v1",
        "authorization_boundary": "offline_adapter_spike_only_not_production",
        "registry_kind": "non_authoritative_closed_fixture_locator_not_catalog",
        "identity_scope": "w6_fixture_only",
        "canonical_status": "missing",
        "w6_upstream_baseline": {
            "commit": "4d42297f9bf4d08de0f695554635291e278a38bf",
            "run_id": "w6-20261206T183938Z-20241x904000",
            "investigation_path": "docs/investigations/v26-integration-seams-2026-12-07.md",
            "investigation_sha256": "1c907e85deb5580a8e3fd8c5bcec57333c9c3fe75a9e052efe2f0eba7f83b3f1",
            "plan_path": "docs/plans/v26-integration-observation-spike-plan-2026-12-07.md",
            "plan_sha256": "5e981370b78547e9af95f535a2c55bd9edf4bd8e0ff1cae7dd0c28ccfe9c7b8b",
        },
        "path_contract": {
            "repo_root_relative_only": True,
            "forbid_absolute_paths": True,
            "forbid_parent_references": True,
            "forbid_symlink_escape": True,
            "base_readonly_roots": ["v26/w6/artifacts", "v26/w6/abi", "v26/w6/abi_negatives/artifacts", "v26/w6/fixtures", "v26/w6/harness/cwasm", "v26/w6/corpus"],
            "integration_fixture_root": "v26/integration/fixtures",
            "run_override_root_pattern": "v26/integration/evidence/<run-id>/fixtures",
        },
        "selection": {
            "positive_fixture_ids": ["c17-positive", "cpp20-positive"],
            "directional_negative_fixture_ids": list(W6_NEGATIVES),
            "semantic_control_fixture_ids": ["W6-SEM-01"],
            "integration_fixture_ids": [FIXTURE_ID],
            "coverage_notes": [
                "V12 covers a nonzero component/WASI-shaped import. No current W6 directional artifact specifically injects an import into the target core module; L04 must use an authorized run-scoped substitution rather than claiming this registry supplies one.",
                "V11 and V14 are declared pre-decode negatives with null cwasm coordinates; CwasmBound still reaches their byte-parse failure before any missing-cwasm decode error.",
                "The C17 wide-output probe uses vector input of 496 bytes and the existing positive component, yielding 512 output bytes; no wide-output component fixture is registered.",
            ],
        },
        "entries": entries,
    }


def validate_repo_path(path_text: str) -> None:
    pure = PurePosixPath(path_text)
    if pure.is_absolute() or ".." in pure.parts or path_text == "":
        raise RuntimeError(f"invalid registry path: {path_text!r}")


def check_file(path_text: str, expected: dict[str, Any]) -> None:
    validate_repo_path(path_text)
    cursor = ROOT
    for part in PurePosixPath(path_text).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise RuntimeError(f"registry path traverses a symlink: {path_text}")
    path = ROOT / path_text
    if not path.is_file():
        raise RuntimeError(f"missing registry file: {path_text}")
    actual = {"path": path_text, "sha256": sha256_file(path), "size_bytes": path.stat().st_size}
    if actual != expected:
        raise RuntimeError(f"file coordinate mismatch for {path_text}: actual={actual} expected={expected}")


def validate_registry() -> dict[str, Any]:
    registry_path = ROOT / REGISTRY_REL
    registry = load_json(registry_path)
    if registry.get("schema_version") != "v26-integration-offline-fixture-registry-v1":
        raise RuntimeError("registry schema mismatch")
    baseline = registry.get("w6_upstream_baseline")
    if not isinstance(baseline, dict):
        raise RuntimeError("registry upstream baseline missing")
    plan_path_text = baseline.get("plan_path")
    if plan_path_text != "docs/plans/v26-integration-observation-spike-plan-2026-12-07.md":
        raise RuntimeError("registry plan path mismatch")
    validate_repo_path(plan_path_text)
    if sha256_file(ROOT / plan_path_text) != baseline.get("plan_sha256"):
        raise RuntimeError("registry plan SHA-256 does not match current authorized plan bytes")
    entries = registry.get("entries")
    if not isinstance(entries, list) or not entries:
        raise RuntimeError("registry entries missing")
    digests = [entry.get("artifact_digest") for entry in entries]
    fixture_ids = [entry.get("fixture_id") for entry in entries]
    if len(digests) != len(set(digests)):
        raise RuntimeError("duplicate artifact digest in registry")
    if len(fixture_ids) != len(set(fixture_ids)):
        raise RuntimeError("duplicate fixture id in registry")
    for entry in entries:
        for key in ["identities_path", "descriptor_path", "expected_abi_path", "component_path"]:
            validate_repo_path(entry[key])
        if entry["cwasm_path"] is not None:
            validate_repo_path(entry["cwasm_path"])
        files = entry["consumed_coordinates"]["files"]
        check_file(entry["identities_path"], files["identities"])
        check_file(entry["descriptor_path"], files["descriptor"])
        check_file(entry["expected_abi_path"], files["expected_abi"])
        check_file(entry["component_path"], files["component"])
        identity_doc = load_json(ROOT / entry["identities_path"])
        matches = [row for row in identity_doc["records"] if row.get("fixture_id") == entry["identity_fixture_id"]]
        if len(matches) != 1:
            raise RuntimeError(f"identity match count for {entry['fixture_id']} is {len(matches)}")
        identity = matches[0]
        if identity != entry["consumed_coordinates"]["identity_record"]:
            raise RuntimeError(f"identity record drift for {entry['fixture_id']}")
        descriptor = load_json(ROOT / entry["descriptor_path"])
        descriptor_digest = canonical_sha256(descriptor)
        if descriptor_digest != identity["descriptor_digest"]:
            raise RuntimeError(f"descriptor canonical digest mismatch for {entry['fixture_id']}")
        component_sha256 = sha256_file(ROOT / entry["component_path"])
        if component_sha256 != identity["component_sha256"]:
            raise RuntimeError(f"component digest mismatch for {entry['fixture_id']}")
        if entry["cwasm_path"] is None:
            if identity["cwasm_digest"] is not None:
                raise RuntimeError(f"null cwasm path but nonnull identity digest for {entry['fixture_id']}")
        else:
            check_file(entry["cwasm_path"], files["cwasm"])
            cwasm_digest = sha256_file(ROOT / entry["cwasm_path"])
            if cwasm_digest != identity["cwasm_digest"]:
                raise RuntimeError(f"cwasm digest mismatch for {entry['fixture_id']}")
        artifact_digest = derive_artifact_digest(identity["source_digest"], identity["descriptor_digest"], identity["artifact_role"])
        if artifact_digest != identity["artifact_digest"] or artifact_digest != entry["artifact_digest"]:
            raise RuntimeError(f"artifact digest roundtrip mismatch for {entry['fixture_id']}")
        expected_approval, expected_attestation = expected_uuid_pair(identity)
        if identity["approval_id"] != expected_approval or identity["attestation_id"] != expected_attestation:
            raise RuntimeError(f"approval or attestation UUID roundtrip mismatch for {entry['fixture_id']}")
        source_coordinate = entry["source_coordinate"]
        if source_coordinate.get("kind") == "integration_local_build_provenance":
            validate_repo_path(source_coordinate["source_coordinate_path"])
            validate_repo_path(source_coordinate["build_provenance_path"])
            source_path = ROOT / source_coordinate["source_coordinate_path"]
            provenance_path = ROOT / source_coordinate["build_provenance_path"]
            if sha256_file(source_path) != source_coordinate["source_coordinate_sha256"]:
                raise RuntimeError("freshness source-coordinate file hash mismatch")
            if sha256_file(provenance_path) != source_coordinate["build_provenance_file_sha256"]:
                raise RuntimeError("freshness build-provenance file hash mismatch")
            stored_coordinate = load_json(source_path)
            if derive_source_digest(stored_coordinate) != identity["source_digest"]:
                raise RuntimeError("freshness source digest derivation mismatch")
            if entry.get("freshness_probe") != freshness_probe_metadata():
                raise RuntimeError("freshness probe metadata mismatch")
    return {"entries_checked": len(entries), "registry_sha256": sha256_file(registry_path)}


def smoke_call(input_hex: str, case_id: str) -> dict[str, Any]:
    argv = [
        W6_HOST_REL.as_posix(),
        "call",
        "--fixture-id",
        FIXTURE_ID,
        "--identities",
        (ARTIFACT_REL / "identities.json").as_posix(),
        "--descriptor",
        (ARTIFACT_REL / "descriptor.json").as_posix(),
        "--expected-abi",
        EXPECTED_ABI_REL.as_posix(),
        "--component",
        (ARTIFACT_REL / "freshness.component.wasm").as_posix(),
        "--cwasm",
        (ARTIFACT_REL / "freshness.cwasm").as_posix(),
        "--input-hex",
        input_hex,
        "--case-id",
        case_id,
    ]
    proc = subprocess.run(argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"w6_host smoke {case_id} exited {proc.returncode}: {proc.stderr.decode('utf-8', errors='replace')[:300]}")
    return json.loads(proc.stdout.decode("utf-8"))


def check() -> dict[str, Any]:
    validation = validate_registry()
    scratch = Path(tempfile.mkdtemp(prefix=".build-scratch-", dir=FIXTURES_ABS))
    records: list[dict[str, Any]] = []
    try:
        env = child_env(scratch)
        tool_provenance(records, env)
        pass1 = compile_one(records, env, scratch, "pass1")
        pass2 = compile_one(records, env, scratch, "pass2")
        repro = compare_passes(pass1, pass2)
        if not repro["all_compared_outputs_byte_equal"]:
            raise RuntimeError("freshness check double-build outputs differ")
        for key, committed in [("core", "freshness.core.wasm"), ("embedded", "freshness.embedded.wasm"), ("component", "freshness.component.wasm")]:
            if sha256_file(pass1[key]) != sha256_file(ARTIFACT_ABS / committed):
                raise RuntimeError(f"rebuilt {key} does not match committed artifact")
        scratch_cwasm1 = scratch / "pass1" / "freshness.cwasm"
        scratch_cwasm2 = scratch / "pass2" / "freshness.cwasm"
        compile_cwasm(records, env, pass1["component"], scratch_cwasm1, None, None)
        compile_cwasm(records, env, pass2["component"], scratch_cwasm2, None, None)
        committed_cwasm = sha256_file(ARTIFACT_ABS / "freshness.cwasm")
        if sha256_file(scratch_cwasm1) != committed_cwasm or sha256_file(scratch_cwasm2) != committed_cwasm:
            raise RuntimeError("rebuilt cwasm does not match committed artifact")
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    measure = smoke_call(MEASURE_INPUT_HEX, "fixture-check-measure")
    call = measure.get("call", {})
    if call.get("kind") != "ok" or call.get("output_hex") != INITIAL_MEASURE_OUTPUT_HEX or call.get("output_len") != 17:
        raise RuntimeError(f"freshness measure smoke mismatch: {call}")
    trap = smoke_call(TRAP_INPUT_HEX, "fixture-check-trap")
    if trap.get("call", {}).get("kind") != "trap" or trap.get("call", {}).get("trap_variant") != "unreachable":
        raise RuntimeError(f"freshness trap smoke mismatch: {trap.get('call')}")
    empty = smoke_call("", "fixture-check-empty-input")
    empty_call = empty.get("call", {})
    if empty_call.get("kind") != "guest_err" or empty_call.get("error_preview") != "empty input":
        raise RuntimeError(f"freshness empty-input smoke mismatch: {empty_call}")
    return {
        "status": "check_pass",
        "registry_entries_checked": validation["entries_checked"],
        "registry_sha256": validation["registry_sha256"],
        "freshness_reproducibility": "byte_equal",
        "measure_output_sha256": sha256_bytes(bytes.fromhex(INITIAL_MEASURE_OUTPUT_HEX)),
        "trap_variant": "unreachable",
        "empty_input_kind": "guest_err",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="offline v26 integration fixture builder/checker; not an authoritative gate")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--build", action="store_true")
    group.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        result = build_and_write() if args.build else check()
    except Exception as exc:
        print(canonical_json_bytes({"status": "error", "error": str(exc)}).decode("utf-8"), end="")
        return 1
    print(canonical_json_bytes(result).decode("utf-8"), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
