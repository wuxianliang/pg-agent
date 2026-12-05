use pgrx::pg_sys;
use pgrx::prelude::*;
use pgrx::{spi::quote_literal, JsonB};
use serde_json::{json, Value};
use std::collections::HashMap;
use std::path::{Component as PathComponent, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Mutex, MutexGuard};
use std::time::{Instant, SystemTime, UNIX_EPOCH};
use wasmtime::component::types::{ComponentItem, Type};
use wasmtime::component::{Component, Linker};
use wasmtime::{Engine, ResourceLimiter, Store, StoreLimits, StoreLimitsBuilder};

mod cbor;
mod runtime_config;
mod runtime_manifest;
mod util;

use runtime_manifest::RuntimeCoordinates;
use util::{canonical_json, hex_encode, is_sha256_hex, sha256_hex};

::pgrx::pg_module_magic!(name, version);

const SPIKE_ABI_VERSION: &str = "w2-pgagent-fiber-step-v1";
const RESULT_SCHEMA_VERSION: &str = "w2-execute-step-result-v1";
const CONTROL_SCHEMA_VERSION: &str = "w2-known-reuse-control-result-v1";
const OUTPUT_COMMITMENT_CONTRACT: &str = "pgagent-output-commitment-cbor-v1";
const CONTROL_FUEL_LIMIT: u64 = 10_000_000;
const CONTROL_MEMORY_LIMIT: u64 = 64 * 1024 * 1024;
const CONTROL_TABLE_LIMIT: u64 = 1024;

static NEXT_EVENT_SEQ: AtomicU64 = AtomicU64::new(1);
static NEXT_STORE_ID: AtomicU64 = AtomicU64::new(1);
static NEXT_INSTANCE_ID: AtomicU64 = AtomicU64::new(1);
static NEXT_VALIDATION_GENERATION: AtomicU64 = AtomicU64::new(1);
static RUNTIME: Mutex<Option<BackendRuntime>> = Mutex::new(None);

fn lock_unpoison<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn unix_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_millis())
        .unwrap_or(0)
}

fn backend_pid() -> i32 {
    unsafe { pg_sys::MyProcPid as i32 }
}

fn backend_start_token() -> i64 {
    unsafe { pg_sys::MyStartTime as i64 }
}

#[derive(Clone)]
struct CacheEntry {
    component: Component,
    validation_generation: u64,
    byte_validation_token: String,
}

struct BackendRuntime {
    engine: Engine,
    engine_id: String,
    cache: HashMap<String, CacheEntry>,
}

#[derive(Clone)]
struct CacheHit {
    component: Component,
    validation_generation: u64,
    byte_validation_token: String,
}

fn ensure_runtime() -> Result<(Engine, String), String> {
    let mut guard = lock_unpoison(&RUNTIME);
    if guard.is_none() {
        let engine = runtime_config::new_engine()
            .map_err(|error| format!("pinned wasmtime engine creation failed: {error:#}"))?;
        let engine_id = format!("w2eng-p{}-b{}", backend_pid(), backend_start_token());
        *guard = Some(BackendRuntime {
            engine,
            engine_id,
            cache: HashMap::new(),
        });
    }
    let runtime = guard
        .as_ref()
        .ok_or_else(|| "backend runtime missing after initialization".to_string())?;
    Ok((runtime.engine.clone(), runtime.engine_id.clone()))
}

fn cache_lookup(cache_key: &str) -> Option<CacheHit> {
    let guard = lock_unpoison(&RUNTIME);
    guard.as_ref()?.cache.get(cache_key).map(|entry| CacheHit {
        component: entry.component.clone(),
        validation_generation: entry.validation_generation,
        byte_validation_token: entry.byte_validation_token.clone(),
    })
}

fn cache_insert(
    cache_key: &str,
    component: Component,
    validation_generation: u64,
    byte_validation_token: String,
) {
    let mut guard = lock_unpoison(&RUNTIME);
    if let Some(runtime) = guard.as_mut() {
        runtime.cache.insert(
            cache_key.to_string(),
            CacheEntry {
                component,
                validation_generation,
                byte_validation_token,
            },
        );
    }
}

#[derive(Clone)]
struct CallIdentity {
    execution_id: String,
    attempt: i32,
    step_label: String,
    artifact_digest: String,
    backend_pid: i32,
    backend_start_token: i64,
}

impl CallIdentity {
    fn new(artifact_digest: &str, execution_id: &str, attempt: i32, step_label: &str) -> Self {
        Self {
            execution_id: execution_id.to_string(),
            attempt,
            step_label: step_label.to_string(),
            artifact_digest: artifact_digest.to_string(),
            backend_pid: backend_pid(),
            backend_start_token: backend_start_token(),
        }
    }
}

fn stage_order(stage: &str) -> u32 {
    match stage {
        "admission" => 0,
        "artifact_source_verify" => 10,
        "approval_resolve" => 20,
        "build_coordinate_verify" => 30,
        "cwasm_bytes_verify" => 35,
        "attestation_verify" => 40,
        "cache_validate" => 45,
        "cwasm_deserialize" => 50,
        "abi_validate" => 60,
        "store_create" => 70,
        "instance_create" => 80,
        "step_export_bind" => 85,
        "guest_call" => 90,
        "instance_drop" => 100,
        "store_drop" => 110,
        "receipt_write" => 120,
        _ => 999,
    }
}

fn merge_object(target: &mut Value, extra: Value) {
    if let (Value::Object(target_map), Value::Object(extra_map)) = (target, extra) {
        for (key, value) in extra_map {
            target_map.insert(key, value);
        }
    }
}

fn push_event(
    events: &mut Vec<Value>,
    identity: &CallIdentity,
    runtime: &RuntimeCoordinates,
    stage: &str,
    phase: &str,
    result: &str,
    extra: Value,
) {
    let mut event = json!({
        "event_seq": NEXT_EVENT_SEQ.fetch_add(1, Ordering::SeqCst),
        "at_unix_ms": unix_ms().to_string(),
        "stage": stage,
        "stage_order": stage_order(stage),
        "phase": phase,
        "result": result,
        "execution_id": identity.execution_id,
        "attempt": identity.attempt,
        "step_label": identity.step_label,
        "backend_pid": identity.backend_pid,
        "backend_start_token": identity.backend_start_token,
        "artifact_digest": identity.artifact_digest,
        "engine_fingerprint": runtime.engine_fingerprint,
        "compiler_options_digest": runtime.compiler_options_digest,
        "runtime_manifest_digest": runtime.manifest_digest,
    });
    merge_object(&mut event, extra);
    events.push(event);
}

fn object_insert(object: &mut Value, key: &str, value: Value) {
    if let Value::Object(map) = object {
        map.insert(key.to_string(), value);
    }
}

fn compose_result(
    schema_version: &str,
    status: &str,
    failure_stage: Option<&str>,
    failure_class: Option<&str>,
    failure_detail: Option<String>,
    identity: &CallIdentity,
    validated: Value,
    events: Vec<Value>,
    deserialize_attempted: bool,
    guest_entered: bool,
    output_hex: Option<String>,
    typed_error: Option<Value>,
    fuel_consumed: Option<u64>,
    budget_usage: Value,
    caller: Option<&CallerContext>,
) -> Value {
    let caller_json = caller.map_or(Value::Null, |caller| {
        json!({
            "scratch_user": caller.current_user,
            "scratch_role": caller.current_role,
            "backend_start": caller.backend_start,
            "sql_text_sha256": caller.sql_text_sha256,
            "capability_count": 0,
        })
    });
    json!({
        "schema_version": schema_version,
        "status": status,
        "failure_stage": failure_stage,
        "failure_class": failure_class,
        "failure_detail": failure_detail,
        "deserialize_attempted": deserialize_attempted,
        "guest_entered": guest_entered,
        "output_hex": output_hex,
        "typed_error": typed_error,
        "fuel_consumed": fuel_consumed,
        "budget_usage": budget_usage,
        "validated": validated,
        "caller": caller_json,
        "backend_pid": identity.backend_pid,
        "backend_start_token": identity.backend_start_token,
        "execution_id": identity.execution_id,
        "attempt": identity.attempt,
        "step_label": identity.step_label,
        "events": events,
    })
}

#[derive(Clone)]
struct CallerContext {
    current_user: String,
    current_role: String,
    backend_start: Option<String>,
    sql_text_sha256: Option<String>,
}

fn fetch_caller_context() -> Option<CallerContext> {
    let query = "SELECT current_user::text, current_role::text, backend_start::text, query FROM pg_stat_activity WHERE pid = pg_backend_pid()";
    let result: Result<Option<CallerContext>, pgrx::spi::SpiError> = Spi::connect(|client| {
        let mut table = client.select(query, Some(1), &[])?;
        let Some(row) = table.next() else {
            return Ok(None);
        };
        let current_user = row
            .get::<String>(1)?
            .unwrap_or_else(|| "unknown".to_string());
        let current_role = row
            .get::<String>(2)?
            .unwrap_or_else(|| "unknown".to_string());
        let backend_start = row.get::<String>(3)?;
        let query_text = row.get::<String>(4)?;
        Ok(Some(CallerContext {
            current_user,
            current_role,
            backend_start,
            sql_text_sha256: query_text
                .as_deref()
                .map(|text| sha256_hex(text.as_bytes())),
        }))
    });
    result.ok().flatten()
}

#[derive(Clone)]
struct BudgetLimits {
    wall_clock_deadline: String,
    wall_clock_deadline_unix_micros: i128,
    fuel_limit: u64,
    guest_memory_limit: u64,
    table_limit: u64,
    host_sql_time_limit: u64,
    host_sql_row_limit: u64,
    host_sql_bytes_limit: u64,
    input_bytes_limit: u64,
    output_bytes_limit: u64,
    compile_time_limit: u64,
    instantiation_time_limit: u64,
    serialization_bytes_limit: u64,
    max_nesting_depth: u32,
}

struct Admission {
    normalized_execution_id: String,
    budget: BudgetLimits,
}

fn normalize_uuid(value: &str) -> Option<String> {
    let bytes = value.as_bytes();
    if bytes.len() != 36 {
        return None;
    }
    for (index, byte) in bytes.iter().copied().enumerate() {
        let expected_hyphen = matches!(index, 8 | 13 | 18 | 23);
        if expected_hyphen {
            if byte != b'-' {
                return None;
            }
        } else if !byte.is_ascii_hexdigit() {
            return None;
        }
    }
    Some(value.to_ascii_lowercase())
}

fn parse_fixed_digits(bytes: &[u8], start: usize, len: usize) -> Option<u32> {
    if start.checked_add(len)? > bytes.len() {
        return None;
    }
    let mut value = 0u32;
    for index in start..start + len {
        let byte = bytes[index];
        if !byte.is_ascii_digit() {
            return None;
        }
        value = value * 10 + u32::from(byte - b'0');
    }
    Some(value)
}

fn leap_year(year: i64) -> bool {
    (year % 4 == 0 && year % 100 != 0) || year % 400 == 0
}

fn days_in_month(year: i64, month: i64) -> i64 {
    match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if leap_year(year) => 29,
        2 => 28,
        _ => 0,
    }
}

fn days_from_civil(year: i64, month: i64, day: i64) -> i64 {
    let adjusted_year = year - i64::from(month <= 2);
    let era = adjusted_year.div_euclid(400);
    let year_of_era = adjusted_year - era * 400;
    let shifted_month = (month + 9).rem_euclid(12);
    let day_of_year = (153 * shifted_month + 2) / 5 + day - 1;
    let day_of_era = year_of_era * 365 + year_of_era / 4 - year_of_era / 100 + day_of_year;
    era * 146_097 + day_of_era - 719_468
}

