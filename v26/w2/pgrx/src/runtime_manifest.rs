use crate::util::{canonical_json, is_sha256_hex, sha256_hex};
use serde_json::{json, Value};
use std::sync::OnceLock;

const MANIFEST_TEXT: &str = include_str!("../runtime-manifest.json");
static COORDINATES: OnceLock<Result<RuntimeCoordinates, String>> = OnceLock::new();

#[derive(Clone, Debug)]
pub struct RuntimeCoordinates {
    pub engine_fingerprint: String,
    pub compiler_options_digest: String,
    pub manifest_digest: String,
    pub label: String,
    pub production_status: String,
}

fn input_object<'a>(inputs: &'a Value, name: &str) -> Result<&'a Value, String> {
    inputs
        .get(name)
        .ok_or_else(|| format!("runtime manifest inputs.{name} is missing"))
}

fn object_field<'a>(value: &'a Value, name: &str) -> Result<&'a Value, String> {
    value
        .get(name)
        .ok_or_else(|| format!("runtime manifest field {name} is missing"))
}

fn string_field(value: &Value, name: &str) -> Result<String, String> {
    object_field(value, name)?
        .as_str()
        .map(str::to_string)
        .ok_or_else(|| format!("runtime manifest field {name} is not a string"))
}

fn load_coordinates() -> Result<RuntimeCoordinates, String> {
    let manifest: Value = serde_json::from_str(MANIFEST_TEXT)
        .map_err(|error| format!("embedded runtime-manifest.json is not valid JSON: {error}"))?;

    if string_field(&manifest, "schema_version")? != "w2-spike-runtime-manifest-v1" {
        return Err("runtime manifest schema_version mismatch".to_string());
    }
    if object_field(&manifest, "non_production")?.as_bool() != Some(true) {
        return Err("runtime manifest non_production must be true".to_string());
    }
    if string_field(&manifest, "production_canonical_fingerprint_status")? != "missing" {
        return Err(
            "runtime manifest must state that production canonical fingerprint is missing"
                .to_string(),
        );
    }
    let label = string_field(&manifest, "label")?;
    if label != "spike-local-runtime-fingerprint-not-production-canonical" {
        return Err("runtime manifest non-production label mismatch".to_string());
    }

    let inputs = object_field(&manifest, "inputs")?;
    let abi = input_object(inputs, "abi")?.clone();
    let engine_config = input_object(inputs, "engine_config")?.clone();
    let compiler_config = input_object(inputs, "compiler_config")?.clone();
    let postgresql = input_object(inputs, "postgresql")?.clone();
    let rust_toolchain = input_object(inputs, "rust_toolchain")?.clone();
    let serialization = input_object(inputs, "serialization")?.clone();
    let wasmtime = input_object(inputs, "wasmtime")?.clone();

    let engine_preimage_obj = json!({
        "abi": abi,
        "engine_config": engine_config,
        "postgresql": postgresql,
        "rust_toolchain": rust_toolchain,
        "serialization": serialization,
        "wasmtime": wasmtime,
    });
    let compiler_preimage_obj = json!({
        "compiler_config": compiler_config,
        "serialization": serialization,
        "wasmtime": wasmtime,
    });

    let engine_preimage = format!(
        "w2-spike-engine-fingerprint-v1\n{}",
        canonical_json(&engine_preimage_obj)
    );
    let compiler_preimage = format!(
        "w2-spike-compiler-options-v1\n{}",
        canonical_json(&compiler_preimage_obj)
    );
    let engine_fingerprint = sha256_hex(engine_preimage.as_bytes());
    let compiler_options_digest = sha256_hex(compiler_preimage.as_bytes());

    let mut manifest_without_digest = manifest.clone();
    manifest_without_digest
        .as_object_mut()
        .ok_or_else(|| "runtime manifest root is not an object".to_string())?
        .insert("manifest_digest".to_string(), Value::Null);
    let manifest_digest = sha256_hex(canonical_json(&manifest_without_digest).as_bytes());

    let values = object_field(&manifest, "values")?;
    let declared_engine = string_field(values, "engine_fingerprint")?;
    let declared_compiler = string_field(values, "compiler_options_digest")?;
    let declared_manifest = string_field(&manifest, "manifest_digest")?;

    if !is_sha256_hex(&engine_fingerprint)
        || !is_sha256_hex(&compiler_options_digest)
        || !is_sha256_hex(&manifest_digest)
    {
        return Err("runtime manifest recomputed digest has invalid shape".to_string());
    }
    if declared_engine != engine_fingerprint {
        return Err(format!(
            "runtime manifest engine fingerprint mismatch: declared={declared_engine} recomputed={engine_fingerprint}"
        ));
    }
    if declared_compiler != compiler_options_digest {
        return Err(format!(
            "runtime manifest compiler options digest mismatch: declared={declared_compiler} recomputed={compiler_options_digest}"
        ));
    }
    if declared_manifest != manifest_digest {
        return Err(format!(
            "runtime manifest digest mismatch: declared={declared_manifest} recomputed={manifest_digest}"
        ));
    }

    Ok(RuntimeCoordinates {
        engine_fingerprint,
        compiler_options_digest,
        manifest_digest,
        label,
        production_status: "missing".to_string(),
    })
}

pub fn runtime_coordinates() -> Result<RuntimeCoordinates, String> {
    COORDINATES.get_or_init(load_coordinates).clone()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn embedded_manifest_self_verifies_exact_spike_values() {
        let coordinates =
            runtime_coordinates().expect("embedded runtime manifest must self-verify");
        assert_eq!(
            coordinates.engine_fingerprint,
            "f002258d1b3049e045f0bb4e991db5178e6135776ba723879011a26d87a10ffe"
        );
        assert_eq!(
            coordinates.compiler_options_digest,
            "1f1eb8de865d8989257ffb471e1935a5a673ab38c0f5e22468c5ba730808d752"
        );
        assert_eq!(
            coordinates.manifest_digest,
            "696f578965050489f29f64b8e2913b79c7d21ed7c9e33ac49e9955f7915350cb"
        );
        assert_eq!(coordinates.production_status, "missing");
    }
}
