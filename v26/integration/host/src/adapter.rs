use crate::budget::{
    admission_clock, duration_plus_injection, is_out_of_fuel, trap_variant, unix_time_micros_now,
    AdapterStoreState, FaultInjection, LimiterDenial,
};
use crate::model::{
    admission_class, hex_encode, is_sha256_hex, parse_json_duplicate_rejecting,
    parse_json_object_duplicate_rejecting, preview_160, sha256_hex, validate_request_object,
    BudgetContext, BudgetEnforcement, BudgetObservation, BudgetUsage, ExecuteStepResponse,
    FieldError, GuestErrorObservation, InputObservation, JsonDocumentFailure, LifecycleObservation,
    LimiterObservation, ObservationIntegrity, OutcomeObservation, OutputObservation,
    ReceiptObservation, RequestEcho, RequestValidation, RuntimeEvidence, TrapFrameObservation,
    TrapObservation, AUTHORIZATION_BOUNDARY, EXPECTED_ABI_VERSION, MAX_TRAP_FRAMES,
    REGISTRY_SCHEMA_VERSION, RESPONSE_SCHEMA_VERSION,
};
use serde_json::{Map, Value};
use std::collections::BTreeSet;
use std::fs;
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::Instant;
use w6_host::abi::ExpectedAbi;
use w6_host::byte_inspect::ByteInspection;
use w6_host::cli_support::verify_expected_abi_binding;
use w6_host::identity::{select_identity, IdentityRecord};
use w6_host::runtime::{preflight_component, DecodeMode, HostRuntime, PreflightInput};
use w6_host::util::canonical_sha256;
use wasmtime::component::Linker;
use wasmtime::Store;

static LIFECYCLE_COUNTER: AtomicUsize = AtomicUsize::new(0);

#[derive(Clone, Debug)]
pub struct RegistryEntry {
    pub artifact_digest: String,
    pub fixture_id: String,
    pub case_kind: String,
    pub artifact_role: String,
    pub identity_fixture_id: String,
    pub identities_path: String,
    pub descriptor_path: String,
    pub expected_abi_path: String,
    pub component_path: String,
    pub cwasm_path: Option<String>,
    pub identity_record: IdentityRecord,
    pub identity_record_json: Value,
    pub source_coordinate: Value,
    pub consumed_coordinates: Value,
    pub expected_gate: Value,
    pub freshness_probe: Option<Value>,
    pub positive_output_contract: Option<Value>,
}

#[derive(Clone, Debug)]
pub struct FixtureRegistry {
    pub entries: Vec<RegistryEntry>,
    pub duplicate_digests: BTreeSet<String>,
    pub duplicate_fixture_ids: BTreeSet<String>,
}

impl FixtureRegistry {
    pub fn matches_for_digest<'a>(&'a self, digest: &str) -> Vec<&'a RegistryEntry> {
        self.entries
            .iter()
            .filter(|entry| entry.artifact_digest == digest)
            .collect()
    }
}

#[derive(Clone, Debug)]
pub struct RegistryLoadError {
    pub class: String,
    pub detail: String,
}

#[derive(Clone, Debug)]
pub struct RegistryDocument {
    pub path: String,
    pub sha256: Option<String>,
    pub registry: Result<FixtureRegistry, RegistryLoadError>,
}

impl RegistryDocument {
    pub fn read(path: impl AsRef<Path>) -> Self {
        let display = path.as_ref().to_string_lossy().to_string();
        match fs::read(path.as_ref()) {
            Ok(bytes) => {
                let sha256 = sha256_hex(&bytes);
                let registry = parse_registry_bytes(&bytes)
                    .map_err(|(class, detail)| RegistryLoadError { class, detail });
                RegistryDocument {
                    path: display,
                    sha256: Some(sha256),
                    registry,
                }
            }
            Err(error) => RegistryDocument {
                path: display.clone(),
                sha256: None,
                registry: Err(RegistryLoadError {
                    class: "registry_io_error".to_string(),
                    detail: format!("failed to read registry {display}: {error}"),
                }),
            },
        }
    }
}

fn registry_error(class: &str, detail: impl Into<String>) -> (String, String) {
    (class.to_string(), detail.into())
}

fn required_string(
    object: &Map<String, Value>,
    name: &str,
    context: &str,
) -> Result<String, (String, String)> {
    object
        .get(name)
        .and_then(Value::as_str)
        .map(str::to_string)
        .ok_or_else(|| {
            registry_error(
                "registry_schema_mismatch",
                format!("{context} missing string field {name}"),
            )
        })
}

fn parse_registry_entry(value: &Value, index: usize) -> Result<RegistryEntry, (String, String)> {
    let context = format!("registry entry {index}");
    let object = value.as_object().ok_or_else(|| {
        registry_error(
            "registry_schema_mismatch",
            format!("{context} is not an object"),
        )
    })?;
    let allowed: BTreeSet<&str> = [
        "artifact_digest",
        "fixture_id",
        "case_kind",
        "artifact_role",
        "identity_fixture_id",
        "identities_path",
        "descriptor_path",
        "expected_abi_path",
        "component_path",
        "cwasm_path",
        "source_coordinate",
        "consumed_coordinates",
        "expected_gate",
        "freshness_probe",
        "positive_output_contract",
    ]
    .into_iter()
    .collect();
    for key in object.keys() {
        if !allowed.contains(key.as_str()) {
            return Err(registry_error(
                "registry_schema_mismatch",
                format!("{context} has unknown key {key}"),
            ));
        }
    }
    for required in [
        "artifact_digest",
        "fixture_id",
        "case_kind",
        "artifact_role",
        "identity_fixture_id",
        "identities_path",
        "descriptor_path",
        "expected_abi_path",
        "component_path",
        "cwasm_path",
        "source_coordinate",
        "consumed_coordinates",
        "expected_gate",
    ] {
        if !object.contains_key(required) {
            return Err(registry_error(
                "registry_schema_mismatch",
                format!("{context} missing key {required}"),
            ));
        }
    }
    let artifact_digest = required_string(object, "artifact_digest", &context)?;
    if !is_sha256_hex(&artifact_digest) {
        return Err(registry_error(
            "registry_schema_mismatch",
            format!("{context} artifact_digest is not lowercase sha256 hex"),
        ));
    }
    let cwasm_path = match object.get("cwasm_path") {
        Some(Value::Null) => None,
        Some(Value::String(path)) => Some(path.clone()),
        _ => {
            return Err(registry_error(
                "registry_schema_mismatch",
                format!("{context} cwasm_path must be a string or null"),
            ))
        }
    };
    let consumed_coordinates = object
        .get("consumed_coordinates")
        .cloned()
        .unwrap_or(Value::Null);
    let identity_json = consumed_coordinates
        .get("identity_record")
        .cloned()
        .ok_or_else(|| {
            registry_error(
                "registry_schema_mismatch",
                format!("{context} consumed_coordinates.identity_record is missing"),
            )
        })?;
    let identity_record: IdentityRecord =
        serde_json::from_value(identity_json.clone()).map_err(|error| {
            registry_error(
                "registry_schema_mismatch",
                format!("{context} embedded identity record is malformed: {error}"),
            )
        })?;
    Ok(RegistryEntry {
        artifact_digest,
        fixture_id: required_string(object, "fixture_id", &context)?,
        case_kind: required_string(object, "case_kind", &context)?,
        artifact_role: required_string(object, "artifact_role", &context)?,
        identity_fixture_id: required_string(object, "identity_fixture_id", &context)?,
        identities_path: required_string(object, "identities_path", &context)?,
        descriptor_path: required_string(object, "descriptor_path", &context)?,
        expected_abi_path: required_string(object, "expected_abi_path", &context)?,
        component_path: required_string(object, "component_path", &context)?,
        cwasm_path,
        identity_record,
        identity_record_json: identity_json,
        source_coordinate: object
            .get("source_coordinate")
            .cloned()
            .unwrap_or(Value::Null),
        consumed_coordinates,
        expected_gate: object.get("expected_gate").cloned().unwrap_or(Value::Null),
        freshness_probe: object.get("freshness_probe").cloned(),
        positive_output_contract: object.get("positive_output_contract").cloned(),
    })
}