/// Conservative ISO-8601 timestamptz parser for the W2 JSON fixture shape.
/// Accepted forms are YYYY-MM-DD[T or space]HH:MM:SS[.fraction](Z|+HH[:MM]|-HH[:MM]).
/// PostgreSQL's wider timestamp input language and infinity values are not
/// accepted here; this is a spike admission restriction, not a contract rewrite.
fn parse_timestamptz_micros(value: &str) -> Option<i128> {
    if !value.is_ascii() {
        return None;
    }
    let bytes = value.as_bytes();
    if bytes.len() < 20 {
        return None;
    }
    if bytes[4] != b'-' || bytes[7] != b'-' || !(bytes[10] == b'T' || bytes[10] == b' ') {
        return None;
    }
    if bytes[13] != b':' || bytes[16] != b':' {
        return None;
    }
    let year = i64::from(parse_fixed_digits(bytes, 0, 4)?);
    let month = i64::from(parse_fixed_digits(bytes, 5, 2)?);
    let day = i64::from(parse_fixed_digits(bytes, 8, 2)?);
    let hour = i64::from(parse_fixed_digits(bytes, 11, 2)?);
    let minute = i64::from(parse_fixed_digits(bytes, 14, 2)?);
    let second = i64::from(parse_fixed_digits(bytes, 17, 2)?);
    if !(1..=9999).contains(&year)
        || !(1..=12).contains(&month)
        || day < 1
        || day > days_in_month(year, month)
        || hour > 23
        || minute > 59
        || second > 60
    {
        return None;
    }

    let mut cursor = 19usize;
    let mut fraction_micros = 0i128;
    if bytes.get(cursor) == Some(&b'.') {
        cursor += 1;
        let fraction_start = cursor;
        while bytes.get(cursor).is_some_and(u8::is_ascii_digit) {
            cursor += 1;
        }
        let digits = cursor - fraction_start;
        if digits == 0 {
            return None;
        }
        for index in 0..6 {
            let digit = if index < digits {
                u32::from(bytes[fraction_start + index] - b'0')
            } else {
                0
            };
            fraction_micros = fraction_micros * 10 + i128::from(digit);
        }
    }

    if cursor >= bytes.len() {
        return None;
    }
    let offset_seconds: i64 = if bytes[cursor] == b'Z' {
        cursor += 1;
        0
    } else if bytes[cursor] == b'+' || bytes[cursor] == b'-' {
        let sign = if bytes[cursor] == b'+' { 1i64 } else { -1i64 };
        cursor += 1;
        let offset_hour = i64::from(parse_fixed_digits(bytes, cursor, 2)?);
        cursor += 2;
        let offset_minute = if bytes.get(cursor) == Some(&b':') {
            cursor += 1;
            let minute = i64::from(parse_fixed_digits(bytes, cursor, 2)?);
            cursor += 2;
            minute
        } else {
            0
        };
        if offset_hour > 23 || offset_minute > 59 {
            return None;
        }
        sign * (offset_hour * 3600 + offset_minute * 60)
    } else {
        return None;
    };
    if cursor != bytes.len() {
        return None;
    }

    let days = days_from_civil(year, month, day);
    let local_seconds = days * 86_400 + hour * 3600 + minute * 60 + second.min(59);
    Some(i128::from(local_seconds - offset_seconds) * 1_000_000 + fraction_micros)
}

fn required_u64(
    map: &serde_json::Map<String, Value>,
    name: &str,
    max: Option<u64>,
) -> Result<u64, (String, String)> {
    let Some(value) = map.get(name) else {
        return Err((
            "missing_budget_field".to_string(),
            format!("budget_context.{name} is required"),
        ));
    };
    let Some(number) = value.as_u64() else {
        return Err((
            "invalid_budget_field_type".to_string(),
            format!("budget_context.{name} must be a nonnegative uint64 integer"),
        ));
    };
    if max.is_some_and(|maximum| number > maximum) {
        return Err((
            "invalid_budget_field_range".to_string(),
            format!("budget_context.{name} exceeds its uint32/uint64 bound"),
        ));
    }
    Ok(number)
}

fn validate_admission(
    artifact_digest: &str,
    execution_id: &str,
    attempt: i32,
    abi_version: &str,
    input: &[u8],
    budget_context: &Value,
) -> Result<Admission, (String, String)> {
    if !is_sha256_hex(artifact_digest) {
        return Err((
            "invalid_artifact_digest_shape".to_string(),
            "artifact_digest must be lowercase sha256 hex/64".to_string(),
        ));
    }
    let Some(normalized_execution_id) = normalize_uuid(execution_id) else {
        return Err((
            "invalid_execution_id_shape".to_string(),
            "execution_id text must be a hyphenated UUID string for receipt coordinates"
                .to_string(),
        ));
    };
    if attempt < 1 {
        return Err((
            "invalid_attempt".to_string(),
            "attempt must be >= 1".to_string(),
        ));
    }
    if abi_version.trim().is_empty() {
        return Err((
            "invalid_abi_version".to_string(),
            "abi_version must be nonempty".to_string(),
        ));
    }
    let Some(map) = budget_context.as_object() else {
        return Err((
            "invalid_budget_context_type".to_string(),
            "budget_context must be a jsonb object".to_string(),
        ));
    };
    const REQUIRED: [&str; 13] = [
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
    ];
    if map.len() != REQUIRED.len() || REQUIRED.iter().any(|name| !map.contains_key(*name)) {
        return Err((
            "invalid_budget_context_fields".to_string(),
            "budget_context must contain exactly the 13 logical-schemas-v2 required fields"
                .to_string(),
        ));
    }

    let deadline = map
        .get("wall_clock_deadline")
        .and_then(Value::as_str)
        .ok_or_else(|| {
            (
                "invalid_budget_field_type".to_string(),
                "budget_context.wall_clock_deadline must be an ISO timestamptz string".to_string(),
            )
        })?;
    let Some(deadline_micros) = parse_timestamptz_micros(deadline) else {
        return Err(("invalid_wall_clock_deadline".to_string(), "wall_clock_deadline must be finite ISO-8601 with explicit UTC offset; infinity is rejected".to_string()));
    };
    let now_micros = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_micros() as i128)
        .unwrap_or(0);
    if deadline_micros <= now_micros {
        return Err((
            "deadline_expired".to_string(),
            "wall_clock_deadline is not in the future".to_string(),
        ));
    }

    let budget = BudgetLimits {
        wall_clock_deadline: deadline.to_string(),
        wall_clock_deadline_unix_micros: deadline_micros,
        fuel_limit: required_u64(map, "fuel_limit", None)?,
        guest_memory_limit: required_u64(map, "guest_memory_limit", None)?,
        table_limit: required_u64(map, "table_limit", None)?,
        host_sql_time_limit: required_u64(map, "host_sql_time_limit", None)?,
        host_sql_row_limit: required_u64(map, "host_sql_row_limit", None)?,
        host_sql_bytes_limit: required_u64(map, "host_sql_bytes_limit", None)?,
        input_bytes_limit: required_u64(map, "input_bytes_limit", None)?,
        output_bytes_limit: required_u64(map, "output_bytes_limit", None)?,
        compile_time_limit: required_u64(map, "compile_time_limit", None)?,
        instantiation_time_limit: required_u64(map, "instantiation_time_limit", None)?,
        serialization_bytes_limit: required_u64(map, "serialization_bytes_limit", None)?,
        max_nesting_depth: required_u64(map, "max_nesting_depth", Some(u64::from(u32::MAX)))?
            as u32,
    };
    if input.len() as u64 > budget.input_bytes_limit {
        return Err((
            "input_bytes_budget_exceeded".to_string(),
            format!(
                "input length {} exceeds input_bytes_limit {}",
                input.len(),
                budget.input_bytes_limit
            ),
        ));
    }
    Ok(Admission {
        normalized_execution_id,
        budget,
    })
}

#[derive(Clone)]
struct ResolvedBytes {
    bytes: Vec<u8>,
    kind: String,
    reference: Option<String>,
    resolved_path: Option<String>,
}

fn inline_or_external(
    blob: Option<Vec<u8>>,
    reference: Option<String>,
    label: &str,
) -> Result<ResolvedBytes, String> {
    match (blob, reference) {
        (Some(bytes), None) => Ok(ResolvedBytes {
            bytes,
            kind: "inline".to_string(),
            reference: None,
            resolved_path: None,
        }),
        (None, Some(reference)) => {
            let resolved = resolve_external_test_ref(&reference)?;
            let bytes = std::fs::read(&resolved).map_err(|error| {
                format!(
                    "unable to read {label} external test-ref {}: {error}",
                    resolved.display()
                )
            })?;
            Ok(ResolvedBytes {
                bytes,
                kind: "external-test-ref".to_string(),
                reference: Some(reference),
                resolved_path: Some(resolved.display().to_string()),
            })
        }
        _ => Err(format!(
            "{label} must have exactly one of inline blob or external test-ref"
        )),
    }
}

fn fixture_external_root() -> Result<PathBuf, String> {
    let root_text = std::env::var("W2_FIXTURE_ROOT").map_err(|_| {
        "W2_FIXTURE_ROOT is not set; external test-refs are unavailable".to_string()
    })?;
    if root_text.trim().is_empty() || root_text.contains('\0') {
        return Err("W2_FIXTURE_ROOT is empty or contains NUL".to_string());
    }
    let root = PathBuf::from(root_text);
    if !root.is_absolute() {
        return Err("W2_FIXTURE_ROOT must be an absolute scratch fixture root".to_string());
    }
    if root
        .components()
        .any(|component| matches!(component, PathComponent::ParentDir))
    {
        return Err("W2_FIXTURE_ROOT must not contain '..' components".to_string());
    }
    let metadata = root.metadata().map_err(|error| {
        format!(
            "W2_FIXTURE_ROOT {} metadata failed: {error}",
            root.display()
        )
    })?;
    if !metadata.is_dir() {
        return Err("W2_FIXTURE_ROOT does not resolve to a directory".to_string());
    }
    Ok(root)
}

/// Resolve the frozen W2 external-test-ref shape.  Harness substitutes an
/// absolute path below the run-private W2_FIXTURE_ROOT into catalog rows.  The
/// executor deliberately rejects relative refs and lexical escapes rather than
/// trying to normalize or repair them.
///
/// Honest spike limitation: Rust std does not provide openat2/RESOLVE_NO_SYMLINKS.
/// We reject `..`, require lexical containment, and use symlink_metadata for
/// every path component below the root before one direct open/read of the same
/// path.  A concurrent filesystem swap after that check remains a TOCTOU race;
/// this is recorded as a deviation and is not production external-ref safety.
fn resolve_external_test_ref(reference: &str) -> Result<PathBuf, String> {
    if reference.trim().is_empty() || reference.contains('\0') {
        return Err("external test-ref is empty or contains NUL".to_string());
    }
    let without_scheme = reference.strip_prefix("file://").unwrap_or(reference);
    let candidate = PathBuf::from(without_scheme);
    if !candidate.is_absolute() {
        return Err("external test-ref must be the harness-substituted absolute path".to_string());
    }
    if candidate
        .components()
        .any(|component| matches!(component, PathComponent::ParentDir))
    {
        return Err("external test-ref must not contain '..' components".to_string());
    }

    let root = fixture_external_root()?;
    if !candidate.starts_with(&root) {
        return Err(format!(
            "external test-ref {reference} is not lexically below scratch-only root {}",
            root.display()
        ));
    }
    let relative = candidate
        .strip_prefix(&root)
        .map_err(|_| "external test-ref is not below scratch-only root".to_string())?;
    if relative.as_os_str().is_empty() {
        return Err("external test-ref names the fixture root rather than a file".to_string());
    }

    let mut current = root.clone();
    for component in relative.components() {
        current.push(component.as_os_str());
        let metadata = std::fs::symlink_metadata(&current).map_err(|error| {
            format!(
                "external test-ref component {} metadata failed: {error}",
                current.display()
            )
        })?;
        if metadata.file_type().is_symlink() {
            return Err(format!(
                "external test-ref component {} is a symlink",
                current.display()
            ));
        }
    }
    let metadata = std::fs::symlink_metadata(&candidate).map_err(|error| {
        format!(
            "external test-ref {} metadata failed: {error}",
            candidate.display()
        )
    })?;
    if !metadata.file_type().is_file() {
        return Err("external test-ref does not resolve to a regular file".to_string());
    }
    Ok(candidate)
}

struct ArtifactValidation {
    artifact_digest: String,
    declared_source_digest: String,
    actual_source_digest: String,
    source_kind: String,
    source_len: u64,
}

struct ApprovalValidation {
    approval_id: String,
    approved_by: String,
    approved_at: String,
    policy_version: String,
    build_policy_digest: String,
    approved_builder_identity: String,
}

struct BuildValidation {
    engine_fingerprint: String,
    compiler_options_digest: String,
    declared_cwasm_digest: String,
    actual_cwasm_digest: String,
    cwasm_len: u64,
    cwasm_bytes: Vec<u8>,
}

struct AttestationValidation {
    attestation_id: String,
    artifact_approval_id: String,
    builder_identity: String,
    created_at: String,
    exact_tuple_sha256: String,
}

struct ValidatedChain {
    artifact: ArtifactValidation,
    approval: ApprovalValidation,
    build: BuildValidation,
    attestation: AttestationValidation,
    validation_generation: u64,
    byte_validation_token: String,
    cache_key: String,
}

struct ChainRejection {
    stage: &'static str,
    class: String,
    message: String,
}

fn rejection(
    stage: &'static str,
    class: impl Into<String>,
    message: impl Into<String>,
) -> ChainRejection {
    ChainRejection {
        stage,
        class: class.into(),
        message: message.into(),
    }
}

fn fetch_artifact_row(
    artifact_digest: &str,
) -> Result<
    Option<(
        String,
        Option<Vec<u8>>,
        Option<String>,
        String,
        String,
        String,
    )>,
    String,
> {
    let sql = format!(
        "SELECT source_digest, source_blob, source_ref, descriptor::text, descriptor_digest, status FROM pgagent_wasm.artifact WHERE artifact_digest = {}",
        quote_literal(artifact_digest)
    );
    let result: Result<
        Option<(
            String,
            Option<Vec<u8>>,
            Option<String>,
            String,
            String,
            String,
        )>,
        pgrx::spi::SpiError,
    > = Spi::connect(|client| {
        let mut table = client.select(sql.as_str(), Some(2), &[])?;
        if table.len() == 0 {
            return Ok(None);
        }
        let Some(row) = table.next() else {
            return Ok(None);
        };
        Ok(Some((
            row.get::<String>(1)?.unwrap_or_default(),
            row.get::<Vec<u8>>(2)?,
            row.get::<String>(3)?,
            row.get::<String>(4)?.unwrap_or_default(),
            row.get::<String>(5)?.unwrap_or_default(),
            row.get::<String>(6)?.unwrap_or_default(),
        )))
    });
    result.map_err(|error| format!("artifact SPI query failed: {error}"))
}

