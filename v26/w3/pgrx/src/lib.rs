use pgrx::pg_sys;
use pgrx::pg_sys::errcodes::PgSqlErrorCode;
use pgrx::pg_sys::panic::CaughtError;
use pgrx::prelude::*;
use pgrx::{spi::quote_literal, JsonB};
use serde_json::{json, Map, Value};
use sha2::{Digest, Sha256};
use std::ffi::CString;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Mutex, MutexGuard};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use wasmtime::component::types::{ComponentItem, Type};
use wasmtime::component::{Component, Linker};
use wasmtime::{Config, Engine, ResourceLimiter, Store, StoreLimits, StoreLimitsBuilder, UpdateDeadline};

::pgrx::pg_module_magic!(name, version);

const ABI_VERSION: &str = "w3-pgagent-fiber-step-v1";
const RESULT_SCHEMA: &str = "w3-execute-step-result-v1";
const EVENT_RING_CAPACITY: usize = 4096;

static EVENT_SEQ: AtomicU64 = AtomicU64::new(1);
static STORE_SEQ: AtomicU64 = AtomicU64::new(1);
static INSTANCE_SEQ: AtomicU64 = AtomicU64::new(1);
static EVENT_DROPPED: AtomicU64 = AtomicU64::new(0);
static ACTIVE_CALLS: AtomicU64 = AtomicU64::new(0);
static LAST_STORE: AtomicU64 = AtomicU64::new(0);
static LAST_INSTANCE: AtomicU64 = AtomicU64::new(0);
static EVENT_RING: Mutex<Vec<Value>> = Mutex::new(Vec::new());
static ENGINE: Mutex<Option<Engine>> = Mutex::new(None);
static TICKER_STARTED: AtomicBool = AtomicBool::new(false);
static TICKER_TICKS: AtomicU64 = AtomicU64::new(0);
static TICKER_SIGNAL_MASK_RC: AtomicU64 = AtomicU64::new(u64::MAX);

fn lock_unpoison<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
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

fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    hex_encode(&hasher.finalize())
}

fn hex_encode(bytes: &[u8]) -> String {
    const HEX: &[u8; 16] = b"0123456789abcdef";
    let mut out = String::with_capacity(bytes.len() * 2);
    for byte in bytes {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 15) as usize] as char);
    }
    out
}

fn error_preview(error: &str) -> String {
    let compact = error.split_whitespace().collect::<Vec<_>>().join(" ");
    compact.chars().take(500).collect()
}

#[allow(clippy::too_many_arguments)]
fn push_event(
    event: &str,
    execution_id: &str,
    attempt: i32,
    step_label: &str,
    artifact_digest: &str,
    store_id: Option<u64>,
    instance_id: Option<u64>,
    stage: Option<&str>,
    details: Value,
) -> u64 {
    let seq = EVENT_SEQ.fetch_add(1, Ordering::SeqCst);
    let value = json!({
        "event_seq": seq,
        "event": event,
        "at_unix_ms": unix_ms(),
        "backend_pid": backend_pid(),
        "execution_id": execution_id,
        "attempt": attempt,
        "step_label": step_label,
        "artifact_digest": artifact_digest,
        "store_id": store_id,
        "instance_id": instance_id,
        "stage": stage,
        "details": details,
    });
    let mut ring = lock_unpoison(&EVENT_RING);
    if ring.len() >= EVENT_RING_CAPACITY {
        ring.remove(0);
        EVENT_DROPPED.fetch_add(1, Ordering::SeqCst);
    }
    ring.push(value);
    seq
}

fn take_events() -> Vec<Value> {
    std::mem::take(&mut *lock_unpoison(&EVENT_RING))
}

fn ring_snapshot() -> (usize, usize, u64) {
    let ring = lock_unpoison(&EVENT_RING);
    (ring.len(), EVENT_RING_CAPACITY, EVENT_DROPPED.load(Ordering::SeqCst))
}

fn block_all_signals_at_thread_start() -> i32 {
    unsafe {
        let mut set: libc::sigset_t = std::mem::zeroed();
        libc::sigfillset(&mut set);
        libc::pthread_sigmask(libc::SIG_BLOCK, &set, std::ptr::null_mut())
    }
}

fn start_spike_epoch_ticker(engine: &Engine) {
    if TICKER_STARTED.swap(true, Ordering::SeqCst) {
        return;
    }
    let ticker_engine = engine.clone();
    thread::Builder::new()
        .name("w3-spike-epoch-ticker".to_string())
        .spawn(move || {
            let rc = block_all_signals_at_thread_start();
            TICKER_SIGNAL_MASK_RC.store(rc as u64, Ordering::SeqCst);
            loop {
                thread::sleep(Duration::from_millis(2));
                ticker_engine.increment_epoch();
                TICKER_TICKS.fetch_add(1, Ordering::SeqCst);
            }
        })
        .expect("failed to spawn W3 spike epoch ticker");
}

fn engine() -> Result<Engine, String> {
    if let Some(engine) = lock_unpoison(&ENGINE).clone() {
        return Ok(engine);
    }
    let mut config = Config::new();
    config.consume_fuel(true);
    config.epoch_interruption(true);
    config.signals_based_traps(false);
    config.macos_use_mach_ports(false);
    config.max_wasm_stack(524288);
    let engine = Engine::new(&config).map_err(|error| format!("wasmtime engine creation failed: {error:#}"))?;
    start_spike_epoch_ticker(&engine);
    *lock_unpoison(&ENGINE) = Some(engine.clone());
    Ok(engine)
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
                .instances(4)
                .memories(4)
                .tables(4)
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
    fn memory_growing(&mut self, current: usize, desired: usize, maximum: Option<usize>) -> wasmtime::Result<bool> {
        self.memory_growing_calls += 1;
        self.max_memory_desired = self.max_memory_desired.max(desired);
        self.inner.memory_growing(current, desired, maximum)
    }
    fn table_growing(&mut self, current: usize, desired: usize, maximum: Option<usize>) -> wasmtime::Result<bool> {
        self.table_growing_calls += 1;
        self.max_table_desired = self.max_table_desired.max(desired);
        self.inner.table_growing(current, desired, maximum)
    }
    fn instances(&self) -> usize { self.inner.instances() }
    fn tables(&self) -> usize { self.inner.tables() }
    fn memories(&self) -> usize { self.inner.memories() }
}

