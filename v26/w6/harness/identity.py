"""Deterministic W6 fixture identity deriver/verifier (Lane D, spike-only).

The module never uses Lane C's recipe artifact digests or UUIDs as authoritative
identity values.  It measures artifact bytes, recomputes descriptor canonical
digests, derives provenance-meaningful source coordinates, and then applies the
registry-frozen artifact-digest preimage exactly.
"""
from __future__ import annotations

import copy
import json
import os
import re
from pathlib import Path
import subprocess
import uuid
from typing import Any

from .common import (
    ROOT,
    HarnessError,
    canonical_json_bytes,
    canonical_sha256,
    load_json,
    pretty_json_text,
    repo_relative,
    sha256_bytes,
    sha256_file,
    scrub_string,
    write_text_if_changed,
)

PLAN_PATH = "docs/plans/v26-w6-multilang-body-plan-2026-12-06.md"
PLAN_SHA256 = "40bb2b8e2b55e3084caf28315edba31eeeff7d0a0420eaeb32f9c2c235e3ff71"
REGISTRY_PATH = "v26/w6/registry.json"
REGISTRY_SHA256 = "3d5625ae93c87ab975a56f82b78144e48369e37b5c1bbfdaed5dcb63a385b334"
ADJUDICATION_PATH = "docs/reviews/v26-w6-oracle-adjudication-2026-12-06.md"
ADJUDICATION_SHA256 = "7c7f6b2b3b6ae51596caa87495e6276d1c71745abe93eae7b3afb21335ba174c"
EXPECTED_ABI_PATH = "v26/w6/abi/expected_abi.json"
BUILD_MANIFEST_PATH = "v26/w6/fixtures/build-manifest.json"
MUTATION_MANIFEST_PATH = "v26/w6/abi_negatives/artifacts/mutation-manifest.json"
IDENTITIES_PATH = "v26/w6/fixtures/identities.json"
FIXTURE_MANIFEST_PATH = "v26/w6/fixtures/manifest.json"
CONTRACT_WIT_PATH = "v26/contracts/wit/fiber.wit"
HOST_CWASM_COMPILE = "v26/w6/host/target/debug/w6_cwasm_compile"

ABI_VERSION = "w6-pgagent-fiber-step-result-v1"
PROFILE = "standard32/cm32p2"
SOURCE_DIGEST_DOMAIN = "v26-w6-spike-source-digest-v1"
ARTIFACT_DIGEST_DOMAIN = "v26-w6-spike-artifact-digest-v1"
APPROVAL_UUID_DOMAIN = "v26-w6-spike-approval-id-v1"
ATTESTATION_UUID_DOMAIN = "v26-w6-spike-attestation-id-v1"

V_CASES = [f"V{i:02d}" for i in range(1, 15)]
XP_CASES = [f"XP{i:02d}" for i in range(1, 9)]
FIXTURE_ORDER = ["c17-positive", "cpp20-positive", "baseline-wat-control"] + V_CASES + XP_CASES + ["W6-SEM-01"]
FIXTURE_ID_MAPPING = {
    "c17-positive": "c17-positive",
    "cpp20-positive": "cpp20-positive",
    "baseline-wat-control": "baseline-wat-control",
    **{case: case for case in V_CASES},
    **{case: case for case in XP_CASES},
    "W6-SEM-01": "W6-SEM-01",
}

APPROVAL_UUID_PREIMAGE_PARTS = [
    "literal:approval",
    "fixture_id",
    "artifact_role",
    "frontend.lang",
    "frontend.driver",
    "frontend.driver_version",
    "frontend.flags_sha256",
    "source_digest",
    "descriptor_digest",
    "component_sha256",
    "cwasm_digest_or_literal_<null>",
    "presentation_lane",
    "source_lane",
]
ATTESTATION_UUID_PREIMAGE_PARTS = [
    "literal:attestation",
    "fixture_id",
    "artifact_digest",
    "expected_runtime_result",
    "abi_version",
    "profile",
]


def canonical_digest(value: Any) -> str:
    return canonical_sha256(value)


def command_argv_digest(argv: list[str]) -> str:
    return canonical_sha256(argv)


def redact_repo_strings(value: Any) -> Any:
    root = str(ROOT)
    if isinstance(value, str):
        return scrub_string(value.replace(root, "<repo>"))
    if isinstance(value, list):
        return [redact_repo_strings(item) for item in value]
    if isinstance(value, dict):
        return {key: redact_repo_strings(item) for key, item in value.items()}
    return value


def validate_file_coordinate(entry: dict[str, Any], *, label: str) -> dict[str, Any]:
    path = ROOT / entry["path"]
    if not path.exists():
        raise HarnessError(f"{label} missing: {entry['path']}")
    actual = sha256_file(path)
    if actual != entry["sha256"]:
        raise HarnessError(f"{label} digest mismatch for {entry['path']}: actual={actual} recorded={entry['sha256']}")
    size = path.stat().st_size
    if "size_bytes" in entry and size != entry["size_bytes"]:
        raise HarnessError(f"{label} size mismatch for {entry['path']}: actual={size} recorded={entry['size_bytes']}")
    return {"path": entry["path"], "sha256": actual, "size_bytes": size}