fn fetch_approval_rows(
    artifact_digest: &str,
) -> Result<Vec<(String, String, String, String, String, String)>, String> {
    let sql = format!(
        "SELECT approval_id::text, approved_by, approved_at::text, policy_version, build_policy_digest, approved_builder_identity FROM pgagent_wasm.artifact_approval WHERE artifact_digest = {} ORDER BY approval_id",
        quote_literal(artifact_digest)
    );
    let result: Result<Vec<(String, String, String, String, String, String)>, pgrx::spi::SpiError> =
        Spi::connect(|client| {
            let table = client.select(sql.as_str(), None, &[])?;
            let mut rows = Vec::new();
            for row in table {
                rows.push((
                    row.get::<String>(1)?.unwrap_or_default(),
                    row.get::<String>(2)?.unwrap_or_default(),
                    row.get::<String>(3)?.unwrap_or_default(),
                    row.get::<String>(4)?.unwrap_or_default(),
                    row.get::<String>(5)?.unwrap_or_default(),
                    row.get::<String>(6)?.unwrap_or_default(),
                ));
            }
            Ok(rows)
        });
    result.map_err(|error| format!("approval SPI query failed: {error}"))
}

fn fetch_build_row(
    artifact_digest: &str,
    engine_fingerprint: &str,
    compiler_options_digest: &str,
) -> Result<Option<(String, Option<Vec<u8>>, Option<String>, String)>, String> {
    let sql = format!(
        "SELECT cwasm_digest, cwasm_blob, cwasm_ref, build_status FROM pgagent_wasm.artifact_build WHERE artifact_digest = {} AND engine_fingerprint = {} AND compiler_options_digest = {}",
        quote_literal(artifact_digest),
        quote_literal(engine_fingerprint),
        quote_literal(compiler_options_digest)
    );
    let result: Result<
        Option<(String, Option<Vec<u8>>, Option<String>, String)>,
        pgrx::spi::SpiError,
    > = Spi::connect(|client| {
        let mut table = client.select(sql.as_str(), Some(2), &[])?;
        if table.len() == 0 {
            return Ok(None);
        }
        let Some(row) = table.next() else {
            return Ok(None);
        };
        Ok(Some((
            row.get::<String>(1)?.unwrap_or_default(),
            row.get::<Vec<u8>>(2)?,
            row.get::<String>(3)?,
            row.get::<String>(4)?.unwrap_or_default(),
        )))
    });
    result.map_err(|error| format!("artifact_build SPI query failed: {error}"))
}

fn fetch_attestation_rows(
    artifact_digest: &str,
    engine_fingerprint: &str,
    compiler_options_digest: &str,
    cwasm_digest: &str,
) -> Result<Vec<(String, String, String, String)>, String> {
    let sql = format!(
        "SELECT attestation_id::text, artifact_approval_id::text, builder_identity, created_at::text FROM pgagent_wasm.artifact_build_attestation WHERE artifact_digest = {} AND engine_fingerprint = {} AND compiler_options_digest = {} AND cwasm_digest = {} ORDER BY attestation_id",
        quote_literal(artifact_digest),
        quote_literal(engine_fingerprint),
        quote_literal(compiler_options_digest),
        quote_literal(cwasm_digest)
    );
    let result: Result<Vec<(String, String, String, String)>, pgrx::spi::SpiError> =
        Spi::connect(|client| {
            let table = client.select(sql.as_str(), None, &[])?;
            let mut rows = Vec::new();
            for row in table {
                rows.push((
                    row.get::<String>(1)?.unwrap_or_default(),
                    row.get::<String>(2)?.unwrap_or_default(),
                    row.get::<String>(3)?.unwrap_or_default(),
                    row.get::<String>(4)?.unwrap_or_default(),
                ));
            }
            Ok(rows)
        });
    result.map_err(|error| format!("attestation SPI query failed: {error}"))
}

fn validate_chain(
    artifact_digest: &str,
    identity: &CallIdentity,
    runtime: &RuntimeCoordinates,
    events: &mut Vec<Value>,
    validated: &mut Value,
) -> Result<ValidatedChain, ChainRejection> {
    push_event(
        events,
        identity,
        runtime,
        "artifact_source_verify",
        "artifact_resolve_begin",
        "ok",
        json!({}),
    );
    let artifact_row = match fetch_artifact_row(artifact_digest) {
        Ok(Some(row)) => row,
        Ok(None) => {
            push_event(
                events,
                identity,
                runtime,
                "artifact_source_verify",
                "artifact_resolve_end",
                "error",
                json!({"failure_class":"artifact_not_found", "artifact_lookup_count": 0}),
            );
            return Err(rejection(
                "artifact_source_verify",
                "artifact_not_found",
                "artifact digest did not resolve to exactly one catalog row",
            ));
        }
        Err(message) => {
            push_event(
                events,
                identity,
                runtime,
                "artifact_source_verify",
                "artifact_resolve_end",
                "error",
                json!({"failure_class":"spi_error","error_sha256":sha256_hex(message.as_bytes())}),
            );
            return Err(rejection("artifact_source_verify", "spi_error", message));
        }
    };
    let (
        declared_source_digest,
        source_blob,
        source_ref,
        descriptor_text,
        descriptor_digest,
        artifact_status,
    ) = artifact_row;
    let source = match inline_or_external(source_blob, source_ref, "artifact source") {
        Ok(source) => source,
        Err(message) => {
            push_event(
                events,
                identity,
                runtime,
                "artifact_source_verify",
                "artifact_source_bytes_read",
                "error",
                json!({"failure_class":"source_ref_resolve_failed","error_sha256":sha256_hex(message.as_bytes())}),
            );
            return Err(rejection(
                "artifact_source_verify",
                "source_ref_resolve_failed",
                message,
            ));
        }
    };
    let actual_source_digest = sha256_hex(&source.bytes);
    let digest_matches = actual_source_digest == declared_source_digest;
    object_insert(validated, "artifact_digest", json!(artifact_digest));
    object_insert(
        validated,
        "source_digest_declared",
        json!(declared_source_digest),
    );
    object_insert(
        validated,
        "source_digest_actual",
        json!(actual_source_digest),
    );
    object_insert(validated, "source_digest_matches", json!(digest_matches));
    object_insert(validated, "source_kind", json!(source.kind));
    object_insert(
        validated,
        "source_bytes_len",
        json!(source.bytes.len() as u64),
    );
    object_insert(validated, "source_ref", json!(source.reference));
    object_insert(
        validated,
        "source_resolved_path",
        json!(source.resolved_path),
    );
    object_insert(validated, "descriptor_digest", json!(descriptor_digest));
    object_insert(
        validated,
        "descriptor_text_sha256",
        json!(sha256_hex(descriptor_text.as_bytes())),
    );
    object_insert(validated, "artifact_status", json!(artifact_status));
    if !digest_matches {
        push_event(
            events,
            identity,
            runtime,
            "artifact_source_verify",
            "artifact_source_verify_end",
            "error",
            json!({
                "failure_class":"source_digest_mismatch",
                "declared_source_digest": declared_source_digest,
                "actual_source_digest": actual_source_digest,
            }),
        );
        return Err(rejection(
            "artifact_source_verify",
            "source_digest_mismatch",
            "actual source bytes sha256 differs from catalog source_digest",
        ));
    }
    let artifact = ArtifactValidation {
        artifact_digest: artifact_digest.to_string(),
        declared_source_digest: declared_source_digest.clone(),
        actual_source_digest,
        source_kind: source.kind,
        source_len: source.bytes.len() as u64,
    };
    push_event(
        events,
        identity,
        runtime,
        "artifact_source_verify",
        "artifact_source_verify_end",
        "ok",
        json!({
            "declared_source_digest": artifact.declared_source_digest,
            "actual_source_digest": artifact.actual_source_digest,
            "source_kind": artifact.source_kind,
            "source_bytes_len": artifact.source_len,
            "artifact_lookup_count": 1,
            "digest_compare_result": "match",
        }),
    );

    push_event(
        events,
        identity,
        runtime,
        "approval_resolve",
        "approval_resolve_begin",
        "ok",
        json!({}),
    );
    let mut approvals = match fetch_approval_rows(artifact_digest) {
        Ok(rows) => rows,
        Err(message) => {
            push_event(
                events,
                identity,
                runtime,
                "approval_resolve",
                "approval_resolve_end",
                "error",
                json!({"failure_class":"spi_error","error_sha256":sha256_hex(message.as_bytes())}),
            );
            return Err(rejection("approval_resolve", "spi_error", message));
        }
    };
    if approvals.len() != 1 {
        push_event(
            events,
            identity,
            runtime,
            "approval_resolve",
            "approval_resolve_end",
            "error",
            json!({
                "failure_class": if approvals.is_empty() {"approval_missing"} else {"approval_ambiguous"},
                "candidate_approval_count": approvals.len(),
            }),
        );
        return Err(rejection(
            "approval_resolve",
            if approvals.is_empty() {
                "approval_missing"
            } else {
                "approval_ambiguous"
            },
            format!(
                "expected exactly one approval in W2 fixture, found {}",
                approvals.len()
            ),
        ));
    }
    let approval_row = approvals.remove(0);
    let approval = ApprovalValidation {
        approval_id: approval_row.0,
        approved_by: approval_row.1,
        approved_at: approval_row.2,
        policy_version: approval_row.3,
        build_policy_digest: approval_row.4,
        approved_builder_identity: approval_row.5,
    };
    object_insert(validated, "approval_id", json!(approval.approval_id));
    object_insert(validated, "approved_by", json!(approval.approved_by));
    object_insert(validated, "approved_at", json!(approval.approved_at));
    object_insert(validated, "policy_version", json!(approval.policy_version));
    object_insert(
        validated,
        "build_policy_digest",
        json!(approval.build_policy_digest),
    );
    object_insert(
        validated,
        "approved_builder_identity",
        json!(approval.approved_builder_identity),
    );
    object_insert(validated, "candidate_approval_count", json!(1));
    push_event(
        events,
        identity,
        runtime,
        "approval_resolve",
        "approval_resolve_end",
        "ok",
        json!({
            "approval_id": approval.approval_id,
            "approved_builder_identity": approval.approved_builder_identity,
            "candidate_approval_count": 1,
        }),
    );

    push_event(
        events,
        identity,
        runtime,
        "build_coordinate_verify",
        "build_coordinate_verify_begin",
        "ok",
        json!({
            "runtime_engine_fingerprint": runtime.engine_fingerprint,
            "runtime_compiler_options_digest": runtime.compiler_options_digest,
        }),
    );
    let build_row = match fetch_build_row(
        artifact_digest,
        &runtime.engine_fingerprint,
        &runtime.compiler_options_digest,
    ) {
        Ok(Some(row)) => row,
        Ok(None) => {
            push_event(
                events,
                identity,
                runtime,
                "build_coordinate_verify",
                "build_coordinate_verify_end",
                "error",
                json!({
                    "failure_class":"build_coordinate_not_found",
                    "build_lookup_count": 0,
                    "catalog_engine_fingerprint": Value::Null,
                    "runtime_engine_fingerprint": runtime.engine_fingerprint,
                    "catalog_compiler_options_digest": Value::Null,
                    "runtime_compiler_options_digest": runtime.compiler_options_digest,
                }),
            );
            return Err(rejection("build_coordinate_verify", "build_coordinate_not_found", "no artifact_build row matches current spike runtime fingerprint and compiler-options digest"));
        }
        Err(message) => {
            push_event(
                events,
                identity,
                runtime,
                "build_coordinate_verify",
                "build_coordinate_verify_end",
                "error",
                json!({"failure_class":"spi_error","error_sha256":sha256_hex(message.as_bytes())}),
            );
            return Err(rejection("build_coordinate_verify", "spi_error", message));
        }
    };
    push_event(
        events,
        identity,
        runtime,
        "build_coordinate_verify",
        "build_coordinate_verify_end",
        "ok",
        json!({
            "build_lookup_count": 1,
            "catalog_engine_fingerprint": runtime.engine_fingerprint,
            "runtime_engine_fingerprint": runtime.engine_fingerprint,
            "catalog_compiler_options_digest": runtime.compiler_options_digest,
            "runtime_compiler_options_digest": runtime.compiler_options_digest,
        }),
    );

    push_event(
        events,
        identity,
        runtime,
        "cwasm_bytes_verify",
        "cwasm_bytes_read_begin",
        "ok",
        json!({}),
    );
    let (declared_cwasm_digest, cwasm_blob, cwasm_ref, build_status) = build_row;
    let cwasm = match inline_or_external(cwasm_blob, cwasm_ref, "artifact build cwasm") {
        Ok(cwasm) => cwasm,
        Err(message) => {
            push_event(
                events,
                identity,
                runtime,
                "cwasm_bytes_verify",
                "cwasm_bytes_verify_end",
                "error",
                json!({"failure_class":"cwasm_ref_resolve_failed","error_sha256":sha256_hex(message.as_bytes())}),
            );
            return Err(rejection(
                "cwasm_bytes_verify",
                "cwasm_ref_resolve_failed",
                message,
            ));
        }
    };
    let actual_cwasm_digest = sha256_hex(&cwasm.bytes);
    let cwasm_matches = actual_cwasm_digest == declared_cwasm_digest;
    object_insert(
        validated,
        "catalog_engine_fingerprint",
        json!(runtime.engine_fingerprint),
    );
    object_insert(
        validated,
        "catalog_compiler_options_digest",
        json!(runtime.compiler_options_digest),
    );
    object_insert(
        validated,
        "cwasm_digest_declared",
        json!(declared_cwasm_digest),
    );
    object_insert(validated, "cwasm_digest_actual", json!(actual_cwasm_digest));
    object_insert(validated, "cwasm_digest_matches", json!(cwasm_matches));
    object_insert(validated, "cwasm_kind", json!(cwasm.kind));
    object_insert(
        validated,
        "cwasm_bytes_len",
        json!(cwasm.bytes.len() as u64),
    );
    object_insert(validated, "cwasm_ref", json!(cwasm.reference));
    object_insert(validated, "cwasm_resolved_path", json!(cwasm.resolved_path));
    object_insert(validated, "build_status", json!(build_status));
    if !cwasm_matches {
        push_event(
            events,
            identity,
            runtime,
            "cwasm_bytes_verify",
            "cwasm_bytes_verify_end",
            "error",
            json!({
                "failure_class":"cwasm_digest_mismatch",
                "declared_cwasm_digest": declared_cwasm_digest,
                "actual_cwasm_digest": actual_cwasm_digest,
                "deserialize_attempted": false,
            }),
        );
        return Err(rejection(
            "cwasm_bytes_verify",
            "cwasm_digest_mismatch",
            "actual cwasm bytes sha256 differs from catalog cwasm_digest",
        ));
    }
    let build = BuildValidation {
        engine_fingerprint: runtime.engine_fingerprint.clone(),
        compiler_options_digest: runtime.compiler_options_digest.clone(),
        declared_cwasm_digest: declared_cwasm_digest.clone(),
        actual_cwasm_digest,
        cwasm_len: cwasm.bytes.len() as u64,
        cwasm_bytes: cwasm.bytes,
    };
    push_event(
        events,
        identity,
        runtime,
        "cwasm_bytes_verify",
        "cwasm_bytes_verify_end",
        "ok",
        json!({
            "declared_cwasm_digest": build.declared_cwasm_digest,
            "actual_cwasm_digest": build.actual_cwasm_digest,
            "cwasm_bytes_len": build.cwasm_len,
            "digest_compare_result": "match",
        }),
    );

    push_event(
        events,
        identity,
        runtime,
        "attestation_verify",
        "attestation_verify_begin",
        "ok",
        json!({}),
    );
    let mut attestations = match fetch_attestation_rows(
        artifact_digest,
        &runtime.engine_fingerprint,
        &runtime.compiler_options_digest,
        &build.declared_cwasm_digest,
    ) {
        Ok(rows) => rows,
        Err(message) => {
            push_event(
                events,
                identity,
                runtime,
                "attestation_verify",
                "attestation_verify_end",
                "error",
                json!({"failure_class":"spi_error","error_sha256":sha256_hex(message.as_bytes())}),
            );
            return Err(rejection("attestation_verify", "spi_error", message));
        }
    };
    if attestations.len() != 1 {
        push_event(
            events,
            identity,
            runtime,
            "attestation_verify",
            "attestation_verify_end",
            "error",
            json!({
                "failure_class": if attestations.is_empty() {"attestation_missing"} else {"attestation_ambiguous"},
                "attestation_lookup_count": attestations.len(),
            }),
        );
        return Err(rejection(
            "attestation_verify",
            if attestations.is_empty() {
                "attestation_missing"
            } else {
                "attestation_ambiguous"
            },
            format!(
                "expected exactly one exact-coordinate attestation in W2 fixture, found {}",
                attestations.len()
            ),
        ));
    }
    let attestation_row = attestations.remove(0);
    if attestation_row.1 != approval.approval_id
        || attestation_row.2 != approval.approved_builder_identity
    {
        push_event(
            events,
            identity,
            runtime,
            "attestation_verify",
            "attestation_verify_end",
            "error",
            json!({
                "failure_class":"approval_builder_mismatch",
                "attestation_approval_id": attestation_row.1,
                "approval_id": approval.approval_id,
                "attestation_builder_identity": attestation_row.2,
                "approved_builder_identity": approval.approved_builder_identity,
            }),
        );
        return Err(rejection("attestation_verify", "approval_builder_mismatch", "exact-coordinate attestation does not connect the selected approval and approved builder identity"));
    }
    let exact_tuple_preimage = format!(
        "w2-exact-attestation-v1\n{}\n{}\n{}\n{}\n{}\n{}\n",
        artifact_digest,
        runtime.engine_fingerprint,
        runtime.compiler_options_digest,
        build.declared_cwasm_digest,
        attestation_row.0,
        approval.approval_id
    );
    let attestation = AttestationValidation {
        attestation_id: attestation_row.0,
        artifact_approval_id: attestation_row.1,
        builder_identity: attestation_row.2,
        created_at: attestation_row.3,
        exact_tuple_sha256: sha256_hex(exact_tuple_preimage.as_bytes()),
    };
    object_insert(
        validated,
        "attestation_id",
        json!(attestation.attestation_id),
    );
    object_insert(
        validated,
        "attestation_approval_id",
        json!(attestation.artifact_approval_id),
    );
    object_insert(
        validated,
        "builder_identity",
        json!(attestation.builder_identity),
    );
    object_insert(
        validated,
        "attestation_created_at",
        json!(attestation.created_at),
    );
    object_insert(
        validated,
        "exact_attestation_tuple_sha256",
        json!(attestation.exact_tuple_sha256),
    );
    object_insert(validated, "attestation_lookup_count", json!(1));
    push_event(
        events,
        identity,
        runtime,
        "attestation_verify",
        "attestation_verify_end",
        "ok",
        json!({
            "attestation_id": attestation.attestation_id,
            "artifact_approval_id": attestation.artifact_approval_id,
            "builder_identity": attestation.builder_identity,
            "exact_tuple_sha256": attestation.exact_tuple_sha256,
        }),
    );

    let validation_generation = NEXT_VALIDATION_GENERATION.fetch_add(1, Ordering::SeqCst);
    let cache_key_preimage = format!(
        "w2-verified-cwasm-cache-key-v1\n{}\n{}\n{}\n",
        build.declared_cwasm_digest, runtime.engine_fingerprint, runtime.compiler_options_digest
    );
    let cache_key = sha256_hex(cache_key_preimage.as_bytes());
    let byte_token_preimage = format!(
        "w2-byte-validation-token-v1\nartifact={}\nsource_digest={}\nsource_len={}\ncwasm_digest={}\ncwasm_len={}\nengine={}\ncompiler={}\napproval={}\nattestation={}\ngeneration={}\n",
        artifact.artifact_digest,
        artifact.actual_source_digest,
        artifact.source_len,
        build.actual_cwasm_digest,
        build.cwasm_len,
        runtime.engine_fingerprint,
        runtime.compiler_options_digest,
        approval.approval_id,
        attestation.attestation_id,
        validation_generation
    );
    let byte_validation_token = sha256_hex(byte_token_preimage.as_bytes());
    object_insert(
        validated,
        "validation_generation",
        json!(validation_generation),
    );
    object_insert(
        validated,
        "byte_validation_token",
        json!(byte_validation_token),
    );
    object_insert(validated, "cache_key", json!(cache_key));

    Ok(ValidatedChain {
        artifact,
        approval,
        build,
        attestation,
        validation_generation,
        byte_validation_token,
        cache_key,
    })
}