struct HostState {
    limiter: AuditLimiter,
    execution_id: String,
    attempt: i32,
    step_label: String,
    artifact_digest: String,
    fault_kind: String,
    fault_params: Value,
    host_sql_time_limit: u64,
    host_sql_row_limit: u64,
    host_sql_bytes_limit: u64,
    fuel_limit: u64,
    epoch_checkpoint_count: u64,
    store_id: u64,
    instance_id: u64,
}

#[derive(Clone)]
struct Budget {
    declared: Value,
    wall_clock_deadline: String,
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
    max_nesting_depth: u64,
}

fn required_u64(map: &Map<String, Value>, name: &str) -> Result<u64, String> {
    map.get(name)
        .and_then(Value::as_u64)
        .ok_or_else(|| format!("budget_context.{name} must be a nonnegative uint64 integer"))
}

fn validate_budget(value: &Value, input_len: usize) -> Result<Budget, String> {
    let map = value.as_object().ok_or_else(|| "budget_context must be a jsonb object".to_string())?;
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
        return Err("budget_context must contain exactly the 13 required fields".to_string());
    }
    let deadline = map
        .get("wall_clock_deadline")
        .and_then(Value::as_str)
        .ok_or_else(|| "budget_context.wall_clock_deadline must be a finite timestamptz string".to_string())?;
    if deadline.trim().is_empty() || deadline.eq_ignore_ascii_case("infinity") || deadline.eq_ignore_ascii_case("-infinity") {
        return Err("wall_clock_deadline must be finite".to_string());
    }
    let bytes = deadline.as_bytes();
    let digit_at = |index: usize| bytes.get(index).is_some_and(u8::is_ascii_digit);
    let iso_shape = bytes.len() >= 20
        && digit_at(0) && digit_at(1) && digit_at(2) && digit_at(3)
        && bytes.get(4) == Some(&b'-')
        && digit_at(5) && digit_at(6)
        && bytes.get(7) == Some(&b'-')
        && digit_at(8) && digit_at(9)
        && matches!(bytes.get(10), Some(b'T') | Some(b't') | Some(b' '))
        && digit_at(11) && digit_at(12)
        && bytes.get(13) == Some(&b':')
        && digit_at(14) && digit_at(15)
        && bytes.get(16) == Some(&b':')
        && digit_at(17) && digit_at(18)
        && (deadline.ends_with('Z') || deadline.ends_with('z') || deadline.rfind(['+', '-']).is_some_and(|index| index > 10));
    if !iso_shape {
        return Err("wall_clock_deadline must be a finite ISO/timestamptz-shaped timestamp string".to_string());
    }
    let budget = Budget {
        declared: value.clone(),
        wall_clock_deadline: deadline.to_string(),
        fuel_limit: required_u64(map, "fuel_limit")?,
        guest_memory_limit: required_u64(map, "guest_memory_limit")?,
        table_limit: required_u64(map, "table_limit")?,
        host_sql_time_limit: required_u64(map, "host_sql_time_limit")?,
        host_sql_row_limit: required_u64(map, "host_sql_row_limit")?,
        host_sql_bytes_limit: required_u64(map, "host_sql_bytes_limit")?,
        input_bytes_limit: required_u64(map, "input_bytes_limit")?,
        output_bytes_limit: required_u64(map, "output_bytes_limit")?,
        compile_time_limit: required_u64(map, "compile_time_limit")?,
        instantiation_time_limit: required_u64(map, "instantiation_time_limit")?,
        serialization_bytes_limit: required_u64(map, "serialization_bytes_limit")?,
        max_nesting_depth: required_u64(map, "max_nesting_depth")?,
    };
    if budget.fuel_limit == 0 {
        return Err("fuel_limit must be positive finite uint64".to_string());
    }
    if input_len as u64 > budget.input_bytes_limit {
        return Err(format!("input length {input_len} exceeds input_bytes_limit {}", budget.input_bytes_limit));
    }
    Ok(budget)
}