def compile_positive_cwasm(lang: str) -> dict[str, Any]:
    """Ensure the Lane D-owned positive cwasm exists and validate its compile receipt."""
    component_rel = f"v26/w6/artifacts/positive/{lang}/{lang}.component.wasm"
    output_rel = f"v26/w6/harness/cwasm/{lang}-positive.cwasm"
    stdout_rel = f"v26/w6/harness/cwasm/{lang}-positive.cwasm-compile.stdout.json"
    stderr_rel = f"v26/w6/harness/cwasm/{lang}-positive.cwasm-compile.stderr"
    compiler = ROOT / HOST_CWASM_COMPILE
    if not compiler.exists():
        raise HarnessError(f"host cwasm compiler missing: {HOST_CWASM_COMPILE}")
    output = ROOT / output_rel
    stdout_path = ROOT / stdout_rel
    stderr_path = ROOT / stderr_rel
    command = [HOST_CWASM_COMPILE, "--component", component_rel, "--output", output_rel]
    if not output.exists():
        done = subprocess.run(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
            check=False,
        )
        # These are Lane D build receipts, not gate evidence.  They are create-only
        # when absent so a later regeneration cannot silently rewrite history.
        try:
            with stdout_path.open("xb") as handle:
                handle.write(done.stdout)
        except FileExistsError as exc:
            raise HarnessError(f"compile stdout receipt already exists: {stdout_rel}") from exc
        try:
            with stderr_path.open("xb") as handle:
                handle.write(done.stderr)
        except FileExistsError as exc:
            raise HarnessError(f"compile stderr receipt already exists: {stderr_rel}") from exc
        if done.returncode != 0:
            raise HarnessError(f"positive cwasm compile failed for {lang}; see {stdout_rel}")
    for required in (stdout_path, stderr_path):
        if not required.exists():
            raise HarnessError(f"positive cwasm compile receipt missing: {repo_relative(required)}")
    try:
        receipt = json.loads(stdout_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise HarnessError(f"positive cwasm compile receipt is not JSON: {stdout_rel}") from exc
    component_digest = sha256_file(ROOT / component_rel)
    cwasm_digest = sha256_file(output)
    if receipt.get("component_sha256") != component_digest:
        raise HarnessError(f"{lang} compile receipt component digest mismatch")
    if receipt.get("cwasm_sha256") != cwasm_digest:
        raise HarnessError(f"{lang} compile receipt cwasm digest mismatch")
    if receipt.get("double_compile_byte_equal") is not True:
        raise HarnessError(f"{lang} cwasm double-compile byte equality is not recorded as true")
    if receipt.get("output_path") != output_rel:
        raise HarnessError(f"{lang} compile receipt output path mismatch")
    return {
        "component_path": component_rel,
        "component_sha256": component_digest,
        "cwasm_path": output_rel,
        "cwasm_sha256": cwasm_digest,
        "cwasm_len": output.stat().st_size,
        "double_compile_byte_equal": True,
        "compile_stdout_receipt": {"path": stdout_rel, "sha256": sha256_file(stdout_path)},
        "compile_stderr_receipt": {"path": stderr_rel, "sha256": sha256_file(stderr_path)},
        "compile_command": command,
    }


def deterministic_uuid(domain: str, parts: list[str]) -> str:
    preimage = domain.encode("utf-8") + b"\0" + b"\0".join(part.encode("utf-8") for part in parts)
    digest = bytearray(__import__("hashlib").sha256(preimage).digest()[:16])
    digest[6] = (digest[6] & 0x0F) | 0x50
    digest[8] = (digest[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(digest)))


def derive_artifact_digest(source_digest: str, descriptor_digest: str, artifact_role: str) -> str:
    preimage = (
        ARTIFACT_DIGEST_DOMAIN.encode("utf-8")
        + b"\0"
        + bytes.fromhex(source_digest)
        + b"\0"
        + bytes.fromhex(descriptor_digest)
        + b"\0"
        + artifact_role.encode("utf-8")
    )
    return sha256_bytes(preimage)


def derive_source_digest(source_coordinate: dict[str, Any]) -> str:
    preimage = SOURCE_DIGEST_DOMAIN.encode("utf-8") + b"\0" + canonical_json_bytes(source_coordinate)
    return sha256_bytes(preimage)


def case_prefix(case_id: str) -> str:
    if case_id.startswith("XP"):
        return case_id.lower()
    if case_id == "W6-SEM-01":
        return "w6-sem-01"
    if case_id == "baseline-wat-control":
        return "baseline"
    return case_id.lower()


def command_digests_for(case_id: str, mutation_manifest: dict[str, Any]) -> list[dict[str, str]]:
    prefix = case_prefix(case_id) + "."
    rows = []
    for record in mutation_manifest.get("command_records", []):
        command_id = record.get("id", "")
        if command_id.startswith(prefix):
            argv = record.get("argv")
            if not isinstance(argv, list) or not all(isinstance(x, str) for x in argv):
                raise HarnessError(f"mutation command {command_id} lacks an argv array")
            rows.append({"id": command_id, "argv_sha256": command_argv_digest(argv)})
    rows.sort(key=lambda row: row["id"])
    return rows


def compile_command_for(case_id: str, mutation_manifest: dict[str, Any]) -> list[str] | None:
    wanted = case_prefix(case_id) + ".compile"
    for record in mutation_manifest.get("command_records", []):
        if record.get("id") == wanted:
            argv = record.get("argv")
            if isinstance(argv, list) and all(isinstance(x, str) for x in argv):
                return argv
    return None


def mutation_coordinate(case_id: str, entry: dict[str, Any]) -> dict[str, Any]:
    mutation = copy.deepcopy(entry.get("mutation") or {})
    # Keep only semantic coordinates and expectations, never Lane C digest/UUID recipes.
    allowed_keys = {
        "baseline_wat_control_is_not_language_positive",
        "component_byte_difference_count",
        "construction_presentation",
        "core_module_byte_identical_to_baseline",
        "defect",
        "deliberate_mutation",
        "dimension",
        "exercise_corpus_case_ids",
        "expected",
        "gh_expected",
        "hg_direction_required_realizable",
        "hg_recipe",
        "mandatory_core_consequence",
        "mutated_variable",
        "parser_level_rejection_before_wasmtime_decode",
        "pass_criteria",
        "required_abi",
        "w6_miss_01_triggered",
    }
    coordinate = {key: value for key, value in mutation.items() if key in allowed_keys}
    coordinate.update({
        "case_id": case_id,
        "kind": entry.get("kind"),
        "expected_runtime_result_lane_c": entry.get("expected_runtime_result"),
    })
    return redact_repo_strings(coordinate)


def path_coordinate_with_digest(path: Path, *, label: str) -> dict[str, Any]:
    if not path.exists():
        raise HarnessError(f"{label} missing: {path}")
    rel = repo_relative(path)
    return {"path": rel, "sha256": sha256_file(path), "size_bytes": path.stat().st_size}


def stable_tool_coordinate(tool: dict[str, Any]) -> dict[str, Any]:
    """Stable tool identity without making local absolute paths literal evidence."""
    path = str(tool.get("path", ""))
    resolved = str(tool.get("resolved_path", ""))
    return {
        "path_redacted": scrub_string(path),
        "path_sha256": sha256_bytes(path.encode("utf-8")),
        "resolved_path_redacted": scrub_string(resolved),
        "resolved_path_sha256": sha256_bytes(resolved.encode("utf-8")),
        "version_first_line": tool.get("version_first_line"),
        "expected_version_first_line": tool.get("expected_version_first_line"),
        "exact_version_observed": tool.get("exact_version_observed"),
        "version_stdout_sha256": tool.get("version_stdout_sha256"),
        "version_stderr_sha256": tool.get("version_stderr_sha256"),
    }


def stable_build_provenance_projection(lang: str, build_manifest: dict[str, Any]) -> dict[str, Any]:
    """Canonical contract-relevant Lane A projection used as source-digest input.

    Deliberately excludes the mutable whole-file digest of build-manifest.json;
    that file digest is recorded only as corroborating metadata in the fixture
    manifest outside source_digest derivation.
    """
    artifacts = build_manifest["positive_artifacts"][lang]
    repro_coordinate = validate_file_coordinate(build_manifest["reproducibility_file"], label="reproducibility file")
    repro = load_json(ROOT / repro_coordinate["path"])
    xbuild_coordinate = validate_file_coordinate(build_manifest["xbuild_evidence_file"], label="xbuild evidence file")
    xbuild = load_json(ROOT / xbuild_coordinate["path"])
    toolchain_coordinate = validate_file_coordinate(build_manifest["toolchain_json"], label="toolchain json")
    import_audit_coordinate = validate_file_coordinate(build_manifest["import_and_shape_audit_file"], label="import/shape audit file")
    tools = build_manifest.get("tools", {})
    tool_names = ["clang", "clang++", "wasm-ld", "wasm-tools"]
    missing_tools = [name for name in tool_names if name not in tools]
    if missing_tools:
        raise HarnessError(f"Lane A tool provenance missing: {missing_tools}")
    return {
        "projection_schema_version": "w6-build-provenance-projection-v1",
        "tools": {name: stable_tool_coordinate(tools[name]) for name in tool_names},
        "toolchain_json_file": toolchain_coordinate,
        "env": {"LC_ALL": (build_manifest.get("env") or {}).get("LC_ALL"), "env_allowlist": build_manifest.get("env_allowlist")},
        "compile_flags_sha256": build_manifest["source_inputs"][lang]["compile_flags_sha256"],
        "link_flags_sha256": build_manifest["link_flags_sha256"],
        "link_flags_redacted": redact_repo_strings(build_manifest["link_flags"]),
        "source_artifact_digests": {
            role: validate_file_coordinate(artifacts[role], label=f"{lang} {role} artifact")
            for role in ("core", "embedded", "component")
        },
        "reproducibility": {
            "file": repro_coordinate,
            "all_compared_outputs_byte_equal": repro.get("all_compared_outputs_byte_equal"),
            "double_build_byte_equal": repro.get("all_compared_outputs_byte_equal"),
        },
        "xbuild_evidence": {
            "file": xbuild_coordinate,
            "all_controls_satisfied": xbuild.get("all_controls_satisfied"),
        },
        "safety_facts": {
            "component_new_reject_legacy_names_used": build_manifest.get("component_new_reject_legacy_names_used"),
            "allow_undefined_used": build_manifest.get("allow_undefined_used"),
        },
        "import_and_shape_audit_file": import_audit_coordinate,
        "mutable_build_manifest_file_digest_is_source_input": False,
    }


def measure_producers_sections() -> dict[str, Any]:
    """Read-only measurement of existing wasm-tools print producers sections."""
    pattern = re.compile(r'\(processed-by\s+"([^"]+)"\s+"([^"]+)"\)')
    measured: dict[str, Any] = {}
    for lang in ("c17", "cpp20"):
        rel = f"v26/w6/artifacts/positive/{lang}/{lang}.component.print.txt"
        path = ROOT / rel
        if not path.exists():
            return {
                "measured": False,
                "missing_reason": f"required existing print output absent: {rel}",
                "distinguishes_frontends": False,
                "w6_miss_02_triggered": True,
            }
        entries = sorted(set(pattern.findall(path.read_text(encoding="utf-8", errors="replace"))))
        measured[lang] = {
            "print_file": {"path": rel, "sha256": sha256_file(path), "size_bytes": path.stat().st_size},
            "processed_by_entries": [{"name": name, "version": version} for name, version in entries],
            "processed_by_entries_sha256": canonical_sha256(entries),
        }
    c17 = measured["c17"]["processed_by_entries"]
    cpp = measured["cpp20"]["processed_by_entries"]
    distinguishes = c17 != cpp
    return {
        "measured": True,
        "measurement_basis": "read-only parse of existing Lane A wasm-tools component print @producers processed-by entries; identical entries and/or stripped/absent sections mean the clang producers corroborating signal does not distinguish frontends in the inspected artifacts",
        "c17": measured["c17"],
        "cpp20": measured["cpp20"],
        "entries_equal": c17 == cpp,
        "distinguishes_frontends": distinguishes,
        "w6_miss_02_triggered": not distinguishes,
        "corroborating_signal_only": True,
        "w6_miss_02_meaning": "the clang producers corroborating signal does not distinguish C17/C++20 in these inspected artifacts; this does not claim clang inherently cannot emit distinguishing producers metadata",
        "does_not_claim_clang_inherently_cannot_emit_producers_metadata": True,
    }


def positive_source_coordinate(
    lang: str,
    build_manifest: dict[str, Any],
    compile_info: dict[str, Any],
    contract_wit: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, str]]:
    source_inputs = build_manifest["source_inputs"][lang]
    driver = "clang" if lang == "c17" else "clang++"
    frontend = {
        "lang": lang,
        "driver": driver,
        "driver_version": build_manifest.get("tools", {}).get(driver, {}).get("expected_version_first_line", "23.1.6").split()[-1],
        "flags_sha256": source_inputs["compile_flags_sha256"],
    }
    body = validate_file_coordinate(source_inputs["body"], label=f"{lang} body source")
    glue = validate_file_coordinate(source_inputs["glue"], label=f"{lang} glue source")
    artifact_coords = build_manifest["positive_artifacts"][lang]
    coordinate = {
        "schema_version": "w6-source-coordinate-v1",
        "coordinate_kind": "positive",
        "fixture_id": f"{lang}-positive",
        "artifact_role": "positive",
        "source_lane": lang,
        "presentation_lane": lang,
        "frontend": frontend,
        "sources": [
            {"role": "body", **body},
            {"role": "glue", **glue},
        ],
        "compile_flags_sha256": source_inputs["compile_flags_sha256"],
        "compile_flags_redacted": redact_repo_strings(source_inputs["compile_flags"]),
        "compile_flags_digest_formula": "sha256(canonical_json_bytes(exact compile flag array)); canonical JSON is UTF-8, sorted keys, no whitespace, trailing LF",
        "link_flags_sha256": build_manifest["link_flags_sha256"],
        "contract_wit": contract_wit,
        "build_provenance": stable_build_provenance_projection(lang, build_manifest),
        "cwasm_provenance": {
            "path": compile_info["cwasm_path"],
            "sha256": compile_info["cwasm_sha256"],
            "double_compile_byte_equal": compile_info["double_compile_byte_equal"],
        },
    }
    return redact_repo_strings(coordinate), frontend