struct AuditLimiter {
    inner: StoreLimits,
    memory_growing_calls: usize,
    table_growing_calls: usize,
    max_memory_desired: usize,
    max_table_desired: usize,
}

impl AuditLimiter {
    fn new(memory_limit: u64, table_limit: u64) -> Self {
        let memory_size = usize::try_from(memory_limit).unwrap_or(usize::MAX);
        let table_elements = usize::try_from(table_limit).unwrap_or(usize::MAX);
        Self {
            inner: StoreLimitsBuilder::new()
                .memory_size(memory_size)
                .table_elements(table_elements)
                .instances(16)
                .memories(16)
                .tables(16)
                .trap_on_grow_failure(true)
                .build(),
            memory_growing_calls: 0,
            table_growing_calls: 0,
            max_memory_desired: 0,
            max_table_desired: 0,
        }
    }
}

impl ResourceLimiter for AuditLimiter {
    fn memory_growing(
        &mut self,
        current: usize,
        desired: usize,
        maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        self.memory_growing_calls += 1;
        self.max_memory_desired = self.max_memory_desired.max(desired);
        self.inner.memory_growing(current, desired, maximum)
    }

    fn table_growing(
        &mut self,
        current: usize,
        desired: usize,
        maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        self.table_growing_calls += 1;
        self.max_table_desired = self.max_table_desired.max(desired);
        self.inner.table_growing(current, desired, maximum)
    }

    fn instances(&self) -> usize {
        self.inner.instances()
    }

    fn tables(&self) -> usize {
        self.inner.tables()
    }

    fn memories(&self) -> usize {
        self.inner.memories()
    }
}

struct HostState {
    limiter: AuditLimiter,
}

struct AbiReport {
    import_count: usize,
    export_count: usize,
    imports_digest_list: Value,
    exports_digest_list: Value,
    inventory_digest: String,
    shape_descriptor_digest: String,
    ok: bool,
    failure_class: Option<String>,
    message: Option<String>,
}

fn component_item_kind(item: &ComponentItem) -> &'static str {
    match item {
        ComponentItem::ComponentFunc(_) => "component-func",
        ComponentItem::CoreFunc(_) => "core-func",
        ComponentItem::Module(_) => "module",
        ComponentItem::Component(_) => "component",
        ComponentItem::ComponentInstance(_) => "component-instance",
        ComponentItem::Type(_) => "type",
        ComponentItem::Resource(_) => "resource",
    }
}

fn is_list_u8(value: &Type) -> bool {
    match value {
        Type::List(list) => matches!(list.ty(), Type::U8),
        _ => false,
    }
}

fn validate_abi(engine: &Engine, component: &Component, abi_version: &str) -> AbiReport {
    let component_type = component.component_type();
    let mut imports: Vec<(String, String)> = component_type
        .imports(engine)
        .map(|(name, item)| (name.to_string(), component_item_kind(&item).to_string()))
        .collect();
    let mut exports: Vec<(String, String, ComponentItem)> = component_type
        .exports(engine)
        .map(|(name, item)| {
            (
                name.to_string(),
                component_item_kind(&item).to_string(),
                item,
            )
        })
        .collect();
    imports.sort_by(|left, right| left.0.cmp(&right.0));
    exports.sort_by(|left, right| left.0.cmp(&right.0));

    let imports_digest_list = Value::Array(
        imports
            .iter()
            .map(|(name, kind)| json!({"name_sha256": sha256_hex(name.as_bytes()), "kind": kind}))
            .collect(),
    );
    let exports_digest_list = Value::Array(
        exports
            .iter()
            .map(
                |(name, kind, _)| json!({"name_sha256": sha256_hex(name.as_bytes()), "kind": kind}),
            )
            .collect(),
    );
    let inventory_value = json!({
        "imports": imports_digest_list,
        "exports": exports_digest_list,
    });
    let inventory_digest = sha256_hex(canonical_json(&inventory_value).as_bytes());

    let mut step_shape_ok = false;
    let mut shape_detail = "export set is not exactly step".to_string();
    if exports.len() == 1 && exports[0].0 == "step" {
        if let ComponentItem::ComponentFunc(func) = &exports[0].2 {
            let params: Vec<(String, Type)> = func
                .params()
                .map(|(name, ty)| (name.to_string(), ty))
                .collect();
            let results: Vec<Type> = func.results().collect();
            step_shape_ok = !func.async_()
                && params.len() == 1
                && params[0].0 == "input"
                && is_list_u8(&params[0].1)
                && results.len() == 1
                && is_list_u8(&results[0]);
            shape_detail = if step_shape_ok {
                "exact step func(input: list<u8>) -> list<u8>".to_string()
            } else {
                format!(
                    "step shape mismatch: async={} params={} results={}",
                    func.async_(),
                    params.len(),
                    results.len()
                )
            };
        } else {
            shape_detail = "step export is not a component function".to_string();
        }
    }
    let shape_descriptor = json!({
        "abi_version_expected": SPIKE_ABI_VERSION,
        "imports": imports_digest_list,
        "exports": exports_digest_list,
        "step_shape_detail": shape_detail,
    });
    let shape_descriptor_digest = sha256_hex(canonical_json(&shape_descriptor).as_bytes());

    let (ok, failure_class, message) = if !imports.is_empty() {
        (
            false,
            Some("nonzero_imports".to_string()),
            Some(format!(
                "component has {} world-level imports; zero-import closed world requires 0",
                imports.len()
            )),
        )
    } else if exports.len() != 1 || exports[0].0 != "step" {
        (
            false,
            Some("unexpected_export_set".to_string()),
            Some(format!(
                "component export set must be exactly the single step export, found {}",
                exports.len()
            )),
        )
    } else if !step_shape_ok {
        (
            false,
            Some("step_shape_mismatch".to_string()),
            Some(shape_detail),
        )
    } else if abi_version != SPIKE_ABI_VERSION {
        (
            false,
            Some("abi_version_mismatch".to_string()),
            Some(format!(
                "abi_version actual {abi_version} does not equal spike-pinned {SPIKE_ABI_VERSION}"
            )),
        )
    } else {
        (true, None, None)
    };

    AbiReport {
        import_count: imports.len(),
        export_count: exports.len(),
        imports_digest_list,
        exports_digest_list,
        inventory_digest,
        shape_descriptor_digest,
        ok,
        failure_class,
        message,
    }
}