fn validate_fault_spec(value: &Value) -> Result<(String, Value), String> {
    let map = value.as_object().ok_or_else(|| "fault_spec must be a jsonb object".to_string())?;
    if map.len() != 3 || !map.contains_key("kind") || !map.contains_key("spike_only") || !map.contains_key("params") {
        return Err("fault_spec must contain exactly kind/spike_only/params".to_string());
    }
    if map.get("spike_only") != Some(&Value::Bool(true)) {
        return Err("fault_spec.spike_only must be true".to_string());
    }
    let kind = map.get("kind").and_then(Value::as_str).unwrap_or("").to_string();
    let allowed = matches!(
        kind.as_str(),
        "none" | "guest_trap" | "protected_pg_error" | "outer_pg_error" | "cancel_barrier" | "fuel_exhaustion" | "budget_cap" | "classification_barrier"
    );
    if !allowed {
        return Err(format!("unknown fault_spec.kind {kind:?}"));
    }
    let params = map.get("params").cloned().unwrap_or(Value::Null);
    let params_map = params.as_object().ok_or_else(|| "fault_spec.params must be an object".to_string())?;
    match kind.as_str() {
        "none" | "guest_trap" | "fuel_exhaustion" => {
            if !params_map.is_empty() {
                return Err(format!("fault_spec.params for {kind} must be empty"));
            }
        }
        "outer_pg_error" => {
            if params_map.len() != 1 || params_map.get("outer_action").and_then(Value::as_str) != Some("raise_after_cleanup") {
                return Err("fault_spec.params.outer_action must be exactly raise_after_cleanup".to_string());
            }
        }
        "protected_pg_error" => {
            if params_map.len() != 1 || params_map.get("host_action").and_then(Value::as_str) != Some("division_by_zero") {
                return Err("fault_spec.params.host_action must be exactly division_by_zero".to_string());
            }
        }
        "cancel_barrier" => {
            if params_map.len() != 1 || !matches!(params_map.get("cancel_channel").and_then(Value::as_str), Some("explicit_pg_cancel") | Some("statement_timeout")) {
                return Err("fault_spec.params.cancel_channel must be explicit_pg_cancel or statement_timeout".to_string());
            }
        }
        "budget_cap" => {
            let cap_field = params_map.get("cap_field").and_then(Value::as_str).unwrap_or("");
            let valid = match cap_field {
                "host_sql_time_limit" => params_map.len() == 2 && params_map.get("host_delay_ms").and_then(Value::as_u64).is_some_and(|v| (1..=60000).contains(&v)),
                "host_sql_row_limit" => params_map.len() == 2 && params_map.get("host_rows").and_then(Value::as_u64).is_some_and(|v| (1..=1000000).contains(&v)),
                "host_sql_bytes_limit" => params_map.len() == 2 && params_map.get("host_bytes").and_then(Value::as_u64).is_some_and(|v| (1..=1048576).contains(&v)),
                "wall_clock_deadline" | "guest_memory_limit" | "table_limit" | "input_bytes_limit" | "output_bytes_limit" | "compile_time_limit" | "instantiation_time_limit" | "serialization_bytes_limit" | "max_nesting_depth" => params_map.len() == 1 || (cap_field == "wall_clock_deadline" && params_map.len() == 2),
                _ => false,
            };
            if !valid {
                return Err("fault_spec.params does not match the closed budget_cap construct schema".to_string());
            }
        }
        _ => {}
    }
    Ok((kind, params))
}

struct ArtifactRow {
    component_sha256: String,
    abi_version: String,
    spike_only: bool,
    component: Vec<u8>,
    catalog_row_text: String,
}

fn fetch_artifact(artifact_digest: &str) -> Result<Option<ArtifactRow>, String> {
    let sql = format!(
        "SELECT component_sha256, abi_version, spike_only, component, catalog_row::text FROM w3_spike.artifact_registry WHERE artifact_digest = {}",
        quote_literal(artifact_digest)
    );
    let result: Result<Option<ArtifactRow>, pgrx::spi::SpiError> = Spi::connect(|client| {
        let mut table = client.select(sql.as_str(), Some(2), &[])?;
        if table.len() == 0 {
            return Ok(None);
        }
        let Some(row) = table.next() else { return Ok(None) };
        Ok(Some(ArtifactRow {
            component_sha256: row.get::<String>(1)?.unwrap_or_default(),
            abi_version: row.get::<String>(2)?.unwrap_or_default(),
            spike_only: row.get::<bool>(3)?.unwrap_or(false),
            component: row.get::<Vec<u8>>(4)?.unwrap_or_default(),
            catalog_row_text: row.get::<String>(5)?.unwrap_or_default(),
        }))
    });
    result.map_err(|error| format!("artifact registry SPI query failed: {error}"))
}

fn is_list_u8(value: &Type) -> bool {
    matches!(value, Type::List(list) if matches!(list.ty(), Type::U8))
}

fn validate_component_shape(engine: &Engine, component: &Component) -> Result<(usize, bool), String> {
    let component_type = component.component_type();
    let imports: Vec<(String, String)> = component_type
        .imports(engine)
        .map(|(name, item)| (name.to_string(), format!("{item:?}")))
        .collect();
    let exports: Vec<(String, ComponentItem)> = component_type
        .exports(engine)
        .map(|(name, item)| (name.to_string(), item))
        .collect();
    if exports.len() != 1 || exports[0].0 != "step" {
        return Err(format!("component export surface must be exactly step, got {} exports", exports.len()));
    }
    if let ComponentItem::ComponentFunc(func) = &exports[0].1 {
        let params: Vec<(String, Type)> = func.params().map(|(name, ty)| (name.to_string(), ty)).collect();
        let results: Vec<Type> = func.results().collect();
        let shape_ok = !func.async_()
            && params.len() == 1
            && params[0].0 == "input"
            && is_list_u8(&params[0].1)
            && results.len() == 1
            && is_list_u8(&results[0]);
        if !shape_ok {
            return Err("step export shape is not func(input: list<u8>) -> list<u8>".to_string());
        }
    } else {
        return Err("step export is not a component function".to_string());
    }
    let trigger_only = imports.len() == 1 && imports[0].0 == "trigger-error";
    if imports.len() > 1 || (imports.len() == 1 && !trigger_only) {
        return Err(format!("component imports must be zero or exactly trigger-error, got {} imports", imports.len()));
    }
    Ok((imports.len(), trigger_only))
}


fn caught_sqlerrcode(error: &CaughtError) -> Option<PgSqlErrorCode> {
    match error {
        CaughtError::PostgresError(report) => Some(report.sql_error_code()),
        CaughtError::ErrorReport(report) => Some(report.sql_error_code()),
        CaughtError::RustPanic { .. } => None,
    }
}

fn trigger_division_by_zero() {
    Spi::connect(|_client| unsafe {
        pg_sys::SPI_execute(c"select 1/0".as_ptr(), false, 0);
    });
}

