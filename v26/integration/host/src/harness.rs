use crate::adapter::{
    execute_raw_request, runtime_evidence, ExecutionControls, RegistryDocument, RegistryMutation,
    RegistryMutationKind, RegistryOverride,
};
use crate::budget::{FaultInjection, LimiterResource};
use crate::model::{
    parse_json_duplicate_rejecting, ExecuteStepResponse, RuntimeEvidence, AUTHORIZATION_BOUNDARY,
    BATCH_RESPONSE_SCHEMA_VERSION, HARNESS_CONFIG_SCHEMA_VERSION,
};
use serde::Serialize;
use serde_json::{Map, Value};
use std::collections::BTreeSet;
use std::fmt;
use std::fs;
use std::path::{Component, Path, PathBuf};
use w6_host::runtime::HostRuntime;

#[derive(Clone, Debug)]
pub struct HarnessError {
    pub kind: &'static str,
    pub detail: String,
}

impl HarnessError {
    pub fn input(detail: impl Into<String>) -> Self {
        HarnessError {
            kind: "input",
            detail: detail.into(),
        }
    }

    pub fn host(detail: impl Into<String>) -> Self {
        HarnessError {
            kind: "host",
            detail: detail.into(),
        }
    }
}

impl fmt::Display for HarnessError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: {}", self.kind, self.detail)
    }
}

impl std::error::Error for HarnessError {}

#[derive(Clone, Debug)]
pub struct HarnessCase {
    pub case_id: String,
    pub request_path: String,
    pub base_fixture_id: String,
    pub harness_only: bool,
    pub controls: ExecutionControls,
}

#[derive(Clone, Debug)]
pub struct HarnessConfig {
    pub run_id: String,
    pub registry_path: String,
    pub override_root: String,
    pub cases: Vec<HarnessCase>,
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchCaseResponse {
    pub case_id: String,
    pub harness_only: bool,
    pub request_path: String,
    pub base_fixture_id: String,
    pub request_sha256: String,
    pub response: ExecuteStepResponse,
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchRuntimeEvidence {
    #[serde(flatten)]
    pub runtime: RuntimeEvidence,
    pub engine_new_count: usize,
    pub same_engine_group: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct BatchResponse {
    pub schema_version: String,
    pub authorization_boundary: String,
    pub run_id: String,
    pub runtime_evidence: BatchRuntimeEvidence,
    pub engine_new_count: usize,
    pub case_count: usize,
    pub cases: Vec<BatchCaseResponse>,
}

fn object<'a>(value: &'a Value, context: &str) -> Result<&'a Map<String, Value>, HarnessError> {
    value
        .as_object()
        .ok_or_else(|| HarnessError::input(format!("{context} must be a closed JSON object")))
}

fn required_string(
    object: &Map<String, Value>,
    name: &str,
    context: &str,
) -> Result<String, HarnessError> {
    object
        .get(name)
        .and_then(Value::as_str)
        .filter(|value| !value.is_empty())
        .map(str::to_string)
        .ok_or_else(|| HarnessError::input(format!("{context} missing nonempty string {name}")))
}

fn reject_unknown_keys(
    object: &Map<String, Value>,
    allowed: &[&str],
    context: &str,
) -> Result<(), HarnessError> {
    let allowed: BTreeSet<&str> = allowed.iter().copied().collect();
    for key in object.keys() {
        if !allowed.contains(key.as_str()) {
            return Err(HarnessError::input(format!(
                "{context} has unknown key {key}"
            )));
        }
    }
    Ok(())
}

fn simple_repo_relative(path_text: &str, context: &str) -> Result<(), HarnessError> {
    if path_text.is_empty() {
        return Err(HarnessError::input(format!("{context} path is empty")));
    }
    for component in Path::new(path_text).components() {
        match component {
            Component::Normal(_) | Component::CurDir => {}
            Component::ParentDir => {
                return Err(HarnessError::input(format!(
                    "{context} path contains a parent reference"
                )))
            }
            Component::RootDir | Component::Prefix(_) => {
                return Err(HarnessError::input(format!("{context} path is absolute")))
            }
        }
    }
    Ok(())
}

fn valid_override_root(path_text: &str, run_id: &str) -> bool {
    let parts: Vec<&str> = path_text.split('/').collect();
    parts.len() == 5
        && parts[0] == "v26"
        && parts[1] == "integration"
        && parts[2] == "evidence"
        && parts[3] == run_id
        && parts[4] == "fixtures"
}

fn optional_string(
    object: &Map<String, Value>,
    name: &str,
    context: &str,
) -> Result<Option<String>, HarnessError> {
    match object.get(name) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::String(value)) => Ok(Some(value.clone())),
        _ => Err(HarnessError::input(format!(
            "{context}.{name} must be a string"
        ))),
    }
}

