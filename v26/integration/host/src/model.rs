use serde::de::{self, MapAccess, SeqAccess, Visitor};
use serde::{Deserialize, Serialize};
use serde_json::{Map, Number, Value};
use sha2::{Digest, Sha256};
use std::collections::BTreeSet;
use std::fmt;

pub const REQUEST_SCHEMA_VERSION: &str = "v26-integration-execute-step-request-v1";
pub const RESPONSE_SCHEMA_VERSION: &str = "v26-integration-execute-step-response-v1";
pub const BATCH_RESPONSE_SCHEMA_VERSION: &str = "v26-integration-batch-response-v1";
pub const HARNESS_CONFIG_SCHEMA_VERSION: &str = "v26-integration-harness-config-v1";
pub const REGISTRY_SCHEMA_VERSION: &str = "v26-integration-offline-fixture-registry-v1";
pub const AUTHORIZATION_BOUNDARY: &str = "offline_adapter_spike_only_not_production";
pub const EXPECTED_ABI_VERSION: &str = "w6-pgagent-fiber-step-result-v1";
pub const EMPTY_CAPABILITY_KIND: &str = "offline_empty_capability_set_v1";
pub const MAX_FIELD_ERRORS: usize = 32;
pub const MAX_FIELD_PATH_BYTES: usize = 128;
pub const MAX_PREVIEW_CHARS: usize = 160;
pub const MAX_TRAP_FRAMES: usize = 64;

pub fn sha256_hex(bytes: &[u8]) -> String {
    hex_encode(&Sha256::digest(bytes))
}

pub fn hex_encode(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0f) as usize] as char);
    }
    out
}

pub fn hex_decode_lower(text: &str) -> Result<Vec<u8>, ()> {
    if text.len() % 2 != 0 || !text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f')) {
        return Err(());
    }
    let mut out = Vec::with_capacity(text.len() / 2);
    for index in (0..text.len()).step_by(2) {
        out.push(u8::from_str_radix(&text[index..index + 2], 16).map_err(|_| ())?);
    }
    Ok(out)
}

pub fn is_sha256_hex(text: &str) -> bool {
    text.len() == 64 && text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

pub fn is_canonical_uuid_text(text: &str) -> bool {
    let bytes = text.as_bytes();
    if bytes.len() != 36
        || bytes[8] != b'-'
        || bytes[13] != b'-'
        || bytes[18] != b'-'
        || bytes[23] != b'-'
    {
        return false;
    }
    bytes.iter().enumerate().all(|(index, byte)| {
        if matches!(index, 8 | 13 | 18 | 23) {
            *byte == b'-'
        } else {
            matches!(*byte, b'0'..=b'9' | b'a'..=b'f')
        }
    })
}

pub fn preview_160(text: &str) -> (String, bool) {
    let mut chars = text.chars();
    let preview: String = chars.by_ref().take(MAX_PREVIEW_CHARS).collect();
    (preview, chars.next().is_some())
}

fn capped_field_path(path: &str) -> String {
    if path.len() <= MAX_FIELD_PATH_BYTES {
        return path.to_string();
    }
    let mut end = MAX_FIELD_PATH_BYTES;
    while end > 0 && !path.is_char_boundary(end) {
        end -= 1;
    }
    path[..end].to_string()
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct FieldError {
    pub code: String,
    pub path: String,
}

impl FieldError {
    pub fn new(code: impl Into<String>, path: impl AsRef<str>) -> Self {
        FieldError {
            code: code.into(),
            path: capped_field_path(path.as_ref()),
        }
    }
}

#[derive(Clone, Debug)]
pub struct JsonDocumentFailure {
    pub kind: &'static str,
    pub detail: String,
}

impl fmt::Display for JsonDocumentFailure {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}: {}", self.kind, self.detail)
    }
}

impl std::error::Error for JsonDocumentFailure {}

struct DuplicateCheckedValue(Value);

impl<'de> Deserialize<'de> for DuplicateCheckedValue {
    fn deserialize<D>(deserializer: D) -> Result<Self, D::Error>
    where
        D: serde::Deserializer<'de>,
    {
        deserializer.deserialize_any(DuplicateCheckedVisitor)
    }
}

struct DuplicateCheckedVisitor;

impl<'de> Visitor<'de> for DuplicateCheckedVisitor {
    type Value = DuplicateCheckedValue;

    fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str("any JSON value with no duplicate object members")
    }

    fn visit_bool<E>(self, value: bool) -> Result<Self::Value, E> {
        Ok(DuplicateCheckedValue(Value::Bool(value)))
    }

    fn visit_i64<E>(self, value: i64) -> Result<Self::Value, E> {
        Ok(DuplicateCheckedValue(Value::Number(value.into())))
    }

    fn visit_u64<E>(self, value: u64) -> Result<Self::Value, E> {
        Ok(DuplicateCheckedValue(Value::Number(value.into())))
    }

    fn visit_f64<E>(self, value: f64) -> Result<Self::Value, E>
    where
        E: de::Error,
    {
        let number = Number::from_f64(value)
            .ok_or_else(|| E::custom("non-finite JSON number is not representable"))?;
        Ok(DuplicateCheckedValue(Value::Number(number)))
    }

    fn visit_str<E>(self, value: &str) -> Result<Self::Value, E> {
        Ok(DuplicateCheckedValue(Value::String(value.to_string())))
    }

    fn visit_string<E>(self, value: String) -> Result<Self::Value, E> {
        Ok(DuplicateCheckedValue(Value::String(value)))
    }

    fn visit_none<E>(self) -> Result<Self::Value, E> {
        Ok(DuplicateCheckedValue(Value::Null))
    }

    fn visit_unit<E>(self) -> Result<Self::Value, E> {
        Ok(DuplicateCheckedValue(Value::Null))
    }

    fn visit_seq<A>(self, mut seq: A) -> Result<Self::Value, A::Error>
    where
        A: SeqAccess<'de>,
    {
        let mut items = Vec::new();
        while let Some(item) = seq.next_element::<DuplicateCheckedValue>()? {
            items.push(item.0);
        }
        Ok(DuplicateCheckedValue(Value::Array(items)))
    }

    fn visit_map<A>(self, mut map: A) -> Result<Self::Value, A::Error>
    where
        A: MapAccess<'de>,
    {
        let mut seen = BTreeSet::new();
        let mut object = Map::new();
        while let Some(key) = map.next_key::<String>()? {
            if !seen.insert(key.clone()) {
                return Err(de::Error::custom(format!(
                    "duplicate object member at nesting level: {key}"
                )));
            }
            let value = map.next_value::<DuplicateCheckedValue>()?.0;
            object.insert(key, value);
        }
        Ok(DuplicateCheckedValue(Value::Object(object)))
    }
}

pub fn parse_json_duplicate_rejecting(bytes: &[u8]) -> Result<Value, JsonDocumentFailure> {
    let text = std::str::from_utf8(bytes).map_err(|error| JsonDocumentFailure {
        kind: "invalid_utf8",
        detail: error.to_string(),
    })?;
    let mut deserializer = serde_json::Deserializer::from_str(text);
    let value = DuplicateCheckedValue::deserialize(&mut deserializer).map_err(|error| {
        let detail = error.to_string();
        let kind = if detail.contains("duplicate object member") {
            "duplicate_object_member"
        } else {
            "malformed_json"
        };
        JsonDocumentFailure { kind, detail }
    })?;
    deserializer.end().map_err(|error| JsonDocumentFailure {
        kind: "malformed_json",
        detail: error.to_string(),
    })?;
    Ok(value.0)
}

pub fn parse_json_object_duplicate_rejecting(
    bytes: &[u8],
) -> Result<Map<String, Value>, JsonDocumentFailure> {
    match parse_json_duplicate_rejecting(bytes)? {
        Value::Object(object) => Ok(object),
        _ => Err(JsonDocumentFailure {
            kind: "top_level_not_object",
            detail: "request document must be a JSON object".to_string(),
        }),
    }
}

#[derive(Clone, Debug, Serialize, PartialEq, Eq)]
pub struct BudgetContext {
    pub wall_clock_deadline: i64,
    pub fuel_limit: u64,
    pub guest_memory_limit: u64,
    pub table_limit: u64,
    pub host_sql_time_limit: u64,
    pub host_sql_row_limit: u64,
    pub host_sql_bytes_limit: u64,
    pub input_bytes_limit: u64,
    pub output_bytes_limit: u64,
    pub compile_time_limit: u64,
    pub instantiation_time_limit: u64,
    pub serialization_bytes_limit: u64,
    pub max_nesting_depth: u32,
}