#[allow(clippy::too_many_arguments)]
fn protected_pg_section_w3(
    execution_id: &str,
    attempt: i32,
    step_label: &str,
    artifact_digest: &str,
    store_id: u64,
    instance_id: u64,
) -> String {
    let old_context = unsafe { pg_sys::CurrentMemoryContext };
    let old_owner = unsafe { pg_sys::CurrentResourceOwner };
    let before_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    push_event("pg_try_enter", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({}));
    let outcome = PgTryBuilder::new(|| {
        unsafe {
            pg_sys::BeginInternalSubTransaction(std::ptr::null());
        }
        push_event("subxact_begin", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({"before_nest": before_nest}));
        trigger_division_by_zero();
        unsafe {
            pg_sys::ReleaseCurrentSubTransaction();
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::CurrentResourceOwner = old_owner;
        }
        "completed".to_string()
    })
    .catch_others(|error| {
        let sqlstate_code = caught_sqlerrcode(&error);
        let sqlstate = if sqlstate_code == Some(PgSqlErrorCode::ERRCODE_DIVISION_BY_ZERO) { "22012" } else { "unknown" };
        push_event("sqlstate_captured", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({"source_sqlstate": sqlstate, "sqlstate_code": format!("{sqlstate_code:?}")}));
        push_event("pg_catch_enter", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({}));
        push_event("subxact_rollback_begin", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({}));
        unsafe {
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::RollbackAndReleaseCurrentSubTransaction();
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::CurrentResourceOwner = old_owner;
        }
        push_event("subxact_rollback_end", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({}));
        push_event("stable_error_copy_end", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({"source_sqlstate": sqlstate}));
        format!("caught source_sqlstate={sqlstate}")
    })
    .execute();
    let after_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    format!("{outcome}; before_nest={before_nest}; after_nest={after_nest}")
}


fn spi_execute_budget_sql(sql: &str) -> Result<u64, String> {
    let c_sql = CString::new(sql).map_err(|_| "host SQL contains NUL".to_string())?;
    let rc = unsafe { pg_sys::SPI_connect() };
    if rc < 0 {
        return Err(format!("SPI_connect failed rc={rc}"));
    }
    let execute_rc = unsafe { pg_sys::SPI_execute(c_sql.as_ptr(), false, 0) };
    let processed = unsafe { pg_sys::SPI_processed };
    let finish_rc = unsafe { pg_sys::SPI_finish() };
    if execute_rc < 0 {
        return Err(format!("SPI_execute failed rc={execute_rc}"));
    }
    if finish_rc < 0 {
        return Err(format!("SPI_finish failed rc={finish_rc}"));
    }
    Ok(processed)
}

