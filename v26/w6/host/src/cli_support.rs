use crate::abi::ExpectedAbi;
use crate::identity::{select_identity, IdentityRecord};
use crate::runtime::{
    invoke_prepared, preflight_component, DecodeMode, HostRuntime, PreflightInput,
};
use crate::util::sha256_hex;
use serde_json::{json, Value};
use std::fs;
use std::path::{Path, PathBuf};

pub fn read_bytes(path: &str) -> Result<Vec<u8>, String> {
    fs::read(path).map_err(|e| format!("failed to read {path}: {e}"))
}

pub fn read_json(path: &str) -> Result<Value, String> {
    let text = fs::read_to_string(path).map_err(|e| format!("failed to read {path}: {e}"))?;
    serde_json::from_str(&text).map_err(|e| format!("failed to parse JSON {path}: {e}"))
}

pub fn load_expected(path: &str) -> Result<ExpectedAbi, String> {
    ExpectedAbi::parse(&read_json(path)?)
}

pub fn print_json(value: &Value) {
    println!(
        "{}",
        serde_json::to_string_pretty(value).expect("JSON serialization failed")
    );
}

fn opt_value(args: &[String], name: &str) -> Option<String> {
    args.iter()
        .position(|a| a == name)
        .and_then(|i| args.get(i + 1))
        .cloned()
}

fn required(args: &[String], name: &str) -> Result<String, String> {
    opt_value(args, name).ok_or_else(|| format!("missing required argument {name}"))
}

pub struct CliSpec {
    pub case_id: String,
    pub fixture_id: String,
    pub identities_path: String,
    pub descriptor_path: String,
    pub expected_abi_path: String,
    pub component_path: String,
    pub cwasm_path: Option<String>,
    pub mode: DecodeMode,
    pub input_bytes: Option<Vec<u8>>,
    pub allow_host_expectation_mutation: bool,
}

pub fn parse_single_args(args: &[String], input_required: bool) -> Result<CliSpec, String> {
    let mode_text = opt_value(args, "--mode").unwrap_or_else(|| "cwasm".to_string());
    let mode = match mode_text.as_str() {
        "cwasm" => DecodeMode::CwasmBound,
        "raw" => DecodeMode::RawTestOnly,
        _ => return Err("--mode must be cwasm or raw".into()),
    };
    let input_bytes = if let Some(path) = opt_value(args, "--input") {
        Some(read_bytes(&path)?)
    } else if let Some(hex) = opt_value(args, "--input-hex") {
        Some(parse_hex(&hex)?)
    } else if input_required {
        return Err("missing required argument --input PATH or --input-hex HEX".into());
    } else {
        None
    };
    Ok(CliSpec {
        case_id: opt_value(args, "--case-id").unwrap_or_else(|| "single".into()),
        fixture_id: required(args, "--fixture-id")?,
        identities_path: required(args, "--identities")?,
        descriptor_path: required(args, "--descriptor")?,
        expected_abi_path: required(args, "--expected-abi")?,
        component_path: required(args, "--component")?,
        cwasm_path: opt_value(args, "--cwasm"),
        mode,
        input_bytes,
        allow_host_expectation_mutation: args
            .iter()
            .any(|arg| arg == "--allow-host-expectation-mutation"),
    })
}

fn parse_hex(text: &str) -> Result<Vec<u8>, String> {
    if text.len() % 2 != 0 || !text.bytes().all(|b| b.is_ascii_hexdigit()) {
        return Err("hex input must have even length and contain only hex digits".into());
    }
    let mut out = Vec::with_capacity(text.len() / 2);
    for i in (0..text.len()).step_by(2) {
        out.push(u8::from_str_radix(&text[i..i + 2], 16).map_err(|e| e.to_string())?);
    }
    Ok(out)
}

pub fn run_cli_spec(runtime: &HostRuntime, spec: CliSpec) -> Result<Value, String> {
    let identities = read_json(&spec.identities_path)?;
    let descriptor = read_json(&spec.descriptor_path)?;
    let expected_bytes = read_bytes(&spec.expected_abi_path)?;
    let expected_sha256 = sha256_hex(&expected_bytes);
    let expected_value: Value = serde_json::from_slice(&expected_bytes)
        .map_err(|e| format!("failed to parse JSON {}: {e}", spec.expected_abi_path))?;
    let expected_abi = ExpectedAbi::parse(&expected_value)?;
    verify_expected_abi_binding(
        runtime,
        &expected_sha256,
        spec.allow_host_expectation_mutation,
        false,
    )?;
    let component = read_bytes(&spec.component_path)?;
    let cwasm = match (&spec.cwasm_path, spec.mode) {
        (Some(path), _) => Some(read_bytes(path)?),
        (None, DecodeMode::CwasmBound) => {
            return Err("--cwasm PATH is required in cwasm mode".into())
        }
        (None, DecodeMode::RawTestOnly) => None,
    };
    let identity = select_identity(&identities, &spec.fixture_id).map_err(|e| {
        format!(
            "identity selection failed before artifact load: {}: {}",
            e.class, e.detail
        )
    })?;
    let mut report = run_loaded(
        runtime,
        LoadedSpec {
            case_id: spec.case_id,
            fixture_id: spec.fixture_id,
            identity,
            descriptor,
            expected_abi,
            component,
            cwasm,
            mode: spec.mode,
            input_bytes: spec.input_bytes,
        },
    )?;
    report["expected_abi_binding"] = expected_abi_binding_json(
        runtime,
        &expected_sha256,
        spec.allow_host_expectation_mutation,
    );
    Ok(report)
}