struct LoadedComponent {
    engine: Engine,
    engine_id: String,
    component: Component,
    deserialize_attempted: bool,
    cache_hit: bool,
    deserialize_time_us: u64,
}

fn load_component_after_chain(
    chain: &ValidatedChain,
    abi_version: &str,
    identity: &CallIdentity,
    runtime: &RuntimeCoordinates,
    events: &mut Vec<Value>,
    validated: &mut Value,
) -> Result<LoadedComponent, ChainRejection> {
    let (engine, engine_id) = match ensure_runtime() {
        Ok(parts) => parts,
        Err(message) => {
            push_event(
                events,
                identity,
                runtime,
                "cwasm_deserialize",
                "cwasm_deserialize_end",
                "error",
                json!({
                    "failure_class":"engine_create_failed",
                    "deserialize_attempted": false,
                    "error_sha256": sha256_hex(message.as_bytes()),
                }),
            );
            return Err(rejection(
                "cwasm_deserialize",
                "engine_create_failed",
                message,
            ));
        }
    };

    let mut deserialize_attempted = false;
    let mut cache_generation = None;
    let mut validation_source = "fresh_verified_bytes".to_string();
    let mut deserialize_time_us = 0u64;
    let component = if let Some(hit) = cache_lookup(&chain.cache_key) {
        cache_generation = Some(hit.validation_generation);
        validation_source = "verified_cache".to_string();
        push_event(
            events,
            identity,
            runtime,
            "cache_validate",
            "cache_validate_hit",
            "ok",
            json!({
                "cache_key": chain.cache_key,
                "cache_hit": true,
                "cache_generation": hit.validation_generation,
                "cache_byte_validation_token": hit.byte_validation_token,
                "current_validation_generation": chain.validation_generation,
                "current_byte_validation_token": chain.byte_validation_token,
            }),
        );
        object_insert(validated, "deserialize_attempted", json!(false));
        hit.component
    } else {
        push_event(
            events,
            identity,
            runtime,
            "cache_validate",
            "cache_validate_miss",
            "ok",
            json!({
                "cache_key": chain.cache_key,
                "cache_hit": false,
                "current_validation_generation": chain.validation_generation,
            }),
        );
        push_event(
            events,
            identity,
            runtime,
            "cwasm_deserialize",
            "cwasm_deserialize_begin",
            "ok",
            json!({
                "byte_validation_token": chain.byte_validation_token,
                "validation_source": validation_source,
            }),
        );
        deserialize_attempted = true;
        object_insert(validated, "deserialize_attempted", json!(true));
        let started = Instant::now();
        // SAFETY: W2 deliberately uses wasmtime precompiled cwasm.  The bytes
        // passed here are the exact catalog-resolved bytes whose sha256 was
        // verified in C and whose exact attestation was verified in D.  Any
        // wasmtime compatibility/format error is returned and treated as a
        // fail-closed rejection; no recovery or fallback compilation occurs.
        let deserialized = unsafe { Component::deserialize(&engine, &chain.build.cwasm_bytes) };
        deserialize_time_us = started.elapsed().as_micros() as u64;
        match deserialized {
            Ok(component) => {
                push_event(
                    events,
                    identity,
                    runtime,
                    "cwasm_deserialize",
                    "cwasm_deserialize_end",
                    "ok",
                    json!({
                        "deserialize_attempted": true,
                        "validation_source": validation_source,
                        "deserialize_time_us": deserialize_time_us,
                        "byte_validation_token": chain.byte_validation_token,
                    }),
                );
                component
            }
            Err(error) => {
                let error_text = format!("{error:#}");
                push_event(
                    events,
                    identity,
                    runtime,
                    "cwasm_deserialize",
                    "cwasm_deserialize_end",
                    "error",
                    json!({
                        "failure_class":"cwasm_deserialize_failed",
                        "deserialize_attempted": true,
                        "validation_source": validation_source,
                        "deserializer_error_class":"wasmtime_error",
                        "error_sha256": sha256_hex(error_text.as_bytes()),
                        "byte_validation_token": chain.byte_validation_token,
                    }),
                );
                return Err(rejection(
                    "cwasm_deserialize",
                    "cwasm_deserialize_failed",
                    "wasmtime fail-closed cwasm deserialization returned an error",
                ));
            }
        }
    };

    object_insert(validated, "cache_hit", json!(!deserialize_attempted));
    object_insert(validated, "cache_generation", json!(cache_generation));
    object_insert(validated, "validation_source", json!(validation_source));
    object_insert(validated, "engine_id", json!(engine_id));

    push_event(
        events,
        identity,
        runtime,
        "abi_validate",
        "abi_validate_begin",
        "ok",
        json!({
            "abi_version_expected": SPIKE_ABI_VERSION,
            "abi_version_actual": abi_version,
        }),
    );
    let abi_report = validate_abi(&engine, &component, abi_version);
    object_insert(
        validated,
        "abi_import_count",
        json!(abi_report.import_count),
    );
    object_insert(
        validated,
        "abi_export_count",
        json!(abi_report.export_count),
    );
    object_insert(
        validated,
        "abi_inventory_digest",
        json!(abi_report.inventory_digest),
    );
    object_insert(
        validated,
        "abi_shape_descriptor_digest",
        json!(abi_report.shape_descriptor_digest),
    );
    object_insert(validated, "abi_version_expected", json!(SPIKE_ABI_VERSION));
    object_insert(validated, "abi_version_actual", json!(abi_version));
    if !abi_report.ok {
        let failure_class = abi_report
            .failure_class
            .clone()
            .unwrap_or_else(|| "abi_invalid".to_string());
        let message = abi_report
            .message
            .clone()
            .unwrap_or_else(|| "closed ABI validation failed".to_string());
        push_event(
            events,
            identity,
            runtime,
            "abi_validate",
            "abi_validate_end",
            "error",
            json!({
                "failure_class": failure_class,
                "import_count": abi_report.import_count,
                "export_count": abi_report.export_count,
                "imports_digest_list": abi_report.imports_digest_list,
                "exports_digest_list": abi_report.exports_digest_list,
                "inventory_digest": abi_report.inventory_digest,
                "shape_descriptor_digest": abi_report.shape_descriptor_digest,
                "abi_version_expected": SPIKE_ABI_VERSION,
                "abi_version_actual": abi_version,
            }),
        );
        return Err(rejection("abi_validate", failure_class, message));
    }
    push_event(
        events,
        identity,
        runtime,
        "abi_validate",
        "abi_validate_end",
        "ok",
        json!({
            "import_count": abi_report.import_count,
            "export_count": abi_report.export_count,
            "imports_digest_list": abi_report.imports_digest_list,
            "exports_digest_list": abi_report.exports_digest_list,
            "inventory_digest": abi_report.inventory_digest,
            "shape_descriptor_digest": abi_report.shape_descriptor_digest,
            "closed_world_comparison": "match",
        }),
    );

    if deserialize_attempted {
        cache_insert(
            &chain.cache_key,
            component.clone(),
            chain.validation_generation,
            chain.byte_validation_token.clone(),
        );
    }

    Ok(LoadedComponent {
        engine,
        engine_id,
        component,
        deserialize_attempted,
        cache_hit: !deserialize_attempted,
        deserialize_time_us,
    })
}

fn clamped_error_preview(text: &str) -> String {
    const LIMIT: usize = 180;
    if text.len() <= LIMIT {
        return text.to_string();
    }
    let mut end = LIMIT;
    while !text.is_char_boundary(end) {
        end -= 1;
    }
    format!("{}...", &text[..end])
}

#[derive(Clone)]
struct TypedErrorInfo {
    code: String,
    detail: Vec<u8>,
    error_sha256: Option<String>,
    error_preview: Option<String>,
    trap_variant: Option<String>,
}

impl TypedErrorInfo {
    fn as_json(&self) -> Value {
        json!({
            "code": self.code,
            "detail_hex": hex_encode(&self.detail),
            "error_sha256": self.error_sha256,
            "error_preview": self.error_preview,
            "trap_variant": self.trap_variant,
        })
    }
}

fn typed_error_from_wasm(error: &wasmtime::Error) -> TypedErrorInfo {
    let error_text = format!("{error:#}");
    let lowered = error_text.to_ascii_lowercase();
    let trap_variant = error
        .downcast_ref::<wasmtime::Trap>()
        .map(|trap| format!("{trap:?}"));
    let root_is_trap = error.root_cause().is::<wasmtime::Trap>();
    let code = if lowered.contains("fuel") {
        "budget_exhausted"
    } else if (lowered.contains("memory") || lowered.contains("table"))
        && (lowered.contains("limit") || lowered.contains("maximum") || lowered.contains("grow"))
    {
        "capacity_denied"
    } else if root_is_trap || trap_variant.is_some() {
        "guest_trap"
    } else {
        "guest_trap"
    };
    let error_hash = sha256_hex(error_text.as_bytes());
    let detail = format!(
        "stage=typed-call;class={code};trap_variant={};error_sha256={error_hash}",
        trap_variant.clone().unwrap_or_else(|| "none".to_string())
    )
    .into_bytes();
    TypedErrorInfo {
        code: code.to_string(),
        detail,
        error_sha256: Some(error_hash),
        error_preview: Some(clamped_error_preview(&error_text)),
        trap_variant,
    }
}

struct GuestExecution {
    guest_entered: bool,
    pre_guest_failure: Option<(String, String, String)>,
    output: Option<Vec<u8>>,
    typed_error: Option<TypedErrorInfo>,
    fuel_consumed: Option<u64>,
    budget_usage: Value,
    store_id: u64,
    instance_id: Option<u64>,
}

fn budget_usage_json(
    input_len: usize,
    output_len: usize,
    serialization_bytes: usize,
    fuel_consumed: Option<u64>,
    compile_time_us: u64,
    instantiate_us: u64,
    wall_clock_elapsed_us: u64,
    memory_growing_calls: usize,
    table_growing_calls: usize,
    max_memory_desired: usize,
    max_table_desired: usize,
) -> Value {
    json!({
        "schema_version": "w2-budget-usage-spike-v1",
        "wall_clock_elapsed_us": wall_clock_elapsed_us,
        "fuel_consumed": fuel_consumed,
        "guest_memory_max_desired_bytes": max_memory_desired,
        "table_max_desired_entries": max_table_desired,
        "host_sql_time_us": 0,
        "host_sql_rows": 0,
        "host_sql_bytes": 0,
        "input_bytes": input_len,
        "output_bytes": output_len,
        "compile_time_us": compile_time_us,
        "instantiation_time_us": instantiate_us,
        "serialization_bytes": serialization_bytes,
        "max_nesting_depth_used": 0,
        "memory_growing_calls": memory_growing_calls,
        "table_growing_calls": table_growing_calls,
        "note": "spike usage projection; host SQL is impossible under zero imports and wall-clock enforcement is not claimed",
    })
}

fn limiter_snapshot(store: &Store<HostState>) -> (usize, usize, usize, usize) {
    let data = store.data();
    (
        data.limiter.memory_growing_calls,
        data.limiter.table_growing_calls,
        data.limiter.max_memory_desired,
        data.limiter.max_table_desired,
    )
}

/// wasmtime 44 component Instance and typed function handles are Copy handles
/// owned by their Store.  This helper makes retirement of those lightweight
/// handles explicit without pretending that it is independent instance
/// deallocation; the subsequent Store drop is what reclaims store-owned state.
fn release_store_owned_copy_handle<T: Copy>(handle: T) {
    let _ = handle;
}