fn optional_u64(
    object: &Map<String, Value>,
    name: &str,
    context: &str,
) -> Result<Option<u64>, HarnessError> {
    match object.get(name) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Number(value)) => value
            .as_u64()
            .map(Some)
            .ok_or_else(|| HarnessError::input(format!("{context}.{name} must be a u64 integer"))),
        _ => Err(HarnessError::input(format!(
            "{context}.{name} must be a u64 integer"
        ))),
    }
}

fn optional_i64(
    object: &Map<String, Value>,
    name: &str,
    context: &str,
) -> Result<Option<i64>, HarnessError> {
    match object.get(name) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Number(value)) => value
            .as_i64()
            .map(Some)
            .ok_or_else(|| HarnessError::input(format!("{context}.{name} must be an i64 integer"))),
        _ => Err(HarnessError::input(format!(
            "{context}.{name} must be an i64 integer"
        ))),
    }
}

fn fault_detail(
    object: &Map<String, Value>,
    name: &str,
    context: &str,
) -> Result<Option<String>, HarnessError> {
    match object.get(name) {
        None | Some(Value::Null) => Ok(None),
        Some(Value::Bool(true)) => Ok(Some(name.to_string())),
        Some(Value::String(detail)) => Ok(Some(detail.clone())),
        _ => Err(HarnessError::input(format!(
            "{context}.{name} must be a string or true"
        ))),
    }
}

fn parse_faults(value: Option<&Value>, context: &str) -> Result<FaultInjection, HarnessError> {
    let Some(value) = value else {
        return Ok(FaultInjection::default());
    };
    let object = object(value, context)?;
    reject_unknown_keys(
        object,
        &[
            "admission_clock_unix_us",
            "preflight_duration_micros",
            "instantiation_duration_micros",
            "limiter_denial",
            "store_create_failure",
            "set_fuel_failure",
            "instantiation_failure",
            "bind_failure",
            "post_call_fuel_accounting_failure",
            "post_call_response_serialization_failure",
            "runtime_initialization_failure",
        ],
        context,
    )?;
    let limiter_denial_resource = match object.get("limiter_denial") {
        None | Some(Value::Null) => None,
        Some(Value::String(resource)) => match resource.as_str() {
            "guest_memory_limit" => Some(LimiterResource::GuestMemoryLimit),
            "table_limit" => Some(LimiterResource::TableLimit),
            _ => {
                return Err(HarnessError::input(format!(
                    "{context}.limiter_denial has unknown resource"
                )))
            }
        },
        Some(Value::Object(limit)) => {
            reject_unknown_keys(limit, &["resource"], &format!("{context}.limiter_denial"))?;
            match required_string(limit, "resource", &format!("{context}.limiter_denial"))?.as_str()
            {
                "guest_memory_limit" => Some(LimiterResource::GuestMemoryLimit),
                "table_limit" => Some(LimiterResource::TableLimit),
                _ => {
                    return Err(HarnessError::input(format!(
                        "{context}.limiter_denial.resource is unknown"
                    )))
                }
            }
        }
        _ => {
            return Err(HarnessError::input(format!(
                "{context}.limiter_denial must be a string or object"
            )))
        }
    };
    Ok(FaultInjection {
        admission_clock_unix_us: optional_i64(object, "admission_clock_unix_us", context)?,
        preflight_duration_micros: optional_u64(object, "preflight_duration_micros", context)?,
        instantiation_duration_micros: optional_u64(
            object,
            "instantiation_duration_micros",
            context,
        )?,
        limiter_denial_resource,
        store_create_failure: fault_detail(object, "store_create_failure", context)?,
        set_fuel_failure: fault_detail(object, "set_fuel_failure", context)?,
        instantiation_failure: fault_detail(object, "instantiation_failure", context)?,
        bind_failure: fault_detail(object, "bind_failure", context)?,
        post_call_fuel_accounting_failure: fault_detail(
            object,
            "post_call_fuel_accounting_failure",
            context,
        )?,
        post_call_response_serialization_failure: fault_detail(
            object,
            "post_call_response_serialization_failure",
            context,
        )?,
        runtime_initialization_failure: fault_detail(
            object,
            "runtime_initialization_failure",
            context,
        )?,
    })
}