pub fn verify_expected_abi_binding(
    runtime: &HostRuntime,
    source_sha256: &str,
    mutation_allowed: bool,
    inline: bool,
) -> Result<(), String> {
    let manifest_sha256 = &runtime.coordinates.expected_abi_sha256;
    if inline && !mutation_allowed {
        return Err("inline expected ABI JSON cannot be bound to the frozen byte digest; use --expected-abi PATH for the frozen input or explicitly allow a host-expectation mutation".into());
    }
    if source_sha256 != manifest_sha256 && !mutation_allowed {
        return Err(format!(
            "expected ABI input digest {source_sha256} does not match runtime manifest digest {manifest_sha256}; pass explicit host-expectation mutation authorization if this is an H->G variation"
        ));
    }
    Ok(())
}

pub fn expected_abi_binding_json(
    runtime: &HostRuntime,
    source_sha256: &str,
    mutation_allowed: bool,
) -> Value {
    let manifest_sha256 = &runtime.coordinates.expected_abi_sha256;
    json!({
        "source_sha256": source_sha256,
        "runtime_manifest_expected_abi_sha256": manifest_sha256,
        "exact_frozen_digest_match": source_sha256 == manifest_sha256,
        "host_expectation_mutation_explicitly_allowed": mutation_allowed,
    })
}

pub struct LoadedSpec {
    pub case_id: String,
    pub fixture_id: String,
    pub identity: IdentityRecord,
    pub descriptor: Value,
    pub expected_abi: ExpectedAbi,
    pub component: Vec<u8>,
    pub cwasm: Option<Vec<u8>>,
    pub mode: DecodeMode,
    pub input_bytes: Option<Vec<u8>>,
}

pub fn run_loaded(runtime: &HostRuntime, spec: LoadedSpec) -> Result<Value, String> {
    let input_bytes = spec.input_bytes.clone();
    let outcome = preflight_component(
        runtime,
        PreflightInput {
            case_id: spec.case_id,
            fixture_id: spec.fixture_id,
            identity: spec.identity,
            descriptor: spec.descriptor,
            expected_abi: spec.expected_abi,
            component_bytes: &spec.component,
            cwasm_bytes: spec.cwasm.as_deref(),
            decode_mode: spec.mode,
        },
    );
    let Some(prepared) = outcome.prepared else {
        return Ok(outcome.report);
    };
    if let Some(input) = input_bytes {
        Ok(invoke_prepared(runtime, &prepared, &input))
    } else {
        Ok(outcome.report)
    }
}

fn entry_string(entry: &Value, name: &str) -> Result<String, String> {
    entry
        .get(name)
        .and_then(Value::as_str)
        .map(str::to_string)
        .ok_or_else(|| format!("matrix entry missing string field {name}"))
}

fn resolve_path(job_dir: &Path, path: &str) -> String {
    let p = PathBuf::from(path);
    if p.is_absolute() {
        path.to_string()
    } else if p.exists() {
        path.to_string()
    } else {
        job_dir.join(p).to_string_lossy().to_string()
    }
}

pub fn run_matrix_file(runtime: &HostRuntime, path: &str) -> Result<Value, String> {
    let job_path = PathBuf::from(path);
    let job_dir = job_path
        .parent()
        .unwrap_or_else(|| Path::new("."))
        .to_path_buf();
    let job = read_json(path)?;
    if job.get("schema_version").and_then(Value::as_str) != Some("w6-host-matrix-job-v1") {
        return Err("matrix job schema_version must be w6-host-matrix-job-v1".into());
    }
    let entries = job
        .get("entries")
        .and_then(Value::as_array)
        .ok_or_else(|| "matrix job entries missing".to_string())?;
    let global_identities = job
        .get("identities_path")
        .and_then(Value::as_str)
        .map(str::to_string);
    let global_expected = job
        .get("expected_abi_path")
        .and_then(Value::as_str)
        .map(str::to_string);
    let allow_raw = job
        .get("allow_test_only_raw_decode")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let allow_host_mutation = job
        .get("allow_host_expectation_mutation")
        .and_then(Value::as_bool)
        .unwrap_or(false);
    let mut outputs = Vec::new();
    for (index, entry) in entries.iter().enumerate() {
        let result = run_matrix_entry(
            runtime,
            entry,
            &job_dir,
            global_identities.as_deref(),
            global_expected.as_deref(),
            allow_raw,
            allow_host_mutation,
            index,
        );
        outputs.push(match result {
            Ok(value) => value,
            Err(detail) => json!({"schema_version":"w6-host-result-v1","case_id":entry.get("case_id").cloned().unwrap_or(Value::Null),"stage":{"name":"host_input","outcome":"error","class":"host_input_error","error_preview":detail},"call":{"kind":"not_called"}}),
        });
    }
    let engine_count = HostRuntime::engine_new_count();
    let assertion = runtime.assert_primary_matrix_exactly_one_engine();
    Ok(json!({
        "schema_version": "w6-host-matrix-result-v1",
        "engine": runtime.engine_json(),
        "entries": outputs,
        "engine_new_count": engine_count,
        "same_engine_primary_matrix_assertion": if assertion.is_ok() { json!("pass") } else { json!(assertion.unwrap_err()) },
        "authorization_boundary": "spike_only_not_production"
    }))
}

