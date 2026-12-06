"""Independent Python recomputation of Lane B runtime-manifest digests."""
from __future__ import annotations

from typing import Any

from .common import ROOT, HarnessError, canonical_json_bytes, load_json, sha256_bytes, sha256_file

RUNTIME_MANIFEST_PATH = "v26/w6/host/runtime-manifest.json"
RUNTIME_CONFIG_SOURCE_PATH = "v26/w2/pgrx/src/runtime_config.rs"


def canonical_sha256_bytes(value: Any) -> bytes:
    return canonical_json_bytes(value)


def recompute_runtime_digests(manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    manifest = manifest or load_json(ROOT / RUNTIME_MANIFEST_PATH)
    inputs = manifest["inputs"]
    compiler_obj = {key: inputs[key] for key in ("compiler_config", "serialization", "wasmtime")}
    engine_obj = {key: inputs[key] for key in ("abi", "config_source_sha256", "engine_config", "rust_toolchain", "serialization", "wasmtime")}
    compiler = sha256_bytes(b"w6-spike-compiler-options-v1\n" + canonical_sha256_bytes(compiler_obj))
    engine = sha256_bytes(b"w6-spike-engine-fingerprint-v1\n" + canonical_sha256_bytes(engine_obj))
    manifest_null = dict(manifest)
    manifest_null["manifest_digest"] = None
    manifest_digest = sha256_bytes(canonical_sha256_bytes(manifest_null))
    return {
        "compiler_options_digest": compiler,
        "engine_fingerprint": engine,
        "manifest_digest": manifest_digest,
        "config_source_sha256_actual": sha256_file(ROOT / RUNTIME_CONFIG_SOURCE_PATH),
        "formula_basis": {
            "canonical_json": "UTF-8, sorted object keys, no insignificant whitespace, trailing LF",
            "compiler_options_digest": "sha256('w6-spike-compiler-options-v1\\n' || canonical_json({compiler_config,serialization,wasmtime}))",
            "engine_fingerprint": "sha256('w6-spike-engine-fingerprint-v1\\n' || canonical_json({abi,config_source_sha256,engine_config,rust_toolchain,serialization,wasmtime}))",
        },
    }


def validate_runtime_manifest() -> dict[str, Any]:
    manifest = load_json(ROOT / RUNTIME_MANIFEST_PATH)
    recomputed = recompute_runtime_digests(manifest)
    checks = {
        "compiler_options_digest_matches_manifest": recomputed["compiler_options_digest"] == manifest["values"]["compiler_options_digest"],
        "engine_fingerprint_matches_manifest": recomputed["engine_fingerprint"] == manifest["values"]["engine_fingerprint"],
        "manifest_digest_matches_manifest": recomputed["manifest_digest"] == manifest["manifest_digest"],
        "config_source_matches_manifest_input": recomputed["config_source_sha256_actual"] == manifest["inputs"]["config_source_sha256"],
    }
    return {"manifest": manifest, "recomputed": recomputed, "checks": checks, "valid": all(checks.values())}


def engine_coordinate_keys() -> list[str]:
    return ["engine_id", "pid", "start_token", "config_source_sha256", "engine_fingerprint", "compiler_options_digest"]


def validate_matrix_engine(matrix_result: dict[str, Any]) -> dict[str, Any]:
    """Validate same Engine, independent fingerprints, and fresh Store/Instance uniqueness."""
    runtime_validation = validate_runtime_manifest()
    manifest = runtime_validation["manifest"]
    expected_values = manifest["values"]
    root_engine = matrix_result.get("engine") or {}
    keys = engine_coordinate_keys()
    missing_engine_entries = []
    coordinate_mismatches = []
    fingerprint_mismatches = []
    stores: dict[str, list[str]] = {}
    instances: dict[str, list[str]] = {}
    missing_fresh_lifecycle = []
    called_entries = []
    for entry in matrix_result.get("entries", []):
        case_id = str(entry.get("case_id"))
        engine = entry.get("engine")
        if not isinstance(engine, dict):
            missing_engine_entries.append(case_id)
            continue
        for key in keys:
            if engine.get(key) != root_engine.get(key):
                coordinate_mismatches.append({"case_id": case_id, "key": key})
        for key in ("engine_fingerprint", "compiler_options_digest", "config_source_sha256"):
            expected = expected_values.get(key) if key != "config_source_sha256" else manifest["inputs"]["config_source_sha256"]
            if engine.get(key) != expected:
                fingerprint_mismatches.append({"case_id": case_id, "key": key, "observed": engine.get(key), "expected": expected})
        call_kind = ((entry.get("call") or {}).get("kind"))
        if call_kind not in (None, "not_called"):
            called_entries.append(case_id)
            lifecycle = entry.get("lifecycle") or {}
            store_id = lifecycle.get("store_id")
            instance_id = lifecycle.get("instance_id")
            if not store_id or not instance_id or lifecycle.get("store_created") is not True or lifecycle.get("instance_created") is not True:
                missing_fresh_lifecycle.append(case_id)
            if store_id:
                stores.setdefault(str(store_id), []).append(case_id)
            if instance_id:
                instances.setdefault(str(instance_id), []).append(case_id)
    duplicate_stores = {sid: cases for sid, cases in stores.items() if len(cases) > 1}
    duplicate_instances = {iid: cases for iid, cases in instances.items() if len(cases) > 1}
    valid = (
        matrix_result.get("engine_new_count") == 1
        and matrix_result.get("same_engine_primary_matrix_assertion") == "pass"
        and not missing_engine_entries
        and not coordinate_mismatches
        and not fingerprint_mismatches
        and not missing_fresh_lifecycle
        and not duplicate_stores
        and not duplicate_instances
        and runtime_validation["valid"]
    )
    return {
        "valid": valid,
        "runtime_manifest_independent_recomputation": runtime_validation,
        "engine_new_count": matrix_result.get("engine_new_count"),
        "same_engine_primary_matrix_assertion": matrix_result.get("same_engine_primary_matrix_assertion"),
        "missing_engine_entries": missing_engine_entries,
        "coordinate_mismatches": coordinate_mismatches,
        "independent_fingerprint_mismatches": fingerprint_mismatches,
        "called_entries": called_entries,
        "missing_fresh_lifecycle_entries": missing_fresh_lifecycle,
        "duplicate_store_ids": duplicate_stores,
        "duplicate_instance_ids": duplicate_instances,
        "store_id_count": len(stores),
        "instance_id_count": len(instances),
    }


def require_valid_matrix_engine(matrix_result: dict[str, Any]) -> dict[str, Any]:
    result = validate_matrix_engine(matrix_result)
    if not result["valid"]:
        raise HarnessError("matrix engine/runtime/fresh-lifecycle validation failed: " + repr({k: result[k] for k in ("missing_engine_entries", "coordinate_mismatches", "independent_fingerprint_mismatches", "missing_fresh_lifecycle_entries", "duplicate_store_ids", "duplicate_instance_ids")}))
    return result