fn value_key_set(value: Option<&Value>) -> BTreeSet<String> {
    value
        .and_then(Value::as_object)
        .map(|object| object.keys().cloned().collect())
        .unwrap_or_default()
}

fn validate_provenance_record(value: &Value, context: &str) -> Result<(), HarnessError> {
    let record = object(value, context)?;
    reject_unknown_keys(
        record,
        &[
            "before_state",
            "before_path",
            "before_sha256",
            "after_state",
            "after_path",
            "after_sha256",
        ],
        context,
    )?;
    for name in ["before_state", "after_state"] {
        if record
            .get(name)
            .and_then(Value::as_str)
            .filter(|value| !value.is_empty())
            .is_none()
        {
            return Err(HarnessError::input(format!(
                "{context}.{name} must be a nonempty string"
            )));
        }
    }
    for name in ["before_path", "after_path"] {
        if !matches!(record.get(name), Some(Value::String(_)) | Some(Value::Null)) {
            return Err(HarnessError::input(format!(
                "{context}.{name} must be a string or null"
            )));
        }
    }
    for name in ["before_sha256", "after_sha256"] {
        match record.get(name) {
            Some(Value::Null) => {}
            Some(Value::String(value))
                if value.len() == 64
                    && value
                        .bytes()
                        .all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f')) => {}
            _ => {
                return Err(HarnessError::input(format!(
                    "{context}.{name} must be null or exactly 64 lowercase hex characters"
                )))
            }
        }
    }
    Ok(())
}

fn validate_provenance(
    value: Option<&Value>,
    overrides_value: Option<&Value>,
    faults_value: Option<&Value>,
    context: &str,
) -> Result<(), HarnessError> {
    if (overrides_value.is_some() || faults_value.is_some()) && value.is_none() {
        return Err(HarnessError::input(format!(
            "{context}.provenance is required when overrides or faults are present"
        )));
    }
    let Some(value) = value else {
        return Ok(());
    };
    let provenance_context = format!("{context}.provenance");
    let provenance = object(value, &provenance_context)?;
    reject_unknown_keys(provenance, &["overrides", "faults"], &provenance_context)?;
    for side in ["overrides", "faults"] {
        let side_context = format!("{provenance_context}.{side}");
        let side_value = provenance.get(side).ok_or_else(|| {
            HarnessError::input(format!(
                "{provenance_context} must contain exactly overrides and faults objects"
            ))
        })?;
        let side_object = object(side_value, &side_context)?;
        for (key, record) in side_object {
            validate_provenance_record(record, &format!("{side_context}.{key}"))?;
        }
    }
    for (side, case_value) in [("overrides", overrides_value), ("faults", faults_value)] {
        let provenance_keys = value_key_set(provenance.get(side));
        let case_keys = value_key_set(case_value);
        if provenance_keys != case_keys {
            return Err(HarnessError::input(format!(
                "{provenance_context}.{side} keys must exactly cover the case {side} keys"
            )));
        }
    }
    Ok(())
}

