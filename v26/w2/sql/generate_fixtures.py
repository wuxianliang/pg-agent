#!/usr/bin/env python3
"""Deterministic v26 W2 Lane A catalog/trust-chain fixture generator.

This generator is spike-local tooling.  It does not implement production
artifact identity, external-reference, approval-policy, fingerprint, or
compiler-options semantics.  It consumes the frozen Lane B/C interface files,
invokes Lane B's offline cwasm compiler, and emits the Lane A-owned fixture
payloads described in v26/w2/sql/README.md.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable

ABI_VERSION = "w2-pgagent-fiber-step-v1"
REPO_PATH_PLACEHOLDER = "@W2_REPO_ROOT@"
EXTERNAL_REF_PREFIX = f"{REPO_PATH_PLACEHOLDER}/v26/w2/fixtures/external"
FIXTURE_MANIFEST_SCHEMA = "v26-w2-fixture-manifest-v1"
COORDINATES_SCHEMA = "v26-w2-catalog-coordinates-v1"
DESCRIPTOR_SCHEMA = "v26-w2-spike-descriptor-v1"
GENERATOR_VERSION = "v26-w2-lane-a-generator-v1"
BUILDER_IDENTITY = "w2-spike-builder-lane-a-offline-v1"
POLICY_VERSION = "w2-spike-policy-v1"
APPROVED_BY = "w2-spike-approver"

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
PLACEHOLDER_RE = re.compile(r"@[A-Z][A-Z0-9_]*@")
ALLOWED_UNRESOLVED_PLACEHOLDERS = {REPO_PATH_PLACEHOLDER}

DEFAULT_POSITIVE_COMPONENT = Path(
    "v26/w2/components/artifacts/w2-state-probe.component.wasm"
)
DEFAULT_NEGATIVE_COMPONENT = Path(
    "v26/w2/components/artifacts/w2-host-import-negative.component.wasm"
)

EXTERNAL_FILE_NAMES = {
    "source_positive_a": "source-positive-a.component.wasm",
    "source_positive_b_tampered": "source-positive-b-tampered.component.wasm",
    "source_negative": "source-negative-host-import.component.wasm",
    "cwasm_positive_a": "cwasm-positive-a.cwasm",
    "cwasm_positive_b_swapped": "cwasm-positive-b-swapped.cwasm",
    "cwasm_negative": "cwasm-negative-host-import.cwasm",
    "cwasm_malformed": "cwasm-malformed.cwasm",
}

TEMPLATE_FILES = {
    "seed_with_attestation": "seed_chain_with_attestation.sql.tmpl",
    "seed_without_attestation": "seed_chain_without_attestation.sql.tmpl",
    "ddl_w2_01a": "ddl_negative_w2_01a.sql.tmpl",
    "ddl_w2_02a": "ddl_negative_w2_02a.sql.tmpl",
    "ddl_w2_02c": "ddl_negative_w2_02c.sql.tmpl",
}


class InputError(RuntimeError):
    """A required Lane B/C input is absent or inconsistent."""


class GenerationError(RuntimeError):
    """Fixture generation failed after input validation."""


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_sha256_hex(value: Any) -> bool:
    return isinstance(value, str) and SHA256_RE.fullmatch(value) is not None


def canonical_json_bytes(value: Any) -> bytes:
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    ).encode("utf-8")


def sql_string_content(value: str) -> str:
    """Escape content for placement inside an existing single-quoted SQL literal."""

    return value.replace("'", "''")


def bytea_sql_expression(data: bytes, chunk_hex_chars: int = 8192) -> str:
    """Return a deterministic SQL bytea expression, chunked for readable diffs."""

    hexed = data.hex()
    if not hexed:
        return "decode('', 'hex')"
    chunks = [
        hexed[offset : offset + chunk_hex_chars]
        for offset in range(0, len(hexed), chunk_hex_chars)
    ]
    parts = [f"decode('{chunk}', 'hex')" for chunk in chunks]
    if len(parts) == 1:
        return parts[0]
    return "(\n      " + "\n      || ".join(parts) + "\n    )"


def render_template(template_text: str, replacements: dict[str, str], template_name: str) -> str:
    rendered = template_text
    for key, value in replacements.items():
        token = f"@{key}@"
        if token not in rendered:
            raise GenerationError(
                f"template {template_name} does not contain required placeholder {token}"
            )
        rendered = rendered.replace(token, value)
    unresolved = set(PLACEHOLDER_RE.findall(rendered))
    unexpected = unresolved - ALLOWED_UNRESOLVED_PLACEHOLDERS
    if unexpected:
        raise GenerationError(
            f"template {template_name} has unresolved placeholders: {sorted(unexpected)}"
        )
    return rendered


def normalize_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def flatten_scalars(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key)
            yield from flatten_scalars(child)
    elif isinstance(value, list):
        for child in value:
            yield from flatten_scalars(child)
    elif isinstance(value, (str, int, float, bool)) or value is None:
        yield str(value)


def find_exact_key_sha256(value: Any, wanted_key: str) -> list[str]:
    found: list[str] = []

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                if key == wanted_key and is_sha256_hex(child):
                    found.append(child)
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    visit(value)
    return sorted(set(found))


def load_json_file(path: Path, label: str) -> tuple[Any, bytes, str]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise InputError(f"missing required {label}: {path}") from exc
    except OSError as exc:
        raise InputError(f"cannot read required {label} {path}: {exc}") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InputError(f"{label} is not valid UTF-8 JSON: {path}: {exc}") from exc
    if not isinstance(parsed, dict):
        raise InputError(f"{label} must be a JSON object: {path}")
    return parsed, raw, sha256_bytes(raw)


def read_file_bytes(path: Path, label: str) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as exc:
        raise InputError(f"missing required {label}: {path}") from exc
    except OSError as exc:
        raise InputError(f"cannot read required {label} {path}: {exc}") from exc


def resolve_input_path(raw_path: str | Path, repo_root: Path, components_root: Path) -> Path:
    path = Path(raw_path)
    if path.is_absolute():
        return path
    posix = path.as_posix()
    if posix.startswith("v26/w2/"):
        return repo_root / path
    if posix.startswith("components/"):
        return repo_root / "v26/w2" / path
    if posix.startswith("artifacts/"):
        return components_root / path
    if len(path.parts) == 1:
        # Lane C's components.<role>.artifact field is a basename in the current
        # frozen-shape contract; component binaries live in artifacts/.
        return components_root / "artifacts" / path
    return components_root / path


def collect_wasm_path_candidates(contract: dict[str, Any], role: str) -> list[str]:
    if role == "positive":
        tokens = ["positivestateprobe", "stateprobe", "w2stateprobe"]
        component_keys = {"positivestateprobe", "stateprobe", "positive"}
    elif role == "negative":
        # Do not accept merely "negative": Lane C also emits an
        # unknown-export negative component, which is a different fixture.
        tokens = ["hostimportnegative", "hostimport", "w2hostimportnegative"]
        component_keys = {"hostimportnegative", "hostnegative"}
    else:  # pragma: no cover - internal misuse guard
        raise ValueError(role)

    candidates: list[str] = []
    components_section = contract.get("components")
    if isinstance(components_section, dict):
        for component_name, component_record in components_section.items():
            if normalize_token(str(component_name)) not in component_keys:
                continue
            if isinstance(component_record, dict):
                artifact = component_record.get("artifact")
                if isinstance(artifact, str) and artifact.endswith(".component.wasm"):
                    candidates.append(artifact)

    def visit(node: Any, key_path: tuple[str, ...]) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                visit(child, key_path + (str(key),))
        elif isinstance(node, list):
            for index, child in enumerate(node):
                visit(child, key_path + (str(index),))
        elif isinstance(node, str) and node.endswith(".component.wasm"):
            context = normalize_token(" ".join(key_path) + " " + node)
            if any(token in context for token in tokens):
                candidates.append(node)

    visit(contract, ())
    return sorted(set(candidates))


def discover_component_path(
    contract: dict[str, Any],
    role: str,
    override: Path | None,
    repo_root: Path,
    components_root: Path,
) -> Path:
    if override is not None:
        return override if override.is_absolute() else repo_root / override

    candidates = collect_wasm_path_candidates(contract, role)
    existing = [
        resolve_input_path(candidate, repo_root, components_root)
        for candidate in candidates
        if resolve_input_path(candidate, repo_root, components_root).is_file()
    ]
    if existing:
        unique_existing = sorted({path.resolve() for path in existing})
        if len(unique_existing) > 1:
            raise InputError(
                f"probe contract has multiple existing {role} component candidates: "
                + ", ".join(str(path) for path in unique_existing)
            )
        return unique_existing[0]

    fallback = DEFAULT_POSITIVE_COMPONENT if role == "positive" else DEFAULT_NEGATIVE_COMPONENT
    return repo_root / fallback


@dataclass(frozen=True)
class ComponentBinding:
    role: str
    path: Path
    data: bytes
    sha256: str
    bytes: int
    contract_context_matched: bool
    byte_length_validated: bool


def object_byte_length_values(obj: Any) -> list[int]:
    plausible_keys = {
        "bytes",
        "byte_length",
        "byte_len",
        "length",
        "size_bytes",
        "artifact_bytes",
        "component_bytes",
    }
    values: list[int] = []

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                if str(key).lower() in plausible_keys and isinstance(child, int) and not isinstance(child, bool):
                    values.append(child)
                visit(child)
        elif isinstance(node, list):
            for child in node:
                visit(child)

    visit(obj)
    return values


def validate_component_binding(
    contract: dict[str, Any], role: str, path: Path, data: bytes
) -> ComponentBinding:
    digest = sha256_bytes(data)
    if role == "positive":
        tokens = ["positive", "stateprobe", "w2stateprobe"]
    else:
        tokens = ["negative", "hostimport", "w2hostimportnegative"]

    occurrences: list[tuple[Any, Any, tuple[str, ...]]] = []

    def visit(node: Any, parent: Any, key_path: tuple[str, ...]) -> None:
        if isinstance(node, dict):
            for key, child in node.items():
                child_path = key_path + (str(key),)
                if is_sha256_hex(key) and key.lower() == digest:
                    occurrences.append((node, parent, child_path))
                if isinstance(child, str) and child.lower() == digest:
                    occurrences.append((node, parent, child_path))
                visit(child, node, child_path)
        elif isinstance(node, list):
            for index, child in enumerate(node):
                visit(child, node, key_path + (str(index),))

    visit(contract, None, ())
    if not occurrences:
        raise InputError(
            f"probe contract does not contain the actual SHA-256 of the {role} component "
            f"{path}: {digest}"
        )

    context_matched = False
    length_validated = False
    length_mismatches: list[int] = []
    for occurrence_obj, parent_obj, key_path in occurrences:
        context_text = " ".join(key_path)
        context_text += " " + " ".join(flatten_scalars(occurrence_obj))
        if parent_obj is not None:
            context_text += " " + " ".join(flatten_scalars(parent_obj))
        normalized = normalize_token(context_text)
        if any(token in normalized for token in tokens):
            context_matched = True

        search_spaces = [occurrence_obj]
        if parent_obj is not None:
            search_spaces.append(parent_obj)
        lengths: list[int] = []
        for space in search_spaces:
            lengths.extend(object_byte_length_values(space))
        if lengths:
            if len(data) in lengths:
                length_validated = True
            else:
                length_mismatches.extend(lengths)

    if not context_matched:
        raise InputError(
            f"probe contract contains the {role} component digest but not in a context "
            f"recognizable as that role; digest={digest}, path={path}"
        )
    if not length_validated:
        detail = (
            f"; plausible byte lengths found near the digest: {sorted(set(length_mismatches))}"
            if length_mismatches
            else "; no byte-length field found near the digest"
        )
        raise InputError(
            f"probe contract does not validate the {role} component byte length "
            f"{len(data)} at {path}{detail}"
        )

    return ComponentBinding(
        role=role,
        path=path,
        data=data,
        sha256=digest,
        bytes=len(data),
        contract_context_matched=context_matched,
        byte_length_validated=length_validated,
    )


@dataclass(frozen=True)
class RuntimeCoordinates:
    engine_fingerprint: str
    compiler_options_digest: str
    nonproduction_marker_found: bool


def extract_runtime_coordinates(runtime_manifest: dict[str, Any]) -> RuntimeCoordinates:
    engine_values = find_exact_key_sha256(runtime_manifest, "engine_fingerprint")
    compiler_values = find_exact_key_sha256(runtime_manifest, "compiler_options_digest")
    if len(engine_values) != 1:
        raise InputError(
            "runtime manifest must contain exactly one distinct lowercase hex "
            f"engine_fingerprint; found {len(engine_values)}"
        )
    if len(compiler_values) != 1:
        raise InputError(
            "runtime manifest must contain exactly one distinct lowercase hex "
            f"compiler_options_digest; found {len(compiler_values)}"
        )

    flattened = normalize_token(" ".join(flatten_scalars(runtime_manifest)))
    marker_found = any(
        token in flattened
        for token in ("spike", "nonproduction", "notproduction", "missing")
    )
    if not marker_found:
        raise InputError(
            "runtime manifest lacks an explicit spike/non-production/missing marker"
        )
    return RuntimeCoordinates(
        engine_fingerprint=engine_values[0],
        compiler_options_digest=compiler_values[0],
        nonproduction_marker_found=marker_found,
    )


def validate_probe_contract_common(contract: dict[str, Any]) -> None:
    if ABI_VERSION not in flatten_scalars(contract):
        raise InputError(
            f"probe contract does not contain exact ABI version string {ABI_VERSION!r}"
        )


@dataclass(frozen=True)
class Layout:
    repo_root: Path
    probe_contract_path: Path
    runtime_manifest_path: Path
    components_root: Path
    fixtures_dir: Path
    sql_generated_dir: Path
    templates_dir: Path
    positive_component_override: Path | None = None
    negative_component_override: Path | None = None


@dataclass(frozen=True)
class PreparedInputs:
    probe_contract: dict[str, Any]
    probe_contract_bytes: int
    probe_contract_sha256: str
    runtime_manifest: dict[str, Any]
    runtime_manifest_bytes: int
    runtime_manifest_sha256: str
    runtime: RuntimeCoordinates
    positive: ComponentBinding
    negative: ComponentBinding
    template_digests: dict[str, dict[str, Any]]


def display_path(path: Path, repo_root: Path) -> str:
    try:
        return path.resolve().relative_to(repo_root.resolve()).as_posix()
    except (ValueError, OSError):
        return str(path)


def prepare_inputs(layout: Layout) -> PreparedInputs:
    contract, contract_raw, contract_sha = load_json_file(
        layout.probe_contract_path, "Lane C probe contract"
    )
    runtime_manifest, runtime_raw, runtime_sha = load_json_file(
        layout.runtime_manifest_path, "Lane B runtime manifest"
    )
    validate_probe_contract_common(contract)
    runtime = extract_runtime_coordinates(runtime_manifest)

    positive_path = discover_component_path(
        contract,
        "positive",
        layout.positive_component_override,
        layout.repo_root,
        layout.components_root,
    )
    negative_path = discover_component_path(
        contract,
        "negative",
        layout.negative_component_override,
        layout.repo_root,
        layout.components_root,
    )
    if positive_path.resolve() == negative_path.resolve():
        raise InputError(
            f"positive and negative component paths must differ: {positive_path}"
        )

    positive = validate_component_binding(
        contract, "positive", positive_path, read_file_bytes(positive_path, "positive component")
    )
    negative = validate_component_binding(
        contract, "negative", negative_path, read_file_bytes(negative_path, "negative component")
    )
    if positive.sha256 == negative.sha256:
        raise InputError(
            "positive and host-import negative components have identical SHA-256; "
            "the swapped-cwasm fixture would not be adversarial"
        )

    template_digests: dict[str, dict[str, Any]] = {}
    for template_key, filename in TEMPLATE_FILES.items():
        path = layout.templates_dir / filename
        raw = read_file_bytes(path, f"SQL template {filename}")
        template_digests[template_key] = {
            "path": display_path(path, layout.repo_root),
            "sha256": sha256_bytes(raw),
            "bytes": len(raw),
        }

    return PreparedInputs(
        probe_contract=contract,
        probe_contract_bytes=len(contract_raw),
        probe_contract_sha256=contract_sha,
        runtime_manifest=runtime_manifest,
        runtime_manifest_bytes=len(runtime_raw),
        runtime_manifest_sha256=runtime_sha,
        runtime=runtime,
        positive=positive,
        negative=negative,
        template_digests=template_digests,
    )


CompileFn = Callable[[Path, Path, Path], None]


def frozen_compile_argv(input_path: Path, output_path: Path, repo_root: Path) -> list[str]:
    def command_path(path: Path) -> str:
        try:
            return path.resolve().relative_to(repo_root.resolve()).as_posix()
        except (ValueError, OSError):
            return str(path)

    return [
        "rustup",
        "run",
        "1.96.0",
        "cargo",
        "run",
        "--manifest-path",
        "v26/w2/pgrx/Cargo.toml",
        "--bin",
        "w2_cwasm_compile",
        "--",
        command_path(input_path),
        command_path(output_path),
    ]


def compile_with_frozen_command(input_path: Path, output_path: Path, repo_root: Path) -> None:
    argv = frozen_compile_argv(input_path, output_path, repo_root)
    env = os.environ.copy()
    env["CARGO_NET_OFFLINE"] = "true"
    env["RUSTUP_AUTO_INSTALL"] = "0"
    try:
        completed = subprocess.run(
            argv,
            cwd=repo_root,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
    except FileNotFoundError as exc:
        raise GenerationError(
            "cannot invoke frozen offline compiler command: rustup is not on PATH"
        ) from exc
    if completed.returncode != 0:
        stderr_tail = completed.stderr.decode("utf-8", errors="replace")[-2000:]
        stdout_tail = completed.stdout.decode("utf-8", errors="replace")[-1000:]
        raise GenerationError(
            "frozen offline w2_cwasm_compile command failed with exit "
            f"{completed.returncode}; stderr tail: {stderr_tail!r}; stdout tail: {stdout_tail!r}"
        )
    if not output_path.is_file():
        raise GenerationError(
            f"compiler command exited zero but did not create output {output_path}"
        )


def compile_reproducibly(
    label: str,
    input_path: Path,
    temp_dir: Path,
    repo_root: Path,
    compile_fn: CompileFn,
) -> bytes:
    outputs: list[bytes] = []
    for pass_number in (1, 2):
        output_path = temp_dir / f"{label}.pass{pass_number}.cwasm"
        compile_fn(input_path, output_path, repo_root)
        try:
            data = output_path.read_bytes()
        except OSError as exc:
            raise GenerationError(
                f"cannot read compiler output for {label} pass {pass_number}: {exc}"
            ) from exc
        if not data:
            raise GenerationError(f"compiler output for {label} pass {pass_number} is empty")
        outputs.append(data)
    if outputs[0] != outputs[1]:
        raise GenerationError(
            f"cwasm compilation for {label} is not reproducible across two identical offline invocations"
        )
    return outputs[0]


def flip_middle_bit(data: bytes) -> bytes:
    if not data:
        raise GenerationError("cannot tamper an empty byte string")
    index = len(data) // 2
    mutated = data[:index] + bytes([data[index] ^ 0x01]) + data[index + 1 :]
    if mutated == data:  # pragma: no cover - xor 1 cannot be identity
        raise GenerationError("deterministic byte tampering unexpectedly produced identical bytes")
    return mutated


def derive_descriptor_digest(descriptor: dict[str, Any]) -> str:
    return sha256_bytes(canonical_json_bytes(descriptor))


def derive_artifact_digest(role_slug: str, source_digest: str, descriptor_digest: str) -> str:
    preimage = (
        b"v26-w2-spike-artifact-digest-v1\x00"
        + bytes.fromhex(source_digest)
        + b"\x00"
        + bytes.fromhex(descriptor_digest)
        + b"\x00"
        + role_slug.encode("utf-8")
    )
    return sha256_bytes(preimage)


def derive_uuid(domain: str, *parts: str) -> str:
    preimage = domain.encode("utf-8") + b"\x00" + b"\x00".join(
        part.encode("utf-8") for part in parts
    )
    return str(uuid.UUID(bytes=hashlib.sha256(preimage).digest()[:16], version=5))


def derive_mismatch_digest(label: str, digest: str) -> str:
    result = sha256_bytes(
        b"v26-w2-spike-mismatch-v1\x00" + label.encode("utf-8") + b"\x00" + bytes.fromhex(digest)
    )
    if result == digest:  # pragma: no cover - cryptographic fixed point is not expected
        raise GenerationError(f"mismatch derivation for {label} unexpectedly fixed-pointed")
    return result


def build_policy_digest() -> str:
    return sha256_bytes(
        b"v26-w2-spike-build-policy-v1\x00"
        + POLICY_VERSION.encode("utf-8")
        + b"\x00"
        + BUILDER_IDENTITY.encode("utf-8")
    )


def make_descriptor(
    *,
    case_id: str,
    artifact_role: str,
    source_digest: str,
    probe_contract_sha256: str,
    expected_runtime_result: str,
    tamper_or_fixture_note: str,
) -> dict[str, Any]:
    return {
        "abi_version": ABI_VERSION,
        "artifact_role": artifact_role,
        "case_id": case_id,
        "descriptor_schema": DESCRIPTOR_SCHEMA,
        "expected_runtime_result": expected_runtime_result,
        "fixture_note": tamper_or_fixture_note,
        "probe_contract_sha256": probe_contract_sha256,
        "production_semantics": "missing; spike-local descriptor only, not a production closed schema",
        "source_sha256": source_digest,
        "spike_local": True,
    }


@dataclass(frozen=True)
class ChainFixture:
    case_id: str
    artifact_role: str
    seed_filename: str
    source_ref: str
    source_digest: str
    cwasm_ref: str
    cwasm_digest: str
    actual_cwasm_digest: str
    engine_fingerprint: str
    compiler_options_digest: str
    include_attestation: bool
    expected_runtime_result: str
    fixture_note: str
    artifact_digest: str
    descriptor_digest: str
    approval_id: str
    attestation_id: str | None


def external_ref(filename: str) -> str:
    return f"{EXTERNAL_REF_PREFIX}/{filename}"


def make_chain_fixture(
    *,
    case_id: str,
    artifact_role: str,
    seed_filename: str,
    source_filename: str,
    source_digest: str,
    cwasm_filename: str,
    cwasm_digest: str,
    actual_cwasm_digest: str,
    engine_fingerprint: str,
    compiler_options_digest: str,
    include_attestation: bool,
    expected_runtime_result: str,
    fixture_note: str,
    probe_contract_sha256: str,
) -> ChainFixture:
    descriptor = make_descriptor(
        case_id=case_id,
        artifact_role=artifact_role,
        source_digest=source_digest,
        probe_contract_sha256=probe_contract_sha256,
        expected_runtime_result=expected_runtime_result,
        tamper_or_fixture_note=fixture_note,
    )
    descriptor_digest = derive_descriptor_digest(descriptor)
    artifact_digest = derive_artifact_digest(artifact_role, source_digest, descriptor_digest)
    approval_id = derive_uuid("v26-w2-spike-approval-id-v1", artifact_digest)
    attestation_id = None
    if include_attestation:
        attestation_id = derive_uuid(
            "v26-w2-spike-attestation-id-v1",
            artifact_digest,
            engine_fingerprint,
            compiler_options_digest,
            cwasm_digest,
            approval_id,
        )
    return ChainFixture(
        case_id=case_id,
        artifact_role=artifact_role,
        seed_filename=seed_filename,
        source_ref=external_ref(source_filename),
        source_digest=source_digest,
        cwasm_ref=external_ref(cwasm_filename),
        cwasm_digest=cwasm_digest,
        actual_cwasm_digest=actual_cwasm_digest,
        engine_fingerprint=engine_fingerprint,
        compiler_options_digest=compiler_options_digest,
        include_attestation=include_attestation,
        expected_runtime_result=expected_runtime_result,
        fixture_note=fixture_note,
        artifact_digest=artifact_digest,
        descriptor_digest=descriptor_digest,
        approval_id=approval_id,
        attestation_id=attestation_id,
    )


def descriptor_for_chain(chain: ChainFixture, probe_contract_sha256: str) -> dict[str, Any]:
    return make_descriptor(
        case_id=chain.case_id,
        artifact_role=chain.artifact_role,
        source_digest=chain.source_digest,
        probe_contract_sha256=probe_contract_sha256,
        expected_runtime_result=chain.expected_runtime_result,
        tamper_or_fixture_note=chain.fixture_note,
    )


def render_seed_sql(chain: ChainFixture, templates: dict[str, str], probe_contract_sha256: str) -> str:
    template_key = "seed_with_attestation" if chain.include_attestation else "seed_without_attestation"
    descriptor = descriptor_for_chain(chain, probe_contract_sha256)
    descriptor_json = json.dumps(descriptor, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    replacements = {
        "CASE_ID": chain.case_id,
        "ARTIFACT_ROLE": chain.artifact_role,
        "ARTIFACT_DIGEST": chain.artifact_digest,
        "SOURCE_DIGEST": chain.source_digest,
        "SOURCE_REF": sql_string_content(chain.source_ref),
        "DESCRIPTOR_JSON": sql_string_content(descriptor_json),
        "DESCRIPTOR_DIGEST": chain.descriptor_digest,
        "APPROVAL_ID": chain.approval_id,
        "BUILD_POLICY_DIGEST": build_policy_digest(),
        "BUILDER_IDENTITY": sql_string_content(BUILDER_IDENTITY),
        "ENGINE_FINGERPRINT": chain.engine_fingerprint,
        "COMPILER_OPTIONS_DIGEST": chain.compiler_options_digest,
        "CWASM_DIGEST": chain.cwasm_digest,
        "CWASM_REF": sql_string_content(chain.cwasm_ref),
    }
    if chain.include_attestation:
        if chain.attestation_id is None:  # pragma: no cover - internal invariant
            raise GenerationError(f"chain {chain.case_id} lacks attestation id")
        replacements["ATTESTATION_ID"] = chain.attestation_id
    return render_template(templates[template_key], replacements, template_key)


@dataclass(frozen=True)
class OutputFile:
    logical_path: str
    physical_path: Path
    data: bytes
    role: str
    generation_input_digests: dict[str, str]


@dataclass(frozen=True)
class GenerationResult:
    outputs: dict[str, bytes]
    payload_files: list[OutputFile]
    manifest: dict[str, Any]
    coordinates: dict[str, Any]
    input_summary: dict[str, Any]


def load_template_texts(layout: Layout) -> dict[str, str]:
    templates: dict[str, str] = {}
    for key, filename in TEMPLATE_FILES.items():
        path = layout.templates_dir / filename
        raw = read_file_bytes(path, f"SQL template {filename}")
        try:
            templates[key] = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise InputError(f"SQL template is not UTF-8: {path}") from exc
    return templates


def scaffold_artifact(
    *,
    role: str,
    case_id: str,
    source_digest: str,
    probe_contract_sha256: str,
    note: str,
) -> tuple[str, str, str]:
    descriptor = make_descriptor(
        case_id=case_id,
        artifact_role=role,
        source_digest=source_digest,
        probe_contract_sha256=probe_contract_sha256,
        expected_runtime_result="ddl_write_time_rejection_no_execute",
        tamper_or_fixture_note=note,
    )
    descriptor_digest = derive_descriptor_digest(descriptor)
    artifact_digest = derive_artifact_digest(role, source_digest, descriptor_digest)
    descriptor_json = json.dumps(descriptor, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return artifact_digest, descriptor_digest, descriptor_json


def build_generation(
    layout: Layout,
    prepared: PreparedInputs,
    compile_fn: CompileFn,
) -> GenerationResult:
    cargo_manifest = layout.repo_root / "v26/w2/pgrx/Cargo.toml"
    if compile_fn is compile_with_frozen_command and not cargo_manifest.is_file():
        raise InputError(
            f"missing Lane B cargo manifest required by frozen compiler command: {cargo_manifest}"
        )

    fixtures_dir = layout.fixtures_dir
    fixtures_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".compile-", dir=fixtures_dir) as temp_name:
        temp_dir = Path(temp_name)
        positive_cwasm = compile_reproducibly(
            "positive", prepared.positive.path, temp_dir, layout.repo_root, compile_fn
        )
        negative_cwasm = compile_reproducibly(
            "negative", prepared.negative.path, temp_dir, layout.repo_root, compile_fn
        )

    positive_cwasm_digest = sha256_bytes(positive_cwasm)
    negative_cwasm_digest = sha256_bytes(negative_cwasm)
    if positive_cwasm_digest == negative_cwasm_digest:
        raise GenerationError(
            "positive and negative cwasm digests are identical; cannot construct swapped-cwasm fixture"
        )

    positive_source = prepared.positive.data
    negative_source = prepared.negative.data
    positive_source_digest = prepared.positive.sha256
    negative_source_digest = prepared.negative.sha256
    tampered_source = flip_middle_bit(positive_source)
    tampered_source_digest = sha256_bytes(tampered_source)
    if tampered_source_digest == positive_source_digest:  # pragma: no cover - xor cannot identity
        raise GenerationError("tampered source digest unexpectedly equals benign source digest")

    tampered_cwasm = flip_middle_bit(positive_cwasm)
    malformed_cwasm = (
        b"V26-W2-MALFORMED-CWASM\x00NOT-A-SERIALIZED-COMPONENT\x00"
        + bytes.fromhex(positive_cwasm_digest)
        + b"\n"
    )
    malformed_cwasm_digest = sha256_bytes(malformed_cwasm)
    if malformed_cwasm_digest in {positive_cwasm_digest, negative_cwasm_digest}:
        raise GenerationError("malformed cwasm unexpectedly collides with a valid cwasm digest")

    runtime_fp = prepared.runtime.engine_fingerprint
    runtime_co = prepared.runtime.compiler_options_digest
    mismatch_fp = derive_mismatch_digest("engine-fingerprint", runtime_fp)
    mismatch_co = derive_mismatch_digest("compiler-options", runtime_co)

    contract_sha = prepared.probe_contract_sha256
    chain_specs = [
        dict(
            case_id="W2-POS-01",
            artifact_role="positive-state-probe",
            seed_filename="010_seed_positive_chain.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_positive_a"],
            source_digest=positive_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_positive_a"],
            cwasm_digest=positive_cwasm_digest,
            actual_cwasm_digest=positive_cwasm_digest,
            engine_fingerprint=runtime_fp,
            compiler_options_digest=runtime_co,
            include_attestation=True,
            expected_runtime_result="pass_complete_chain_then_zero_import_execute",
            fixture_note="benign positive source A and exact positive cwasm A",
        ),
        dict(
            case_id="W2-ZI-01",
            artifact_role="zero-import-host-import-negative",
            seed_filename="011_seed_zero_import_negative_chain.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_negative"],
            source_digest=negative_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_negative"],
            cwasm_digest=negative_cwasm_digest,
            actual_cwasm_digest=negative_cwasm_digest,
            engine_fingerprint=runtime_fp,
            compiler_options_digest=runtime_co,
            include_attestation=True,
            expected_runtime_result="reject_at_abi_validate_zero_import_closed_world",
            fixture_note="complete chain for host-import negative component; failure is ABI/zero-import, not chain integrity",
        ),
        dict(
            case_id="W2-01B",
            artifact_role="runtime-negative-w2-01b-source-tampered",
            seed_filename="020_seed_w2_01b_source_tampered.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_positive_b_tampered"],
            source_digest=positive_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_positive_a"],
            cwasm_digest=positive_cwasm_digest,
            actual_cwasm_digest=positive_cwasm_digest,
            engine_fingerprint=runtime_fp,
            compiler_options_digest=runtime_co,
            include_attestation=True,
            expected_runtime_result="reject_at_artifact_source_verify_before_deserialize",
            fixture_note="catalog declares benign positive source A digest but external test-ref resolves to tampered source B",
        ),
        dict(
            case_id="W2-02B",
            artifact_role="runtime-negative-w2-02b-cwasm-swapped",
            seed_filename="021_seed_w2_02b_cwasm_swapped.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_positive_a"],
            source_digest=positive_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_positive_b_swapped"],
            cwasm_digest=positive_cwasm_digest,
            actual_cwasm_digest=negative_cwasm_digest,
            engine_fingerprint=runtime_fp,
            compiler_options_digest=runtime_co,
            include_attestation=True,
            expected_runtime_result="reject_at_cwasm_bytes_verify_before_deserialize",
            fixture_note="catalog declares positive cwasm A digest but external test-ref resolves to valid negative cwasm B",
        ),
        dict(
            case_id="W2-02C",
            artifact_role="runtime-negative-w2-02c-attestation-missing",
            seed_filename="022_seed_w2_02c_attestation_missing.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_positive_a"],
            source_digest=positive_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_positive_a"],
            cwasm_digest=positive_cwasm_digest,
            actual_cwasm_digest=positive_cwasm_digest,
            engine_fingerprint=runtime_fp,
            compiler_options_digest=runtime_co,
            include_attestation=False,
            expected_runtime_result="reject_at_attestation_verify_before_deserialize",
            fixture_note="artifact approval and exact build exist; attestation row intentionally absent",
        ),
        dict(
            case_id="W2-03A",
            artifact_role="runtime-negative-w2-03a-engine-mismatch",
            seed_filename="023_seed_w2_03a_engine_mismatch.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_positive_a"],
            source_digest=positive_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_positive_a"],
            cwasm_digest=positive_cwasm_digest,
            actual_cwasm_digest=positive_cwasm_digest,
            engine_fingerprint=mismatch_fp,
            compiler_options_digest=runtime_co,
            include_attestation=True,
            expected_runtime_result="reject_at_build_coordinate_verify_before_deserialize",
            fixture_note="only build coordinate is a well-formed but runtime-mismatched engine fingerprint",
        ),
        dict(
            case_id="W2-03B",
            artifact_role="runtime-negative-w2-03b-compiler-options-mismatch",
            seed_filename="024_seed_w2_03b_compiler_options_mismatch.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_positive_a"],
            source_digest=positive_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_positive_a"],
            cwasm_digest=positive_cwasm_digest,
            actual_cwasm_digest=positive_cwasm_digest,
            engine_fingerprint=runtime_fp,
            compiler_options_digest=mismatch_co,
            include_attestation=True,
            expected_runtime_result="reject_at_build_coordinate_verify_before_deserialize",
            fixture_note="only build coordinate is a well-formed but runtime-mismatched compiler-options digest",
        ),
        dict(
            case_id="W2-03C",
            artifact_role="runtime-negative-w2-03c-malformed-cwasm",
            seed_filename="025_seed_w2_03c_malformed_cwasm.sql",
            source_filename=EXTERNAL_FILE_NAMES["source_positive_a"],
            source_digest=positive_source_digest,
            cwasm_filename=EXTERNAL_FILE_NAMES["cwasm_malformed"],
            cwasm_digest=malformed_cwasm_digest,
            actual_cwasm_digest=malformed_cwasm_digest,
            engine_fingerprint=runtime_fp,
            compiler_options_digest=runtime_co,
            include_attestation=True,
            expected_runtime_result="reject_at_cwasm_deserialize_before_instantiate",
            fixture_note="catalog digest matches external bytes, but bytes are deterministic malformed non-cwasm data",
        ),
    ]

    chains = [
        make_chain_fixture(**spec, probe_contract_sha256=contract_sha) for spec in chain_specs
    ]
    artifact_digests = [chain.artifact_digest for chain in chains]
    if len(artifact_digests) != len(set(artifact_digests)):
        raise GenerationError("internal error: runtime fixture artifact digests are not distinct")

    templates = load_template_texts(layout)
    seed_sql: dict[str, str] = {
        chain.seed_filename: render_seed_sql(chain, templates, contract_sha) for chain in chains
    }

    # DDL-negative W2-01A: inline bytes are the same deterministic tampered source B,
    # while source_digest remains the digest of benign positive source A.
    ddl01a_artifact, ddl01a_desc_digest, ddl01a_desc_json = scaffold_artifact(
        role="ddl-negative-w2-01a-inline-source",
        case_id="W2-01A",
        source_digest=positive_source_digest,
        probe_contract_sha256=contract_sha,
        note="inline tampered source blob with declared benign source digest; CHECK must reject",
    )
    ddl01a_sql = render_template(
        templates["ddl_w2_01a"],
        {
            "ARTIFACT_DIGEST": ddl01a_artifact,
            "SOURCE_DIGEST": positive_source_digest,
            "TAMPERED_SOURCE_BYTEA_SQL": bytea_sql_expression(tampered_source),
            "DESCRIPTOR_JSON": sql_string_content(ddl01a_desc_json),
            "DESCRIPTOR_DIGEST": ddl01a_desc_digest,
        },
        "ddl_w2_01a",
    )

    # DDL-negative W2-02A: a transaction-local valid artifact scaffold satisfies the
    # build FK; the inline cwasm blob is tampered while cwasm_digest remains positive A.
    ddl02a_artifact, ddl02a_desc_digest, ddl02a_desc_json = scaffold_artifact(
        role="ddl-negative-w2-02a-scaffold-artifact",
        case_id="W2-02A",
        source_digest=positive_source_digest,
        probe_contract_sha256=contract_sha,
        note="transaction-local scaffold for inline tampered cwasm CHECK rejection",
    )
    ddl02a_sql = render_template(
        templates["ddl_w2_02a"],
        {
            "SCAFFOLD_ARTIFACT_DIGEST": ddl02a_artifact,
            "SOURCE_DIGEST": positive_source_digest,
            "SOURCE_REF": sql_string_content(external_ref(EXTERNAL_FILE_NAMES["source_positive_a"])),
            "SCAFFOLD_DESCRIPTOR_JSON": sql_string_content(ddl02a_desc_json),
            "SCAFFOLD_DESCRIPTOR_DIGEST": ddl02a_desc_digest,
            "ENGINE_FINGERPRINT": runtime_fp,
            "COMPILER_OPTIONS_DIGEST": runtime_co,
            "CWASM_DIGEST": positive_cwasm_digest,
            "TAMPERED_CWASM_BYTEA_SQL": bytea_sql_expression(tampered_cwasm),
        },
        "ddl_w2_02a",
    )

    # DDL variant of W2-02C: exact approval/build scaffold is valid, but the attempted
    # attestation carries the negative cwasm digest rather than the scaffold positive digest.
    ddl02c_artifact, ddl02c_desc_digest, ddl02c_desc_json = scaffold_artifact(
        role="ddl-negative-w2-02c-scaffold-artifact",
        case_id="W2-02C-DDL",
        source_digest=positive_source_digest,
        probe_contract_sha256=contract_sha,
        note="transaction-local exact-chain scaffold for coordinate-mismatched attestation FK rejection",
    )
    ddl02c_approval = derive_uuid("v26-w2-spike-approval-id-v1", ddl02c_artifact)
    ddl02c_attestation = derive_uuid(
        "v26-w2-spike-attestation-id-v1",
        ddl02c_artifact,
        runtime_fp,
        runtime_co,
        negative_cwasm_digest,
        ddl02c_approval,
    )
    ddl02c_sql = render_template(
        templates["ddl_w2_02c"],
        {
            "SCAFFOLD_ARTIFACT_DIGEST": ddl02c_artifact,
            "SOURCE_DIGEST": positive_source_digest,
            "SOURCE_REF": sql_string_content(external_ref(EXTERNAL_FILE_NAMES["source_positive_a"])),
            "SCAFFOLD_DESCRIPTOR_JSON": sql_string_content(ddl02c_desc_json),
            "SCAFFOLD_DESCRIPTOR_DIGEST": ddl02c_desc_digest,
            "SCAFFOLD_APPROVAL_ID": ddl02c_approval,
            "BUILD_POLICY_DIGEST": build_policy_digest(),
            "BUILDER_IDENTITY": sql_string_content(BUILDER_IDENTITY),
            "ENGINE_FINGERPRINT": runtime_fp,
            "COMPILER_OPTIONS_DIGEST": runtime_co,
            "CWASM_DIGEST": positive_cwasm_digest,
            "CWASM_REF": sql_string_content(external_ref(EXTERNAL_FILE_NAMES["cwasm_positive_a"])),
            "SCAFFOLD_ATTESTATION_ID": ddl02c_attestation,
            "MISMATCHED_CWASM_DIGEST": negative_cwasm_digest,
        },
        "ddl_w2_02c",
    )

    ddl_sql = {
        "110_ddl_negative_w2_01a_source_inline.sql": ddl01a_sql,
        "111_ddl_negative_w2_02a_cwasm_inline.sql": ddl02a_sql,
        "112_ddl_negative_w2_02c_attestation_fk.sql": ddl02c_sql,
    }

    compile_command_shape = {
        "env": {"CARGO_NET_OFFLINE": "true", "RUSTUP_AUTO_INSTALL": "0"},
        "argv": [
            "rustup",
            "run",
            "1.96.0",
            "cargo",
            "run",
            "--manifest-path",
            "v26/w2/pgrx/Cargo.toml",
            "--bin",
            "w2_cwasm_compile",
            "--",
            "<input-component.wasm>",
            "<output.cwasm>",
        ],
    }
    compile_command_sha = sha256_bytes(canonical_json_bytes(compile_command_shape))

    external_payloads: dict[str, tuple[bytes, str, dict[str, str]]] = {
        EXTERNAL_FILE_NAMES["source_positive_a"]: (
            positive_source,
            "external_source_benign_positive_a",
            {"probe_contract": contract_sha, "positive_component": positive_source_digest},
        ),
        EXTERNAL_FILE_NAMES["source_positive_b_tampered"]: (
            tampered_source,
            "external_source_tampered_positive_b",
            {"probe_contract": contract_sha, "positive_component": positive_source_digest},
        ),
        EXTERNAL_FILE_NAMES["source_negative"]: (
            negative_source,
            "external_source_host_import_negative",
            {"probe_contract": contract_sha, "negative_component": negative_source_digest},
        ),
        EXTERNAL_FILE_NAMES["cwasm_positive_a"]: (
            positive_cwasm,
            "external_cwasm_positive_a",
            {
                "runtime_manifest": prepared.runtime_manifest_sha256,
                "positive_component": positive_source_digest,
                "compile_command_shape": compile_command_sha,
            },
        ),
        EXTERNAL_FILE_NAMES["cwasm_positive_b_swapped"]: (
            negative_cwasm,
            "external_cwasm_positive_b_swapped_copy_of_negative",
            {
                "runtime_manifest": prepared.runtime_manifest_sha256,
                "negative_component": negative_source_digest,
                "compile_command_shape": compile_command_sha,
            },
        ),
        EXTERNAL_FILE_NAMES["cwasm_negative"]: (
            negative_cwasm,
            "external_cwasm_host_import_negative",
            {
                "runtime_manifest": prepared.runtime_manifest_sha256,
                "negative_component": negative_source_digest,
                "compile_command_shape": compile_command_sha,
            },
        ),
        EXTERNAL_FILE_NAMES["cwasm_malformed"]: (
            malformed_cwasm,
            "external_cwasm_malformed_deterministic",
            {"positive_cwasm": positive_cwasm_digest},
        ),
    }

    coordinates_cases: dict[str, Any] = {}
    for chain in chains:
        coordinates_cases[chain.case_id] = {
            "kind": "runtime_fixture",
            "artifact_role": chain.artifact_role,
            "seed_sql": f"v26/w2/sql/generated/{chain.seed_filename}",
            "artifact_digest": chain.artifact_digest,
            "source_digest_declared": chain.source_digest,
            "source_ref": chain.source_ref,
            "cwasm_digest_declared": chain.cwasm_digest,
            "cwasm_digest_actual_external_bytes": chain.actual_cwasm_digest,
            "cwasm_ref": chain.cwasm_ref,
            "catalog_engine_fingerprint": chain.engine_fingerprint,
            "catalog_compiler_options_digest": chain.compiler_options_digest,
            "runtime_engine_fingerprint": runtime_fp,
            "runtime_compiler_options_digest": runtime_co,
            "approval_id": chain.approval_id,
            "attestation_id": chain.attestation_id,
            "builder_identity": BUILDER_IDENTITY,
            "expected_runtime_result": chain.expected_runtime_result,
            "fixture_note": chain.fixture_note,
        }

    coordinates_cases["W2-01A"] = {
        "kind": "ddl_negative_input",
        "sql": "v26/w2/sql/generated/110_ddl_negative_w2_01a_source_inline.sql",
        "expected_constraint": "artifact_source_blob_digest_match",
        "expected_sqlstate_class": "23",
        "artifact_digest_attempted": ddl01a_artifact,
        "source_digest_declared": positive_source_digest,
        "source_digest_actual_inline_bytes": tampered_source_digest,
        "execute_step_expected": False,
    }
    coordinates_cases["W2-02A"] = {
        "kind": "ddl_negative_input",
        "sql": "v26/w2/sql/generated/111_ddl_negative_w2_02a_cwasm_inline.sql",
        "expected_constraint": "artifact_build_cwasm_blob_digest_match",
        "expected_sqlstate_class": "23",
        "scaffold_artifact_digest": ddl02a_artifact,
        "cwasm_digest_declared": positive_cwasm_digest,
        "cwasm_digest_actual_inline_bytes": sha256_bytes(tampered_cwasm),
        "execute_step_expected": False,
    }
    coordinates_cases["W2-02C-DDL"] = {
        "kind": "ddl_negative_input",
        "sql": "v26/w2/sql/generated/112_ddl_negative_w2_02c_attestation_fk.sql",
        "expected_constraint": "artifact_build_attestation_exact_build_fk",
        "expected_sqlstate": "23503",
        "scaffold_artifact_digest": ddl02c_artifact,
        "scaffold_approval_id": ddl02c_approval,
        "scaffold_attestation_id_attempted": ddl02c_attestation,
        "valid_scaffold_cwasm_digest": positive_cwasm_digest,
        "mismatched_attestation_cwasm_digest": negative_cwasm_digest,
        "execute_step_expected": False,
    }

    coordinates = {
        "schema": COORDINATES_SCHEMA,
        "spike_local": True,
        "production_semantics": "missing; these coordinates are spike fixtures only",
        "abi_version": ABI_VERSION,
        "repo_path_placeholder": REPO_PATH_PLACEHOLDER,
        "placeholder_use": "Harness substitutes an absolute repository path for @W2_REPO_ROOT@ in SQL file refs before execution.",
        "external_test_refs": {
            "scratch_only_fixture_resolver": True,
            "production_external_ref_semantics": "missing",
            "default_root_after_substitution": "<repo>/v26/w2/fixtures/external",
            "harness_executor_alignment_note": "All generated refs resolve below that controlled directory after placeholder substitution. If the executor requires an explicit scratch root (for example an environment variable), the harness must configure it before backend start and keep it lexically aligned with these refs; Lane A does not own that executor setting.",
        },
        "runtime": {
            "engine_fingerprint": runtime_fp,
            "compiler_options_digest": runtime_co,
            "manifest_path": display_path(layout.runtime_manifest_path, layout.repo_root),
            "manifest_sha256": prepared.runtime_manifest_sha256,
        },
        "artifact_digest_derivation": {
            "status": "spike-local-not-production",
            "formula": "sha256(b'v26-w2-spike-artifact-digest-v1\\0' + source_digest_bytes + b'\\0' + descriptor_digest_bytes + b'\\0' + artifact_role_utf8)",
            "descriptor_canonicalization": "UTF-8 JSON, object keys sorted recursively, no insignificant whitespace, trailing LF, SHA-256",
        },
        "seed_order": [f"v26/w2/sql/generated/{chain.seed_filename}" for chain in chains],
        "ddl_negative_order": [
            "v26/w2/sql/generated/110_ddl_negative_w2_01a_source_inline.sql",
            "v26/w2/sql/generated/111_ddl_negative_w2_02a_cwasm_inline.sql",
            "v26/w2/sql/generated/112_ddl_negative_w2_02c_attestation_fk.sql",
        ],
        "cases": coordinates_cases,
    }
    coordinates_bytes = canonical_json_bytes(coordinates)

    output_files: list[OutputFile] = []
    fixture_external_dir = layout.fixtures_dir / "external"
    for filename, (data, role, input_digests) in sorted(external_payloads.items()):
        logical = f"v26/w2/fixtures/external/{filename}"
        output_files.append(
            OutputFile(
                logical_path=logical,
                physical_path=fixture_external_dir / filename,
                data=data,
                role=role,
                generation_input_digests=input_digests,
            )
        )

    all_sql = {**seed_sql, **ddl_sql}
    template_key_by_filename = {
        chain.seed_filename: (
            "seed_with_attestation" if chain.include_attestation else "seed_without_attestation"
        )
        for chain in chains
    }
    template_key_by_filename.update(
        {
            "110_ddl_negative_w2_01a_source_inline.sql": "ddl_w2_01a",
            "111_ddl_negative_w2_02a_cwasm_inline.sql": "ddl_w2_02a",
            "112_ddl_negative_w2_02c_attestation_fk.sql": "ddl_w2_02c",
        }
    )
    for filename, sql_text in sorted(all_sql.items()):
        data = sql_text.encode("utf-8")
        logical = f"v26/w2/sql/generated/{filename}"
        role = "catalog_seed_sql" if filename.startswith("0") else "ddl_negative_input_sql"
        input_digests = {
            "probe_contract": contract_sha,
            "runtime_manifest": prepared.runtime_manifest_sha256,
            "positive_component": positive_source_digest,
            "negative_component": negative_source_digest,
            "positive_cwasm": positive_cwasm_digest,
            "negative_cwasm": negative_cwasm_digest,
            "compile_command_shape": compile_command_sha,
            "sql_template": prepared.template_digests[template_key_by_filename[filename]]["sha256"],
        }
        output_files.append(
            OutputFile(
                logical_path=logical,
                physical_path=layout.sql_generated_dir / filename,
                data=data,
                role=role,
                generation_input_digests=input_digests,
            )
        )

    output_files.append(
        OutputFile(
            logical_path="v26/w2/fixtures/catalog-coordinates.json",
            physical_path=layout.fixtures_dir / "catalog-coordinates.json",
            data=coordinates_bytes,
            role="machine_coordinate_index",
            generation_input_digests={
                "probe_contract": contract_sha,
                "runtime_manifest": prepared.runtime_manifest_sha256,
                "positive_component": positive_source_digest,
                "negative_component": negative_source_digest,
                "positive_cwasm": positive_cwasm_digest,
                "negative_cwasm": negative_cwasm_digest,
                "compile_command_shape": compile_command_sha,
            },
        )
    )

    generator_path = layout.repo_root / "v26/w2/sql/generate_fixtures.py"
    generator_bytes = read_file_bytes(generator_path, "generator source")
    generator_sha = sha256_bytes(generator_bytes)

    file_entries = []
    for output in sorted(output_files, key=lambda item: item.logical_path):
        file_entries.append(
            {
                "path": output.logical_path,
                "sha256": sha256_bytes(output.data),
                "bytes": len(output.data),
                "role": output.role,
                "generation_input_digests": dict(
                    sorted(output.generation_input_digests.items())
                ),
            }
        )

    manifest = {
        "schema": FIXTURE_MANIFEST_SCHEMA,
        "generator": {
            "path": "v26/w2/sql/generate_fixtures.py",
            "version": GENERATOR_VERSION,
            "sha256": generator_sha,
        },
        "spike_local": True,
        "production_semantics": "missing; fixture does not implement production trust-chain semantics",
        "repo_path_placeholder": REPO_PATH_PLACEHOLDER,
        "determinism": {
            "identical_inputs_produce_identical_outputs": True,
            "compiler_reproducibility_check": "each component compiled twice with the frozen offline command shape and byte equality required",
            "json_encoding": "canonical UTF-8 JSON with sorted keys, no insignificant whitespace, trailing LF",
        },
        "artifact_digest_derivation": coordinates["artifact_digest_derivation"],
        "generation_inputs": {
            "probe_contract": {
                "path": display_path(layout.probe_contract_path, layout.repo_root),
                "sha256": prepared.probe_contract_sha256,
                "bytes": prepared.probe_contract_bytes,
            },
            "runtime_manifest": {
                "path": display_path(layout.runtime_manifest_path, layout.repo_root),
                "sha256": prepared.runtime_manifest_sha256,
                "bytes": prepared.runtime_manifest_bytes,
            },
            "positive_component": {
                "path": display_path(prepared.positive.path, layout.repo_root),
                "sha256": prepared.positive.sha256,
                "bytes": prepared.positive.bytes,
            },
            "negative_component": {
                "path": display_path(prepared.negative.path, layout.repo_root),
                "sha256": prepared.negative.sha256,
                "bytes": prepared.negative.bytes,
            },
            "templates": prepared.template_digests,
            "compile_command_shape_sha256": compile_command_sha,
        },
        "compile_command_shape": compile_command_shape,
        "derived_digests": {
            "positive_cwasm": positive_cwasm_digest,
            "negative_cwasm": negative_cwasm_digest,
            "tampered_positive_source": tampered_source_digest,
            "tampered_positive_cwasm": sha256_bytes(tampered_cwasm),
            "malformed_cwasm": malformed_cwasm_digest,
            "mismatched_engine_fingerprint": mismatch_fp,
            "mismatched_compiler_options_digest": mismatch_co,
        },
        "file_coverage": {
            "covers_all_payload_files_emitted_by_generator": True,
            "manifest_self_entry_present": False,
            "manifest_self_omission_reason": "a finite manifest cannot practically contain the SHA-256 fixed point of its own final bytes; manifest.json indexes every other emitted payload file and is itself canonical deterministic output",
        },
        "file_count": len(file_entries),
        "files": file_entries,
    }
    manifest_bytes = canonical_json_bytes(manifest)

    outputs = {output.logical_path: output.data for output in output_files}
    outputs["v26/w2/fixtures/manifest.json"] = manifest_bytes

    input_summary = {
        "probe_contract_sha256": prepared.probe_contract_sha256,
        "runtime_manifest_sha256": prepared.runtime_manifest_sha256,
        "positive_component_sha256": prepared.positive.sha256,
        "negative_component_sha256": prepared.negative.sha256,
        "positive_cwasm_sha256": positive_cwasm_digest,
        "negative_cwasm_sha256": negative_cwasm_digest,
        "runtime_engine_fingerprint": runtime_fp,
        "runtime_compiler_options_digest": runtime_co,
        "payload_file_count": len(file_entries),
        "manifest_sha256": sha256_bytes(manifest_bytes),
    }
    return GenerationResult(
        outputs=outputs,
        payload_files=output_files,
        manifest=manifest,
        coordinates=coordinates,
        input_summary=input_summary,
    )


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(
        prefix=f".{path.name}.tmp-", dir=path.parent
    )
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(temp, 0o644)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def clean_generated_dirs(layout: Layout, output_files: list[OutputFile]) -> None:
    expected_external = {
        output.physical_path.name
        for output in output_files
        if output.logical_path.startswith("v26/w2/fixtures/external/")
    }
    external_dir = layout.fixtures_dir / "external"
    external_dir.mkdir(parents=True, exist_ok=True)
    for child in external_dir.iterdir():
        if child.name not in expected_external:
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()

    expected_sql = {
        output.physical_path.name
        for output in output_files
        if output.logical_path.startswith("v26/w2/sql/generated/")
    }
    layout.sql_generated_dir.mkdir(parents=True, exist_ok=True)
    for child in layout.sql_generated_dir.iterdir():
        if child.name not in expected_sql:
            if child.is_dir() and not child.is_symlink():
                shutil.rmtree(child)
            else:
                child.unlink()


def write_generation(layout: Layout, result: GenerationResult) -> None:
    payload_outputs = result.payload_files
    clean_generated_dirs(layout, payload_outputs)
    for output in payload_outputs:
        atomic_write(output.physical_path, output.data)
    atomic_write(
        layout.fixtures_dir / "manifest.json",
        result.outputs["v26/w2/fixtures/manifest.json"],
    )


def dry_run_summary(layout: Layout, prepared: PreparedInputs) -> dict[str, Any]:
    cargo_manifest = layout.repo_root / "v26/w2/pgrx/Cargo.toml"
    return {
        "status": "dry-run-ok",
        "probe_contract": {
            "path": display_path(layout.probe_contract_path, layout.repo_root),
            "sha256": prepared.probe_contract_sha256,
            "bytes": prepared.probe_contract_bytes,
        },
        "runtime_manifest": {
            "path": display_path(layout.runtime_manifest_path, layout.repo_root),
            "sha256": prepared.runtime_manifest_sha256,
            "bytes": prepared.runtime_manifest_bytes,
            "engine_fingerprint": prepared.runtime.engine_fingerprint,
            "compiler_options_digest": prepared.runtime.compiler_options_digest,
        },
        "positive_component": {
            "path": display_path(prepared.positive.path, layout.repo_root),
            "sha256": prepared.positive.sha256,
            "bytes": prepared.positive.bytes,
        },
        "negative_component": {
            "path": display_path(prepared.negative.path, layout.repo_root),
            "sha256": prepared.negative.sha256,
            "bytes": prepared.negative.bytes,
        },
        "compiler_cargo_manifest_present": cargo_manifest.is_file(),
    }


def make_default_layout(args: argparse.Namespace, repo_root: Path) -> Layout:
    def optional_path(value: str | None) -> Path | None:
        return Path(value) if value else None

    return Layout(
        repo_root=repo_root,
        probe_contract_path=Path(args.probe_contract)
        if Path(args.probe_contract).is_absolute()
        else repo_root / args.probe_contract,
        runtime_manifest_path=Path(args.runtime_manifest)
        if Path(args.runtime_manifest).is_absolute()
        else repo_root / args.runtime_manifest,
        components_root=repo_root / "v26/w2/components",
        fixtures_dir=repo_root / "v26/w2/fixtures",
        sql_generated_dir=repo_root / "v26/w2/sql/generated",
        templates_dir=repo_root / "v26/w2/sql/templates",
        positive_component_override=optional_path(args.positive_component),
        negative_component_override=optional_path(args.negative_component),
    )


def fake_compile_for_selftest(input_path: Path, output_path: Path, repo_root: Path) -> None:
    del repo_root
    data = input_path.read_bytes()
    output_path.write_bytes(b"W2-LANE-A-SELFTEST-CWASM\x00" + hashlib.sha256(data).digest())


def run_self_test(repo_root: Path) -> int:
    fixtures_root = repo_root / "v26/w2/fixtures"
    fixtures_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".lane-a-selftest-", dir=fixtures_root) as temp_name:
        temp_root = Path(temp_name)
        input_dir = temp_root / "mock-inputs"
        input_dir.mkdir(parents=True)
        positive = input_dir / "w2-state-probe.component.wasm"
        negative = input_dir / "w2-host-import-negative.component.wasm"
        positive_data = b"\x00asm\x01\x00\x00\x00W2-LANE-A-SELFTEST-POSITIVE\n"
        negative_data = b"\x00asm\x01\x00\x00\x00W2-LANE-A-SELFTEST-HOST-IMPORT-NEGATIVE\n"
        positive.write_bytes(positive_data)
        negative.write_bytes(negative_data)

        def digest(data: bytes) -> str:
            return hashlib.sha256(data).hexdigest()

        probe_contract = {
            "schema": "v26-w2-probe-contract-selftest-v1",
            "abi_version": ABI_VERSION,
            "artifacts": {
                "positive_state_probe": {
                    "path": str(positive),
                    "sha256": digest(positive_data),
                    "bytes": len(positive_data),
                    "imports": [],
                    "exports": ["step"],
                },
                "host_import_negative": {
                    "path": str(negative),
                    "sha256": digest(negative_data),
                    "bytes": len(negative_data),
                    "imports": ["w2:selftest/import"],
                    "exports": ["step"],
                },
            },
        }
        probe_contract_path = input_dir / "probe-contract.json"
        probe_contract_path.write_bytes(canonical_json_bytes(probe_contract))
        engine_fp = digest(b"selftest engine fingerprint")
        compiler_options = digest(b"selftest compiler options")
        runtime_manifest = {
            "schema": "v26-w2-runtime-manifest-selftest-v1",
            "spike_local": True,
            "production_semantics": "missing non-production selftest",
            "engine_fingerprint": engine_fp,
            "compiler_options_digest": compiler_options,
        }
        runtime_manifest_path = input_dir / "runtime-manifest.json"
        runtime_manifest_path.write_bytes(canonical_json_bytes(runtime_manifest))

        results: list[GenerationResult] = []
        for run_index in (1, 2):
            out_root = temp_root / f"out{run_index}"
            layout = Layout(
                repo_root=repo_root,
                probe_contract_path=probe_contract_path,
                runtime_manifest_path=runtime_manifest_path,
                components_root=input_dir,
                fixtures_dir=out_root / "fixtures",
                sql_generated_dir=out_root / "sql" / "generated",
                templates_dir=repo_root / "v26/w2/sql/templates",
            )
            prepared = prepare_inputs(layout)
            result = build_generation(layout, prepared, fake_compile_for_selftest)
            write_generation(layout, result)
            results.append(result)

        if results[0].outputs != results[1].outputs:
            raise GenerationError("self-test generation was not byte-for-byte reproducible")
        required = {
            "v26/w2/fixtures/manifest.json",
            "v26/w2/fixtures/catalog-coordinates.json",
            "v26/w2/fixtures/external/source-positive-a.component.wasm",
            "v26/w2/fixtures/external/source-positive-b-tampered.component.wasm",
            "v26/w2/fixtures/external/cwasm-positive-a.cwasm",
            "v26/w2/fixtures/external/cwasm-positive-b-swapped.cwasm",
            "v26/w2/sql/generated/010_seed_positive_chain.sql",
            "v26/w2/sql/generated/022_seed_w2_02c_attestation_missing.sql",
            "v26/w2/sql/generated/110_ddl_negative_w2_01a_source_inline.sql",
            "v26/w2/sql/generated/111_ddl_negative_w2_02a_cwasm_inline.sql",
            "v26/w2/sql/generated/112_ddl_negative_w2_02c_attestation_fk.sql",
        }
        missing = required - set(results[0].outputs)
        if missing:
            raise GenerationError(f"self-test missing expected outputs: {sorted(missing)}")
        coordinates = results[0].coordinates
        runtime_cases = [
            "W2-POS-01",
            "W2-ZI-01",
            "W2-01B",
            "W2-02B",
            "W2-02C",
            "W2-03A",
            "W2-03B",
            "W2-03C",
        ]
        artifact_digests = {
            coordinates["cases"][case]["artifact_digest"] for case in runtime_cases
        }
        if len(artifact_digests) != len(runtime_cases):
            raise GenerationError("self-test runtime fixture artifact digests are not distinct")
        if coordinates["cases"]["W2-02C"]["attestation_id"] is not None:
            raise GenerationError("self-test W2-02C runtime fixture unexpectedly has attestation")
        manifest = results[0].manifest
        if manifest["file_count"] != len(manifest["files"]):
            raise GenerationError("self-test manifest file count mismatch")
        if any(not is_sha256_hex(entry["sha256"]) for entry in manifest["files"]):
            raise GenerationError("self-test manifest contains malformed file sha256")
        print(
            "SELFTEST PASS "
            f"payload_files={manifest['file_count']} "
            f"manifest_sha256={results[0].input_summary['manifest_sha256']}"
        )
        return 0


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate deterministic v26 W2 Lane A catalog/trust-chain fixtures."
    )
    parser.add_argument(
        "--probe-contract",
        default="v26/w2/components/probe-contract.json",
        help="Lane C probe contract JSON (default: %(default)s)",
    )
    parser.add_argument(
        "--runtime-manifest",
        default="v26/w2/pgrx/runtime-manifest.json",
        help="Lane B runtime manifest JSON (default: %(default)s)",
    )
    parser.add_argument(
        "--positive-component",
        default=None,
        help="optional explicit positive component path; normally discovered from probe contract/frozen filename",
    )
    parser.add_argument(
        "--negative-component",
        default=None,
        help="optional explicit host-import negative component path; normally discovered from probe contract/frozen filename",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate inputs and print resolved digests without compiling or writing fixtures",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="run an ephemeral mock-input self-test under Lane A fixtures; does not read real inputs or write final fixtures",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parents[3]

    try:
        if args.self_test:
            if args.dry_run:
                raise InputError("--self-test and --dry-run are mutually exclusive")
            return run_self_test(repo_root)

        layout = make_default_layout(args, repo_root)
        prepared = prepare_inputs(layout)
        if args.dry_run:
            summary = dry_run_summary(layout, prepared)
            print(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2))
            return 0

        result = build_generation(layout, prepared, compile_with_frozen_command)
        write_generation(layout, result)
        print(
            "GENERATED "
            f"payload_files={len(result.payload_files)} "
            f"manifest=v26/w2/fixtures/manifest.json "
            f"manifest_sha256={result.input_summary['manifest_sha256']}"
        )
        return 0
    except (InputError, GenerationError) as exc:
        print(f"ERROR {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