fn execute_guest_fresh(
    loaded: &LoadedComponent,
    input: &[u8],
    budget: &BudgetLimits,
    identity: &CallIdentity,
    runtime: &RuntimeCoordinates,
    chain: &ValidatedChain,
    events: &mut Vec<Value>,
) -> GuestExecution {
    let wall_started = Instant::now();
    let store_id = NEXT_STORE_ID.fetch_add(1, Ordering::SeqCst);
    push_event(
        events,
        identity,
        runtime,
        "store_create",
        "store_create_begin",
        "ok",
        json!({
            "store_id": store_id,
            "cache_key": chain.cache_key,
            "cwasm_digest": chain.build.actual_cwasm_digest,
            "engine_id": loaded.engine_id,
        }),
    );
    let mut store = Store::new(
        &loaded.engine,
        HostState {
            limiter: AuditLimiter::new(budget.guest_memory_limit, budget.table_limit),
        },
    );
    store.limiter(|state| &mut state.limiter);
    if let Err(error) = store.set_fuel(budget.fuel_limit) {
        let message = format!("unable to install mandatory finite fuel budget: {error:#}");
        push_event(
            events,
            identity,
            runtime,
            "store_create",
            "store_create_end",
            "error",
            json!({
                "store_id": store_id,
                "failure_class":"fuel_install_failed",
                "error_sha256": sha256_hex(message.as_bytes()),
            }),
        );
        push_event(
            events,
            identity,
            runtime,
            "store_drop",
            "store_drop_begin",
            "ok",
            json!({"store_id": store_id}),
        );
        let snapshot = limiter_snapshot(&store);
        drop(store);
        push_event(
            events,
            identity,
            runtime,
            "store_drop",
            "store_drop_end",
            "ok",
            json!({"store_id": store_id}),
        );
        return GuestExecution {
            guest_entered: false,
            pre_guest_failure: Some((
                "store_create".to_string(),
                "fuel_install_failed".to_string(),
                message,
            )),
            output: None,
            typed_error: None,
            fuel_consumed: None,
            budget_usage: budget_usage_json(
                input.len(),
                0,
                0,
                None,
                0,
                0,
                wall_started.elapsed().as_micros() as u64,
                snapshot.0,
                snapshot.1,
                snapshot.2,
                snapshot.3,
            ),
            store_id,
            instance_id: None,
        };
    }
    push_event(
        events,
        identity,
        runtime,
        "store_create",
        "store_create_end",
        "ok",
        json!({
            "store_id": store_id,
            "fuel_limit": budget.fuel_limit,
            "guest_memory_limit": budget.guest_memory_limit,
            "table_limit": budget.table_limit,
        }),
    );

    let instance_id = NEXT_INSTANCE_ID.fetch_add(1, Ordering::SeqCst);
    push_event(
        events,
        identity,
        runtime,
        "instance_create",
        "instance_create_begin",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
        }),
    );
    let linker = Linker::<HostState>::new(&loaded.engine);
    let instantiate_started = Instant::now();
    let instance_result = linker.instantiate(&mut store, &loaded.component);
    let instantiate_us = instantiate_started.elapsed().as_micros() as u64;
    let instance = match instance_result {
        Ok(instance) => instance,
        Err(error) => {
            let error_text = format!("{error:#}");
            push_event(
                events,
                identity,
                runtime,
                "instance_create",
                "instance_create_end",
                "error",
                json!({
                    "store_id": store_id,
                    "instance_id": instance_id,
                    "failure_class":"instantiate_failed",
                    "error_sha256": sha256_hex(error_text.as_bytes()),
                    "instantiation_time_us": instantiate_us,
                }),
            );
            let fuel_after = store.get_fuel().ok();
            let fuel_consumed =
                fuel_after.map(|remaining| budget.fuel_limit.saturating_sub(remaining));
            let snapshot = limiter_snapshot(&store);
            push_event(
                events,
                identity,
                runtime,
                "store_drop",
                "store_drop_begin",
                "ok",
                json!({"store_id": store_id}),
            );
            drop(store);
            push_event(
                events,
                identity,
                runtime,
                "store_drop",
                "store_drop_end",
                "ok",
                json!({"store_id": store_id}),
            );
            let elapsed = wall_started.elapsed().as_micros() as u64;
            return GuestExecution {
                guest_entered: false,
                pre_guest_failure: Some((
                    "instance_create".to_string(),
                    "instantiate_failed".to_string(),
                    "zero-import component instantiation failed before guest entry".to_string(),
                )),
                output: None,
                typed_error: None,
                fuel_consumed,
                budget_usage: budget_usage_json(
                    input.len(),
                    0,
                    0,
                    fuel_consumed,
                    loaded.deserialize_time_us,
                    instantiate_us,
                    elapsed,
                    snapshot.0,
                    snapshot.1,
                    snapshot.2,
                    snapshot.3,
                ),
                store_id,
                instance_id: Some(instance_id),
            };
        }
    };
    push_event(
        events,
        identity,
        runtime,
        "instance_create",
        "instance_create_end",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "instantiation_time_us": instantiate_us,
        }),
    );

    push_event(
        events,
        identity,
        runtime,
        "step_export_bind",
        "step_export_bind_begin",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
        }),
    );
    let step_result = instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "step");
    let step = match step_result {
        Ok(step) => {
            push_event(
                events,
                identity,
                runtime,
                "step_export_bind",
                "step_export_bind_end",
                "ok",
                json!({
                    "store_id": store_id,
                    "instance_id": instance_id,
                }),
            );
            step
        }
        Err(error) => {
            let error_text = format!("{error:#}");
            push_event(
                events,
                identity,
                runtime,
                "step_export_bind",
                "step_export_bind_end",
                "error",
                json!({
                    "store_id": store_id,
                    "instance_id": instance_id,
                    "failure_class":"step_export_bind_failed",
                    "error_sha256": sha256_hex(error_text.as_bytes()),
                }),
            );
            let fuel_after = store.get_fuel().ok();
            let fuel_consumed =
                fuel_after.map(|remaining| budget.fuel_limit.saturating_sub(remaining));
            let snapshot = limiter_snapshot(&store);
            push_event(
                events,
                identity,
                runtime,
                "instance_drop",
                "instance_drop_begin",
                "ok",
                json!({
                    "store_id": store_id,
                    "instance_id": instance_id,
                    "teardown_model": "wasmtime-store-owned",
                    "drop_semantics":"wasmtime_component_instance_copy_handle_release; state reclamation is store-owned",
                }),
            );
            release_store_owned_copy_handle(instance);
            push_event(
                events,
                identity,
                runtime,
                "store_drop",
                "store_drop_begin",
                "ok",
                json!({
                    "store_id": store_id,
                    "teardown_model": "wasmtime-store-owned",
                }),
            );
            drop(store);
            push_event(
                events,
                identity,
                runtime,
                "instance_drop",
                "instance_drop_end",
                "ok",
                json!({
                    "store_id": store_id,
                    "instance_id": instance_id,
                    "teardown_model": "wasmtime-store-owned",
                }),
            );
            push_event(
                events,
                identity,
                runtime,
                "store_drop",
                "store_drop_end",
                "ok",
                json!({
                    "store_id": store_id,
                    "teardown_model": "wasmtime-store-owned",
                    "store_owned_instance_state_reclaimed": true,
                }),
            );
            let elapsed = wall_started.elapsed().as_micros() as u64;
            return GuestExecution {
                guest_entered: false,
                pre_guest_failure: Some((
                    "step_export_bind".to_string(),
                    "step_export_bind_failed".to_string(),
                    "validated step export could not be bound before guest entry".to_string(),
                )),
                output: None,
                typed_error: None,
                fuel_consumed,
                budget_usage: budget_usage_json(
                    input.len(),
                    0,
                    0,
                    fuel_consumed,
                    loaded.deserialize_time_us,
                    instantiate_us,
                    elapsed,
                    snapshot.0,
                    snapshot.1,
                    snapshot.2,
                    snapshot.3,
                ),
                store_id,
                instance_id: Some(instance_id),
            };
        }
    };

    push_event(
        events,
        identity,
        runtime,
        "guest_call",
        "guest_enter",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "cache_key": chain.cache_key,
            "cwasm_digest": chain.build.actual_cwasm_digest,
        }),
    );
    let call_started = Instant::now();
    let call_result = step.call(&mut store, (input.to_vec(),));
    let call_us = call_started.elapsed().as_micros() as u64;
    let fuel_after = store.get_fuel().ok();
    let fuel_consumed = fuel_after.map(|remaining| budget.fuel_limit.saturating_sub(remaining));

    let (call_output, mut typed_error, exit_result, trap_info) = match call_result {
        Ok((output,)) => (Some(output), None, "ok", None),
        Err(error) => {
            let typed = typed_error_from_wasm(&error);
            let trap_info = typed.trap_variant.clone();
            (
                None,
                Some(typed),
                if trap_info.is_some() { "trap" } else { "error" },
                trap_info,
            )
        }
    };
    push_event(
        events,
        identity,
        runtime,
        "guest_call",
        "guest_exit",
        exit_result,
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "call_time_us": call_us,
            "fuel_before": budget.fuel_limit,
            "fuel_after": fuel_after,
            "fuel_consumed": fuel_consumed,
        }),
    );
    if let Some(trap_variant) = trap_info {
        push_event(
            events,
            identity,
            runtime,
            "guest_call",
            "trap_observed",
            "trap",
            json!({
                "store_id": store_id,
                "instance_id": instance_id,
                "trap_variant": trap_variant,
            }),
        );
    }

    if let Some(output) = &call_output {
        if output.len() as u64 > budget.output_bytes_limit {
            let detail = format!(
                "class=output_bytes_budget_exceeded;output_len={};limit={}",
                output.len(),
                budget.output_bytes_limit
            )
            .into_bytes();
            typed_error = Some(TypedErrorInfo {
                code: "capacity_denied".to_string(),
                detail,
                error_sha256: None,
                error_preview: Some("guest output exceeded output_bytes_limit".to_string()),
                trap_variant: None,
            });
        }
    }
    let produced_output_len = call_output.as_ref().map_or(0, Vec::len);
    let final_output = if typed_error.is_some() {
        None
    } else {
        call_output
    };

    let snapshot = limiter_snapshot(&store);
    push_event(
        events,
        identity,
        runtime,
        "instance_drop",
        "instance_drop_begin",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "teardown_model": "wasmtime-store-owned",
            "drop_semantics":"wasmtime_component_instance_copy_handle_release; state reclamation is store-owned",
        }),
    );
    release_store_owned_copy_handle(step);
    release_store_owned_copy_handle(instance);
    push_event(
        events,
        identity,
        runtime,
        "store_drop",
        "store_drop_begin",
        "ok",
        json!({
            "store_id": store_id,
            "teardown_model": "wasmtime-store-owned",
        }),
    );
    drop(store);
    push_event(
        events,
        identity,
        runtime,
        "instance_drop",
        "instance_drop_end",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "teardown_model": "wasmtime-store-owned",
        }),
    );
    push_event(
        events,
        identity,
        runtime,
        "store_drop",
        "store_drop_end",
        "ok",
        json!({
            "store_id": store_id,
            "teardown_model": "wasmtime-store-owned",
            "store_owned_instance_state_reclaimed": true,
        }),
    );
    let elapsed = wall_started.elapsed().as_micros() as u64;
    let usage = budget_usage_json(
        input.len(),
        produced_output_len,
        0,
        fuel_consumed,
        loaded.deserialize_time_us,
        instantiate_us,
        elapsed,
        snapshot.0,
        snapshot.1,
        snapshot.2,
        snapshot.3,
    );

    GuestExecution {
        guest_entered: true,
        pre_guest_failure: None,
        output: final_output,
        typed_error,
        fuel_consumed,
        budget_usage: usage,
        store_id,
        instance_id: Some(instance_id),
    }
}

fn write_receipt(
    chain: &ValidatedChain,
    abi_version: &str,
    execution_id: &str,
    attempt: i32,
    input_hash: &str,
    output_hash: &str,
    fuel_consumed: u64,
    budget_usage: &Value,
) -> Result<Value, String> {
    let budget_text = canonical_json(budget_usage);
    if budget_text.len() > 1024 {
        return Err(format!(
            "budget_usage canonical JSON length {} exceeds receipt cap 1024",
            budget_text.len()
        ));
    }
    let precheck_sql = format!(
        "SELECT 1 FROM pgagent_wasm.step_receipt WHERE execution_id = {}::uuid AND attempt = {}",
        quote_literal(execution_id),
        attempt
    );
    let insert_sql = format!(
        "INSERT INTO pgagent_wasm.step_receipt (artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest, approval_id, build_attestation_id, abi_version, execution_id, attempt, input_hash, output_hash, output_commitment_contract, fuel_consumed, budget_usage) VALUES ({}, {}, {}, {}, {}, {}::uuid, {}::uuid, {}, {}::uuid, {}, {}, {}, {}, {}, {}::jsonb) RETURNING execution_id::text, attempt",
        quote_literal(&chain.artifact.artifact_digest),
        quote_literal(&chain.artifact.actual_source_digest),
        quote_literal(&chain.build.actual_cwasm_digest),
        quote_literal(&chain.build.engine_fingerprint),
        quote_literal(&chain.build.compiler_options_digest),
        quote_literal(&chain.approval.approval_id),
        quote_literal(&chain.attestation.attestation_id),
        quote_literal(abi_version),
        quote_literal(execution_id),
        attempt,
        quote_literal(input_hash),
        quote_literal(output_hash),
        quote_literal(OUTPUT_COMMITMENT_CONTRACT),
        fuel_consumed,
        quote_literal(&budget_text)
    );
    let result: Result<Value, pgrx::spi::SpiError> = Spi::connect_mut(|client| {
        let existing = client.select(precheck_sql.as_str(), Some(1), &[])?;
        if existing.len() != 0 {
            return Ok(json!({
                "receipt_inserted": false,
                "receipt_write_error": "duplicate_execution_attempt_pk_precheck",
                "execution_id": execution_id,
                "attempt": attempt,
            }));
        }
        let inserted = client.update(insert_sql.as_str(), Some(1), &[])?;
        Ok(json!({
            "receipt_inserted": inserted.len() == 1,
            "receipt_row_count": inserted.len(),
            "execution_id": execution_id,
            "attempt": attempt,
            "artifact_digest": chain.artifact.artifact_digest,
            "source_digest": chain.artifact.actual_source_digest,
            "cwasm_digest": chain.build.actual_cwasm_digest,
            "engine_fingerprint": chain.build.engine_fingerprint,
            "compiler_options_digest": chain.build.compiler_options_digest,
            "approval_id": chain.approval.approval_id,
            "build_attestation_id": chain.attestation.attestation_id,
            "abi_version": abi_version,
            "input_hash": input_hash,
            "output_hash": output_hash,
            "output_commitment_contract": OUTPUT_COMMITMENT_CONTRACT,
            "fuel_consumed": fuel_consumed,
            "budget_usage_octets": budget_text.len(),
        }))
    });
    let value = result.map_err(|error| format!("receipt SPI write failed: {error}"))?;
    if value.get("receipt_inserted").and_then(Value::as_bool) != Some(true) {
        let detail = value
            .get("receipt_write_error")
            .and_then(Value::as_str)
            .unwrap_or("insert returning count was not exactly one");
        return Err(format!(
            "receipt insert did not produce exactly one row: {detail}"
        ));
    }
    Ok(value)
}