fn parse_registry_override(
    value: Option<&Value>,
    context: &str,
) -> Result<Option<RegistryOverride>, HarnessError> {
    let Some(value) = value else {
        return Ok(None);
    };
    if value.is_null() {
        return Ok(None);
    }
    let object = object(value, context)?;
    reject_unknown_keys(
        object,
        &[
            "identities_path",
            "descriptor_path",
            "expected_abi_path",
            "component_path",
            "cwasm_path",
            "identity_record",
            "registry_mutation",
        ],
        context,
    )?;
    let cwasm_path = match object.get("cwasm_path") {
        None => None,
        Some(Value::Null) => Some(None),
        Some(Value::String(path)) => Some(Some(path.clone())),
        _ => {
            return Err(HarnessError::input(format!(
                "{context}.cwasm_path must be a string or null"
            )))
        }
    };
    let mutation = match object.get("registry_mutation") {
        None | Some(Value::Null) => None,
        Some(value) => {
            let mutation_object = self::object(value, &format!("{context}.registry_mutation"))?;
            reject_unknown_keys(
                mutation_object,
                &["kind", "field", "path"],
                &format!("{context}.registry_mutation"),
            )?;
            let kind_text = required_string(
                mutation_object,
                "kind",
                &format!("{context}.registry_mutation"),
            )?;
            let kind = match kind_text.as_str() {
                "duplicate_digest" => RegistryMutationKind::DuplicateDigest,
                "absolute_path" => RegistryMutationKind::AbsolutePath,
                "parent_escape" => RegistryMutationKind::ParentEscape,
                "symlink_escape" => RegistryMutationKind::SymlinkEscape,
                _ => {
                    return Err(HarnessError::input(format!(
                        "{context}.registry_mutation.kind is unknown"
                    )))
                }
            };
            let field = optional_string(
                mutation_object,
                "field",
                &format!("{context}.registry_mutation"),
            )?;
            let path = optional_string(
                mutation_object,
                "path",
                &format!("{context}.registry_mutation"),
            )?;
            if kind != RegistryMutationKind::DuplicateDigest && (field.is_none() || path.is_none())
            {
                return Err(HarnessError::input(format!(
                    "{context}.registry_mutation path escapes require explicit field and path"
                )));
            }
            Some(RegistryMutation { kind, field, path })
        }
    };
    Ok(Some(RegistryOverride {
        identities_path: optional_string(object, "identities_path", context)?,
        descriptor_path: optional_string(object, "descriptor_path", context)?,
        expected_abi_path: optional_string(object, "expected_abi_path", context)?,
        component_path: optional_string(object, "component_path", context)?,
        cwasm_path,
        identity_record: object.get("identity_record").cloned(),
        mutation,
    }))
}

pub fn parse_harness_config_bytes(bytes: &[u8]) -> Result<HarnessConfig, HarnessError> {
    let value = parse_json_duplicate_rejecting(bytes).map_err(|error| {
        HarnessError::input(format!("harness config document failure: {error}"))
    })?;
    let root = object(&value, "harness config")?;
    reject_unknown_keys(
        root,
        &[
            "schema_version",
            "run_id",
            "registry_path",
            "override_root",
            "cases",
        ],
        "harness config",
    )?;
    if root.get("schema_version").and_then(Value::as_str) != Some(HARNESS_CONFIG_SCHEMA_VERSION) {
        return Err(HarnessError::input(
            "harness config schema_version is not v26-integration-harness-config-v1",
        ));
    }
    let run_id = required_string(root, "run_id", "harness config")?;
    let registry_path = required_string(root, "registry_path", "harness config")?;
    simple_repo_relative(&registry_path, "harness config registry_path")?;
    let override_root = required_string(root, "override_root", "harness config")?;
    if !valid_override_root(&override_root, &run_id) {
        return Err(HarnessError::input(
            "override_root must be v26/integration/evidence/<run-id>/fixtures",
        ));
    }
    let cases_value = root
        .get("cases")
        .and_then(Value::as_array)
        .filter(|cases| !cases.is_empty())
        .ok_or_else(|| HarnessError::input("harness config cases must be a nonempty array"))?;
    let mut cases = Vec::new();
    let mut case_ids = BTreeSet::new();
    for (index, case_value) in cases_value.iter().enumerate() {
        let context = format!("harness case {index}");
        let case_object = object(case_value, &context)?;
        reject_unknown_keys(
            case_object,
            &[
                "case_id",
                "request_path",
                "base_fixture_id",
                "harness_only",
                "overrides",
                "faults",
                "provenance",
            ],
            &context,
        )?;
        let case_id = required_string(case_object, "case_id", &context)?;
        if !case_ids.insert(case_id.clone()) {
            return Err(HarnessError::input(format!(
                "duplicate harness case_id {case_id}"
            )));
        }
        let request_path = required_string(case_object, "request_path", &context)?;
        simple_repo_relative(&request_path, &format!("{context}.request_path"))?;
        let base_fixture_id = required_string(case_object, "base_fixture_id", &context)?;
        let harness_only = case_object
            .get("harness_only")
            .and_then(Value::as_bool)
            .ok_or_else(|| HarnessError::input(format!("{context}.harness_only must be true")))?;
        if !harness_only {
            return Err(HarnessError::input(format!(
                "{context}.harness_only must be true"
            )));
        }
        let registry_override = parse_registry_override(
            case_object.get("overrides"),
            &format!("{context}.overrides"),
        )?;
        let faults = parse_faults(case_object.get("faults"), &format!("{context}.faults"))?;
        validate_provenance(
            case_object.get("provenance"),
            case_object.get("overrides"),
            case_object.get("faults"),
            &context,
        )?;
        cases.push(HarnessCase {
            case_id: case_id.clone(),
            request_path,
            base_fixture_id,
            harness_only,
            controls: ExecutionControls {
                case_id: Some(case_id),
                run_id: Some(run_id.clone()),
                override_root: Some(override_root.clone()),
                registry_override,
                faults,
            },
        });
    }
    Ok(HarnessConfig {
        run_id,
        registry_path,
        override_root,
        cases,
    })
}