def frontend_for_mutation_entry(
    case_id: str,
    entry: dict[str, Any],
    mutation_manifest: dict[str, Any],
    positive_frontends: dict[str, dict[str, str]],
) -> dict[str, str]:
    base = dict(entry["frontend"])
    if case_id in ("XP07", "XP08"):
        underlying = entry["source_lane"]
        return dict(positive_frontends[underlying])
    compile_argv = compile_command_for(case_id, mutation_manifest)
    if compile_argv is not None:
        flags_sha256 = command_argv_digest(compile_argv)
    else:
        flags_coordinate = {
            "schema_version": "w6-frontend-flags-v1",
            "kind": "wat-or-component-mutation-generation",
            "fixture_id": case_id,
            "driver": base["driver"],
            "driver_version": base["driver_version"],
            "command_digests": command_digests_for(case_id, mutation_manifest),
        }
        flags_sha256 = canonical_sha256(flags_coordinate)
    return {
        "lang": base["lang"],
        "driver": base["driver"],
        "driver_version": base["driver_version"],
        "flags_sha256": flags_sha256,
    }


def negative_source_coordinate(
    case_id: str,
    entry: dict[str, Any],
    mutation_manifest: dict[str, Any],
    frontend: dict[str, str],
    positive_coordinates: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    source_files = [validate_file_coordinate(item, label=f"{case_id} source file") for item in entry.get("source_files", [])]
    if not source_files:
        raise HarnessError(f"{case_id} has no provenance source files")
    generator_path = mutation_manifest.get("generator", {}).get("path", "v26/w6/abi_negatives/gen_negatives.py")
    generator_file = ROOT / generator_path
    generation = {
        "mutation_manifest_path": MUTATION_MANIFEST_PATH,
        "mutation_manifest_sha256": sha256_file(ROOT / MUTATION_MANIFEST_PATH),
        "generator_path": generator_path,
        "generator_sha256": sha256_file(generator_file) if generator_file.exists() else None,
        "generator_version": mutation_manifest.get("generator", {}).get("version"),
        "command_digests": command_digests_for(case_id, mutation_manifest),
    }
    coordinate: dict[str, Any] = {
        "schema_version": "w6-source-coordinate-v1",
        "coordinate_kind": "negative-or-control",
        "fixture_id": case_id,
        "artifact_role": entry["artifact_role"],
        "source_lane": entry["source_lane"],
        "presentation_lane": entry["presentation_lane"],
        "frontend": frontend,
        "sources": source_files,
        "mutation_coordinate": mutation_coordinate(case_id, entry),
        "generation": generation,
    }
    compile_argv = compile_command_for(case_id, mutation_manifest)
    if compile_argv is not None:
        coordinate["compile_command"] = {
            "argv_sha256": command_argv_digest(compile_argv),
            "argv_redacted": redact_repo_strings(compile_argv),
            "digest_formula": "sha256(canonical_json_bytes(exact recorded compile argv))",
        }
    if case_id in ("XP07", "XP08"):
        source_lane = entry["source_lane"]
        if source_lane not in positive_coordinates:
            raise HarnessError(f"{case_id} positive source provenance unavailable for {source_lane}")
        coordinate["real_positive_source_provenance"] = copy.deepcopy(positive_coordinates[source_lane])
        coordinate["copy_presentation_recipe"] = {
            "source_files": source_files,
            "presentation_lane": entry["presentation_lane"],
            "source_lane": source_lane,
            "rule": "real positive source provenance plus copy/presentation recipe; never an opaque copy-only recipe",
        }
    return redact_repo_strings(coordinate)


def uuid_parts_approval(record: dict[str, Any]) -> list[str]:
    frontend = record["frontend"]
    return [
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


def uuid_parts_attestation(record: dict[str, Any]) -> list[str]:
    return [
        "attestation",
        record["fixture_id"],
        record["artifact_digest"],
        record["expected_runtime_result"],
        record["abi_version"],
        record["profile"],
    ]


def expected_uuid_pair(record_without_ids: dict[str, Any]) -> tuple[str, str]:
    approval = deterministic_uuid(APPROVAL_UUID_DOMAIN, uuid_parts_approval(record_without_ids))
    attestation = deterministic_uuid(ATTESTATION_UUID_DOMAIN, uuid_parts_attestation(record_without_ids))
    return approval, attestation


def gh_expected_for_case(case_id: str, registry: dict[str, Any]) -> dict[str, Any] | None:
    for case in registry.get("abi_negative_matrix", {}).get("cases", []):
        if case.get("case_id") == case_id:
            spec = case.get("directions", {}).get("GH", {})
            return spec.get("expected") or spec.get("expected_when_constructible")
    return None


def null_cwasm_digest_is_eligible(fixture_id: str, artifact_role: str, registry: dict[str, Any]) -> bool:
    """Apply digest_and_identity_rules.null_cwasm_digest_eligibility exactly.

    Only artifact-negative G→H inputs whose own bytes are frozen to reject at
    component_byte_parse before decode/precompile are eligible.  That covers
    V11 step_async and V14 not_a_component in the current registry.  Positives,
    controls/baselines, semantic controls, XP artifacts, and later-stage
    negatives are never eligible merely because precompilation is inconvenient.
    """
    if artifact_role != "negative" or fixture_id not in V_CASES:
        return False
    expected = gh_expected_for_case(fixture_id, registry) or {}
    return expected.get("stage") == "component_byte_parse"


def validate_null_cwasm_digest_eligibility(fixture_id: str, artifact_role: str, cwasm_digest: str | None, registry: dict[str, Any]) -> dict[str, Any]:
    eligible = null_cwasm_digest_is_eligible(fixture_id, artifact_role, registry)
    expected = gh_expected_for_case(fixture_id, registry) if fixture_id in V_CASES else None
    detail = {
        "fixture_id": fixture_id,
        "artifact_role": artifact_role,
        "cwasm_digest_null": cwasm_digest is None,
        "null_eligible": eligible,
        "gh_expected": expected,
        "registry_rule": "null_cwasm_digest_eligibility",
    }
    if cwasm_digest is None and not eligible:
        raise HarnessError(f"ineligible null cwasm_digest for {fixture_id} ({artifact_role}); positives, H->G baselines/controls, semantic controls, XP artifacts, and all precompilable negatives require actual cwasm")
    return detail


def verify_record_roundtrip(record: dict[str, Any], descriptor: dict[str, Any]) -> None:
    if not record.get("source_digest"):
        raise HarnessError(f"{record.get('fixture_id')} has null/empty source digest")
    descriptor_digest = canonical_sha256(descriptor)
    if descriptor_digest != record["descriptor_digest"]:
        raise HarnessError(f"{record['fixture_id']} descriptor digest roundtrip mismatch")
    artifact_digest = derive_artifact_digest(record["source_digest"], record["descriptor_digest"], record["artifact_role"])
    if artifact_digest != record["artifact_digest"]:
        raise HarnessError(f"{record['fixture_id']} artifact digest roundtrip mismatch")
    approval, attestation = expected_uuid_pair(record)
    if approval != record["approval_id"] or attestation != record["attestation_id"]:
        raise HarnessError(f"{record['fixture_id']} deterministic UUID roundtrip mismatch")


def validate_authoritative_input_hashes() -> dict[str, str]:
    plan_actual = sha256_file(ROOT / PLAN_PATH)
    registry_actual = sha256_file(ROOT / REGISTRY_PATH)
    adjudication_actual = sha256_file(ROOT / ADJUDICATION_PATH)
    if plan_actual != PLAN_SHA256:
        raise HarnessError(f"authoritative plan sha256 mismatch: actual={plan_actual}")
    if registry_actual != REGISTRY_SHA256:
        raise HarnessError(f"authoritative registry sha256 mismatch: actual={registry_actual}")
    if adjudication_actual != ADJUDICATION_SHA256:
        raise HarnessError(f"Oracle adjudication sha256 mismatch: actual={adjudication_actual}")
    return {"plan_sha256": plan_actual, "registry_sha256": registry_actual, "adjudication_sha256": adjudication_actual}


def derive_fixture_identities() -> dict[str, Any]:
    input_hashes = validate_authoritative_input_hashes()
    registry = load_json(ROOT / REGISTRY_PATH)
    expected_abi = load_json(ROOT / EXPECTED_ABI_PATH)
    build_manifest = load_json(ROOT / BUILD_MANIFEST_PATH)
    mutation_manifest = load_json(ROOT / MUTATION_MANIFEST_PATH)
    entries = {entry["case_id"]: entry for entry in mutation_manifest["entries"]}
    missing_entries = sorted(({"baseline-wat-control", *V_CASES, *XP_CASES, "W6-SEM-01"}) - set(entries))
    if missing_entries:
        raise HarnessError(f"mutation manifest missing entries: {missing_entries}")

    contract_wit = validate_file_coordinate(build_manifest["contract_wit"], label="contract WIT")
    actual_contract = validate_file_coordinate({"path": CONTRACT_WIT_PATH, "sha256": contract_wit["sha256"], "size_bytes": contract_wit["size_bytes"]}, label="contract WIT actual")
    if actual_contract != contract_wit:
        raise HarnessError("contract WIT coordinate mismatch")

    positive_compile = {lang: compile_positive_cwasm(lang) for lang in ("c17", "cpp20")}
    positive_coordinates: dict[str, dict[str, Any]] = {}
    positive_frontends: dict[str, dict[str, str]] = {}
    for lang in ("c17", "cpp20"):
        coordinate, frontend = positive_source_coordinate(lang, build_manifest, positive_compile[lang], contract_wit)
        positive_coordinates[lang] = coordinate
        positive_frontends[lang] = frontend

    records: list[dict[str, Any]] = []
    fixture_rows: list[dict[str, Any]] = []
    descriptor_objects: dict[str, dict[str, Any]] = {}

    def finish_record(
        fixture_id: str,
        artifact_role: str,
        frontend: dict[str, str],
        source_coordinate: dict[str, Any],
        descriptor_path: str,
        descriptor: dict[str, Any],
        component_path: str,
        cwasm_path: str | None,
        presentation_lane: str,
        source_lane: str,
        expected_runtime_result: str,
    ) -> None:
        source_digest = derive_source_digest(source_coordinate)
        if not source_digest:
            raise HarnessError(f"{fixture_id} source digest derivation failed closed")
        descriptor_digest = canonical_sha256(descriptor)
        component_sha256 = sha256_file(ROOT / component_path)
        cwasm_digest = sha256_file(ROOT / cwasm_path) if cwasm_path else None
        null_cwasm_validation = validate_null_cwasm_digest_eligibility(fixture_id, artifact_role, cwasm_digest, registry)
        artifact_digest = derive_artifact_digest(source_digest, descriptor_digest, artifact_role)
        record_without_ids = {
            "fixture_id": fixture_id,
            "artifact_role": artifact_role,
            "frontend": frontend,
            "source_digest": source_digest,
            "descriptor_digest": descriptor_digest,
            "artifact_digest": artifact_digest,
            "component_sha256": component_sha256,
            "cwasm_digest": cwasm_digest,
            "abi_version": ABI_VERSION,
            "profile": PROFILE,
            "presentation_lane": presentation_lane,
            "source_lane": source_lane,
            "expected_runtime_result": expected_runtime_result,
        }
        approval, attestation = expected_uuid_pair(record_without_ids)
        record = dict(record_without_ids)
        record["approval_id"] = approval
        record["attestation_id"] = attestation
        # Preserve schema field order logically by reconstructing in schema order.
        record = {
            "fixture_id": record["fixture_id"],
            "artifact_role": record["artifact_role"],
            "frontend": record["frontend"],
            "source_digest": record["source_digest"],
            "descriptor_digest": record["descriptor_digest"],
            "artifact_digest": record["artifact_digest"],
            "component_sha256": record["component_sha256"],
            "cwasm_digest": record["cwasm_digest"],
            "abi_version": record["abi_version"],
            "profile": record["profile"],
            "presentation_lane": record["presentation_lane"],
            "source_lane": record["source_lane"],
            "approval_id": record["approval_id"],
            "attestation_id": record["attestation_id"],
            "expected_runtime_result": record["expected_runtime_result"],
        }
        verify_record_roundtrip(record, descriptor)
        records.append(record)
        descriptor_objects[fixture_id] = descriptor
        fixture_rows.append({
            "fixture_id": fixture_id,
            "artifact_role": artifact_role,
            "descriptor_path": descriptor_path,
            "component_path": component_path,
            "cwasm_path": cwasm_path,
            "component_sha256": component_sha256,
            "cwasm_digest": cwasm_digest,
            "source_coordinate_sha256": canonical_sha256(source_coordinate),
            "source_coordinate": source_coordinate,
            "presentation_lane": presentation_lane,
            "source_lane": source_lane,
            "expected_runtime_result": expected_runtime_result,
        })

    for lang in ("c17", "cpp20"):
        fixture_id = f"{lang}-positive"
        compile_info = positive_compile[lang]
        finish_record(
            fixture_id,
            "positive",
            positive_frontends[lang],
            positive_coordinates[lang],
            EXPECTED_ABI_PATH,
            expected_abi,
            compile_info["component_path"],
            compile_info["cwasm_path"],
            lang,
            lang,
            "accept",
        )

    for case_id in ["baseline-wat-control"] + V_CASES + XP_CASES + ["W6-SEM-01"]:
        entry = entries[case_id]
        frontend = frontend_for_mutation_entry(case_id, entry, mutation_manifest, positive_frontends)
        coordinate = negative_source_coordinate(case_id, entry, mutation_manifest, frontend, positive_coordinates)
        descriptor_path = entry["descriptor"]["path"]
        descriptor = load_json(ROOT / descriptor_path)
        recomputed_descriptor = canonical_sha256(descriptor)
        if recomputed_descriptor != entry["descriptor"]["canonical_sha256"]:
            raise HarnessError(f"{case_id} Lane C descriptor canonical digest conflicts with independent recomputation")
        component_path = entry["component"]["path"]
        actual_component = sha256_file(ROOT / component_path)
        if actual_component != entry["component"]["sha256"]:
            raise HarnessError(f"{case_id} component digest mismatch")
        cwasm_path = entry.get("cwasm", {}).get("path")
        if cwasm_path:
            actual_cwasm = sha256_file(ROOT / cwasm_path)
            if actual_cwasm != entry["cwasm"]["digest"]:
                raise HarnessError(f"{case_id} cwasm digest mismatch")
        expected_runtime = entry["expected_runtime_result"]
        if case_id == "baseline-wat-control":
            # The identities schema admits `accept`; the control's non-language-positive
            # status is represented by artifact_role=control/source_lane=wat-control.
            expected_runtime = "accept"
        finish_record(
            case_id,
            entry["artifact_role"],
            frontend,
            coordinate,
            descriptor_path,
            descriptor,
            component_path,
            cwasm_path,
            entry["presentation_lane"],
            entry["source_lane"],
            expected_runtime,
        )

    if [record["fixture_id"] for record in records] != FIXTURE_ORDER:
        raise HarnessError("fixture record order does not match frozen Lane D fixture order")

    for row in fixture_rows:
        row["corroborating_inputs"] = {
            "build_manifest_path": BUILD_MANIFEST_PATH,
            "build_manifest_file_sha256": sha256_file(ROOT / BUILD_MANIFEST_PATH),
            "note": "corroborating metadata only; the mutable whole-file digest is not a source_digest input",
        }
    producers_measurement = measure_producers_sections()

    identities = {"schema_version": "w6-identities-v1", "records": records}
    manifest = {
        "schema_version": "w6-fixture-manifest-v1",
        "generated_by": "v26/w6/harness/identity.py",
        "authorization_boundary": "spike_only_not_production",
        "authoritative_inputs": {
            "plan_path": PLAN_PATH,
            "plan_sha256": input_hashes["plan_sha256"],
            "registry_path": REGISTRY_PATH,
            "registry_sha256": input_hashes["registry_sha256"],
            "adjudication_path": ADJUDICATION_PATH,
            "adjudication_sha256": input_hashes["adjudication_sha256"],
            "expected_abi_path": EXPECTED_ABI_PATH,
            "expected_abi_file_sha256": sha256_file(ROOT / EXPECTED_ABI_PATH),
            "build_manifest_path": BUILD_MANIFEST_PATH,
            "build_manifest_file_sha256": sha256_file(ROOT / BUILD_MANIFEST_PATH),
            "mutation_manifest_path": MUTATION_MANIFEST_PATH,
            "mutation_manifest_file_sha256": sha256_file(ROOT / MUTATION_MANIFEST_PATH),
        },
        "fixture_id_mapping": FIXTURE_ID_MAPPING,
        "fixture_order": FIXTURE_ORDER,
        "fixture_count": len(FIXTURE_ORDER),
        "derivation_rules": {
            "canonical_json_shape": registry["digest_and_identity_rules"]["canonical_json_shape"],
            "source_digest_formula": "sha256(bytes(\"v26-w6-spike-source-digest-v1\\0\") || canonical_json_bytes(source_coordinate)); lowercase hex; source_coordinate.schema_version=w6-source-coordinate-v1",
            "source_coordinate_rules": {
                "positive": "includes body+glue path/size/sha256, exact Lane A compile_flags_sha256, redacted compile flags, link_flags_sha256, contract WIT path/sha256, frontend lang/driver/version/flags digest, a stable canonical build-provenance projection, and Lane D cwasm double-compile provenance",
                "negative_or_control": "includes recipe/source files path/size/sha256, semantic mutation coordinate, generator/mutation-manifest coordinates, relevant exact command argv digests, and frontend identity; compiled XP/W6-SEM cases include exact compile argv digest",
                "xp07_xp08": "embeds the complete real positive source coordinate for the true source lane plus the copy/presentation recipe and lane endpoints; it is never copy-only opaque provenance",
                "null_handling": "source_digest is never null and no zero digest substitute is defined; missing source provenance fails closed",
            },
            "stable_build_provenance_projection": "positive source_digest input uses projection_schema_version w6-build-provenance-projection-v1 with redacted/path-digested tool paths and resolved paths, version first lines/digests, exact compile/link flag digests, source/core/embedded/component digests, reproducibility result+file digest, xbuild result+file digest, reject-legacy and no-allow-undefined facts; the mutable whole build-manifest file digest is corroborating metadata only and is not a source_digest input",
            "descriptor_digest_formula": "sha256(canonical_json_bytes(actual descriptor object)); independently recomputed by Lane D; Lane C recipe digests are consistency-checked but never copied as authoritative identity output",
            "artifact_digest_preimage": registry["digest_and_identity_rules"]["artifact_digest_preimage"],
            "role_slug_interpretation": "role_slug is exactly the machine-enumerated artifact_role string, matching Lane B",
            "approval_uuid_domain": APPROVAL_UUID_DOMAIN,
            "attestation_uuid_domain": ATTESTATION_UUID_DOMAIN,
            "uuid_algorithm": "SHA-256(domain.encode('utf-8') || b'\\0' || b'\\0'.join(part.encode('utf-8') for part in parts)); first 16 bytes, RFC variant bits and version=5, lowercase UUID text",
            "approval_uuid_preimage_parts": APPROVAL_UUID_PREIMAGE_PARTS,
            "attestation_uuid_preimage_parts": ATTESTATION_UUID_PREIMAGE_PARTS,
            "null_cwasm_uuid_part": "the literal string <null>; this is only a UUID coordinate encoding and never a digest substitute",
            "frontend_flags_rules": {
                "positive": "frontend.flags_sha256 is exactly Lane A source_inputs.<lang>.compile_flags_sha256",
                "compiled_negative_or_control": "sha256(canonical_json_bytes(exact recorded compile argv))",
                "wat_or_component_mutation": "sha256(canonical_json_bytes({schema_version,kind,fixture_id,driver,driver_version,command_digests})) where command_digests are exact argv digests",
                "xp07_xp08": "underlying real positive compile flags digest because no new compile occurs; copy/presentation provenance is carried in source_digest",
            },
        },
        "positive_cwasm": positive_compile,
        "cwasm_null_rationale": {
            "V11": "cwasm_digest is null because the async artifact is rejected at the parser byte boundary before decode/precompile; the frozen wasmtime feature set lacks component-model-async and cannot precompile it. Raw mode is a test-only parser-stage negative path used for V11/V14 matrix entries; it may be part of the narrow/authoritative matrix solely for those negative parser-stage classifications, but it is never positive execution, never a substitute for the primary positive cwasm path, and never a production path.",
            "V14": "cwasm_digest is null because the input is a core module, not_a_component at component_byte_parse; precompile is not attempted. Raw mode is a test-only parser-stage negative path for this matrix entry; it may be part of the narrow/authoritative matrix solely for this negative parser-stage classification, but it is never positive execution, never a substitute for the primary positive cwasm path, and never a production path.",
        },
        "producers_section_measurement": producers_measurement,
        "lane_c_recipe_nonuse": "lane_c_recipe_source_digest, artifact_digest_lane_c_recipe, approval_id_lane_c_recipe, and attestation_id_lane_c_recipe are not used as authoritative identity values",
        "fixtures": fixture_rows,
    }
    return {
        "identities": identities,
        "manifest": manifest,
        "descriptor_objects": descriptor_objects,
        "records_by_id": {record["fixture_id"]: record for record in records},
    }


def write_fixture_identities() -> dict[str, Any]:
    derived = derive_fixture_identities()
    identities_path = ROOT / IDENTITIES_PATH
    manifest_path = ROOT / FIXTURE_MANIFEST_PATH
    identities_changed = write_text_if_changed(identities_path, pretty_json_text(derived["identities"]))
    manifest_changed = write_text_if_changed(manifest_path, pretty_json_text(derived["manifest"]))
    derived["write_result"] = {
        "identities_path": IDENTITIES_PATH,
        "identities_changed": identities_changed,
        "identities_sha256": sha256_file(identities_path),
        "fixture_manifest_path": FIXTURE_MANIFEST_PATH,
        "fixture_manifest_changed": manifest_changed,
        "fixture_manifest_sha256": sha256_file(manifest_path),
    }
    return derived