fn run_matrix_entry(
    runtime: &HostRuntime,
    entry: &Value,
    job_dir: &Path,
    global_identities: Option<&str>,
    global_expected: Option<&str>,
    allow_raw: bool,
    allow_host_mutation: bool,
    index: usize,
) -> Result<Value, String> {
    let fixture_id = entry_string(entry, "fixture_id")?;
    let identities_path = entry
        .get("identities_path")
        .and_then(Value::as_str)
        .or(global_identities)
        .ok_or_else(|| "matrix identities_path missing".to_string())?;
    let identities = read_json(&resolve_path(job_dir, identities_path))?;
    let descriptor = if let Some(value) = entry.get("descriptor_json") {
        value.clone()
    } else {
        read_json(&resolve_path(
            job_dir,
            &entry_string(entry, "descriptor_path")?,
        ))?
    };
    let entry_allow_mutation = entry
        .get("allow_host_expectation_mutation")
        .and_then(Value::as_bool)
        .unwrap_or(allow_host_mutation);
    let (expected_value, expected_sha256, inline_expected) =
        if let Some(value) = entry.get("expected_abi_json") {
            (value.clone(), crate::util::canonical_sha256(value), true)
        } else if let Some(path) = entry
            .get("expected_abi_path")
            .and_then(Value::as_str)
            .or(global_expected)
        {
            let resolved = resolve_path(job_dir, path);
            let bytes = read_bytes(&resolved)?;
            let value = serde_json::from_slice(&bytes)
                .map_err(|e| format!("failed to parse JSON {resolved}: {e}"))?;
            (value, sha256_hex(&bytes), false)
        } else {
            return Err("matrix expected ABI missing".into());
        };
    verify_expected_abi_binding(
        runtime,
        &expected_sha256,
        entry_allow_mutation,
        inline_expected,
    )?;
    let expected_abi = ExpectedAbi::parse(&expected_value)?;
    let component_path = resolve_path(job_dir, &entry_string(entry, "component_path")?);
    let component = read_bytes(&component_path)?;
    let mode_text = entry.get("mode").and_then(Value::as_str).unwrap_or("cwasm");
    let mode = match mode_text {
        "cwasm" => DecodeMode::CwasmBound,
        "raw" if allow_raw => DecodeMode::RawTestOnly,
        "raw" => {
            return Err(
                "raw mode requires allow_test_only_raw_decode=true in the matrix job".into(),
            )
        }
        _ => return Err("matrix entry mode must be cwasm or raw".into()),
    };
    let cwasm = if let Some(path) = entry.get("cwasm_path").and_then(Value::as_str) {
        Some(read_bytes(&resolve_path(job_dir, path))?)
    } else if mode == DecodeMode::CwasmBound {
        return Err("matrix entry cwasm_path missing in cwasm mode".into());
    } else {
        None
    };
    let input_bytes = if let Some(path) = entry.get("input_path").and_then(Value::as_str) {
        Some(read_bytes(&resolve_path(job_dir, path))?)
    } else if let Some(hex) = entry.get("input_hex").and_then(Value::as_str) {
        Some(parse_hex(hex)?)
    } else {
        None
    };
    let identity = select_identity(&identities, &fixture_id)
        .map_err(|e| format!("identity selection failed: {}: {}", e.class, e.detail))?;
    let mut report = run_loaded(
        runtime,
        LoadedSpec {
            case_id: entry
                .get("case_id")
                .and_then(Value::as_str)
                .map(str::to_string)
                .unwrap_or_else(|| format!("entry-{index}")),
            fixture_id,
            identity,
            descriptor,
            expected_abi,
            component,
            cwasm,
            mode,
            input_bytes,
        },
    )?;
    report["expected_abi_binding"] =
        expected_abi_binding_json(runtime, &expected_sha256, entry_allow_mutation);
    Ok(report)
}