pub fn parse_registry_bytes(bytes: &[u8]) -> Result<FixtureRegistry, (String, String)> {
    let value = parse_json_duplicate_rejecting(bytes).map_err(|error| {
        registry_error(
            "registry_json_integrity",
            format!("registry JSON is not duplicate-free valid UTF-8 JSON: {error}"),
        )
    })?;
    let object = value.as_object().ok_or_else(|| {
        registry_error(
            "registry_schema_mismatch",
            "registry top level is not an object",
        )
    })?;
    let allowed_top: BTreeSet<&str> = [
        "schema_version",
        "authorization_boundary",
        "registry_kind",
        "identity_scope",
        "canonical_status",
        "w6_upstream_baseline",
        "path_contract",
        "selection",
        "entries",
    ]
    .into_iter()
    .collect();
    for key in object.keys() {
        if !allowed_top.contains(key.as_str()) {
            return Err(registry_error(
                "registry_schema_mismatch",
                format!("registry has unknown top-level key {key}"),
            ));
        }
    }
    if object.get("schema_version").and_then(Value::as_str) != Some(REGISTRY_SCHEMA_VERSION) {
        return Err(registry_error(
            "registry_schema_mismatch",
            "registry schema_version mismatch",
        ));
    }
    let entries_value = object
        .get("entries")
        .and_then(Value::as_array)
        .ok_or_else(|| {
            registry_error(
                "registry_schema_mismatch",
                "registry entries must be an array",
            )
        })?;
    let mut entries = Vec::new();
    let mut digests = BTreeSet::new();
    let mut duplicate_digests = BTreeSet::new();
    let mut fixture_ids = BTreeSet::new();
    let mut duplicate_fixture_ids = BTreeSet::new();
    for (index, entry_value) in entries_value.iter().enumerate() {
        let entry = parse_registry_entry(entry_value, index)?;
        if !digests.insert(entry.artifact_digest.clone()) {
            duplicate_digests.insert(entry.artifact_digest.clone());
        }
        if !fixture_ids.insert(entry.fixture_id.clone()) {
            duplicate_fixture_ids.insert(entry.fixture_id.clone());
        }
        entries.push(entry);
    }
    Ok(FixtureRegistry {
        entries,
        duplicate_digests,
        duplicate_fixture_ids,
    })
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum RegistryMutationKind {
    DuplicateDigest,
    AbsolutePath,
    ParentEscape,
    SymlinkEscape,
}

#[derive(Clone, Debug)]
pub struct RegistryMutation {
    pub kind: RegistryMutationKind,
    pub field: Option<String>,
    pub path: Option<String>,
}

#[derive(Clone, Debug, Default)]
pub struct RegistryOverride {
    pub identities_path: Option<String>,
    pub descriptor_path: Option<String>,
    pub expected_abi_path: Option<String>,
    pub component_path: Option<String>,
    pub cwasm_path: Option<Option<String>>,
    pub identity_record: Option<Value>,
    pub mutation: Option<RegistryMutation>,
}

#[derive(Clone, Debug, Default)]
pub struct ExecutionControls {
    pub case_id: Option<String>,
    pub run_id: Option<String>,
    pub override_root: Option<String>,
    pub registry_override: Option<RegistryOverride>,
    pub faults: FaultInjection,
}

struct EffectiveRegistryEntry {
    entry: RegistryEntry,
    duplicate_digest_injected: bool,
    direct_override_fields: BTreeSet<String>,
    mutation_field: Option<String>,
}

fn set_entry_path(entry: &mut RegistryEntry, field: &str, path: Option<String>) -> bool {
    match (field, path) {
        ("identities_path", Some(path)) => entry.identities_path = path,
        ("descriptor_path", Some(path)) => entry.descriptor_path = path,
        ("expected_abi_path", Some(path)) => entry.expected_abi_path = path,
        ("component_path", Some(path)) => entry.component_path = path,
        ("cwasm_path", path) => entry.cwasm_path = path,
        _ => return false,
    }
    true
}

fn effective_entry(
    base: &RegistryEntry,
    override_spec: Option<&RegistryOverride>,
) -> Result<EffectiveRegistryEntry, String> {
    let mut entry = base.clone();
    let mut duplicate_digest_injected = false;
    let mut direct_override_fields = BTreeSet::new();
    let mut mutation_field = None;
    if let Some(override_spec) = override_spec {
        if let Some(path) = &override_spec.identities_path {
            entry.identities_path = path.clone();
            direct_override_fields.insert("identities_path".to_string());
        }
        if let Some(path) = &override_spec.descriptor_path {
            entry.descriptor_path = path.clone();
            direct_override_fields.insert("descriptor_path".to_string());
        }
        if let Some(path) = &override_spec.expected_abi_path {
            entry.expected_abi_path = path.clone();
            direct_override_fields.insert("expected_abi_path".to_string());
        }
        if let Some(path) = &override_spec.component_path {
            entry.component_path = path.clone();
            direct_override_fields.insert("component_path".to_string());
        }
        if let Some(cwasm_path) = &override_spec.cwasm_path {
            entry.cwasm_path = cwasm_path.clone();
            direct_override_fields.insert("cwasm_path".to_string());
        }
        if let Some(identity_json) = &override_spec.identity_record {
            entry.identity_record_json = identity_json.clone();
            entry.identity_record = serde_json::from_value(identity_json.clone())
                .map_err(|error| format!("override identity record is malformed: {error}"))?;
            direct_override_fields.insert("identity_record".to_string());
        }
        if let Some(mutation) = &override_spec.mutation {
            match mutation.kind {
                RegistryMutationKind::DuplicateDigest => duplicate_digest_injected = true,
                RegistryMutationKind::AbsolutePath
                | RegistryMutationKind::ParentEscape
                | RegistryMutationKind::SymlinkEscape => {
                    let field = mutation
                        .field
                        .clone()
                        .unwrap_or_else(|| "component_path".to_string());
                    let path = mutation
                        .path
                        .clone()
                        .unwrap_or_else(|| "v26/integration/fixtures/registry.json".to_string());
                    if !set_entry_path(&mut entry, &field, Some(path)) {
                        return Err(format!(
                            "registry mutation field {field} is not a path field"
                        ));
                    }
                    mutation_field = Some(field);
                }
            }
        }
    }
    Ok(EffectiveRegistryEntry {
        entry,
        duplicate_digest_injected,
        direct_override_fields,
        mutation_field,
    })
}

fn normalized_parts(path_text: &str) -> Result<Vec<String>, String> {
    if path_text.is_empty() {
        return Err("path is empty".to_string());
    }
    let path = Path::new(path_text);
    let mut parts = Vec::new();
    for component in path.components() {
        match component {
            Component::Normal(part) => {
                let part = part
                    .to_str()
                    .ok_or_else(|| "path component is not valid UTF-8".to_string())?;
                parts.push(part.to_string());
            }
            Component::CurDir => {}
            Component::ParentDir => {
                return Err("path contains a parent reference".to_string());
            }
            Component::RootDir | Component::Prefix(_) => {
                return Err("path is absolute".to_string());
            }
        }
    }
    if parts.is_empty() {
        return Err("path has no file component".to_string());
    }
    Ok(parts)
}

fn starts_with_parts(parts: &[String], root: &[String]) -> bool {
    parts.len() > root.len() && parts[..root.len()] == *root
}

fn valid_override_root_parts(path_text: &str) -> Result<Vec<String>, String> {
    let parts = normalized_parts(path_text)?;
    if parts.len() == 5
        && parts[0] == "v26"
        && parts[1] == "integration"
        && parts[2] == "evidence"
        && parts[4] == "fixtures"
    {
        Ok(parts)
    } else {
        Err("override root is not v26/integration/evidence/<run-id>/fixtures".to_string())
    }
}

fn validate_override_root_run_binding(controls: &ExecutionControls) -> Result<(), String> {
    let Some(root) = controls.override_root.as_deref() else {
        return Ok(());
    };
    let parts = valid_override_root_parts(root)?;
    let Some(run_id) = controls
        .run_id
        .as_deref()
        .filter(|run_id| !run_id.is_empty())
    else {
        return Err("override root requires a nonempty ExecutionControls run_id".to_string());
    };
    if parts[3] != run_id {
        return Err(
            "override root run-id segment does not match ExecutionControls run_id".to_string(),
        );
    }
    Ok(())
}

fn allowed_repo_path(parts: &[String], override_root: Option<&str>) -> bool {
    const BASE_ROOTS: [&str; 6] = [
        "v26/w6/artifacts",
        "v26/w6/abi",
        "v26/w6/abi_negatives/artifacts",
        "v26/w6/fixtures",
        "v26/w6/harness/cwasm",
        "v26/w6/corpus",
    ];
    if starts_with_parts(
        parts,
        &["v26".into(), "integration".into(), "fixtures".into()],
    ) {
        return true;
    }
    for root in BASE_ROOTS {
        let root_parts: Vec<String> = root.split('/').map(str::to_string).collect();
        if starts_with_parts(parts, &root_parts) {
            return true;
        }
    }
    if let Some(root) = override_root {
        if let Ok(root_parts) = valid_override_root_parts(root) {
            return starts_with_parts(parts, &root_parts);
        }
    }
    false
}

fn reject_symlink_components(repo_root: &Path, parts: &[String]) -> Result<(), String> {
    let mut cursor = repo_root.to_path_buf();
    for part in parts {
        cursor.push(part);
        match fs::symlink_metadata(&cursor) {
            Ok(metadata) => {
                if metadata.file_type().is_symlink() {
                    return Err(format!(
                        "path traverses a symlink at {}",
                        cursor.strip_prefix(repo_root).unwrap_or(&cursor).display()
                    ));
                }
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => break,
            Err(error) => {
                return Err(format!(
                    "failed to inspect path component {}: {error}",
                    cursor.strip_prefix(repo_root).unwrap_or(&cursor).display()
                ))
            }
        }
    }
    Ok(())
}

fn validate_registry_path(
    repo_root: &Path,
    path_text: &str,
    override_root: Option<&str>,
) -> Result<PathBuf, String> {
    let parts = normalized_parts(path_text)?;
    if !allowed_repo_path(&parts, override_root) {
        return Err("path is outside the declared fixture/override roots".to_string());
    }
    reject_symlink_components(repo_root, &parts)?;
    let mut path = repo_root.to_path_buf();
    for part in parts {
        path.push(part);
    }
    Ok(path)
}

fn path_is_under_override_root(path_text: &str, override_root: Option<&str>) -> bool {
    let (Ok(parts), Some(root)) = (normalized_parts(path_text), override_root) else {
        return false;
    };
    let Ok(root_parts) = valid_override_root_parts(root) else {
        return false;
    };
    starts_with_parts(&parts, &root_parts)
}

fn read_repo_file(
    repo_root: &Path,
    path_text: &str,
    override_root: Option<&str>,
) -> Result<Vec<u8>, String> {
    let path = validate_registry_path(repo_root, path_text, override_root)?;
    fs::read(&path).map_err(|error| format!("failed to read {path_text}: {error}"))
}

fn parse_fixture_json(bytes: &[u8], path_text: &str) -> Result<Value, String> {
    parse_json_duplicate_rejecting(bytes)
        .map_err(|error| format!("failed to parse duplicate-free JSON {path_text}: {error}"))
}

pub fn runtime_evidence(runtime: &HostRuntime) -> RuntimeEvidence {
    RuntimeEvidence {
        engine_id: runtime.engine_id.clone(),
        pid: runtime.pid,
        start_token: runtime.start_token.clone(),
        expected_abi_sha256: runtime.coordinates.expected_abi_sha256.clone(),
        config_source_sha256: runtime.coordinates.config_source_sha256.clone(),
        w6_spike_engine_fingerprint: runtime.coordinates.engine_fingerprint.clone(),
        w6_spike_compiler_options_digest: runtime.coordinates.compiler_options_digest.clone(),
        canonical_status: "missing".to_string(),
        identity_scope: "w6_fixture_only".to_string(),
    }
}

struct EvidenceState {
    echo: RequestEcho,
    budget: Option<crate::model::BudgetContext>,
    usage: BudgetUsage,
    lifecycle: LifecycleObservation,
    integrity: ObservationIntegrity,
    input_observation: Option<InputObservation>,
    output: Option<OutputObservation>,
    guest_error: Option<GuestErrorObservation>,
    trap_observation: Option<TrapObservation>,
    limiter: Option<LimiterObservation>,
    raw_guest_outcome: &'static str,
}

impl EvidenceState {
    fn new(validation: &RequestValidation, raw_request_len: usize) -> Self {
        let input_observation = validation
            .input_bytes
            .as_ref()
            .map(|bytes| InputObservation {
                sha256: sha256_hex(bytes),
                length: bytes.len() as u64,
            });
        let mut usage = BudgetUsage::new(raw_request_len as u64);
        usage.input_bytes = validation
            .input_bytes
            .as_ref()
            .map(|bytes| bytes.len() as u64);
        EvidenceState {
            echo: validation.echo.clone(),
            budget: validation.budget.clone(),
            usage,
            lifecycle: LifecycleObservation::default(),
            integrity: ObservationIntegrity::default(),
            input_observation,
            output: None,
            guest_error: None,
            trap_observation: None,
            limiter: None,
            raw_guest_outcome: "not_attempted",
        }
    }
}

fn detail_evidence(detail: Option<&str>) -> (Option<String>, Option<String>) {
    match detail {
        Some(detail) => (
            Some(sha256_hex(detail.as_bytes())),
            Some(preview_160(detail).0),
        ),
        None => (None, None),
    }
}

fn finish_response(
    runtime: &HostRuntime,
    state: &mut EvidenceState,
    plane: &str,
    stage: &str,
    class: Option<&str>,
    resource: Option<&str>,
    detail: Option<&str>,
    field_errors: Vec<FieldError>,
) -> ExecuteStepResponse {
    if let Some(budget) = &state.budget {
        if let Ok(now) = unix_time_micros_now() {
            state.usage.deadline_expired_at_completion = budget.wall_clock_deadline <= now;
        }
    }
    let (detail_sha256, detail_preview) = detail_evidence(detail);
    ExecuteStepResponse {
        schema_version: RESPONSE_SCHEMA_VERSION.to_string(),
        authorization_boundary: AUTHORIZATION_BOUNDARY.to_string(),
        request: state.echo.clone(),
        outcome: OutcomeObservation {
            plane: plane.to_string(),
            stage: stage.to_string(),
            class: class.map(str::to_string),
            resource: resource.map(str::to_string),
            detail_sha256,
            detail_preview,
            field_errors,
        },
        input_observation: state.input_observation.clone(),
        output: state.output.clone(),
        guest_error: state.guest_error.clone(),
        trap_observation: state.trap_observation.clone(),
        budget_observation: BudgetObservation {
            requested_budget: state.budget.clone(),
            usage: state.usage.clone(),
            enforcement: BudgetEnforcement::default(),
            limiter: state.limiter.clone(),
        },
        lifecycle: state.lifecycle.clone(),
        runtime_evidence: runtime_evidence(runtime),
        raw_guest_outcome: state.raw_guest_outcome.to_string(),
        receipt_observation: ReceiptObservation::default(),
        observation_integrity: state.integrity.clone(),
    }
}

fn finalize_response_size(mut response: ExecuteStepResponse) -> (ExecuteStepResponse, u64) {
    let mut last_len = 0u64;
    for _ in 0..8 {
        let bytes = serde_json::to_vec(&response).expect("closed response JSON must serialize");
        let len = bytes.len() as u64;
        last_len = len;
        if response
            .budget_observation
            .usage
            .response_serialization_bytes
            == Some(len)
        {
            break;
        }
        response
            .budget_observation
            .usage
            .response_serialization_bytes = Some(len);
    }
    (response, last_len)
}

fn finalize_successful_response_size(
    runtime: &HostRuntime,
    state: &mut EvidenceState,
) -> (ExecuteStepResponse, u64) {
    let mut response = finish_response(
        runtime,
        state,
        "ok",
        "guest_call",
        None,
        None,
        None,
        Vec::new(),
    );
    let mut last_len = 0u64;
    for _ in 0..8 {
        let bytes = serde_json::to_vec(&response).expect("closed response JSON must serialize");
        let len = bytes.len() as u64;
        last_len = len;
        if response
            .budget_observation
            .usage
            .response_serialization_bytes
            == Some(len)
            && response
                .budget_observation
                .usage
                .successful_response_serialization_bytes
                == Some(len)
        {
            break;
        }
        response
            .budget_observation
            .usage
            .response_serialization_bytes = Some(len);
        response
            .budget_observation
            .usage
            .successful_response_serialization_bytes = Some(len);
    }
    (response, last_len)
}

fn finish_final(
    runtime: &HostRuntime,
    state: &mut EvidenceState,
    plane: &str,
    stage: &str,
    class: Option<&str>,
    resource: Option<&str>,
    detail: Option<&str>,
    field_errors: Vec<FieldError>,
) -> ExecuteStepResponse {
    let response = finish_response(
        runtime,
        state,
        plane,
        stage,
        class,
        resource,
        detail,
        field_errors,
    );
    finalize_response_size(response).0
}

fn apply_preflight_lifecycle(
    lifecycle: &mut LifecycleObservation,
    failure: Option<&w6_host::runtime::HostFailure>,
) {
    lifecycle.expected_abi_bound = true;
    let Some(failure) = failure else {
        lifecycle.identity_verified = true;
        lifecycle.component_parsed = true;
        lifecycle.core_abi_inspected = true;
        lifecycle.fresh_precompile_completed = true;
        lifecycle.fresh_cwasm_digest_matched = true;
        lifecycle.supplied_cwasm_digest_matched = true;
        lifecycle.deserialize_performed = true;
        lifecycle.surface_validated = true;
        lifecycle.descriptor_checked = true;
        return;
    };
    match failure.stage {
        "identity_verify" => {}
        "component_byte_parse" => {
            lifecycle.identity_verified = true;
        }
        "core_abi_inspect" => {
            lifecycle.identity_verified = true;
            lifecycle.component_parsed = true;
        }
        "component_decode_or_deserialize" => {
            lifecycle.identity_verified = true;
            lifecycle.component_parsed = true;
            lifecycle.core_abi_inspected = true;
            if failure.class == "component_decode_error" {
                return;
            }
            lifecycle.fresh_precompile_completed = true;
            if failure.detail.starts_with("fresh cwasm digest") {
                return;
            }
            lifecycle.fresh_cwasm_digest_matched = true;
            if failure.class == "cwasm_component_binding_mismatch" {
                return;
            }
            lifecycle.supplied_cwasm_digest_matched = true;
            lifecycle.deserialize_performed = failure.class == "component_deserialize_error";
        }
        "component_surface_validate" => {
            lifecycle.identity_verified = true;
            lifecycle.component_parsed = true;
            lifecycle.core_abi_inspected = true;
            lifecycle.fresh_precompile_completed = true;
            lifecycle.fresh_cwasm_digest_matched = true;
            lifecycle.supplied_cwasm_digest_matched = true;
            lifecycle.deserialize_performed = true;
        }
        "descriptor_check" => {
            lifecycle.identity_verified = true;
            lifecycle.component_parsed = true;
            lifecycle.core_abi_inspected = true;
            lifecycle.fresh_precompile_completed = true;
            lifecycle.fresh_cwasm_digest_matched = true;
            lifecycle.supplied_cwasm_digest_matched = true;
            lifecycle.deserialize_performed = true;
            lifecycle.surface_validated = true;
        }
        _ => {}
    }
}

fn export_func_index(inspection: &ByteInspection, export_name: &str) -> Option<u32> {
    let step = inspection.step_lift.as_ref()?;
    let module = inspection.modules.get(step.target_inline_module)?;
    module
        .exports
        .iter()
        .find(|export| export.name == export_name && export.kind == "func")
        .map(|export| export.index)
}

fn trap_observation(
    error: &wasmtime::Error,
    inspection: Option<&ByteInspection>,
) -> (TrapObservation, Option<bool>, Option<bool>, Option<String>) {
    let detail = error.to_string();
    let variant = trap_variant(error);
    let (detail_preview, detail_preview_truncated) = preview_160(&detail);
    let Some(backtrace) = error.downcast_ref::<wasmtime::WasmBacktrace>() else {
        return (
            TrapObservation {
                variant,
                detail_sha256: sha256_hex(detail.as_bytes()),
                detail_preview,
                detail_preview_truncated,
                frames: Vec::new(),
                frame_count: 0,
                frames_truncated: false,
                frame_evidence_status: "unavailable_no_wasm_backtrace".to_string(),
            },
            None,
            None,
            None,
        );
    };
    let all_frames: Vec<_> = backtrace.frames().iter().collect();
    let frame_count = all_frames.len();
    let frames_truncated = frame_count > MAX_TRAP_FRAMES;
    let frames: Vec<TrapFrameObservation> = all_frames
        .iter()
        .take(MAX_TRAP_FRAMES)
        .map(|frame| {
            let target_module = frame.module().get_export("cm32p2_realloc").is_some()
                && frame.module().get_export("cm32p2||step").is_some();
            TrapFrameObservation {
                func_index: frame.func_index(),
                func_name: frame.func_name().map(str::to_string),
                module_offset: frame.module_offset(),
                target_module,
            }
        })
        .collect();
    let frames_value = serde_json::to_value(&frames).unwrap_or(Value::Null);
    let frames_sha256 = canonical_sha256(&frames_value);
    let Some(inspection) = inspection else {
        return (
            TrapObservation {
                variant,
                detail_sha256: sha256_hex(detail.as_bytes()),
                detail_preview,
                detail_preview_truncated,
                frames,
                frame_count,
                frames_truncated,
                frame_evidence_status: "missing_byte_inspection".to_string(),
            },
            None,
            None,
            Some(frames_sha256),
        );
    };
    let realloc_index = export_func_index(inspection, "cm32p2_realloc");
    let step_index = export_func_index(inspection, "cm32p2||step");
    let target_indices: Vec<u32> = all_frames
        .iter()
        .filter(|frame| {
            frame.module().get_export("cm32p2_realloc").is_some()
                && frame.module().get_export("cm32p2||step").is_some()
        })
        .map(|frame| frame.func_index())
        .collect();
    let realloc_entered = realloc_index.map(|index| target_indices.contains(&index));
    let step_entered = step_index.map(|index| target_indices.contains(&index));
    let status = if realloc_index.is_some() && step_index.is_some() {
        "exact_target_frame_indices"
    } else {
        "missing_target_export_index"
    };
    (
        TrapObservation {
            variant,
            detail_sha256: sha256_hex(detail.as_bytes()),
            detail_preview,
            detail_preview_truncated,
            frames,
            frame_count,
            frames_truncated,
            frame_evidence_status: status.to_string(),
        },
        realloc_entered,
        step_entered,
        Some(frames_sha256),
    )
}

fn identity_value_for(identities: &Value, fixture_id: &str) -> Option<Value> {
    identities
        .get("records")?
        .as_array()?
        .iter()
        .find(|record| record.get("fixture_id").and_then(Value::as_str) == Some(fixture_id))
        .cloned()
}

fn lifecycle_ids(runtime: &HostRuntime, controls: &ExecutionControls) -> (String, String) {
    let id = LIFECYCLE_COUNTER.fetch_add(1, Ordering::SeqCst);
    let prefix = controls
        .run_id
        .clone()
        .unwrap_or_else(|| runtime.engine_id.clone());
    (
        format!("{prefix}/store-{id}"),
        format!("{prefix}/instance-{id}"),
    )
}

fn host_range_budget_error(
    state: &mut EvidenceState,
    runtime: &HostRuntime,
) -> Option<ExecuteStepResponse> {
    let Some(budget) = &state.budget else {
        return None;
    };
    let mut errors = Vec::new();
    if usize::try_from(budget.guest_memory_limit).is_err() {
        errors.push(FieldError::new(
            "budget_out_of_host_range",
            "$.budget_context.guest_memory_limit",
        ));
    }
    if usize::try_from(budget.table_limit).is_err() {
        errors.push(FieldError::new(
            "budget_out_of_host_range",
            "$.budget_context.table_limit",
        ));
    }
    if errors.is_empty() {
        None
    } else {
        let class = if errors
            .iter()
            .any(|error| error.code == "budget_out_of_host_range")
        {
            "budget_out_of_host_range"
        } else {
            "invalid_budget_context"
        };
        Some(finish_final(
            runtime,
            state,
            "admission_reject",
            "request_admission",
            Some(class),
            None,
            None,
            errors,
        ))
    }
}

fn update_limiter_observation(
    state: &mut EvidenceState,
    store: &Store<AdapterStoreState>,
    stage: Option<&str>,
) {
    state.limiter = Some(store.data().limiter_observation(stage));
}

fn account_fuel(
    store: &Store<AdapterStoreState>,
    fuel_limit: u64,
    faults: &FaultInjection,
) -> Result<(u64, u64), String> {
    if let Some(detail) = &faults.post_call_fuel_accounting_failure {
        return Err(format!(
            "harness-only injected fuel accounting failure: {detail}"
        ));
    }
    let remaining = store
        .get_fuel()
        .map_err(|error| format!("store fuel readback failed: {error}"))?;
    let consumed = fuel_limit
        .checked_sub(remaining)
        .ok_or_else(|| "store fuel readback exceeded the installed fuel limit".to_string())?;
    Ok((remaining, consumed))
}

enum RawCall {
    Ok(Vec<u8>),
    GuestErr(String),
    Trap { detail: String, out_of_fuel: bool },
}

fn finish_post_call_raw_result(
    runtime: &HostRuntime,
    state: &mut EvidenceState,
    budget: &BudgetContext,
    controls: &ExecutionControls,
    raw_call: RawCall,
    first_denial: Option<&LimiterDenial>,
) -> ExecuteStepResponse {
    if let Some(denial) = first_denial {
        let detail = match &raw_call {
            RawCall::Trap { detail, .. } => detail.clone(),
            _ => format!(
                "adapter resource limiter denied {} during guest_call",
                denial.resource.as_str()
            ),
        };
        return finish_final(
            runtime,
            state,
            "local_budget",
            "guest_call",
            Some("local_limit_exhausted"),
            Some(denial.resource.as_str()),
            Some(&detail),
            Vec::new(),
        );
    }

    match raw_call {
        RawCall::Ok(output) => {
            state.usage.output_bytes = Some(output.len() as u64);
            state.usage.output_sha256 = Some(sha256_hex(&output));
            if output.len() as u64 > budget.output_bytes_limit {
                return finish_final(
                    runtime,
                    state,
                    "local_budget",
                    "response_admission",
                    Some("local_limit_exhausted"),
                    Some("output_bytes_limit"),
                    Some("raw output length exceeds output_bytes_limit"),
                    Vec::new(),
                );
            }
            state.output = Some(OutputObservation {
                encoding: "hex".to_string(),
                data: hex_encode(&output),
                sha256: sha256_hex(&output),
                length: output.len() as u64,
            });
            if let Some(detail) = &controls.faults.post_call_response_serialization_failure {
                state.output = None;
                return finish_final(
                    runtime,
                    state,
                    "host_error",
                    "response_serialization",
                    Some("response_serialization_error"),
                    None,
                    Some(&format!(
                        "harness-only injected response serialization failure: {detail}"
                    )),
                    Vec::new(),
                );
            }
            let (ok_response, successful_len) = finalize_successful_response_size(runtime, state);
            state.usage.successful_response_serialization_bytes = Some(successful_len);
            if successful_len > budget.serialization_bytes_limit {
                state.output = None;
                return finish_final(
                    runtime,
                    state,
                    "local_budget",
                    "response_admission",
                    Some("local_limit_exhausted"),
                    Some("serialization_bytes_limit"),
                    Some("serialized successful response exceeds serialization_bytes_limit"),
                    Vec::new(),
                );
            }
            ok_response
        }
        RawCall::GuestErr(_guest_error) => finish_final(
            runtime,
            state,
            "guest_err",
            "guest_call",
            None,
            None,
            None,
            Vec::new(),
        ),
        RawCall::Trap {
            detail,
            out_of_fuel,
        } => {
            if out_of_fuel {
                return finish_final(
                    runtime,
                    state,
                    "local_budget",
                    "guest_call",
                    Some("local_limit_exhausted"),
                    Some("fuel_limit"),
                    Some(&detail),
                    Vec::new(),
                );
            }
            finish_final(
                runtime,
                state,
                "trap",
                "guest_call",
                None,
                None,
                Some(&detail),
                Vec::new(),
            )
        }
    }
}

pub fn execute_raw_request(
    runtime: &HostRuntime,
    registry_document: &RegistryDocument,
    raw_request: &[u8],
    repo_root: &Path,
    controls: &ExecutionControls,
) -> Result<ExecuteStepResponse, JsonDocumentFailure> {
    let request_sha256 = sha256_hex(raw_request);
    let object = parse_json_object_duplicate_rejecting(raw_request)?;
    let validation = validate_request_object(&object, request_sha256);
    execute_validated_document(
        runtime,
        registry_document,
        raw_request,
        repo_root,
        controls,
        validation,
    )
}

pub fn execute_validated_document(
    runtime: &HostRuntime,
    registry_document: &RegistryDocument,
    raw_request: &[u8],
    repo_root: &Path,
    controls: &ExecutionControls,
    validation: RequestValidation,
) -> Result<ExecuteStepResponse, JsonDocumentFailure> {
    let mut state = EvidenceState::new(&validation, raw_request.len());
    state.integrity.registry_path = Some(registry_document.path.clone());
    state.integrity.registry_sha256 = registry_document.sha256.clone();

    if validation.request.is_none() {
        let class = admission_class(&validation.field_errors);
        return Ok(finish_final(
            runtime,
            &mut state,
            "admission_reject",
            "request_admission",
            Some(class),
            None,
            None,
            validation.field_errors.clone(),
        ));
    }
    let request = validation
        .request
        .clone()
        .expect("presence checked immediately above");
    let budget = request.budget.clone();

    if let Some(response) = host_range_budget_error(&mut state, runtime) {
        return Ok(response);
    }

    let admission_now = match admission_clock(&controls.faults) {
        Ok(now) => now,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "request_admission",
                Some("clock_error"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    match budget.wall_clock_deadline.checked_sub(admission_now) {
        Some(remaining) => state.usage.deadline_remaining_micros_at_admission = Some(remaining),
        None => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "request_admission",
                Some("clock_error"),
                None,
                Some("deadline subtraction overflowed signed microseconds"),
                Vec::new(),
            ))
        }
    }
    if budget.wall_clock_deadline <= admission_now {
        return Ok(finish_final(
            runtime,
            &mut state,
            "local_budget",
            "request_admission",
            Some("local_limit_exhausted"),
            Some("wall_clock_deadline"),
            Some("wall clock deadline is not in the future at request admission"),
            Vec::new(),
        ));
    }
    if request.input_bytes.len() as u64 > budget.input_bytes_limit {
        return Ok(finish_final(
            runtime,
            &mut state,
            "local_budget",
            "request_admission",
            Some("local_limit_exhausted"),
            Some("input_bytes_limit"),
            Some("decoded input length exceeds input_bytes_limit"),
            Vec::new(),
        ));
    }
    if raw_request.len() as u64 > budget.serialization_bytes_limit {
        return Ok(finish_final(
            runtime,
            &mut state,
            "local_budget",
            "request_admission",
            Some("local_limit_exhausted"),
            Some("serialization_bytes_limit"),
            Some("raw request JSON length exceeds serialization_bytes_limit"),
            Vec::new(),
        ));
    }
    if budget.compile_time_limit == 0 {
        return Ok(finish_final(
            runtime,
            &mut state,
            "local_budget",
            "compile_time_admission",
            Some("local_limit_exhausted"),
            Some("compile_time_limit"),
            Some("compile_time_limit is zero before W6 preflight"),
            Vec::new(),
        ));
    }

    let registry = match &registry_document.registry {
        Ok(registry) => registry,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "registry_resolve",
                Some(&error.class),
                None,
                Some(&error.detail),
                Vec::new(),
            ))
        }
    };
    if !registry.duplicate_digests.is_empty() || !registry.duplicate_fixture_ids.is_empty() {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "registry_resolve",
            Some("registry_integrity"),
            None,
            Some("registry contains a duplicate artifact digest or fixture id"),
            Vec::new(),
        ));
    }
    let matches = registry.matches_for_digest(&request.artifact_digest);
    let Some(base_entry) = matches.first().copied() else {
        return Ok(finish_final(
            runtime,
            &mut state,
            "admission_reject",
            "registry_resolve",
            Some("unknown_artifact_digest"),
            None,
            None,
            Vec::new(),
        ));
    };
    if let Err(error) = validate_override_root_run_binding(controls) {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "registry_resolve",
            Some("registry_integrity"),
            None,
            Some(&error),
            Vec::new(),
        ));
    }
    let effective = match effective_entry(base_entry, controls.registry_override.as_ref()) {
        Ok(effective) => effective,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "registry_resolve",
                Some("registry_integrity"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    if effective.duplicate_digest_injected {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "registry_resolve",
            Some("registry_integrity"),
            None,
            Some("case-specific registry view contains a duplicate artifact digest"),
            Vec::new(),
        ));
    }
    let entry = &effective.entry;

    for (field, path) in [
        ("identities_path", Some(entry.identities_path.as_str())),
        ("descriptor_path", Some(entry.descriptor_path.as_str())),
        ("expected_abi_path", Some(entry.expected_abi_path.as_str())),
        ("component_path", Some(entry.component_path.as_str())),
        ("cwasm_path", entry.cwasm_path.as_deref()),
    ] {
        let Some(path) = path else { continue };
        if effective.direct_override_fields.contains(field)
            && effective.mutation_field.as_deref() != Some(field)
            && !path_is_under_override_root(path, controls.override_root.as_deref())
        {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "registry_resolve",
                Some("registry_integrity"),
                None,
                Some("fixture override path is outside the authorized run-scoped override root"),
                Vec::new(),
            ));
        }
        if let Err(error) =
            validate_registry_path(repo_root, path, controls.override_root.as_deref())
        {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "registry_resolve",
                Some("registry_integrity"),
                None,
                Some(&format!("registry path {field} failed validation: {error}")),
                Vec::new(),
            ));
        }
    }

    state.integrity.identities_path = Some(entry.identities_path.clone());
    let identities_bytes = match read_repo_file(
        repo_root,
        &entry.identities_path,
        controls.override_root.as_deref(),
    ) {
        Ok(bytes) => bytes,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "identities_read",
                Some("fixture_io_error"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    state.integrity.identities_sha256 = Some(sha256_hex(&identities_bytes));
    let identities = match parse_fixture_json(&identities_bytes, &entry.identities_path) {
        Ok(value) => value,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "identities_read",
                Some("fixture_json_integrity"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    let identity = match select_identity(&identities, &entry.identity_fixture_id) {
        Ok(identity) => identity,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "registry_resolve",
                Some("registry_integrity"),
                None,
                Some(&format!(
                    "identity selection failed: {}: {}",
                    error.class, error.detail
                )),
                Vec::new(),
            ))
        }
    };
    let selected_identity_json = identity_value_for(&identities, &entry.identity_fixture_id);
    if selected_identity_json.as_ref() != Some(&entry.identity_record_json)
        || identity.artifact_digest != entry.artifact_digest
        || identity.artifact_digest != entry.identity_record.artifact_digest
        || identity.fixture_id != entry.identity_fixture_id
    {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "registry_resolve",
            Some("registry_integrity"),
            None,
            Some("selected identity does not match the immutable registry entry coordinate"),
            Vec::new(),
        ));
    }

    state.integrity.descriptor_path = Some(entry.descriptor_path.clone());
    let descriptor_bytes = match read_repo_file(
        repo_root,
        &entry.descriptor_path,
        controls.override_root.as_deref(),
    ) {
        Ok(bytes) => bytes,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "descriptor_read",
                Some("fixture_io_error"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    state.integrity.descriptor_sha256 = Some(sha256_hex(&descriptor_bytes));
    let descriptor = match parse_fixture_json(&descriptor_bytes, &entry.descriptor_path) {
        Ok(value) => value,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "descriptor_read",
                Some("fixture_json_integrity"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };

    state.integrity.expected_abi_path = Some(entry.expected_abi_path.clone());
    let expected_bytes = match read_repo_file(
        repo_root,
        &entry.expected_abi_path,
        controls.override_root.as_deref(),
    ) {
        Ok(bytes) => bytes,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "expected_abi_read",
                Some("fixture_io_error"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    let expected_sha256 = sha256_hex(&expected_bytes);
    state.integrity.expected_abi_sha256 = Some(expected_sha256.clone());
    if let Err(error) = verify_expected_abi_binding(runtime, &expected_sha256, false, false) {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "expected_abi_binding",
            Some("expected_abi_digest_mismatch"),
            None,
            Some(&error),
            Vec::new(),
        ));
    }
    state.lifecycle.expected_abi_bound = true;
    let expected_value = match parse_fixture_json(&expected_bytes, &entry.expected_abi_path) {
        Ok(value) => value,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "expected_abi_binding",
                Some("fixture_json_integrity"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    let expected_abi = match ExpectedAbi::parse(&expected_value) {
        Ok(expected_abi) => expected_abi,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "expected_abi_binding",
                Some("expected_abi_parse_error"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    if expected_abi.abi_version != EXPECTED_ABI_VERSION
        || request.abi_version != EXPECTED_ABI_VERSION
    {
        return Ok(finish_final(
            runtime,
            &mut state,
            "admission_reject",
            "request_admission",
            Some("unsupported_abi_version"),
            None,
            None,
            Vec::new(),
        ));
    }

    state.integrity.component_path = Some(entry.component_path.clone());
    let component_bytes = match read_repo_file(
        repo_root,
        &entry.component_path,
        controls.override_root.as_deref(),
    ) {
        Ok(bytes) => bytes,
        Err(error) => {
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "component_read",
                Some("fixture_io_error"),
                None,
                Some(&error),
                Vec::new(),
            ))
        }
    };
    state.integrity.component_sha256 = Some(sha256_hex(&component_bytes));
    state.integrity.cwasm_path = entry.cwasm_path.clone();
    let cwasm_bytes = match &entry.cwasm_path {
        Some(path) => {
            let bytes = match read_repo_file(repo_root, path, controls.override_root.as_deref()) {
                Ok(bytes) => bytes,
                Err(error) => {
                    return Ok(finish_final(
                        runtime,
                        &mut state,
                        "host_error",
                        "cwasm_read",
                        Some("fixture_io_error"),
                        None,
                        Some(&error),
                        Vec::new(),
                    ))
                }
            };
            state.integrity.cwasm_sha256 = Some(sha256_hex(&bytes));
            Some(bytes)
        }
        None => None,
    };

    let preflight_started = Instant::now();
    let load_outcome = preflight_component(
        runtime,
        PreflightInput {
            case_id: controls
                .case_id
                .clone()
                .unwrap_or_else(|| "single".to_string()),
            fixture_id: entry.fixture_id.clone(),
            identity: identity.clone(),
            descriptor: descriptor.clone(),
            expected_abi,
            component_bytes: &component_bytes,
            cwasm_bytes: cwasm_bytes.as_deref(),
            decode_mode: DecodeMode::CwasmBound,
        },
    );
    let preflight_elapsed = duration_plus_injection(
        preflight_started.elapsed(),
        controls.faults.preflight_duration_micros,
    );
    state.usage.preflight_window_micros = Some(preflight_elapsed);
    apply_preflight_lifecycle(&mut state.lifecycle, load_outcome.failure.as_ref());
    if let Some(failure) = load_outcome.failure {
        return Ok(finish_final(
            runtime,
            &mut state,
            "load_reject",
            failure.stage,
            Some(&failure.class),
            None,
            Some(&failure.detail),
            Vec::new(),
        ));
    }
    let Some(prepared) = load_outcome.prepared else {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "preflight",
            Some("internal_invariant_error"),
            None,
            Some("W6 preflight accepted without a prepared component"),
            Vec::new(),
        ));
    };
    if preflight_elapsed > budget.compile_time_limit {
        return Ok(finish_final(
            runtime,
            &mut state,
            "local_budget",
            "post_preflight_compile_budget",
            Some("local_limit_exhausted"),
            Some("compile_time_limit"),
            Some("measured total preflight window exceeds compile_time_limit"),
            Vec::new(),
        ));
    }
    if budget.instantiation_time_limit == 0 {
        return Ok(finish_final(
            runtime,
            &mut state,
            "local_budget",
            "instantiation_time_admission",
            Some("local_limit_exhausted"),
            Some("instantiation_time_limit"),
            Some("instantiation_time_limit is zero before Store creation"),
            Vec::new(),
        ));
    }

    let memory_limit = usize::try_from(budget.guest_memory_limit)
        .expect("host range was validated before artifact load");
    let table_limit =
        usize::try_from(budget.table_limit).expect("host range was validated before artifact load");
    state.limiter = Some(LimiterObservation::new(
        budget.guest_memory_limit,
        budget.table_limit,
    ));
    if let Some(detail) = &controls.faults.store_create_failure {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "store_create",
            Some("store_create_error"),
            None,
            Some(&format!(
                "harness-only injected store creation failure: {detail}"
            )),
            Vec::new(),
        ));
    }
    let store_state = AdapterStoreState::new(
        memory_limit,
        table_limit,
        controls.faults.limiter_denial_resource,
    );
    let mut store = Store::new(&runtime.engine, store_state);
    store.limiter(|state| state);
    state.lifecycle.store_created = true;
    let (store_id, instance_id) = lifecycle_ids(runtime, controls);
    state.lifecycle.store_id = Some(store_id);
    if let Some(detail) = &controls.faults.set_fuel_failure {
        update_limiter_observation(&mut state, &store, None);
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "store_create",
            Some("store_configure_error"),
            None,
            Some(&format!(
                "harness-only injected fuel configuration failure: {detail}"
            )),
            Vec::new(),
        ));
    }
    if let Err(error) = store.set_fuel(budget.fuel_limit) {
        update_limiter_observation(&mut state, &store, None);
        let detail = error.to_string();
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "store_create",
            Some("store_configure_error"),
            None,
            Some(&detail),
            Vec::new(),
        ));
    }

    let linker = Linker::<AdapterStoreState>::new(&runtime.engine);
    let instantiation_started = Instant::now();
    let injected_instantiation_failure = controls.faults.instantiation_failure.clone();
    let instance_result = if let Some(detail) = injected_instantiation_failure {
        Err(wasmtime::format_err!(
            "harness-only injected instantiation failure: {detail}"
        ))
    } else {
        linker.instantiate(&mut store, &prepared.component)
    };
    let instantiation_elapsed = duration_plus_injection(
        instantiation_started.elapsed(),
        controls.faults.instantiation_duration_micros,
    );
    state.usage.instantiation_window_micros = Some(instantiation_elapsed);
    let instance = match instance_result {
        Ok(instance) => instance,
        Err(error) => {
            update_limiter_observation(&mut state, &store, Some("instance_create"));
            let detail = error.to_string();
            if let Some(denial) = store.data().first_denial() {
                return Ok(finish_final(
                    runtime,
                    &mut state,
                    "local_budget",
                    "instance_create",
                    Some("local_limit_exhausted"),
                    Some(denial.resource.as_str()),
                    Some(&detail),
                    Vec::new(),
                ));
            }
            if is_out_of_fuel(&error) {
                return Ok(finish_final(
                    runtime,
                    &mut state,
                    "local_budget",
                    "instance_create",
                    Some("local_limit_exhausted"),
                    Some("fuel_limit"),
                    Some(&detail),
                    Vec::new(),
                ));
            }
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "instance_create",
                Some("instantiation_error"),
                None,
                Some(&detail),
                Vec::new(),
            ));
        }
    };
    state.lifecycle.instance_created = true;
    state.lifecycle.instance_id = Some(instance_id);
    update_limiter_observation(&mut state, &store, None);
    if instantiation_elapsed > budget.instantiation_time_limit {
        return Ok(finish_final(
            runtime,
            &mut state,
            "local_budget",
            "instance_create",
            Some("local_limit_exhausted"),
            Some("instantiation_time_limit"),
            Some("measured instantiate window exceeds instantiation_time_limit"),
            Vec::new(),
        ));
    }

    if let Some(detail) = &controls.faults.bind_failure {
        return Ok(finish_final(
            runtime,
            &mut state,
            "host_error",
            "step_export_bind",
            Some("typed_binding_error"),
            None,
            Some(&format!(
                "harness-only injected step binding failure: {detail}"
            )),
            Vec::new(),
        ));
    }
    let func = match instance
        .get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step")
    {
        Ok(func) => func,
        Err(error) => {
            let detail = error.to_string();
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "step_export_bind",
                Some("typed_binding_error"),
                None,
                Some(&detail),
                Vec::new(),
            ));
        }
    };
    state.lifecycle.step_export_bound = true;
    state.lifecycle.guest_call_attempted = true;
    let call_result = func.call(&mut store, (request.input_bytes.clone(),));
    let raw_call = match call_result {
        Ok((Ok(output),)) => RawCall::Ok(output),
        Ok((Err(guest_error),)) => RawCall::GuestErr(guest_error),
        Err(error) => {
            let out_of_fuel = is_out_of_fuel(&error);
            let (observation, realloc_entered, step_entered, frames_sha256) =
                trap_observation(&error, prepared.inspection.as_ref());
            state.trap_observation = Some(observation);
            state.lifecycle.canonical_realloc_entered = realloc_entered;
            state.lifecycle.step_entered = step_entered;
            state.lifecycle.trap_frames_sha256 = frames_sha256;
            RawCall::Trap {
                detail: error.to_string(),
                out_of_fuel,
            }
        }
    };
    update_limiter_observation(&mut state, &store, Some("guest_call"));

    let accounting = account_fuel(&store, budget.fuel_limit, &controls.faults);
    let raw_outcome_name = match &raw_call {
        RawCall::Ok(_) => "ok",
        RawCall::GuestErr(_) => "guest_err",
        RawCall::Trap { .. } => "trap",
    };
    state.raw_guest_outcome = raw_outcome_name;
    match &raw_call {
        RawCall::Ok(output) => {
            state.usage.output_bytes = Some(output.len() as u64);
            state.usage.output_sha256 = Some(sha256_hex(output));
        }
        RawCall::GuestErr(guest_error) => {
            let (preview, preview_truncated) = preview_160(guest_error);
            state.guest_error = Some(GuestErrorObservation {
                sha256: sha256_hex(guest_error.as_bytes()),
                length: guest_error.len() as u64,
                preview,
                preview_truncated,
            });
        }
        RawCall::Trap { .. } => {}
    }
    match accounting {
        Ok((remaining, consumed)) => {
            state.usage.fuel_remaining = Some(remaining);
            state.usage.fuel_consumed = Some(consumed);
            state.usage.fuel_accounting_status = "ok".to_string();
        }
        Err(error) => {
            state.usage.fuel_accounting_status = "failed".to_string();
            return Ok(finish_final(
                runtime,
                &mut state,
                "host_error",
                "fuel_accounting",
                Some("fuel_accounting_error"),
                None,
                Some(&error),
                Vec::new(),
            ));
        }
    }

    Ok(finish_post_call_raw_result(
        runtime,
        &mut state,
        &budget,
        controls,
        raw_call,
        store.data().first_denial(),
    ))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::OnceLock;

    fn test_runtime() -> &'static HostRuntime {
        static RT: OnceLock<HostRuntime> = OnceLock::new();
        RT.get_or_init(|| HostRuntime::new().expect("W6 runtime self-verifies"))
    }

    fn post_call_budget(output_bytes_limit: u64) -> BudgetContext {
        BudgetContext {
            wall_clock_deadline: i64::MAX,
            fuel_limit: 500_000_000,
            guest_memory_limit: 64 * 1024 * 1024,
            table_limit: 1024,
            host_sql_time_limit: 0,
            host_sql_row_limit: 0,
            host_sql_bytes_limit: 0,
            input_bytes_limit: 1_048_576,
            output_bytes_limit,
            compile_time_limit: 5_000_000,
            instantiation_time_limit: 1_000_000,
            serialization_bytes_limit: 1_048_576,
            max_nesting_depth: 0,
        }
    }

    fn post_call_evidence_state(budget: &BudgetContext) -> EvidenceState {
        let mut usage = BudgetUsage::new(0);
        usage.output_bytes = Some(0);
        usage.output_sha256 = Some(sha256_hex(&[]));
        usage.fuel_accounting_status = "ok".to_string();
        let mut lifecycle = LifecycleObservation::default();
        lifecycle.store_created = true;
        lifecycle.instance_created = true;
        lifecycle.step_export_bound = true;
        lifecycle.guest_call_attempted = true;
        EvidenceState {
            echo: RequestEcho {
                artifact_digest: Some("00".repeat(64)),
                abi_version: Some(EXPECTED_ABI_VERSION.to_string()),
                execution_id: Some("00000000-0000-0000-0000-0000000000aa".to_string()),
                attempt: Some(1),
                request_sha256: "00".repeat(64),
            },
            budget: Some(budget.clone()),
            usage,
            lifecycle,
            integrity: ObservationIntegrity::default(),
            input_observation: None,
            output: None,
            guest_error: None,
            trap_observation: None,
            limiter: None,
            raw_guest_outcome: "ok",
        }
    }

    #[test]
    fn post_call_empty_output_zero_cap_retains_ok_without_suppression_or_receipt() {
        let budget = post_call_budget(0);
        let mut state = post_call_evidence_state(&budget);
        let response = finish_post_call_raw_result(
            test_runtime(),
            &mut state,
            &budget,
            &ExecutionControls::default(),
            RawCall::Ok(vec![]),
            None,
        );

        assert_eq!(response.outcome.plane, "ok");
        assert_eq!(response.outcome.stage, "guest_call");
        assert!(response.outcome.class.is_none());
        assert!(response.outcome.resource.is_none());
        assert_eq!(response.raw_guest_outcome, "ok");
        let output = response.output.expect("empty ok output must be retained");
        assert_eq!(output.length, 0);
        assert_eq!(output.data, "");
        assert_eq!(output.sha256, sha256_hex(&[]));
        assert_eq!(response.budget_observation.usage.output_bytes, Some(0));
        assert_eq!(
            response.budget_observation.usage.output_sha256.as_deref(),
            Some(sha256_hex(&[]).as_str())
        );
        assert!(!response.receipt_observation.persistent_receipt_written);
        assert!(!response.receipt_observation.projection_emitted);
    }

    #[test]
    fn post_call_out_of_fuel_trap_retains_trap_raw_outcome() {
        let budget = post_call_budget(1_048_576);
        let mut state = post_call_evidence_state(&budget);
        state.raw_guest_outcome = "trap";
        state.usage.output_bytes = None;
        state.usage.output_sha256 = None;
        let response = finish_post_call_raw_result(
            test_runtime(),
            &mut state,
            &budget,
            &ExecutionControls::default(),
            RawCall::Trap {
                detail: "all fuel consumed by the guest call".to_string(),
                out_of_fuel: true,
            },
            None,
        );

        assert_eq!(response.outcome.plane, "local_budget");
        assert_eq!(response.outcome.stage, "guest_call");
        assert_eq!(
            response.outcome.class.as_deref(),
            Some("local_limit_exhausted")
        );
        assert_eq!(response.outcome.resource.as_deref(), Some("fuel_limit"));
        assert_eq!(response.raw_guest_outcome, "trap");
        assert!(response.lifecycle.instance_created);
        assert!(response.lifecycle.step_export_bound);
        assert!(response.lifecycle.guest_call_attempted);
        assert!(response.output.is_none());
    }
}

pub fn repo_root_from_manifest(manifest_dir: &Path) -> PathBuf {
    manifest_dir
        .ancestors()
        .nth(3)
        .unwrap_or(manifest_dir)
        .to_path_buf()
}
