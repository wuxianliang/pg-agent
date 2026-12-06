use crate::byte_inspect::parse_component_bytes;
use crate::manifest::config_source_sha256;
use crate::runtime_config;
use crate::util::sha256_hex;
use serde_json::{json, Value};
use wasmtime::Config;

fn debug_bool(config_debug: &str, key: &str) -> Option<bool> {
    let needle = format!("{key}: ");
    let start = config_debug.find(&needle)? + needle.len();
    let rest = &config_debug[start..];
    if rest.starts_with("true") {
        Some(true)
    } else if rest.starts_with("false") {
        Some(false)
    } else {
        None
    }
}

pub fn shared_config_debug() -> String {
    let mut config = Config::new();
    runtime_config::configure_wasmtime(&mut config);
    format!("{config:?}")
}

#[cfg(target_os = "macos")]
fn sysctl_bytes(name: &str) -> Option<Vec<u8>> {
    use std::ffi::CString;
    unsafe extern "C" {
        fn sysctlbyname(
            name: *const std::os::raw::c_char,
            oldp: *mut std::os::raw::c_void,
            oldlenp: *mut usize,
            newp: *const std::os::raw::c_void,
            newlen: usize,
        ) -> std::os::raw::c_int;
    }
    let cname = CString::new(name).ok()?;
    let mut len = 0usize;
    let rc = unsafe {
        sysctlbyname(
            cname.as_ptr(),
            std::ptr::null_mut(),
            &mut len,
            std::ptr::null(),
            0,
        )
    };
    if rc != 0 || len == 0 || len > 4096 {
        return None;
    }
    let mut bytes = vec![0u8; len];
    let rc = unsafe {
        sysctlbyname(
            cname.as_ptr(),
            bytes.as_mut_ptr().cast(),
            &mut len,
            std::ptr::null(),
            0,
        )
    };
    if rc != 0 {
        return None;
    }
    bytes.truncate(len);
    Some(bytes)
}

#[cfg(not(target_os = "macos"))]
fn sysctl_bytes(_name: &str) -> Option<Vec<u8>> {
    None
}

fn sysctl_string(name: &str) -> Option<String> {
    let mut bytes = sysctl_bytes(name)?;
    while bytes.last() == Some(&0) {
        bytes.pop();
    }
    String::from_utf8(bytes).ok()
}

fn sysctl_u64(name: &str) -> Option<u64> {
    let bytes = sysctl_bytes(name)?;
    match bytes.len() {
        1 => Some(bytes[0] as u64),
        4 => Some(u32::from_ne_bytes(bytes[..4].try_into().ok()?) as u64),
        8 => Some(u64::from_ne_bytes(bytes[..8].try_into().ok()?)),
        _ => None,
    }
}

fn measured_or_not(value: Option<Value>, measurement: &str) -> Value {
    value.unwrap_or_else(|| json!({"status":"not_measured","measurement":measurement}))
}

pub fn runtime_feature_evidence() -> Value {
    let debug = shared_config_debug();
    let config_source = include_bytes!("../../../w2/pgrx/src/runtime_config.rs");
    let config_text = String::from_utf8_lossy(config_source);
    let explicit_simd = config_text.contains("wasm_simd(");
    let explicit_relaxed = config_text.contains("wasm_relaxed_simd(")
        || config_text.contains("relaxed_simd_deterministic(");
    json!({
        "schema_version": "w6-host-runtime-feature-evidence-v1",
        "wasmtime": "44.0.0",
        "cargo_dependency_shape": {
            "default_features": false,
            "features": ["runtime", "cranelift", "component-model"],
            "note": "build-feature context only; SIMD availability is not inferred from these Cargo features",
        },
        "config_source_sha256": config_source_sha256(),
        "config_debug_sha256": sha256_hex(debug.as_bytes()),
        "resolved_features": {
            "wasm_simd": debug_bool(&debug, "wasm_simd"),
            "wasm_relaxed_simd": debug_bool(&debug, "wasm_relaxed_simd"),
            "wasm_floats": debug_bool(&debug, "wasm_floats"),
            "evidence_source": "wasmtime::Config Debug projection after applying the shared W2 runtime_config; wasmtime 44 does not expose a public resolved-feature getter",
        },
        "shared_config_overrides": {
            "explicit_wasm_simd_call_present": explicit_simd,
            "explicit_relaxed_simd_call_present": explicit_relaxed,
            "meaning": "false means the shared W2 config neither enables nor disables SIMD; the observed values are wasmtime 44 defaults",
        },
        "host": {
            "arch": std::env::consts::ARCH,
            "os": std::env::consts::OS,
            "cpu_brand": measured_or_not(sysctl_string("machdep.cpu.brand_string").map(Value::from), "macOS sysctlbyname machdep.cpu.brand_string"),
            "arm_adv_simd": measured_or_not(sysctl_u64("hw.optional.arm.AdvSIMD").map(Value::from), "macOS sysctlbyname hw.optional.arm.AdvSIMD"),
            "neon": measured_or_not(sysctl_u64("hw.optional.neon").map(Value::from), "macOS sysctlbyname hw.optional.neon"),
        },
        "cranelift_selected_isa": {
            "status": "not_measured",
            "reason": "wasmtime 44 public Rust API does not expose the resolved Cranelift ISA or inferred CPU feature vector; no value is fabricated",
        },
        "evidence_boundary": "current wasmtime 44 shared Config on the current host/OS/CPU only; not a portable SIMD compatibility claim",
    })
}

pub fn artifact_instruction_evidence(component_bytes: &[u8]) -> Result<Value, String> {
    let inspection = parse_component_bytes(component_bytes, false)
        .map_err(|e| format!("{}: {}", e.class, e.detail))?;
    let step = inspection
        .step_lift
        .as_ref()
        .ok_or_else(|| "component has no resolvable step lift".to_string())?;
    let module = inspection
        .modules
        .get(step.target_inline_module)
        .ok_or_else(|| "target inline module missing".to_string())?;
    let evidence = &module.instruction_evidence;
    Ok(json!({
        "schema_version": "w6-host-artifact-instruction-evidence-v1",
        "component_sha256": inspection.component_sha256,
        "target_inline_module": step.target_inline_module,
        "target_core_sha256": module.sha256,
        "operator_count": evidence.operator_count,
        "fixed_simd_operator_count": evidence.fixed_simd_operator_count,
        "fixed_simd_operators": evidence.fixed_simd_operators,
        "relaxed_simd_operator_count": evidence.relaxed_simd_operator_count,
        "relaxed_simd_operators": evidence.relaxed_simd_operators,
        "float_operator_count": evidence.float_operator_count,
        "float_operators": evidence.float_operators,
        "requires_fixed_simd128": evidence.fixed_simd_operator_count > 0,
        "requires_relaxed_simd": evidence.relaxed_simd_operator_count > 0,
        "contains_float_operations": evidence.float_operator_count > 0,
        "memory_count": module.memory_count,
        "memory_types": module.memory_types,
        "table_count": module.table_count,
        "table_types": module.table_types,
        "global_count": module.global_count,
        "global_types": module.global_types,
    }))
}