#[allow(clippy::too_many_arguments)]
fn trigger_host_budget_w3(
    execution_id: &str,
    attempt: i32,
    step_label: &str,
    artifact_digest: &str,
    store_id: u64,
    instance_id: u64,
    params: &Value,
    time_limit: u64,
    row_limit: u64,
    bytes_limit: u64,
) -> wasmtime::Result<()> {
    let cap_field = params.get("cap_field").and_then(Value::as_str).unwrap_or("");
    let started = Instant::now();
    let result = match cap_field {
        "host_sql_time_limit" => {
            let delay_ms = params.get("host_delay_ms").and_then(Value::as_u64).unwrap_or(1);
            let sql = format!("SELECT pg_sleep({})", delay_ms as f64 / 1000.0);
            spi_execute_budget_sql(&sql).map(|rows| (started.elapsed().as_micros() as u64, rows, 0_u64))
        }
        "host_sql_row_limit" => {
            let rows_wanted = params.get("host_rows").and_then(Value::as_u64).unwrap_or(1);
            let sql = format!("SELECT generate_series(1,{rows_wanted})");
            spi_execute_budget_sql(&sql).map(|rows| (started.elapsed().as_micros() as u64, rows, 0_u64))
        }
        "host_sql_bytes_limit" => {
            let bytes_wanted = params.get("host_bytes").and_then(Value::as_u64).unwrap_or(1);
            let sql = format!("SELECT repeat('x',{bytes_wanted})");
            spi_execute_budget_sql(&sql).map(|rows| (started.elapsed().as_micros() as u64, rows, bytes_wanted))
        }
        _ => Ok((0, 0, 0)),
    };
    let (elapsed_us, rows, bytes) = match result {
        Ok(value) => value,
        Err(message) => return Err(wasmtime::Error::msg(format!("W3 host sql execution error {message}"))),
    };
    push_event("host_sql_measurements", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({"cap_field": cap_field, "elapsed_us": elapsed_us, "rows": rows, "bytes": bytes, "time_limit": time_limit, "row_limit": row_limit, "bytes_limit": bytes_limit}));
    let exceeded = match cap_field {
        "host_sql_time_limit" => elapsed_us > time_limit,
        "host_sql_row_limit" => rows > row_limit,
        "host_sql_bytes_limit" => bytes > bytes_limit,
        _ => false,
    };
    if exceeded {
        push_event("host_sql_budget_exceeded", execution_id, attempt, step_label, artifact_digest, Some(store_id), Some(instance_id), Some("host_sql"), json!({"cap_field": cap_field, "elapsed_us": elapsed_us, "rows": rows, "bytes": bytes}));
        return Err(wasmtime::Error::msg(format!("W3 host sql budget exceeded {cap_field} elapsed_us={elapsed_us} rows={rows} bytes={bytes}")));
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
fn trigger_protected_pg_error_w3(
    execution_id: &str,
    attempt: i32,
    step_label: &str,
    artifact_digest: &str,
    store_id: u64,
    instance_id: u64,
) -> wasmtime::Result<()> {
    let outcome = protected_pg_section_w3(execution_id, attempt, step_label, artifact_digest, store_id, instance_id);
    Err(wasmtime::Error::msg(format!("W3 protected host sql error {outcome}")))
}

fn typed_error_json(code: &str, detail: String) -> Value {
    json!({"code": code, "detail": detail})
}

fn result_json(
    status: &str,
    failure_stage: Option<&str>,
    failure_class: Option<&str>,
    failure_detail: Value,
    typed_error: Value,
    guest_entered: bool,
    output: Option<&[u8]>,
    fuel_consumed: Option<u64>,
    budget_usage: Value,
    execution_id: &str,
    attempt: i32,
    step_label: &str,
    store_id: Option<u64>,
    instance_id: Option<u64>,
) -> Value {
    json!({
        "schema_version": RESULT_SCHEMA,
        "status": status,
        "failure_stage": failure_stage,
        "failure_class": failure_class,
        "failure_detail": failure_detail,
        "typed_error": typed_error,
        "guest_entered": guest_entered,
        "output_hex": output.map(hex_encode),
        "fuel_consumed": fuel_consumed,
        "budget_usage": budget_usage,
        "backend_pid": backend_pid(),
        "backend_start_token": backend_start_token(),
        "execution_id": execution_id,
        "attempt": attempt,
        "step_label": step_label,
        "store_id": store_id,
        "instance_id": instance_id,
        "teardown_model": "wasmtime-store-owned-spike",
        "events": take_events(),
    })
}

fn simple_failure(
    status: &str,
    stage: &str,
    class: &str,
    detail: String,
    execution_id: &str,
    attempt: i32,
    step_label: &str,
) -> Value {
    result_json(
        status,
        Some(stage),
        Some(class),
        json!({"message": detail}),
        Value::Null,
        false,
        None,
        None,
        json!({}),
        execution_id,
        attempt,
        step_label,
        None,
        None,
    )
}

fn execute_impl(
    artifact_digest: String,
    execution_id: String,
    attempt: i32,
    step_label: String,
    abi_version: String,
    input: Vec<u8>,
    budget_context: Value,
    fault_spec: Value,
) -> Value {
    ACTIVE_CALLS.fetch_add(1, Ordering::SeqCst);
    let result = execute_impl_inner(
        artifact_digest,
        execution_id,
        attempt,
        step_label,
        abi_version,
        input,
        budget_context,
        fault_spec,
    );
    ACTIVE_CALLS.fetch_sub(1, Ordering::SeqCst);
    result
}

#[allow(clippy::too_many_arguments)]
fn execute_impl_inner(
    artifact_digest: String,
    execution_id: String,
    attempt: i32,
    step_label: String,
    abi_version: String,
    input: Vec<u8>,
    budget_context: Value,
    fault_spec: Value,
) -> Value {
    let no_store: Option<u64> = None;
    push_event("admission_begin", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("admission"), json!({}));
    if abi_version != ABI_VERSION {
        push_event("classification", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("admission"), json!({"failure_class":"abi_version_mismatch"}));
        return simple_failure("admission_error", "admission", "abi_version_mismatch", format!("expected {ABI_VERSION}"), &execution_id, attempt, &step_label);
    }
    let budget = match validate_budget(&budget_context, input.len()) {
        Ok(budget) => budget,
        Err(message) => {
            push_event("classification", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("admission"), json!({"failure_class":"invalid_budget_context","message": error_preview(&message)}));
            if message.contains("exceeds input_bytes_limit") {
                let typed = typed_error_json("budget_exhausted", message.clone());
                return result_json("typed_error", Some("admission"), Some("budget_cap_exceeded"), json!({"message": message}), typed, false, None, None, json!({}), &execution_id, attempt, &step_label, None, None);
            }
            return simple_failure("admission_error", "admission", "invalid_budget_context", message, &execution_id, attempt, &step_label);
        }
    };
    push_event("budget_validated", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("admission"), json!({"fuel_limit": budget.fuel_limit}));
    let (fault_kind, fault_params) = match validate_fault_spec(&fault_spec) {
        Ok(value) => value,
        Err(message) => {
            push_event("classification", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("admission"), json!({"failure_class":"invalid_fault_spec","message": error_preview(&message)}));
            return simple_failure("admission_error", "admission", "invalid_fault_spec", message, &execution_id, attempt, &step_label);
        }
    };
    push_event("admission_end", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("admission"), json!({"fault_kind": fault_kind, "fault_params": fault_params}));

    let artifact = match fetch_artifact(&artifact_digest) {
        Ok(Some(artifact)) => artifact,
        Ok(None) => return simple_failure("load_rejected", "artifact_resolve", "artifact_not_found", "artifact digest did not resolve to exactly one scratch registry row".to_string(), &execution_id, attempt, &step_label),
        Err(message) => return simple_failure("host_error", "artifact_resolve", "spi_error", message, &execution_id, attempt, &step_label),
    };
    let actual_digest = sha256_hex(&artifact.component);
    if !artifact.spike_only || artifact.abi_version != ABI_VERSION || artifact.component_sha256 != actual_digest || artifact_digest != actual_digest {
        return simple_failure("load_rejected", "artifact_validate", "artifact_digest_binding_mismatch", format!("spike_only={} abi={} digest_actual={}", artifact.spike_only, artifact.abi_version, actual_digest), &execution_id, attempt, &step_label);
    }
    push_event("artifact_validated", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("artifact"), json!({"artifact_digest": actual_digest, "catalog_row_sha256": sha256_hex(artifact.catalog_row_text.as_bytes())}));

    let engine = match engine() {
        Ok(engine) => engine,
        Err(message) => return simple_failure("host_error", "engine_create", "wasmtime_engine_error", message, &execution_id, attempt, &step_label),
    };
    push_event("compile_begin", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("compile"), json!({}));
    let compile_started = Instant::now();
    let component = match Component::new(&engine, &artifact.component) {
        Ok(component) => component,
        Err(error) => return simple_failure("load_rejected", "compile", "compile_failed", format!("{error:#}"), &execution_id, attempt, &step_label),
    };
    let compile_us = compile_started.elapsed().as_micros() as u64;
    push_event("compile_end", &execution_id, attempt, &step_label, &artifact_digest, no_store, None, Some("compile"), json!({"compile_time_us": compile_us}));
    if compile_us > budget.compile_time_limit {
        let typed = typed_error_json("budget_exhausted", format!("compile_time_us {compile_us} exceeds limit {}", budget.compile_time_limit));
        return result_json("typed_error", Some("compile"), Some("budget_cap_exceeded"), json!({"compile_time_us": compile_us, "limit": budget.compile_time_limit}), typed, false, None, None, json!({"compile_time_us": compile_us}), &execution_id, attempt, &step_label, None, None);
    }
    let (import_count, host_import) = match validate_component_shape(&engine, &component) {
        Ok(shape) => shape,
        Err(message) => return simple_failure("load_rejected", "abi_validate", "abi_shape_invalid", message, &execution_id, attempt, &step_label),
    };

    let store_id = STORE_SEQ.fetch_add(1, Ordering::SeqCst);
    let instance_id = INSTANCE_SEQ.fetch_add(1, Ordering::SeqCst);
    LAST_STORE.store(store_id, Ordering::SeqCst);
    LAST_INSTANCE.store(instance_id, Ordering::SeqCst);
    let mut store = Store::new(
        &engine,
        HostState {
            limiter: AuditLimiter::new(budget.guest_memory_limit, budget.table_limit),
            execution_id: execution_id.clone(),
            attempt,
            step_label: step_label.clone(),
            artifact_digest: artifact_digest.clone(),
            fault_kind: fault_kind.clone(),
            fault_params: fault_params.clone(),
            host_sql_time_limit: budget.host_sql_time_limit,
            host_sql_row_limit: budget.host_sql_row_limit,
            host_sql_bytes_limit: budget.host_sql_bytes_limit,
            fuel_limit: budget.fuel_limit,
            epoch_checkpoint_count: 0,
            store_id,
            instance_id,
        },
    );
    store.limiter(|state| &mut state.limiter);
    if let Err(error) = store.set_fuel(budget.fuel_limit) {
        return simple_failure("host_error", "fuel_arm", "fuel_install_failed", format!("{error:#}"), &execution_id, attempt, &step_label);
    }
    push_event("fuel_armed", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), None, Some("store"), json!({"fuel_limit": budget.fuel_limit}));
    if fault_kind == "cancel_barrier" {
        store.epoch_deadline_callback(|mut store_ctx| {
            let fuel_remaining = store_ctx.get_fuel().ok();
            let data = store_ctx.data_mut();
            data.epoch_checkpoint_count += 1;
            let checkpoint_index = data.epoch_checkpoint_count;
            let execution_id = data.execution_id.clone();
            let step_label = data.step_label.clone();
            let artifact_digest = data.artifact_digest.clone();
            let store_id = data.store_id;
            let instance_id = data.instance_id;
            let fuel_limit = data.fuel_limit;
            let interrupt_pending = unsafe { pg_sys::InterruptPending != 0 };
            let query_cancel_pending = unsafe { pg_sys::QueryCancelPending != 0 };
            if interrupt_pending || query_cancel_pending {
                push_event("cancel_pending_observed", &execution_id, data.attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("guest"), json!({"interrupt_pending": interrupt_pending, "query_cancel_pending": query_cancel_pending, "observation_point": "epoch_checkpoint_before_trap", "checkpoint_index": checkpoint_index, "fuel_limit": fuel_limit, "fuel_remaining": fuel_remaining, "fuel_not_exhausted": fuel_remaining.is_some_and(|remaining| remaining > 0), "watchdog_tick_budget": 2000, "checkpoint_semantic": "postgres_cancel_polling_checkpoint_not_budget_expiry"}));
                return Ok(UpdateDeadline::Interrupt);
            }
            if checkpoint_index >= 2000 {
                push_event("epoch_watchdog_interrupt", &execution_id, data.attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("guest"), json!({"checkpoint_index": checkpoint_index, "watchdog_tick_budget": 2000, "semantic": "spike safety watchdog only; not evidence of cancel hit"}));
                return Ok(UpdateDeadline::Interrupt);
            }
            Ok(UpdateDeadline::Continue(1))
        });
        store.set_epoch_deadline(1);
        push_event("epoch_deadline_armed", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), None, Some("store"), json!({"deadline_ticks": 1, "watchdog_tick_budget": 2000, "ticker_interval_ms": 2, "semantic": "cancel_checkpoint_polling_with_spike_watchdog_no_hard_wall_clock"}));
    } else {
        store.epoch_deadline_trap();
        store.set_epoch_deadline(250);
        push_event("epoch_deadline_armed", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), None, Some("store"), json!({"deadline_ticks": 250, "ticker_interval_ms": 2, "semantic": "coarse_spike_epoch_window_no_hard_wall_clock"}));
    }

    let mut linker = Linker::<HostState>::new(&engine);
    if host_import {
        if let Err(error) = linker.root().func_wrap("trigger-error", |mut store_ctx: wasmtime::StoreContextMut<'_, HostState>, ()| -> wasmtime::Result<()> {
            let data = store_ctx.data_mut();
            push_event("host_boundary_enter", &data.execution_id.clone(), data.attempt, &data.step_label.clone(), &data.artifact_digest.clone(), Some(data.store_id), Some(data.instance_id), Some("host_boundary"), json!({"fault_kind": data.fault_kind.clone()}));
            if data.fault_kind == "protected_pg_error" {
                let execution_id = data.execution_id.clone();
                let step_label = data.step_label.clone();
                let artifact_digest = data.artifact_digest.clone();
                let store_id = data.store_id;
                let instance_id = data.instance_id;
                trigger_protected_pg_error_w3(&execution_id, data.attempt, &step_label, &artifact_digest, store_id, instance_id)
            } else if data.fault_kind == "budget_cap" && matches!(data.fault_params.get("cap_field").and_then(Value::as_str), Some("host_sql_time_limit") | Some("host_sql_row_limit") | Some("host_sql_bytes_limit")) {
                let execution_id = data.execution_id.clone();
                let step_label = data.step_label.clone();
                let artifact_digest = data.artifact_digest.clone();
                let store_id = data.store_id;
                let instance_id = data.instance_id;
                let params = data.fault_params.clone();
                trigger_host_budget_w3(&execution_id, data.attempt, &step_label, &artifact_digest, store_id, instance_id, &params, data.host_sql_time_limit, data.host_sql_row_limit, data.host_sql_bytes_limit)
            } else {
                Ok(())
            }
        }) {
            return simple_failure("host_error", "linker", "host_import_link_failed", format!("{error:#}"), &execution_id, attempt, &step_label);
        }
    }

    push_event("instantiate_begin", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("instantiate"), json!({"import_count": import_count}));
    let instantiate_started = Instant::now();
    let instance = match linker.instantiate(&mut store, &component) {
        Ok(instance) => instance,
        Err(error) => return simple_failure("load_rejected", "instantiate", "instantiate_failed", format!("{error:#}"), &execution_id, attempt, &step_label),
    };
    let instantiate_us = instantiate_started.elapsed().as_micros() as u64;
    push_event("instantiate_end", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("instantiate"), json!({"instantiation_time_us": instantiate_us}));
    if instantiate_us > budget.instantiation_time_limit {
        let typed = typed_error_json("budget_exhausted", format!("instantiation_time_us {instantiate_us} exceeds limit {}", budget.instantiation_time_limit));
        return result_json("typed_error", Some("instantiate"), Some("budget_cap_exceeded"), json!({"instantiation_time_us": instantiate_us, "limit": budget.instantiation_time_limit}), typed, false, None, None, json!({"compile_time_us": compile_us, "instantiation_time_us": instantiate_us}), &execution_id, attempt, &step_label, Some(store_id), Some(instance_id));
    }

    let step = match instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "step") {
        Ok(step) => step,
        Err(error) => return simple_failure("load_rejected", "abi_validate", "step_lookup_failed", format!("{error:#}"), &execution_id, attempt, &step_label),
    };
    push_event("guest_entered", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("guest"), json!({}));
    if fault_kind != "none" {
        push_event("fault_armed", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("guest"), json!({"kind": fault_kind, "params": fault_params}));
    }
    let call_started = Instant::now();
    let call_result = step.call(&mut store, (input.clone(),));
    let call_us = call_started.elapsed().as_micros() as u64;
    let fuel_after = store.get_fuel().ok();
    let fuel_consumed = fuel_after.map(|remaining| budget.fuel_limit.saturating_sub(remaining));
    let interrupt_pending = unsafe { pg_sys::InterruptPending != 0 };
    let query_cancel_pending = unsafe { pg_sys::QueryCancelPending != 0 };
    if interrupt_pending || query_cancel_pending {
        push_event("cancel_pending_observed", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("classification"), json!({"interrupt_pending": interrupt_pending, "query_cancel_pending": query_cancel_pending}));
    }

    let (output, typed_error, failure_stage, failure_class, failure_detail, status) = match call_result {
        Ok((bytes,)) => {
            if bytes.len() as u64 > budget.output_bytes_limit {
                (None, typed_error_json("budget_exhausted", format!("output bytes {} exceed limit {}", bytes.len(), budget.output_bytes_limit)), Some("output"), Some("budget_cap_exceeded"), json!({"output_bytes": bytes.len(), "limit": budget.output_bytes_limit}), "typed_error")
            } else if bytes.len() as u64 > budget.serialization_bytes_limit {
                (None, typed_error_json("budget_exhausted", format!("serialized output bytes {} exceed limit {}", bytes.len(), budget.serialization_bytes_limit)), Some("serialization"), Some("budget_cap_exceeded"), json!({"serialization_bytes": bytes.len(), "limit": budget.serialization_bytes_limit}), "typed_error")
            } else {
                (Some(bytes), Value::Null, None, None, json!({}), "ok")
            }
        }
        Err(error) => {
            let text = format!("{error:#}");
            let lowered = text.to_ascii_lowercase();
            let trap_variant = error.downcast_ref::<wasmtime::Trap>().map(|trap| format!("{trap:?}"));
            if fault_kind != "none" {
                push_event("fault_hit", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("classification"), json!({"kind": fault_kind}));
            }
            push_event("trap_observed", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("classification"), json!({"trap_variant": trap_variant, "error_preview": error_preview(&text)}));
            let protected_host_error = fault_kind == "protected_pg_error" && text.contains("W3 protected host sql error");
            let host_budget_error = fault_kind == "budget_cap" && text.contains("W3 host sql budget exceeded");
            let code = if protected_host_error {
                "host_sql_error"
            } else if host_budget_error || lowered.contains("fuel") || lowered.contains("memory") || lowered.contains("table") || lowered.contains("limit") {
                "budget_exhausted"
            } else {
                "guest_trap"
            };
            let stage = if protected_host_error || host_budget_error { "host_sql" } else { "guest_call" };
            let class = if protected_host_error { "host_sql_error" } else if code == "budget_exhausted" { "budget_exhausted" } else { "guest_trap" };
            (None, typed_error_json(code, error_preview(&text)), Some(stage), Some(class), json!({"error_preview": error_preview(&text), "trap_variant": trap_variant, "source_sqlstate": if protected_host_error { Some("22012") } else { None }}), "typed_error")
        }
    };

    let memory_calls = store.data().limiter.memory_growing_calls;
    let table_calls = store.data().limiter.table_growing_calls;
    let max_memory = store.data().limiter.max_memory_desired;
    let max_table = store.data().limiter.max_table_desired;
    let budget_usage = json!({
        "schema_version": "w3-budget-usage-spike-v1",
        "wall_clock_elapsed_us": call_us,
        "fuel_consumed": fuel_consumed,
        "guest_memory_max_desired_bytes": max_memory,
        "table_max_desired_entries": max_table,
        "host_sql_time_us": 0,
        "host_sql_rows": 0,
        "host_sql_bytes": 0,
        "input_bytes": input.len(),
        "output_bytes": output.as_ref().map_or(0, Vec::len),
        "compile_time_us": compile_us,
        "instantiation_time_us": instantiate_us,
        "serialization_bytes": output.as_ref().map_or(0, Vec::len),
        "max_nesting_depth_used": 0,
        "memory_growing_calls": memory_calls,
        "table_growing_calls": table_calls,
        "spike_limitations": ["epoch checkpointing is coarse backend-local spike machinery, not production hard wall-clock enablement", "host SQL caps are test-only boundary measurements and do not prove production import applicability"],
    });

    push_event("classification", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("classification"), json!({"status": status, "typed_error": typed_error, "cancel_pending_observed": interrupt_pending || query_cancel_pending}));
    push_event("instance_drop_begin", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("teardown"), json!({"teardown_model":"wasmtime-store-owned-spike"}));
    push_event("store_drop_begin", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("teardown"), json!({}));
    drop(store);
    push_event("instance_drop_end", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("teardown"), json!({}));
    push_event("store_drop_end", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("teardown"), json!({}));

    if interrupt_pending || query_cancel_pending {
        ereport!(ERROR, PgSqlErrorCode::ERRCODE_QUERY_CANCELED, "W3 cancel pending observed after wasmtime boundary");
    }
    if fault_kind == "outer_pg_error" {
        push_event("fault_hit", &execution_id, attempt, &step_label, &artifact_digest, Some(store_id), Some(instance_id), Some("outer_boundary"), json!({"kind": fault_kind, "outer_action": "raise_after_cleanup", "after_store_owned_cleanup": true}));
        ereport!(ERROR, PgSqlErrorCode::ERRCODE_EXTERNAL_ROUTINE_EXCEPTION, "W3 test-only outer PG error after cleanup");
    }

    result_json(status, failure_stage, failure_class, failure_detail, typed_error, true, output.as_deref(), fuel_consumed, budget_usage, &execution_id, attempt, &step_label, Some(store_id), Some(instance_id))
}