pub fn load_harness_config(path: impl AsRef<Path>) -> Result<HarnessConfig, HarnessError> {
    let display = path.as_ref().to_string_lossy().to_string();
    let bytes = fs::read(path.as_ref()).map_err(|error| {
        HarnessError::input(format!("failed to read harness config {display}: {error}"))
    })?;
    parse_harness_config_bytes(&bytes)
}

fn repo_join(repo_root: &Path, rel: &str) -> PathBuf {
    let mut path = repo_root.to_path_buf();
    for part in Path::new(rel).components() {
        if let Component::Normal(part) = part {
            path.push(part);
        }
    }
    path
}

pub fn execute_batch(
    config: &HarnessConfig,
    repo_root: &Path,
) -> Result<BatchResponse, HarnessError> {
    if config.cases.iter().any(|case| {
        case.controls
            .faults
            .runtime_initialization_failure
            .is_some()
    }) {
        return Err(HarnessError::host(
            "harness-only runtime initialization failure was injected before batch runtime construction",
        ));
    }
    let runtime = HostRuntime::new().map_err(|error| {
        HarnessError::host(format!("HostRuntime initialization failed: {error}"))
    })?;
    execute_batch_with_runtime(&runtime, config, repo_root)
}

pub fn execute_batch_with_runtime(
    runtime: &HostRuntime,
    config: &HarnessConfig,
    repo_root: &Path,
) -> Result<BatchResponse, HarnessError> {
    let registry = RegistryDocument::read(repo_join(repo_root, &config.registry_path));
    let mut responses = Vec::new();
    for case in &config.cases {
        let request_path = repo_join(repo_root, &case.request_path);
        let raw_request = fs::read(&request_path).map_err(|error| {
            HarnessError::input(format!(
                "failed to read request {} for case {}: {error}",
                case.request_path, case.case_id
            ))
        })?;
        let response =
            execute_raw_request(runtime, &registry, &raw_request, repo_root, &case.controls)
                .map_err(|error| {
                    HarnessError::input(format!(
                        "request document failure in case {}: {error}",
                        case.case_id
                    ))
                })?;
        responses.push(BatchCaseResponse {
            case_id: case.case_id.clone(),
            harness_only: case.harness_only,
            request_path: case.request_path.clone(),
            base_fixture_id: case.base_fixture_id.clone(),
            request_sha256: response.request.request_sha256.clone(),
            response,
        });
    }
    let engine_new_count = HostRuntime::engine_new_count();
    Ok(BatchResponse {
        schema_version: BATCH_RESPONSE_SCHEMA_VERSION.to_string(),
        authorization_boundary: AUTHORIZATION_BOUNDARY.to_string(),
        run_id: config.run_id.clone(),
        runtime_evidence: BatchRuntimeEvidence {
            runtime: runtime_evidence(runtime),
            engine_new_count,
            same_engine_group: "primary-1".to_string(),
        },
        engine_new_count,
        case_count: responses.len(),
        cases: responses,
    })
}