impl BudgetContext {
    pub fn field_names() -> [&'static str; 13] {
        [
            "wall_clock_deadline",
            "fuel_limit",
            "guest_memory_limit",
            "table_limit",
            "host_sql_time_limit",
            "host_sql_row_limit",
            "host_sql_bytes_limit",
            "input_bytes_limit",
            "output_bytes_limit",
            "compile_time_limit",
            "instantiation_time_limit",
            "serialization_bytes_limit",
            "max_nesting_depth",
        ]
    }
}

#[derive(Clone, Debug)]
pub struct ValidRequest {
    pub artifact_digest: String,
    pub abi_version: String,
    pub input_bytes: Vec<u8>,
    pub input_hex: String,
    pub execution_id: String,
    pub attempt: i32,
    pub budget: BudgetContext,
}

#[derive(Clone, Debug)]
pub struct RequestValidation {
    pub request: Option<ValidRequest>,
    pub echo: RequestEcho,
    pub field_errors: Vec<FieldError>,
    pub budget: Option<BudgetContext>,
    pub input_bytes: Option<Vec<u8>>,
}

#[derive(Clone, Debug, Serialize)]
pub struct RequestEcho {
    pub artifact_digest: Option<String>,
    pub abi_version: Option<String>,
    pub execution_id: Option<String>,
    pub attempt: Option<i32>,
    pub request_sha256: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct InputObservation {
    pub sha256: String,
    pub length: u64,
}

#[derive(Clone, Debug, Serialize)]
pub struct OutputObservation {
    pub encoding: String,
    pub data: String,
    pub sha256: String,
    pub length: u64,
}

#[derive(Clone, Debug, Serialize)]
pub struct GuestErrorObservation {
    pub sha256: String,
    pub length: u64,
    pub preview: String,
    pub preview_truncated: bool,
}

#[derive(Clone, Debug, Serialize)]
pub struct TrapFrameObservation {
    pub func_index: u32,
    pub func_name: Option<String>,
    pub module_offset: Option<usize>,
    pub target_module: bool,
}

#[derive(Clone, Debug, Serialize)]
pub struct TrapObservation {
    pub variant: Option<String>,
    pub detail_sha256: String,
    pub detail_preview: String,
    pub detail_preview_truncated: bool,
    pub frames: Vec<TrapFrameObservation>,
    pub frame_count: usize,
    pub frames_truncated: bool,
    pub frame_evidence_status: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct OutcomeObservation {
    pub plane: String,
    pub stage: String,
    pub class: Option<String>,
    pub resource: Option<String>,
    pub detail_sha256: Option<String>,
    pub detail_preview: Option<String>,
    pub field_errors: Vec<FieldError>,
}

#[derive(Clone, Debug, Serialize)]
pub struct LimiterDenialObservation {
    pub resource: String,
    pub stage: String,
    pub current: u64,
    pub desired: u64,
    pub maximum: Option<u64>,
    pub injected: bool,
}

#[derive(Clone, Debug, Serialize)]
pub struct LimiterObservation {
    pub memory_limit_bytes: u64,
    pub table_limit_elements: u64,
    pub memory_growing_calls: u64,
    pub memory_denials: u64,
    pub table_growing_calls: u64,
    pub table_denials: u64,
    pub denial: Option<LimiterDenialObservation>,
}

impl LimiterObservation {
    pub fn new(memory_limit_bytes: u64, table_limit_elements: u64) -> Self {
        LimiterObservation {
            memory_limit_bytes,
            table_limit_elements,
            memory_growing_calls: 0,
            memory_denials: 0,
            table_growing_calls: 0,
            table_denials: 0,
            denial: None,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct BudgetUsage {
    pub deadline_remaining_micros_at_admission: Option<i64>,
    pub deadline_expired_at_completion: bool,
    pub fuel_remaining: Option<u64>,
    pub fuel_consumed: Option<u64>,
    pub fuel_accounting_status: String,
    pub input_bytes: Option<u64>,
    pub output_bytes: Option<u64>,
    pub output_sha256: Option<String>,
    pub preflight_window_micros: Option<u64>,
    pub instantiation_window_micros: Option<u64>,
    pub request_serialization_bytes: u64,
    pub response_serialization_bytes: Option<u64>,
    pub successful_response_serialization_bytes: Option<u64>,
    pub host_sql_time_micros: u64,
    pub host_sql_rows: u64,
    pub host_sql_bytes: u64,
    pub max_nesting_depth_current: u32,
}

impl BudgetUsage {
    pub fn new(request_serialization_bytes: u64) -> Self {
        BudgetUsage {
            deadline_remaining_micros_at_admission: None,
            deadline_expired_at_completion: false,
            fuel_remaining: None,
            fuel_consumed: None,
            fuel_accounting_status: "not_attempted".to_string(),
            input_bytes: None,
            output_bytes: None,
            output_sha256: None,
            preflight_window_micros: None,
            instantiation_window_micros: None,
            request_serialization_bytes,
            response_serialization_bytes: None,
            successful_response_serialization_bytes: None,
            host_sql_time_micros: 0,
            host_sql_rows: 0,
            host_sql_bytes: 0,
            max_nesting_depth_current: 0,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct BudgetEnforcement {
    pub deadline_enforcement: String,
    pub compile_time_measurement: String,
    pub instantiation_time_measurement: String,
    pub host_sql_time_limit: String,
    pub host_sql_row_limit: String,
    pub host_sql_bytes_limit: String,
    pub max_nesting_depth: String,
    pub memory_bound: String,
    pub table_bound: String,
    pub serialization_scope: String,
}

impl Default for BudgetEnforcement {
    fn default() -> Self {
        BudgetEnforcement {
            deadline_enforcement: "absent_epoch_off".to_string(),
            compile_time_measurement: "post_hoc_total_preflight_window_not_compile_only"
                .to_string(),
            instantiation_time_measurement: "post_hoc_instantiate_only_non_preemptive".to_string(),
            host_sql_time_limit: "not_applicable_zero_import".to_string(),
            host_sql_row_limit: "not_applicable_zero_import".to_string(),
            host_sql_bytes_limit: "not_applicable_zero_import".to_string(),
            max_nesting_depth: "not_applicable_zero_import".to_string(),
            memory_bound: "resource_limiter_growth_not_rss".to_string(),
            table_bound: "resource_limiter_growth_elements".to_string(),
            serialization_scope: "request_and_successful_response_only_diagnostic_exempt"
                .to_string(),
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct BudgetObservation {
    pub requested_budget: Option<BudgetContext>,
    pub usage: BudgetUsage,
    pub enforcement: BudgetEnforcement,
    pub limiter: Option<LimiterObservation>,
}

#[derive(Clone, Debug, Serialize)]
pub struct LifecycleObservation {
    pub expected_abi_bound: bool,
    pub identity_verified: bool,
    pub component_parsed: bool,
    pub core_abi_inspected: bool,
    pub fresh_precompile_completed: bool,
    pub fresh_cwasm_digest_matched: bool,
    pub supplied_cwasm_digest_matched: bool,
    pub deserialize_performed: bool,
    pub surface_validated: bool,
    pub descriptor_checked: bool,
    pub store_created: bool,
    pub instance_created: bool,
    pub step_export_bound: bool,
    pub guest_call_attempted: bool,
    pub store_id: Option<String>,
    pub instance_id: Option<String>,
    pub canonical_realloc_entered: Option<bool>,
    pub step_entered: Option<bool>,
    pub trap_frames_sha256: Option<String>,
}

impl Default for LifecycleObservation {
    fn default() -> Self {
        LifecycleObservation {
            expected_abi_bound: false,
            identity_verified: false,
            component_parsed: false,
            core_abi_inspected: false,
            fresh_precompile_completed: false,
            fresh_cwasm_digest_matched: false,
            supplied_cwasm_digest_matched: false,
            deserialize_performed: false,
            surface_validated: false,
            descriptor_checked: false,
            store_created: false,
            instance_created: false,
            step_export_bound: false,
            guest_call_attempted: false,
            store_id: None,
            instance_id: None,
            canonical_realloc_entered: None,
            step_entered: None,
            trap_frames_sha256: None,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct RuntimeEvidence {
    pub engine_id: String,
    pub pid: u32,
    pub start_token: String,
    pub expected_abi_sha256: String,
    pub config_source_sha256: String,
    pub w6_spike_engine_fingerprint: String,
    pub w6_spike_compiler_options_digest: String,
    pub canonical_status: String,
    pub identity_scope: String,
}

#[derive(Clone, Debug, Serialize)]
pub struct ReceiptObservation {
    pub status: String,
    pub persistent_receipt_written: bool,
    pub projection_emitted: bool,
}

impl Default for ReceiptObservation {
    fn default() -> Self {
        ReceiptObservation {
            status: "not_applicable_offline_observation".to_string(),
            persistent_receipt_written: false,
            projection_emitted: false,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct ObservationIntegrity {
    pub adapter_schema_version: String,
    pub adapter_implementation: String,
    pub registry_path: Option<String>,
    pub registry_sha256: Option<String>,
    pub identities_path: Option<String>,
    pub identities_sha256: Option<String>,
    pub descriptor_path: Option<String>,
    pub descriptor_sha256: Option<String>,
    pub expected_abi_path: Option<String>,
    pub expected_abi_sha256: Option<String>,
    pub component_path: Option<String>,
    pub component_sha256: Option<String>,
    pub cwasm_path: Option<String>,
    pub cwasm_sha256: Option<String>,
}

impl Default for ObservationIntegrity {
    fn default() -> Self {
        ObservationIntegrity {
            adapter_schema_version: RESPONSE_SCHEMA_VERSION.to_string(),
            adapter_implementation: "v26-integration-host-rust-v1".to_string(),
            registry_path: None,
            registry_sha256: None,
            identities_path: None,
            identities_sha256: None,
            descriptor_path: None,
            descriptor_sha256: None,
            expected_abi_path: None,
            expected_abi_sha256: None,
            component_path: None,
            component_sha256: None,
            cwasm_path: None,
            cwasm_sha256: None,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
pub struct ExecuteStepResponse {
    pub schema_version: String,
    pub authorization_boundary: String,
    pub request: RequestEcho,
    pub outcome: OutcomeObservation,
    pub input_observation: Option<InputObservation>,
    pub output: Option<OutputObservation>,
    pub guest_error: Option<GuestErrorObservation>,
    pub trap_observation: Option<TrapObservation>,
    pub budget_observation: BudgetObservation,
    pub lifecycle: LifecycleObservation,
    pub runtime_evidence: RuntimeEvidence,
    pub raw_guest_outcome: String,
    pub receipt_observation: ReceiptObservation,
    pub observation_integrity: ObservationIntegrity,
}

fn push_error(errors: &mut Vec<FieldError>, code: &str, path: impl AsRef<str>) {
    if errors.len() < MAX_FIELD_ERRORS {
        errors.push(FieldError::new(code, path));
    }
}

fn validate_u64_field(
    object: &Map<String, Value>,
    prefix: &str,
    name: &str,
    errors: &mut Vec<FieldError>,
) -> Option<u64> {
    match object.get(name) {
        Some(Value::Number(number)) => {
            if let Some(value) = number.as_u64() {
                Some(value)
            } else {
                push_error(errors, "invalid_budget_context", format!("{prefix}.{name}"));
                None
            }
        }
        Some(_) => {
            push_error(errors, "invalid_budget_context", format!("{prefix}.{name}"));
            None
        }
        None => {
            push_error(errors, "invalid_budget_context", format!("{prefix}.{name}"));
            None
        }
    }
}

fn validate_budget(value: Option<&Value>, errors: &mut Vec<FieldError>) -> Option<BudgetContext> {
    let prefix = "$.budget_context";
    let Some(value) = value else {
        push_error(errors, "missing_required_field", prefix);
        return None;
    };
    let Some(object) = value.as_object() else {
        push_error(errors, "invalid_budget_context", prefix);
        return None;
    };
    let expected: BTreeSet<&str> = BudgetContext::field_names().into_iter().collect();
    for key in object.keys() {
        if !expected.contains(key.as_str()) {
            push_error(errors, "unknown_field", format!("{prefix}.{key}"));
        }
    }
    let wall_clock_deadline = match object.get("wall_clock_deadline") {
        Some(Value::Number(number)) => {
            if let Some(value) = number.as_i64() {
                Some(value)
            } else {
                push_error(
                    errors,
                    "invalid_budget_context",
                    format!("{prefix}.wall_clock_deadline"),
                );
                None
            }
        }
        Some(_) => {
            push_error(
                errors,
                "invalid_budget_context",
                format!("{prefix}.wall_clock_deadline"),
            );
            None
        }
        None => {
            push_error(
                errors,
                "invalid_budget_context",
                format!("{prefix}.wall_clock_deadline"),
            );
            None
        }
    };
    let fuel_limit = validate_u64_field(object, prefix, "fuel_limit", errors);
    let guest_memory_limit = validate_u64_field(object, prefix, "guest_memory_limit", errors);
    let table_limit = validate_u64_field(object, prefix, "table_limit", errors);
    let host_sql_time_limit = validate_u64_field(object, prefix, "host_sql_time_limit", errors);
    let host_sql_row_limit = validate_u64_field(object, prefix, "host_sql_row_limit", errors);
    let host_sql_bytes_limit = validate_u64_field(object, prefix, "host_sql_bytes_limit", errors);
    let input_bytes_limit = validate_u64_field(object, prefix, "input_bytes_limit", errors);
    let output_bytes_limit = validate_u64_field(object, prefix, "output_bytes_limit", errors);
    let compile_time_limit = validate_u64_field(object, prefix, "compile_time_limit", errors);
    let instantiation_time_limit =
        validate_u64_field(object, prefix, "instantiation_time_limit", errors);
    let serialization_bytes_limit =
        validate_u64_field(object, prefix, "serialization_bytes_limit", errors);
    let max_nesting_depth = match object.get("max_nesting_depth") {
        Some(Value::Number(number)) => {
            if let Some(value) = number.as_u64().and_then(|value| u32::try_from(value).ok()) {
                Some(value)
            } else {
                push_error(
                    errors,
                    "invalid_budget_context",
                    format!("{prefix}.max_nesting_depth"),
                );
                None
            }
        }
        Some(_) => {
            push_error(
                errors,
                "invalid_budget_context",
                format!("{prefix}.max_nesting_depth"),
            );
            None
        }
        None => {
            push_error(
                errors,
                "invalid_budget_context",
                format!("{prefix}.max_nesting_depth"),
            );
            None
        }
    };

    if let (
        Some(wall_clock_deadline),
        Some(fuel_limit),
        Some(guest_memory_limit),
        Some(table_limit),
        Some(host_sql_time_limit),
        Some(host_sql_row_limit),
        Some(host_sql_bytes_limit),
        Some(input_bytes_limit),
        Some(output_bytes_limit),
        Some(compile_time_limit),
        Some(instantiation_time_limit),
        Some(serialization_bytes_limit),
        Some(max_nesting_depth),
    ) = (
        wall_clock_deadline,
        fuel_limit,
        guest_memory_limit,
        table_limit,
        host_sql_time_limit,
        host_sql_row_limit,
        host_sql_bytes_limit,
        input_bytes_limit,
        output_bytes_limit,
        compile_time_limit,
        instantiation_time_limit,
        serialization_bytes_limit,
        max_nesting_depth,
    ) {
        Some(BudgetContext {
            wall_clock_deadline,
            fuel_limit,
            guest_memory_limit,
            table_limit,
            host_sql_time_limit,
            host_sql_row_limit,
            host_sql_bytes_limit,
            input_bytes_limit,
            output_bytes_limit,
            compile_time_limit,
            instantiation_time_limit,
            serialization_bytes_limit,
            max_nesting_depth,
        })
    } else {
        None
    }
}

fn validate_capability(value: Option<&Value>, errors: &mut Vec<FieldError>) -> bool {
    let prefix = "$.capability_context";
    let Some(value) = value else {
        push_error(errors, "missing_required_field", prefix);
        return false;
    };
    let Some(object) = value.as_object() else {
        push_error(errors, "unsupported_capability_context", prefix);
        return false;
    };
    let mut valid = true;
    if object.len() != 2 || !object.contains_key("kind") || !object.contains_key("grants") {
        valid = false;
    }
    for key in object.keys() {
        if key != "kind" && key != "grants" {
            push_error(
                errors,
                "unsupported_capability_context",
                format!("{prefix}.{key}"),
            );
        }
    }
    if object.get("kind").and_then(Value::as_str) != Some(EMPTY_CAPABILITY_KIND) {
        push_error(
            errors,
            "unsupported_capability_context",
            format!("{prefix}.kind"),
        );
        valid = false;
    }
    if object.get("grants").and_then(Value::as_array) != Some(&Vec::new()) {
        push_error(
            errors,
            "unsupported_capability_context",
            format!("{prefix}.grants"),
        );
        valid = false;
    }
    valid && object.len() == 2
}

pub fn validate_request_object(
    object: &Map<String, Value>,
    request_sha256: String,
) -> RequestValidation {
    let mut errors = Vec::new();
    let expected: BTreeSet<&str> = [
        "schema_version",
        "artifact_digest",
        "abi_version",
        "input",
        "execution_id",
        "attempt",
        "budget_context",
        "capability_context",
    ]
    .into_iter()
    .collect();
    for key in object.keys() {
        if !expected.contains(key.as_str()) {
            push_error(&mut errors, "unknown_field", format!("$.{key}"));
        }
    }
    for required in expected.iter() {
        if !object.contains_key(*required) {
            push_error(
                &mut errors,
                "missing_required_field",
                format!("$.{required}"),
            );
        }
    }

    if object.get("schema_version").and_then(Value::as_str) != Some(REQUEST_SCHEMA_VERSION) {
        push_error(&mut errors, "invalid_schema_version", "$.schema_version");
    }

    let artifact_digest = match object.get("artifact_digest").and_then(Value::as_str) {
        Some(value) if is_sha256_hex(value) => Some(value.to_string()),
        _ => {
            push_error(&mut errors, "invalid_artifact_digest", "$.artifact_digest");
            None
        }
    };
    let abi_version = match object.get("abi_version").and_then(Value::as_str) {
        Some(value) if value == EXPECTED_ABI_VERSION => Some(value.to_string()),
        _ => {
            push_error(&mut errors, "unsupported_abi_version", "$.abi_version");
            None
        }
    };
    let (input_hex, input_bytes) = match object.get("input").and_then(Value::as_str) {
        Some(value) => match hex_decode_lower(value) {
            Ok(bytes) => (Some(value.to_string()), Some(bytes)),
            Err(()) => {
                push_error(&mut errors, "invalid_input_hex", "$.input");
                (None, None)
            }
        },
        None => {
            push_error(&mut errors, "invalid_input_hex", "$.input");
            (None, None)
        }
    };
    let execution_id = match object.get("execution_id").and_then(Value::as_str) {
        Some(value) if is_canonical_uuid_text(value) => Some(value.to_string()),
        _ => {
            push_error(&mut errors, "invalid_execution_id", "$.execution_id");
            None
        }
    };
    let attempt = match object.get("attempt") {
        Some(Value::Number(number)) => number
            .as_i64()
            .and_then(|value| i32::try_from(value).ok())
            .filter(|value| *value >= 1),
        _ => None,
    };
    if attempt.is_none() {
        push_error(&mut errors, "invalid_attempt", "$.attempt");
    }
    let budget = validate_budget(object.get("budget_context"), &mut errors);
    let capability_valid = validate_capability(object.get("capability_context"), &mut errors);

    let echo = RequestEcho {
        artifact_digest: artifact_digest.clone(),
        abi_version: abi_version.clone(),
        execution_id: execution_id.clone(),
        attempt,
        request_sha256,
    };

    let request = if errors.is_empty() && capability_valid {
        match (
            artifact_digest,
            abi_version,
            input_hex,
            input_bytes.clone(),
            execution_id,
            attempt,
            budget.clone(),
        ) {
            (
                Some(artifact_digest),
                Some(abi_version),
                Some(input_hex),
                Some(input_bytes),
                Some(execution_id),
                Some(attempt),
                Some(budget),
            ) => Some(ValidRequest {
                artifact_digest,
                abi_version,
                input_bytes,
                input_hex,
                execution_id,
                attempt,
                budget,
            }),
            _ => None,
        }
    } else {
        None
    };

    RequestValidation {
        request,
        echo,
        field_errors: errors,
        budget,
        input_bytes,
    }
}

pub fn admission_class(field_errors: &[FieldError]) -> &'static str {
    let has = |code: &str| field_errors.iter().any(|error| error.code == code);
    if has("unsupported_abi_version") {
        "unsupported_abi_version"
    } else if has("unsupported_capability_context") {
        "unsupported_capability_context"
    } else if has("invalid_budget_context") {
        "invalid_budget_context"
    } else if has("invalid_schema_version") {
        "invalid_schema_version"
    } else if has("invalid_artifact_digest") {
        "invalid_artifact_digest"
    } else if has("invalid_execution_id") {
        "invalid_execution_id"
    } else if has("invalid_attempt") {
        "invalid_attempt"
    } else if has("invalid_input_hex") {
        "invalid_input_hex"
    } else if has("unknown_field") || has("missing_required_field") {
        "invalid_request_shape"
    } else {
        "invalid_request_shape"
    }
}