#[pg_extern]
fn w3_execute_step(
    artifact_digest: String,
    execution_id: String,
    attempt: i32,
    step_label: String,
    abi_version: String,
    input: Vec<u8>,
    budget_context: JsonB,
    fault_spec: JsonB,
) -> JsonB {
    JsonB(execute_impl(
        artifact_digest,
        execution_id,
        attempt,
        step_label,
        abi_version,
        input,
        budget_context.0,
        fault_spec.0,
    ))
}

#[pg_extern]
fn w3_debug_take_events() -> JsonB {
    JsonB(json!({
        "schema_version": "w3-debug-events-v1",
        "backend_pid": backend_pid(),
        "backend_start_token": backend_start_token(),
        "events": take_events(),
    }))
}

#[pg_extern]
fn w3_debug_internal_state() -> JsonB {
    let (ring_len, ring_capacity, ring_dropped) = ring_snapshot();
    JsonB(json!({
        "schema_version": "w3-debug-internal-state-v1",
        "backend_pid": backend_pid(),
        "backend_start_token": backend_start_token(),
        "event_ring": {"occupancy": ring_len, "capacity": ring_capacity, "dropped": ring_dropped},
        "active_call_count": ACTIVE_CALLS.load(Ordering::SeqCst),
        "last_store_id": LAST_STORE.load(Ordering::SeqCst),
        "last_instance_id": LAST_INSTANCE.load(Ordering::SeqCst),
        "interrupt_pending": unsafe { pg_sys::InterruptPending != 0 },
        "query_cancel_pending": unsafe { pg_sys::QueryCancelPending != 0 },
        "epoch_ticker": {"started": TICKER_STARTED.load(Ordering::SeqCst), "ticks": TICKER_TICKS.load(Ordering::SeqCst), "signal_mask_rc": if TICKER_SIGNAL_MASK_RC.load(Ordering::SeqCst) == u64::MAX { Value::Null } else { json!(TICKER_SIGNAL_MASK_RC.load(Ordering::SeqCst)) }, "spike_only": true},
        "transaction_nesting": "not_observed_in_vertical_slice",
        "subtransaction_state": "not_observed_in_vertical_slice",
        "spike_only": true,
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn hex_and_digest_shape() {
        assert_eq!(hex_encode(b"\x00\xff"), "00ff");
        assert_eq!(sha256_hex(b"").len(), 64);
    }

    #[test]
    fn budget_rejects_missing_fuel() {
        let mut map = Map::new();
        for key in [
            "guest_memory_limit", "table_limit", "host_sql_time_limit", "host_sql_row_limit", "host_sql_bytes_limit",
            "input_bytes_limit", "output_bytes_limit", "compile_time_limit", "instantiation_time_limit", "serialization_bytes_limit", "max_nesting_depth",
        ] {
            map.insert(key.to_string(), json!(1024));
        }
        map.insert("wall_clock_deadline".to_string(), json!("2099-01-01T00:00:00Z"));
        assert!(validate_budget(&Value::Object(map), 0).is_err());
    }
}