fn initial_validated(runtime: &RuntimeCoordinates, artifact_digest: &str) -> Value {
    json!({
        "artifact_digest_requested": artifact_digest,
        "runtime_engine_fingerprint": runtime.engine_fingerprint,
        "runtime_compiler_options_digest": runtime.compiler_options_digest,
        "runtime_manifest_digest": runtime.manifest_digest,
        "runtime_manifest_label": runtime.label,
        "production_canonical_fingerprint_status": runtime.production_status,
        "cache_key": Value::Null,
        "cache_hit": false,
        "cache_generation": Value::Null,
        "validation_generation": Value::Null,
        "byte_validation_token": Value::Null,
    })
}

fn execute_step_impl(
    artifact_digest: String,
    execution_id: String,
    attempt: i32,
    step_label: String,
    abi_version: String,
    input: Vec<u8>,
    budget_context: Value,
) -> Value {
    let identity = CallIdentity::new(&artifact_digest, &execution_id, attempt, &step_label);
    let runtime = match runtime_manifest::runtime_coordinates() {
        Ok(runtime) => runtime,
        Err(message) => {
            let mut events = Vec::new();
            let fallback_runtime = RuntimeCoordinates {
                engine_fingerprint: "0".repeat(64),
                compiler_options_digest: "0".repeat(64),
                manifest_digest: "0".repeat(64),
                label: "runtime-manifest-invalid".to_string(),
                production_status: "missing".to_string(),
            };
            push_event(
                &mut events,
                &identity,
                &fallback_runtime,
                "admission",
                "admission_end",
                "error",
                json!({
                    "failure_class":"runtime_manifest_invalid",
                    "error_sha256": sha256_hex(message.as_bytes()),
                }),
            );
            return compose_result(
                RESULT_SCHEMA_VERSION,
                "host_error",
                Some("admission"),
                Some("runtime_manifest_invalid"),
                Some(message),
                &identity,
                initial_validated(&fallback_runtime, &artifact_digest),
                events,
                false,
                false,
                None,
                None,
                None,
                Value::Null,
                None,
            );
        }
    };
    let mut events = Vec::new();
    let mut validated = initial_validated(&runtime, &artifact_digest);
    push_event(
        &mut events,
        &identity,
        &runtime,
        "admission",
        "admission_begin",
        "ok",
        json!({
            "budget_required_field_count": 13,
            "capability_count": 0,
        }),
    );
    let admission = match validate_admission(
        &artifact_digest,
        &execution_id,
        attempt,
        &abi_version,
        &input,
        &budget_context,
    ) {
        Ok(admission) => admission,
        Err((class, message)) => {
            push_event(
                &mut events,
                &identity,
                &runtime,
                "admission",
                "admission_end",
                "error",
                json!({
                    "failure_class": class,
                    "error_sha256": sha256_hex(message.as_bytes()),
                }),
            );
            return compose_result(
                RESULT_SCHEMA_VERSION,
                "admission_reject",
                Some("admission"),
                Some(&class),
                Some(message),
                &identity,
                validated,
                events,
                false,
                false,
                None,
                None,
                None,
                Value::Null,
                None,
            );
        }
    };
    let caller = fetch_caller_context();
    push_event(
        &mut events,
        &identity,
        &runtime,
        "admission",
        "admission_end",
        "ok",
        json!({
            "budget_required_field_count": 13,
            "fuel_limit": admission.budget.fuel_limit,
            "fuel_finite": true,
            "input_bytes": input.len(),
            "capability_count": 0,
        }),
    );
    object_insert(
        &mut validated,
        "execution_id_normalized",
        json!(admission.normalized_execution_id),
    );
    object_insert(
        &mut validated,
        "budget_limits",
        json!({
            "wall_clock_deadline": admission.budget.wall_clock_deadline,
            "wall_clock_deadline_unix_micros": admission.budget.wall_clock_deadline_unix_micros.to_string(),
            "fuel_limit": admission.budget.fuel_limit,
            "guest_memory_limit": admission.budget.guest_memory_limit,
            "table_limit": admission.budget.table_limit,
            "host_sql_time_limit": admission.budget.host_sql_time_limit,
            "host_sql_row_limit": admission.budget.host_sql_row_limit,
            "host_sql_bytes_limit": admission.budget.host_sql_bytes_limit,
            "input_bytes_limit": admission.budget.input_bytes_limit,
            "output_bytes_limit": admission.budget.output_bytes_limit,
            "compile_time_limit": admission.budget.compile_time_limit,
            "instantiation_time_limit": admission.budget.instantiation_time_limit,
            "serialization_bytes_limit": admission.budget.serialization_bytes_limit,
            "max_nesting_depth": admission.budget.max_nesting_depth,
            "enforcement_note": "W2 validates the complete 13-field shape and enforces input/output/fuel/memory/table observable caps; compile/instantiation/wall-clock adversarial enforcement remains W3/missing",
        }),
    );

    let chain = match validate_chain(
        &artifact_digest,
        &identity,
        &runtime,
        &mut events,
        &mut validated,
    ) {
        Ok(chain) => chain,
        Err(error) => {
            return compose_result(
                RESULT_SCHEMA_VERSION,
                "load_rejected",
                Some(error.stage),
                Some(&error.class),
                Some(error.message),
                &identity,
                validated,
                events,
                false,
                false,
                None,
                None,
                None,
                Value::Null,
                caller.as_ref(),
            );
        }
    };

    let loaded = match load_component_after_chain(
        &chain,
        &abi_version,
        &identity,
        &runtime,
        &mut events,
        &mut validated,
    ) {
        Ok(loaded) => loaded,
        Err(error) => {
            let deserialize_attempted = validated
                .get("deserialize_attempted")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            return compose_result(
                RESULT_SCHEMA_VERSION,
                "load_rejected",
                Some(error.stage),
                Some(&error.class),
                Some(error.message),
                &identity,
                validated,
                events,
                deserialize_attempted,
                false,
                None,
                None,
                None,
                Value::Null,
                caller.as_ref(),
            );
        }
    };
    object_insert(
        &mut validated,
        "deserialize_attempted",
        json!(loaded.deserialize_attempted),
    );
    object_insert(&mut validated, "cache_hit", json!(loaded.cache_hit));

    let guest = execute_guest_fresh(
        &loaded,
        &input,
        &admission.budget,
        &identity,
        &runtime,
        &chain,
        &mut events,
    );
    object_insert(&mut validated, "store_id", json!(guest.store_id));
    object_insert(&mut validated, "instance_id", json!(guest.instance_id));

    if !guest.guest_entered {
        let (stage, class, message) = guest.pre_guest_failure.clone().unwrap_or_else(|| {
            (
                "instance_create".to_string(),
                "pre_guest_failure".to_string(),
                "execution stopped before guest entry".to_string(),
            )
        });
        return compose_result(
            RESULT_SCHEMA_VERSION,
            "load_rejected",
            Some(&stage),
            Some(&class),
            Some(message),
            &identity,
            validated,
            events,
            loaded.deserialize_attempted,
            false,
            None,
            None,
            guest.fuel_consumed,
            guest.budget_usage,
            caller.as_ref(),
        );
    }

    let (_input_hash_preimage, input_hash) =
        cbor::input_preimage_and_hash(&chain.artifact.artifact_digest, &abi_version, &input);
    let (output_hash, serialization_bytes, final_output_hex, typed_error_json, status) =
        if let Some(output) = &guest.output {
            let (preimage, hash) = cbor::outcome_preimage_and_hash(output);
            (hash, preimage.len(), Some(hex_encode(output)), None, "ok")
        } else {
            let typed = guest.typed_error.clone().unwrap_or(TypedErrorInfo {
                code: "guest_trap".to_string(),
                detail: b"class=missing_typed_error_detail".to_vec(),
                error_sha256: None,
                error_preview: Some("guest error detail missing".to_string()),
                trap_variant: None,
            });
            let (preimage, hash) = cbor::typed_error_preimage_and_hash(&typed.code, &typed.detail);
            (
                hash,
                preimage.len(),
                None,
                Some(typed.as_json()),
                "typed_error",
            )
        };
    let mut budget_usage = guest.budget_usage.clone();
    object_insert(
        &mut budget_usage,
        "serialization_bytes",
        json!(serialization_bytes),
    );
    object_insert(&mut budget_usage, "output_hash", json!(output_hash));
    object_insert(&mut budget_usage, "input_hash", json!(input_hash));

    let serialization_cap_exceeded =
        serialization_bytes as u64 > admission.budget.serialization_bytes_limit;
    if serialization_cap_exceeded {
        // W3 adversarial semantics are out of scope.  For W2 we expose the
        // violation explicitly but do not pretend that replacing the outcome
        // recursively makes the serialization cost disappear.
        object_insert(
            &mut budget_usage,
            "serialization_bytes_limit_exceeded",
            json!(true),
        );
    } else {
        object_insert(
            &mut budget_usage,
            "serialization_bytes_limit_exceeded",
            json!(false),
        );
    }

    let Some(fuel_consumed) = guest.fuel_consumed else {
        return compose_result(
            RESULT_SCHEMA_VERSION,
            "host_error",
            Some("fuel_accounting"),
            Some("fuel_consumed_unavailable"),
            Some("guest was entered but exact fuel consumption could not be read; no receipt was written".to_string()),
            &identity,
            validated,
            events,
            loaded.deserialize_attempted,
            true,
            final_output_hex,
            typed_error_json,
            None,
            budget_usage,
            caller.as_ref(),
        );
    };

    push_event(
        &mut events,
        &identity,
        &runtime,
        "receipt_write",
        "receipt_write_begin",
        "ok",
        json!({
            "execution_id": admission.normalized_execution_id,
            "attempt": attempt,
            "output_commitment_contract": OUTPUT_COMMITMENT_CONTRACT,
        }),
    );
    let receipt = match write_receipt(
        &chain,
        &abi_version,
        &admission.normalized_execution_id,
        attempt,
        &input_hash,
        &output_hash,
        fuel_consumed,
        &budget_usage,
    ) {
        Ok(receipt) => receipt,
        Err(message) => {
            push_event(
                &mut events,
                &identity,
                &runtime,
                "receipt_write",
                "receipt_write_end",
                "error",
                json!({
                    "receipt_inserted": false,
                    "failure_class": "receipt_write_failed",
                    "error_sha256": sha256_hex(message.as_bytes()),
                    "execution_id": admission.normalized_execution_id,
                    "attempt": attempt,
                }),
            );
            return compose_result(
                RESULT_SCHEMA_VERSION,
                "host_error",
                Some("receipt_write"),
                Some("receipt_write_failed"),
                Some(message),
                &identity,
                validated,
                events,
                loaded.deserialize_attempted,
                true,
                final_output_hex,
                typed_error_json,
                Some(fuel_consumed),
                budget_usage,
                caller.as_ref(),
            );
        }
    };
    push_event(
        &mut events,
        &identity,
        &runtime,
        "receipt_write",
        "receipt_write_end",
        "ok",
        json!({
            "receipt_inserted": receipt.get("receipt_inserted").cloned().unwrap_or(Value::Null),
            "execution_id": admission.normalized_execution_id,
            "attempt": attempt,
        }),
    );

    let mut result = compose_result(
        RESULT_SCHEMA_VERSION,
        status,
        None,
        None,
        None,
        &identity,
        validated,
        events,
        loaded.deserialize_attempted,
        true,
        final_output_hex,
        typed_error_json,
        Some(fuel_consumed),
        budget_usage,
        caller.as_ref(),
    );
    object_insert(&mut result, "input_hash", json!(input_hash));
    object_insert(&mut result, "output_hash", json!(output_hash));
    object_insert(
        &mut result,
        "output_commitment_contract",
        json!(OUTPUT_COMMITMENT_CONTRACT),
    );
    object_insert(&mut result, "receipt", receipt);
    result
}

#[pg_extern]
fn w2_execute_step(
    artifact_digest: String,
    execution_id: String,
    attempt: i32,
    step_label: String,
    abi_version: String,
    input: Vec<u8>,
    budget_context: JsonB,
) -> JsonB {
    JsonB(execute_step_impl(
        artifact_digest,
        execution_id,
        attempt,
        step_label,
        abi_version,
        input,
        budget_context.0,
    ))
}

