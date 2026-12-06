use crate::runtime_config;
use crate::util::{canonical_json, is_sha256_hex, sha256_hex};
use serde_json::{json, Value};
use std::sync::OnceLock;

const MANIFEST_TEXT: &str = include_str!("../runtime-manifest.json");
const CONFIG_SOURCE_BYTES: &[u8] = include_bytes!("../../../w2/pgrx/src/runtime_config.rs");
static COORDINATES: OnceLock<Result<RuntimeCoordinates, String>> = OnceLock::new();

#[derive(Clone, Debug)]
pub struct RuntimeCoordinates {
    pub engine_fingerprint: String,
    pub compiler_options_digest: String,
    pub manifest_digest: String,
    pub config_source_sha256: String,
    pub production_status: String,
    pub expected_abi_sha256: String,
}

pub fn config_source_sha256() -> String {
    sha256_hex(CONFIG_SOURCE_BYTES)
}

fn field<'a>(value: &'a Value, name: &str) -> Result<&'a Value, String> {
    value
        .get(name)
        .ok_or_else(|| format!("runtime manifest field {name} is missing"))
}

fn string_field(value: &Value, name: &str) -> Result<String, String> {
    field(value, name)?
        .as_str()
        .map(str::to_string)
        .ok_or_else(|| format!("runtime manifest field {name} is not a string"))
}

fn load_coordinates() -> Result<RuntimeCoordinates, String> {
    let manifest: Value = serde_json::from_str(MANIFEST_TEXT)
        .map_err(|error| format!("embedded runtime-manifest.json is not valid JSON: {error}"))?;
    if string_field(&manifest, "schema_version")? != "w6-spike-runtime-manifest-v1" {
        return Err("runtime manifest schema_version mismatch".to_string());
    }
    if field(&manifest, "non_production")?.as_bool() != Some(true) {
        return Err("runtime manifest non_production must be true".to_string());
    }
    if string_field(&manifest, "production_canonical_fingerprint_status")? != "missing" {
        return Err(
            "runtime manifest production canonical fingerprint status must be missing".to_string(),
        );
    }

    let inputs = field(&manifest, "inputs")?;
    for name in [
        "rust_toolchain",
        "wasmtime",
        "engine_config",
        "compiler_config",
        "serialization",
        "abi",
        "config_source_sha256",
    ] {
        field(inputs, name)?;
    }
    let expected_abi_sha256 = inputs
        .get("abi")
        .and_then(|abi| abi.get("expected_abi_sha256"))
        .and_then(Value::as_str)
        .ok_or_else(|| "runtime manifest inputs.abi.expected_abi_sha256 missing".to_string())?
        .to_string();
    if !is_sha256_hex(&expected_abi_sha256) {
        return Err(
            "runtime manifest inputs.abi.expected_abi_sha256 is not lowercase sha256 hex"
                .to_string(),
        );
    }
    let declared_config_hash = string_field(inputs, "config_source_sha256")?;
    let actual_config_hash = config_source_sha256();
    if declared_config_hash != actual_config_hash {
        return Err(format!(
            "runtime config source hash mismatch: declared={declared_config_hash} actual={actual_config_hash}"
        ));
    }
    let engine_config = field(inputs, "engine_config")?;
    if engine_config.get("consume_fuel").and_then(Value::as_bool) != Some(true)
        || engine_config
            .get("epoch_interruption")
            .and_then(Value::as_bool)
            != Some(false)
        || engine_config
            .get("macos_use_mach_ports")
            .and_then(Value::as_bool)
            != Some(false)
        || engine_config
            .get("signals_based_traps")
            .and_then(Value::as_bool)
            != Some(false)
        || engine_config.get("max_wasm_stack").and_then(Value::as_u64)
            != Some(runtime_config::MAX_WASM_STACK as u64)
        || engine_config.get("strategy").and_then(Value::as_str) != Some("cranelift")
    {
        return Err(
            "runtime manifest engine_config does not match the included W2 config coordinates"
                .to_string(),
        );
    }

    let abi = field(inputs, "abi")?.clone();
    let engine_config = engine_config.clone();
    let compiler_config = field(inputs, "compiler_config")?.clone();
    let rust_toolchain = field(inputs, "rust_toolchain")?.clone();
    let serialization = field(inputs, "serialization")?.clone();
    let wasmtime = field(inputs, "wasmtime")?.clone();

    let engine_preimage_obj = json!({
        "abi": abi,
        "config_source_sha256": actual_config_hash,
        "engine_config": engine_config,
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
        "w6-spike-engine-fingerprint-v1\n{}",
        canonical_json(&engine_preimage_obj)
    );
    let compiler_preimage = format!(
        "w6-spike-compiler-options-v1\n{}",
        canonical_json(&compiler_preimage_obj)
    );
    let engine_fingerprint = sha256_hex(engine_preimage.as_bytes());
    let compiler_options_digest = sha256_hex(compiler_preimage.as_bytes());

    let mut without_digest = manifest.clone();
    without_digest
        .as_object_mut()
        .ok_or_else(|| "runtime manifest root is not an object".to_string())?
        .insert("manifest_digest".to_string(), Value::Null);
    let manifest_digest = sha256_hex(canonical_json(&without_digest).as_bytes());

    let values = field(&manifest, "values")?;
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
        return Err(format!("runtime manifest engine fingerprint mismatch: declared={declared_engine} recomputed={engine_fingerprint}"));
    }
    if declared_compiler != compiler_options_digest {
        return Err(format!("runtime manifest compiler options digest mismatch: declared={declared_compiler} recomputed={compiler_options_digest}"));
    }
    if declared_manifest != manifest_digest {
        return Err(format!("runtime manifest digest mismatch: declared={declared_manifest} recomputed={manifest_digest}"));
    }

    Ok(RuntimeCoordinates {
        engine_fingerprint,
        compiler_options_digest,
        manifest_digest,
        config_source_sha256: actual_config_hash,
        production_status: "missing".to_string(),
        expected_abi_sha256,
    })
}

pub fn runtime_coordinates() -> Result<RuntimeCoordinates, String> {
    COORDINATES.get_or_init(load_coordinates).clone()
}

pub fn embedded_manifest() -> &'static str {
    MANIFEST_TEXT
}