struct ReuseCallOutput {
    output: Option<Vec<u8>>,
    error: Option<TypedErrorInfo>,
    fuel_after: Option<u64>,
    call_us: u64,
}

fn known_reuse_impl(artifact_digest: String, input1: Vec<u8>, input2: Vec<u8>) -> Value {
    let identity = CallIdentity::new(
        &artifact_digest,
        "00000000-0000-0000-0000-000000000000",
        0,
        "known-reuse-control",
    );
    let runtime = match runtime_manifest::runtime_coordinates() {
        Ok(runtime) => runtime,
        Err(message) => {
            return json!({
                "schema_version": CONTROL_SCHEMA_VERSION,
                "status": "host_error",
                "failure_stage": "runtime_manifest",
                "failure_class": "runtime_manifest_invalid",
                "failure_detail": message,
                "reuse_control": true,
                "candidate_path": false,
                "writes_receipt": false,
                "events": [],
            })
        }
    };
    let mut events = Vec::new();
    let mut validated = initial_validated(&runtime, &artifact_digest);
    if !is_sha256_hex(&artifact_digest) {
        return json!({
            "schema_version": CONTROL_SCHEMA_VERSION,
            "status": "admission_reject",
            "failure_stage": "admission",
            "failure_class": "invalid_artifact_digest_shape",
            "reuse_control": true,
            "candidate_path": false,
            "writes_receipt": false,
            "validated": validated,
            "events": events,
        });
    }
    let chain = match validate_chain(
        &artifact_digest,
        &identity,
        &runtime,
        &mut events,
        &mut validated,
    ) {
        Ok(chain) => chain,
        Err(error) => {
            return compose_result(
                CONTROL_SCHEMA_VERSION,
                "load_rejected",
                Some(error.stage),
                Some(&error.class),
                Some(error.message),
                &identity,
                validated,
                events,
                false,
                false,
                None,
                None,
                None,
                Value::Null,
                None,
            );
        }
    };
    let loaded = match load_component_after_chain(
        &chain,
        SPIKE_ABI_VERSION,
        &identity,
        &runtime,
        &mut events,
        &mut validated,
    ) {
        Ok(loaded) => loaded,
        Err(error) => {
            let deserialize_attempted = validated
                .get("deserialize_attempted")
                .and_then(Value::as_bool)
                .unwrap_or(false);
            return compose_result(
                CONTROL_SCHEMA_VERSION,
                "load_rejected",
                Some(error.stage),
                Some(&error.class),
                Some(error.message),
                &identity,
                validated,
                events,
                deserialize_attempted,
                false,
                None,
                None,
                None,
                Value::Null,
                None,
            );
        }
    };

    let control_budget = BudgetLimits {
        wall_clock_deadline: "control-no-wallclock-claim".to_string(),
        wall_clock_deadline_unix_micros: i128::MAX,
        fuel_limit: CONTROL_FUEL_LIMIT,
        guest_memory_limit: CONTROL_MEMORY_LIMIT,
        table_limit: CONTROL_TABLE_LIMIT,
        host_sql_time_limit: 0,
        host_sql_row_limit: 0,
        host_sql_bytes_limit: 0,
        input_bytes_limit: u64::MAX,
        output_bytes_limit: u64::MAX,
        compile_time_limit: u64::MAX,
        instantiation_time_limit: u64::MAX,
        serialization_bytes_limit: u64::MAX,
        max_nesting_depth: 0,
    };

    let wall_started = Instant::now();
    let store_id = NEXT_STORE_ID.fetch_add(1, Ordering::SeqCst);
    push_event(
        &mut events,
        &identity,
        &runtime,
        "store_create",
        "store_create_begin",
        "ok",
        json!({
            "store_id": store_id,
            "reuse_control": true,
        }),
    );
    let mut store = Store::new(
        &loaded.engine,
        HostState {
            limiter: AuditLimiter::new(
                control_budget.guest_memory_limit,
                control_budget.table_limit,
            ),
        },
    );
    store.limiter(|state| &mut state.limiter);
    let fuel_install = store
        .set_fuel(control_budget.fuel_limit)
        .map_err(|error| format!("{error:#}"));
    push_event(
        &mut events,
        &identity,
        &runtime,
        "store_create",
        "store_create_end",
        if fuel_install.is_ok() { "ok" } else { "error" },
        json!({
            "store_id": store_id,
            "reuse_control": true,
            "fuel_limit": control_budget.fuel_limit,
        }),
    );
    if let Err(error_text) = fuel_install {
        push_event(
            &mut events,
            &identity,
            &runtime,
            "store_drop",
            "store_drop_begin",
            "ok",
            json!({"store_id": store_id}),
        );
        drop(store);
        push_event(
            &mut events,
            &identity,
            &runtime,
            "store_drop",
            "store_drop_end",
            "ok",
            json!({"store_id": store_id}),
        );
        return compose_result(
            CONTROL_SCHEMA_VERSION,
            "host_error",
            Some("store_create"),
            Some("fuel_install_failed"),
            Some(error_text),
            &identity,
            validated,
            events,
            loaded.deserialize_attempted,
            false,
            None,
            None,
            None,
            Value::Null,
            None,
        );
    }

    let instance_id = NEXT_INSTANCE_ID.fetch_add(1, Ordering::SeqCst);
    push_event(
        &mut events,
        &identity,
        &runtime,
        "instance_create",
        "instance_create_begin",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "reuse_control": true,
        }),
    );
    let linker = Linker::<HostState>::new(&loaded.engine);
    let instantiate_started = Instant::now();
    let instance_result = linker.instantiate(&mut store, &loaded.component);
    let instantiate_us = instantiate_started.elapsed().as_micros() as u64;
    let instance = match instance_result {
        Ok(instance) => instance,
        Err(error) => {
            let error_text = format!("{error:#}");
            push_event(
                &mut events,
                &identity,
                &runtime,
                "instance_create",
                "instance_create_end",
                "error",
                json!({
                    "store_id": store_id,
                    "instance_id": instance_id,
                    "failure_class":"instantiate_failed",
                    "error_sha256": sha256_hex(error_text.as_bytes()),
                    "reuse_control": true,
                }),
            );
            push_event(
                &mut events,
                &identity,
                &runtime,
                "store_drop",
                "store_drop_begin",
                "ok",
                json!({"store_id": store_id}),
            );
            drop(store);
            push_event(
                &mut events,
                &identity,
                &runtime,
                "store_drop",
                "store_drop_end",
                "ok",
                json!({"store_id": store_id}),
            );
            return compose_result(
                CONTROL_SCHEMA_VERSION,
                "load_rejected",
                Some("instance_create"),
                Some("instantiate_failed"),
                Some("known-reuse control instantiation failed".to_string()),
                &identity,
                validated,
                events,
                loaded.deserialize_attempted,
                false,
                None,
                None,
                None,
                Value::Null,
                None,
            );
        }
    };
    push_event(
        &mut events,
        &identity,
        &runtime,
        "instance_create",
        "instance_create_end",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "instantiation_time_us": instantiate_us,
            "reuse_control": true,
        }),
    );
    let step = match instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "step") {
        Ok(step) => step,
        Err(error) => {
            let error_text = format!("{error:#}");
            push_event(
                &mut events,
                &identity,
                &runtime,
                "step_export_bind",
                "step_export_bind_end",
                "error",
                json!({
                    "store_id": store_id,
                    "instance_id": instance_id,
                    "error_sha256": sha256_hex(error_text.as_bytes()),
                    "reuse_control": true,
                }),
            );
            push_event(
                &mut events,
                &identity,
                &runtime,
                "instance_drop",
                "instance_drop_begin",
                "ok",
                json!({"store_id": store_id, "instance_id": instance_id, "reuse_control": true, "teardown_model": "wasmtime-store-owned"}),
            );
            release_store_owned_copy_handle(instance);
            push_event(
                &mut events,
                &identity,
                &runtime,
                "store_drop",
                "store_drop_begin",
                "ok",
                json!({"store_id": store_id, "reuse_control": true, "teardown_model": "wasmtime-store-owned"}),
            );
            drop(store);
            push_event(
                &mut events,
                &identity,
                &runtime,
                "instance_drop",
                "instance_drop_end",
                "ok",
                json!({"store_id": store_id, "instance_id": instance_id, "reuse_control": true, "teardown_model": "wasmtime-store-owned"}),
            );
            push_event(
                &mut events,
                &identity,
                &runtime,
                "store_drop",
                "store_drop_end",
                "ok",
                json!({"store_id": store_id, "reuse_control": true, "teardown_model": "wasmtime-store-owned"}),
            );
            return compose_result(
                CONTROL_SCHEMA_VERSION,
                "load_rejected",
                Some("step_export_bind"),
                Some("step_export_bind_failed"),
                Some("known-reuse control step export bind failed".to_string()),
                &identity,
                validated,
                events,
                loaded.deserialize_attempted,
                false,
                None,
                None,
                None,
                Value::Null,
                None,
            );
        }
    };

    let mut calls = Vec::new();
    for (call_index, input) in [(1usize, input1.as_slice()), (2usize, input2.as_slice())] {
        push_event(
            &mut events,
            &identity,
            &runtime,
            "guest_call",
            "guest_enter",
            "ok",
            json!({
                "store_id": store_id,
                "instance_id": instance_id,
                "reuse_control": true,
                "reuse_flag": true,
                "control_call_index": call_index,
            }),
        );
        let started = Instant::now();
        let result = step.call(&mut store, (input.to_vec(),));
        let call_us = started.elapsed().as_micros() as u64;
        let fuel_after = store.get_fuel().ok();
        let (output, error, result_tag) = match result {
            Ok((output,)) => (Some(output), None, "ok"),
            Err(error) => {
                let typed = typed_error_from_wasm(&error);
                (None, Some(typed), "trap")
            }
        };
        push_event(
            &mut events,
            &identity,
            &runtime,
            "guest_call",
            "guest_exit",
            result_tag,
            json!({
                "store_id": store_id,
                "instance_id": instance_id,
                "reuse_control": true,
                "reuse_flag": true,
                "control_call_index": call_index,
                "fuel_after": fuel_after,
                "call_time_us": call_us,
            }),
        );
        calls.push(ReuseCallOutput {
            output,
            error,
            fuel_after,
            call_us,
        });
    }

    push_event(
        &mut events,
        &identity,
        &runtime,
        "instance_drop",
        "instance_drop_begin",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "reuse_control": true,
            "teardown_model": "wasmtime-store-owned",
            "drop_semantics":"wasmtime_component_instance_copy_handle_release; state reclamation is store-owned",
        }),
    );
    release_store_owned_copy_handle(step);
    release_store_owned_copy_handle(instance);
    push_event(
        &mut events,
        &identity,
        &runtime,
        "store_drop",
        "store_drop_begin",
        "ok",
        json!({"store_id": store_id, "reuse_control": true, "teardown_model": "wasmtime-store-owned"}),
    );
    drop(store);
    push_event(
        &mut events,
        &identity,
        &runtime,
        "instance_drop",
        "instance_drop_end",
        "ok",
        json!({
            "store_id": store_id,
            "instance_id": instance_id,
            "reuse_control": true,
            "teardown_model": "wasmtime-store-owned",
        }),
    );
    push_event(
        &mut events,
        &identity,
        &runtime,
        "store_drop",
        "store_drop_end",
        "ok",
        json!({
            "store_id": store_id,
            "reuse_control": true,
            "teardown_model": "wasmtime-store-owned",
            "store_owned_instance_state_reclaimed": true,
        }),
    );

    let first = calls.remove(0);
    let second = calls.remove(0);
    let mut result = json!({
        "schema_version": CONTROL_SCHEMA_VERSION,
        "status": "ok",
        "reuse_control": true,
        "reuse_flag": true,
        "candidate_path": false,
        "writes_receipt": false,
        "receipt_write_attempted": false,
        "store_id": store_id,
        "instance_id": instance_id,
        "output1_hex": first.output.as_ref().map(|output| hex_encode(output)),
        "output2_hex": second.output.as_ref().map(|output| hex_encode(output)),
        "call1": {
            "output_hex": first.output.as_ref().map(|output| hex_encode(output)),
            "typed_error": first.error.as_ref().map(TypedErrorInfo::as_json),
            "fuel_after": first.fuel_after,
            "call_time_us": first.call_us,
        },
        "call2": {
            "output_hex": second.output.as_ref().map(|output| hex_encode(output)),
            "typed_error": second.error.as_ref().map(TypedErrorInfo::as_json),
            "fuel_after": second.fuel_after,
            "call_time_us": second.call_us,
        },
        "validated": validated,
        "control_note": "deliberately reuses one Store/Instance for two calls solely as probe sensitivity control; never used by w2_execute_step candidate path",
        "wall_clock_elapsed_us": wall_started.elapsed().as_micros() as u64,
        "events": events,
    });
    object_insert(
        &mut result,
        "deserialize_attempted",
        json!(loaded.deserialize_attempted),
    );
    object_insert(&mut result, "guest_entered", json!(true));
    result
}

#[pg_extern]
fn w2_known_reuse_control(artifact_digest: String, input1: Vec<u8>, input2: Vec<u8>) -> JsonB {
    JsonB(known_reuse_impl(artifact_digest, input1, input2))
}
