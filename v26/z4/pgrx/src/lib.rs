use pgrx::pg_sys;
use pgrx::pg_sys::errcodes::PgSqlErrorCode;
use pgrx::pg_sys::panic::CaughtError;
use pgrx::prelude::*;
use std::collections::HashMap;
use std::ffi::CString;
use std::os::raw::c_char;
use std::os::unix::ffi::OsStrExt;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering as AtomicOrdering};
use std::sync::{Mutex, MutexGuard};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};
use wasmtime::component::{Component, Linker};
use wasmtime::{AsContextMut, Config, Engine, ResourceLimiter, Store, StoreLimits, StoreLimitsBuilder, Strategy};

mod ticker;
use ticker::{spawn_ticker, TickerControl, TickerShutdown};

::pgrx::pg_module_magic!(name, version);

const HELLO_COMPONENT: &[u8] = include_bytes!("../components/z3-hello-component.wasm");
const TRAP_COMPONENT: &[u8] = include_bytes!("../components/z3-trap-component.wasm");
const HOST_IMPORT_COMPONENT: &[u8] = include_bytes!("../components/z3-host-import-component.wasm");
const FINITE_COMPONENT: &[u8] = include_bytes!("../components/z4-finite-work-component.wasm");
const SPIN_COMPONENT: &[u8] = include_bytes!("../components/z4-spin-component.wasm");
const DEFAULT_FUEL: u64 = 1_000_000;
const MAX_WASM_STACK: usize = 524_288;
const MEMORY_LIMIT: usize = 512 * 1024 * 1024;
const HAZARD_TOKEN: &str = "Z4_SCRATCH_ONLY_HAZARD_TOKEN_2026-12-04_NO_PRODUCTION_USE";

#[derive(Clone, Copy, Debug, Eq, PartialEq, Hash)]
enum ComponentKind {
    Hello,
    Trap,
    HostImport,
    FiniteWork,
    Spin,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum HostMode {
    Normal,
    ProtectedPgError,
    CancelLoop,
    FutureReentry,
}

struct AuditLimiter {
    inner: StoreLimits,
    memory_growing_calls: usize,
    table_growing_calls: usize,
}

impl AuditLimiter {
    fn new() -> Self {
        Self {
            inner: StoreLimitsBuilder::new()
                .memory_size(MEMORY_LIMIT)
                .instances(16)
                .memories(16)
                .tables(16)
                .trap_on_grow_failure(true)
                .build(),
            memory_growing_calls: 0,
            table_growing_calls: 0,
        }
    }
}

impl ResourceLimiter for AuditLimiter {
    fn memory_growing(&mut self, current: usize, desired: usize, maximum: Option<usize>) -> wasmtime::Result<bool> {
        self.memory_growing_calls += 1;
        self.inner.memory_growing(current, desired, maximum)
    }
    fn table_growing(&mut self, current: usize, desired: usize, maximum: Option<usize>) -> wasmtime::Result<bool> {
        self.table_growing_calls += 1;
        self.inner.table_growing(current, desired, maximum)
    }
    fn instances(&self) -> usize { self.inner.instances() }
    fn tables(&self) -> usize { self.inner.tables() }
    fn memories(&self) -> usize { self.inner.memories() }
}

struct HostState {
    limiter: AuditLimiter,
    events: Vec<String>,
}

#[derive(Clone)]
struct WasmErrorInfo {
    stage: String,
    message: String,
    trap_variant: Option<String>,
    root_cause_is_trap: bool,
    chain_preview: String,
}

struct InvokeOutcome {
    result: Result<Vec<u8>, WasmErrorInfo>,
    fuel_before: Option<u64>,
    fuel_after: Option<u64>,
    memory_growing_calls: usize,
    table_growing_calls: usize,
    instantiate_ns: u128,
    call_ns: u128,
    events: Vec<String>,
}

#[derive(Clone, Copy)]
struct DesiredRuntimeConfig {
    epoch: bool,
    fuel: bool,
    ticker: bool,
    interval_ms: u64,
}

struct BackendRuntime {
    engine: Engine,
    components: HashMap<ComponentKind, Component>,
    engine_id: String,
    backend_pid: i32,
    backend_boot: i64,
    config: DesiredRuntimeConfig,
    ticker: Option<TickerControl>,
    created_instant: Instant,
    creation_ns: u128,
}

struct EvidenceFile {
    fd: i32,
    path: PathBuf,
    pid: i32,
    boot: i64,
}

static RUNTIME: Mutex<Option<BackendRuntime>> = Mutex::new(None);
static DESIRED_CONFIG: Mutex<DesiredRuntimeConfig> = Mutex::new(DesiredRuntimeConfig {
    epoch: true,
    fuel: true,
    ticker: true,
    interval_ms: 10,
});
static EVIDENCE_DIR: Mutex<Option<PathBuf>> = Mutex::new(None);
static EVIDENCE_FILE: Mutex<Option<EvidenceFile>> = Mutex::new(None);
static EXIT_HOOK_REGISTERED: AtomicBool = AtomicBool::new(false);
static HAZARD_ARMED_CASE: Mutex<Option<String>> = Mutex::new(None);
static PROBE_NOTES: Mutex<Vec<String>> = Mutex::new(Vec::new());
static LAST_BOUNDARY_REPORT: Mutex<Option<String>> = Mutex::new(None);
static HOST_DROP_EVENTS: Mutex<Vec<(String, u128)>> = Mutex::new(Vec::new());
#[cfg(feature = "positive-control")]
static PRE_FORK_ENGINE: Mutex<Option<String>> = Mutex::new(None);

fn lock_unpoison<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|poisoned| poisoned.into_inner())
}

fn unix_ms() -> u128 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_millis()).unwrap_or(0)
}

fn unix_ns() -> u128 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0)
}

fn hex_encode(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

fn opt_u64_json(value: Option<u64>) -> String {
    value.map(|v| v.to_string()).unwrap_or_else(|| "null".to_string())
}

fn json_escape(input: &str) -> String {
    let mut out = String::with_capacity(input.len() + 8);
    for ch in input.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c < ' ' => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out
}

fn component_bytes(kind: ComponentKind) -> &'static [u8] {
    match kind {
        ComponentKind::Hello => HELLO_COMPONENT,
        ComponentKind::Trap => TRAP_COMPONENT,
        ComponentKind::HostImport => HOST_IMPORT_COMPONENT,
        ComponentKind::FiniteWork => FINITE_COMPONENT,
        ComponentKind::Spin => SPIN_COMPONENT,
    }
}

fn make_engine(mach: bool, signals: bool, epoch: bool, fuel: bool) -> Result<Engine, String> {
    let mut config = Config::new();
    config.macos_use_mach_ports(mach);
    config.signals_based_traps(signals);
    config.epoch_interruption(epoch);
    config.consume_fuel(fuel);
    config.max_wasm_stack(MAX_WASM_STACK);
    config.strategy(Strategy::Cranelift);
    Engine::new(&config).map_err(|e| format!("engine error: {e:#}"))
}

fn backend_pid() -> i32 {
    unsafe { pg_sys::MyProcPid as i32 }
}

fn backend_boot() -> i64 {
    unsafe { pg_sys::MyStartTime as i64 }
}

fn configure_open_evidence_file() -> Result<Option<(i32, String, i32, i64)>, String> {
    if let Some(file) = lock_unpoison(&EVIDENCE_FILE).as_ref() {
        return Ok(Some((file.fd, file.path.display().to_string(), file.pid, file.boot)));
    }
    let dir = lock_unpoison(&EVIDENCE_DIR).clone();
    let Some(dir) = dir else { return Ok(None) };
    let pid = backend_pid();
    let boot = backend_boot();
    let path = dir.join(format!("z4-exit-pid{pid}-boot{boot}.jsonl"));
    let c_path = CString::new(path.as_os_str().as_bytes()).map_err(|_| "evidence path contains NUL".to_string())?;
    let fd = unsafe {
        libc::open(
            c_path.as_ptr(),
            libc::O_WRONLY | libc::O_CREAT | libc::O_EXCL | libc::O_CLOEXEC,
            0o600,
        )
    };
    if fd < 0 {
        return Err(format!("unable to create-new probe exit evidence file {}: errno {}", path.display(), std::io::Error::last_os_error()));
    }
    unsafe { libc::fchmod(fd, 0o600) };
    let display = path.display().to_string();
    *lock_unpoison(&EVIDENCE_FILE) = Some(EvidenceFile { fd, path, pid, boot });
    Ok(Some((fd, display, pid, boot)))
}

fn write_fd_all(fd: i32, bytes: &[u8]) {
    let mut offset = 0;
    while offset < bytes.len() {
        let written = unsafe { libc::write(fd, bytes[offset..].as_ptr() as *const _, bytes.len() - offset) };
        if written <= 0 { break; }
        offset += written as usize;
    }
}

fn write_exit_event(fd: i32, event: &str, fields: &str) {
    let line = format!("{{\"event\":\"{}\",\"unix_ms\":{}{}}}\n", json_escape(event), unix_ms(), fields);
    write_fd_all(fd, line.as_bytes());
}

unsafe extern "C-unwind" fn z4_before_shmem_exit(code: i32, _arg: pg_sys::Datum) {
    let _ = catch_unwind(AssertUnwindSafe(|| {
        let evidence = lock_unpoison(&EVIDENCE_FILE).as_ref().map(|f| (f.fd, f.pid, f.boot));
        let Some((fd, pid, boot)) = evidence else { return };
        write_exit_event(fd, "exit_hook_enter", &format!(",\"code\":{},\"pid\":{},\"boot\":{}", code, pid, boot));
        let ticker = {
            let mut guard = lock_unpoison(&RUNTIME);
            guard.as_mut().and_then(|runtime| runtime.ticker.take())
        };
        write_exit_event(fd, "ticker_stop_requested", "");
        write_exit_event(fd, "join_begin", "");
        let join_fields = if let Some(ticker) = ticker {
            let shutdown: TickerShutdown = ticker.shutdown();
            format!(
                ",\"joined\":{},\"join_error\":{},\"join_latency_ms\":{},\"ticks\":{},\"signal_mask_rc\":{}",
                !shutdown.join_error,
                shutdown.join_error,
                shutdown.join_latency_ms,
                shutdown.ticks,
                shutdown.signal_mask_rc.map(|x| x.to_string()).unwrap_or_else(|| "null".to_string())
            )
        } else {
            ",\"joined\":false,\"join_error\":false,\"reason\":\"no_ticker\"".to_string()
        };
        write_exit_event(fd, "join_end_or_join_error", &join_fields);
        write_exit_event(fd, "exit_hook_leave", "");
    }));
}

fn register_exit_hook_once() {
    if EXIT_HOOK_REGISTERED.swap(true, AtomicOrdering::SeqCst) { return; }
    unsafe {
        pg_sys::before_shmem_exit(Some(z4_before_shmem_exit), pg_sys::Datum::from(0));
    }
}

fn initialize_runtime() -> Result<BackendRuntime, String> {
    let create_started = Instant::now();
    let desired = *lock_unpoison(&DESIRED_CONFIG);
    let evidence = configure_open_evidence_file()?;
    let engine = make_engine(false, false, desired.epoch, desired.fuel)?;
    let mut components = HashMap::new();
    for kind in [ComponentKind::Hello, ComponentKind::Trap, ComponentKind::HostImport, ComponentKind::FiniteWork, ComponentKind::Spin] {
        let component = Component::new(&engine, component_bytes(kind)).map_err(|e| format!("component {kind:?} compile error: {e:#}"))?;
        components.insert(kind, component);
    }
    let pid = backend_pid();
    let boot = backend_boot();
    let engine_id = format!("z4eng-p{pid}-b{boot}-{}", unix_ms());
    let ticker = if desired.ticker && desired.epoch {
        Some(spawn_ticker(engine.clone(), desired.interval_ms, format!("{}-t0", engine_id), None))
    } else {
        None
    };
    register_exit_hook_once();
    if let Some((_, path, _, _)) = evidence {
        note(&format!("exit_evidence_file={path}"));
    }
    Ok(BackendRuntime {
        engine,
        components,
        engine_id,
        backend_pid: pid,
        backend_boot: boot,
        config: desired,
        ticker,
        created_instant: Instant::now(),
        creation_ns: create_started.elapsed().as_nanos(),
    })
}

fn ensure_runtime() -> Result<(), String> {
    let mut guard = lock_unpoison(&RUNTIME);
    if guard.is_none() {
        *guard = Some(initialize_runtime()?);
    }
    Ok(())
}

fn persistent_parts(kind: ComponentKind) -> Result<(Engine, Component, String), String> {
    ensure_runtime()?;
    let guard = lock_unpoison(&RUNTIME);
    let runtime = guard.as_ref().ok_or_else(|| "backend runtime missing after initialization".to_string())?;
    let component = runtime.components.get(&kind).cloned().ok_or_else(|| format!("missing cached component {kind:?}"))?;
    Ok((runtime.engine.clone(), component, runtime.engine_id.clone()))
}

fn note(value: &str) {
    lock_unpoison(&PROBE_NOTES).push(format!("{}:{}", unix_ms(), value));
}

fn describe_error(stage: &str, error: wasmtime::Error) -> WasmErrorInfo {
    let trap_variant = error.downcast_ref::<wasmtime::Trap>().map(|trap| format!("{trap:?}"));
    let chain_preview = error.chain().take(4).map(|x| x.to_string()).collect::<Vec<_>>().join(" | ");
    WasmErrorInfo {
        stage: stage.to_string(),
        message: format!("{error:#}"),
        trap_variant,
        root_cause_is_trap: error.root_cause().is::<wasmtime::Trap>(),
        chain_preview,
    }
}

fn invoke_component(
    engine: &Engine,
    component: &Component,
    mode: HostMode,
    input: &[u8],
    fuel_units: Option<u64>,
    epoch_deadline: Option<u64>,
    manual_epoch_increment: bool,
) -> InvokeOutcome {
    let mut linker = Linker::<HostState>::new(engine);
    let engine_for_host = engine.clone();
    let spin_for_reentry = if mode == HostMode::FutureReentry {
        Component::new(engine, SPIN_COMPONENT).ok()
    } else {
        None
    };
    if let Err(error) = linker.root().func_wrap("trigger-error", move |mut store_ctx, ()| -> wasmtime::Result<()> {
        match mode {
            HostMode::Normal => Ok(()),
            HostMode::ProtectedPgError => trigger_protected_pg_error(),
            HostMode::CancelLoop => trigger_cancel_loop(),
            HostMode::FutureReentry => {
                let message = match &spin_for_reentry {
                    Some(spin) => run_inner_reentry_spin(&engine_for_host, spin, 5),
                    None => "inner spin component compile failed".to_string(),
                };
                store_ctx.data_mut().events.push(format!("future_reentry_inner={}", message));
                Ok(())
            }
        }
    }) {
        return InvokeOutcome {
            result: Err(describe_error("linker-func-wrap", error)),
            fuel_before: fuel_units,
            fuel_after: None,
            memory_growing_calls: 0,
            table_growing_calls: 0,
            instantiate_ns: 0,
            call_ns: 0,
            events: vec![],
        };
    }

    let mut store = Store::new(engine, HostState { limiter: AuditLimiter::new(), events: Vec::new() });
    store.limiter(|state| &mut state.limiter);
    if let Some(fuel) = fuel_units {
        if let Err(error) = store.set_fuel(fuel) {
            if !format!("{error:#}").contains("fuel is not configured") {
                return InvokeOutcome {
                    result: Err(describe_error("set-fuel", error)),
                    fuel_before: fuel_units,
                    fuel_after: None,
                    memory_growing_calls: 0,
                    table_growing_calls: 0,
                    instantiate_ns: 0,
                    call_ns: 0,
                    events: vec![],
                };
            }
        }
    }
    if let Some(deadline) = epoch_deadline {
        store.epoch_deadline_trap();
        store.set_epoch_deadline(deadline);
        if manual_epoch_increment {
            engine.increment_epoch();
        }
    }
    let instantiate_start = Instant::now();
    let instance = match linker.instantiate(&mut store, component) {
        Ok(instance) => instance,
        Err(error) => {
            return InvokeOutcome {
                result: Err(describe_error("instantiate", error)),
                fuel_before: fuel_units,
                fuel_after: store.get_fuel().ok(),
                memory_growing_calls: store.data().limiter.memory_growing_calls,
                table_growing_calls: store.data().limiter.table_growing_calls,
                instantiate_ns: instantiate_start.elapsed().as_nanos(),
                call_ns: 0,
                events: store.data().events.clone(),
            }
        }
    };
    let instantiate_ns = instantiate_start.elapsed().as_nanos();
    let probe = match instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "probe") {
        Ok(probe) => probe,
        Err(error) => {
            return InvokeOutcome {
                result: Err(describe_error("get-typed-func", error)),
                fuel_before: fuel_units,
                fuel_after: store.get_fuel().ok(),
                memory_growing_calls: store.data().limiter.memory_growing_calls,
                table_growing_calls: store.data().limiter.table_growing_calls,
                instantiate_ns,
                call_ns: 0,
                events: store.data().events.clone(),
            }
        }
    };
    let call_start = Instant::now();
    let call_result = probe.call(&mut store, (input.to_vec(),));
    let call_ns = call_start.elapsed().as_nanos();
    let fuel_after = store.get_fuel().ok();
    let events = store.data().events.clone();
    let memory_growing_calls = store.data().limiter.memory_growing_calls;
    let table_growing_calls = store.data().limiter.table_growing_calls;
    match call_result {
        Ok((output,)) => InvokeOutcome {
            result: Ok(output),
            fuel_before: fuel_units,
            fuel_after,
            memory_growing_calls,
            table_growing_calls,
            instantiate_ns,
            call_ns,
            events,
        },
        Err(error) => InvokeOutcome {
            result: Err(describe_error("typed-call", error)),
            fuel_before: fuel_units,
            fuel_after,
            memory_growing_calls,
            table_growing_calls,
            instantiate_ns,
            call_ns,
            events,
        },
    }
}

fn trigger_guarded_pg_error() -> wasmtime::Result<()> {
    Spi::connect(|_client| unsafe {
        pg_sys::SPI_execute(c"select 1/0".as_ptr(), false, 0);
    });
    Ok(())
}

fn interruptible_host_loop_ms(ms: u64) {
    let start = Instant::now();
    while start.elapsed() < Duration::from_millis(ms) {
        unsafe {
            if pg_sys::InterruptPending != 0 {
                pg_sys::ProcessInterrupts();
            }
        }
        std::thread::sleep(Duration::from_millis(2));
    }
}

fn summarize_report(kind: &str, report: &pgrx::pg_sys::panic::ErrorReportWithLevel) -> String {
    format!("kind={kind} level={:?} sqlerrcode={:?} message={}", report.level(), report.sql_error_code(), report.message())
}

fn summarize_caught(error: &CaughtError) -> String {
    match error {
        CaughtError::PostgresError(report) => summarize_report("postgres-error", report),
        CaughtError::ErrorReport(report) => summarize_report("rust-error-report", report),
        CaughtError::RustPanic { ereport, payload } => format!("kind=rust-panic message={} payload_type={:?}", ereport.message(), payload.type_id()),
    }
}

fn caught_sqlerrcode(error: &CaughtError) -> Option<PgSqlErrorCode> {
    match error {
        CaughtError::PostgresError(report) => Some(report.sql_error_code()),
        CaughtError::ErrorReport(report) => Some(report.sql_error_code()),
        CaughtError::RustPanic { .. } => None,
    }
}

fn is_query_cancel(error: &CaughtError) -> bool {
    caught_sqlerrcode(error) == Some(PgSqlErrorCode::ERRCODE_QUERY_CANCELED)
}

fn protected_pg_section(cancel_loop: bool) -> String {
    let old_context = unsafe { pg_sys::CurrentMemoryContext };
    let old_owner = unsafe { pg_sys::CurrentResourceOwner };
    let before_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    let outcome = PgTryBuilder::new(|| {
        unsafe {
            pg_sys::BeginInternalSubTransaction(std::ptr::null());
        }
        if cancel_loop {
            interruptible_host_loop_ms(5000);
        } else {
            let _ = trigger_guarded_pg_error();
        }
        unsafe {
            pg_sys::ReleaseCurrentSubTransaction();
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::CurrentResourceOwner = old_owner;
        }
        "completed".to_string()
    })
    .catch_others(|error| {
        let cancel = is_query_cancel(&error);
        let summary = summarize_caught(&error);
        unsafe {
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::RollbackAndReleaseCurrentSubTransaction();
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::CurrentResourceOwner = old_owner;
        }
        format!("caught cancel={cancel} {summary}")
    })
    .execute();
    let after_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    format!("{outcome}; before_nest={before_nest}; after_nest={after_nest}")
}

struct BoundarySentinel {
    label: &'static str,
}

impl BoundarySentinel {
    fn new(label: &'static str) -> Self {
        Self { label }
    }
}

impl Drop for BoundarySentinel {
    fn drop(&mut self) {
        lock_unpoison(&HOST_DROP_EVENTS).push((self.label.to_string(), unix_ns()));
    }
}

fn host_drop_events_json() -> String {
    let events = lock_unpoison(&HOST_DROP_EVENTS);
    let rows = events.iter().map(|(label, ns)| {
        format!("{{\"label\":\"{}\",\"dropped_at_ns\":{}}}", json_escape(label), ns)
    }).collect::<Vec<_>>().join(",");
    format!("[{rows}]")
}

fn protected_pg_section_with_sentinels(cancel_loop: bool) -> String {
    lock_unpoison(&HOST_DROP_EVENTS).clear();
    let typed_call_caller = BoundarySentinel::new("typed_call_caller_boundary");
    let wasmtime_host_frame = BoundarySentinel::new("wasmtime_host_frame_boundary");
    let host_callback_entry = BoundarySentinel::new("host_callback_entry_guard");
    let inner_pg_section = BoundarySentinel::new("inner_protected_pg_section_boundary");
    let outcome = protected_pg_section(cancel_loop);
    drop(inner_pg_section);
    drop(host_callback_entry);
    drop(wasmtime_host_frame);
    drop(typed_call_caller);
    outcome
}

fn trigger_protected_pg_error() -> wasmtime::Result<()> {
    let outcome = protected_pg_section_with_sentinels(false);
    Err(wasmtime::Error::msg(format!("protected_pg_error_converted {outcome}")))
}

fn trigger_cancel_loop() -> wasmtime::Result<()> {
    let outcome = protected_pg_section_with_sentinels(true);
    if outcome.contains("cancel=true") {
        Err(wasmtime::Error::msg(format!("query_canceled_host_import {outcome}")))
    } else {
        Ok(())
    }
}

fn run_inner_reentry_spin(engine: &Engine, spin: &Component, deadline: u64) -> String {
    let linker = Linker::<HostState>::new(engine);
    let mut store = Store::new(engine, HostState { limiter: AuditLimiter::new(), events: Vec::new() });
    store.limiter(|state| &mut state.limiter);
    store.epoch_deadline_trap();
    store.set_epoch_deadline(deadline);
    let started = Instant::now();
    let result = (|| -> wasmtime::Result<String> {
        let instance = linker.instantiate(&mut store, spin)?;
        let probe = instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "probe")?;
        let _ = probe.call(&mut store, (Vec::new(),))?;
        Ok("inner_spin_unexpected_success".to_string())
    })();
    match result {
        Ok(msg) => format!("{msg} elapsed_ms={}", started.elapsed().as_millis()),
        Err(error) => {
            let info = describe_error("inner-typed-call", error);
            format!(
                "inner_error trap={} root_trap={} elapsed_ms={} stage={}",
                info.trap_variant.unwrap_or_else(|| "none".to_string()),
                info.root_cause_is_trap,
                started.elapsed().as_millis(),
                info.stage
            )
        }
    }
}

fn external_error(message: String) -> ! {
    ereport!(ERROR, PgSqlErrorCode::ERRCODE_EXTERNAL_ROUTINE_EXCEPTION, message);
}

fn budget_error(message: String) -> ! {
    ereport!(ERROR, PgSqlErrorCode::ERRCODE_INSUFFICIENT_RESOURCES, message);
}

fn query_cancel_error(message: String) -> ! {
    ereport!(ERROR, PgSqlErrorCode::ERRCODE_QUERY_CANCELED, message);
}

fn current_ticker_ticks() -> Option<u64> {
    lock_unpoison(&RUNTIME).as_ref().and_then(|rt| rt.ticker.as_ref()).map(|t| t.ticks())
}

fn store_last_boundary_report(report: String) {
    *lock_unpoison(&LAST_BOUNDARY_REPORT) = Some(report);
}

fn record_guest_boundary(info: &WasmErrorInfo, outcome: &InvokeOutcome, probe_label: &str, cancel_pending: bool, sqlstate: &str, class_tag: &str) {
    let now = unix_ns();
    let trap = info.trap_variant.clone().unwrap_or_else(|| "none".to_string());
    let report = format!(
        "{{\"schema\":\"v26-z4-boundary-receipt-v1\",\"probe_label\":\"{}\",\"cancel_requested_at_ns\":null,\"cancel_observed_at_ns\":{},\"typed_trap\":{},\"trap_observed_at_ns\":{},\"fuel_before\":{},\"fuel_remaining\":{},\"epoch_at_trap\":{},\"sqlstate\":\"{}\",\"class_tag\":\"{}\",\"ordering_source\":\"backend boundary detection plus observer cancel timestamp merged by harness\",\"typed_call_returned_error\":{},\"guest_output_after_interruption\":false,\"stage\":\"{}\",\"root_cause_is_trap\":{}}}",
        json_escape(probe_label),
        if cancel_pending { now.to_string() } else { "null".to_string() },
        if info.trap_variant.is_some() { format!("\"{}\"", json_escape(&trap)) } else { "null".to_string() },
        now,
        opt_u64_json(outcome.fuel_before),
        opt_u64_json(outcome.fuel_after),
        opt_u64_json(current_ticker_ticks()),
        sqlstate,
        class_tag,
        matches!(outcome.result, Err(_)),
        json_escape(&info.stage),
        info.root_cause_is_trap
    );
    store_last_boundary_report(report);
}

fn guest_boundary_error(info: WasmErrorInfo, probe_label: &str, outcome: &InvokeOutcome) -> ! {
    let cancel_pending = unsafe { pg_sys::QueryCancelPending != 0 || pg_sys::InterruptPending != 0 };
    let trap = info.trap_variant.clone().unwrap_or_else(|| "none".to_string());
    note(&format!("{probe_label}:trap={trap}:cancel_pending={cancel_pending}:stage={}", info.stage));
    if cancel_pending {
        let class_tag = if trap == "Interrupt" {
            "cancel_with_epoch_interruption"
        } else if trap == "OutOfFuel" {
            "cancel_with_fuel_interruption"
        } else {
            "query_canceled_guest_interruption"
        };
        record_guest_boundary(&info, outcome, probe_label, true, "57014", class_tag);
        unsafe { pg_sys::ProcessInterrupts() };
        query_cancel_error(format!("z4 {probe_label}: cancel observed with wasm trap; class_tag={class_tag} trap={trap}"));
    }
    if trap == "Interrupt" {
        record_guest_boundary(&info, outcome, probe_label, false, "53000", "budget_exhausted_epoch");
        budget_error(format!("z4 {probe_label}: class_tag=budget_exhausted_epoch trap=Interrupt"));
    }
    if trap == "OutOfFuel" {
        record_guest_boundary(&info, outcome, probe_label, false, "53000", "budget_exhausted_fuel");
        budget_error(format!("z4 {probe_label}: class_tag=budget_exhausted_fuel trap=OutOfFuel"));
    }
    record_guest_boundary(&info, outcome, probe_label, false, "38000", "ordinary_guest_trap");
    external_error(format!("z4 {probe_label}: wasm trap/error stage={} trap={} message={}", info.stage, trap, info.message))
}

fn invoke_persistent(kind: ComponentKind, mode: HostMode, input: &[u8], fuel: Option<u64>, deadline: Option<u64>) -> Result<InvokeOutcome, String> {
    let (engine, component, _) = persistent_parts(kind)?;
    Ok(invoke_component(&engine, &component, mode, input, fuel, deadline, false))
}

fn invoke_fresh(kind: ComponentKind, input: &[u8], mach: bool, signals: bool, epoch: bool, fuel: bool, fuel_units: Option<u64>, deadline: Option<u64>) -> Result<InvokeOutcome, String> {
    let engine = make_engine(mach, signals, epoch, fuel)?;
    let component = Component::new(&engine, component_bytes(kind)).map_err(|e| format!("component compile error: {e:#}"))?;
    Ok(invoke_component(&engine, &component, HostMode::Normal, input, fuel_units, deadline, false))
}

fn outcome_metrics(outcome: &InvokeOutcome) -> String {
    let (trap, stage) = match &outcome.result {
        Ok(_) => ("none".to_string(), "success".to_string()),
        Err(e) => (e.trap_variant.clone().unwrap_or_else(|| "none".to_string()), e.stage.clone()),
    };
    format!(
        "stage={} trap={} fuel_before={:?} fuel_after={:?} instantiate_ns={} call_ns={} memory_calls={} table_calls={} events={:?}",
        stage, trap, outcome.fuel_before, outcome.fuel_after, outcome.instantiate_ns, outcome.call_ns, outcome.memory_growing_calls, outcome.table_growing_calls, outcome.events
    )
}

fn runtime_info_json() -> String {
    let configured = *lock_unpoison(&DESIRED_CONFIG);
    let guard = lock_unpoison(&RUNTIME);
    let evidence = lock_unpoison(&EVIDENCE_FILE).as_ref().map(|f| f.path.display().to_string());
    match guard.as_ref() {
        Some(rt) => format!(
            "{{\"runtime_exists\":true,\"backend_pid\":{},\"backend_boot\":{},\"engine_id\":\"{}\",\"engine_age_ms\":{},\"engine_creation_ns\":{},\"config\":{{\"macos_use_mach_ports\":false,\"signals_based_traps\":false,\"epoch_interruption\":{},\"consume_fuel\":{},\"async_effective\":false,\"parallel_compilation_effective\":false,\"compiler\":\"cranelift\",\"max_wasm_stack_bytes\":{}}},\"ticker\":{{\"present\":{},\"ticks\":{},\"interval_ms\":{},\"signal_mask_rc\":{},\"thread\":\"{}\"}},\"exit_hook_registered\":{},\"evidence_file\":{}}}",
            rt.backend_pid,
            rt.backend_boot,
            json_escape(&rt.engine_id),
            rt.created_instant.elapsed().as_millis(),
            rt.creation_ns,
            rt.config.epoch,
            rt.config.fuel,
            MAX_WASM_STACK,
            rt.ticker.is_some(),
            rt.ticker.as_ref().map(|t| t.ticks()).unwrap_or(0),
            rt.ticker.as_ref().map(|t| t.interval_ms).unwrap_or(0),
            rt.ticker.as_ref().and_then(|t| t.signal_mask_rc()).map(|x| x.to_string()).unwrap_or_else(|| "null".to_string()),
            json_escape(&rt.ticker.as_ref().and_then(|t| t.thread_identity()).unwrap_or_default()),
            EXIT_HOOK_REGISTERED.load(AtomicOrdering::SeqCst),
            evidence.map(|p| format!("\"{}\"", json_escape(&p))).unwrap_or_else(|| "null".to_string())
        ),
        None => format!(
            "{{\"runtime_exists\":false,\"backend_pid\":{},\"backend_boot\":{},\"configured\":{{\"epoch_interruption\":{},\"consume_fuel\":{},\"ticker\":{},\"interval_ms\":{}}},\"exit_hook_registered\":{},\"evidence_file\":{}}}",
            backend_pid(),
            backend_boot(),
            configured.epoch,
            configured.fuel,
            configured.ticker,
            configured.interval_ms,
            EXIT_HOOK_REGISTERED.load(AtomicOrdering::SeqCst),
            evidence.map(|p| format!("\"{}\"", json_escape(&p))).unwrap_or_else(|| "null".to_string())
        ),
    }
}

fn validate_scratch_dir(path: &str) -> Result<PathBuf, String> {
    let p = PathBuf::from(path);
    if !p.is_absolute() { return Err("evidence directory must be absolute".to_string()); }
    if !p.is_dir() { return Err(format!("evidence directory does not exist or is not a directory: {path}")); }
    let text = p.display().to_string();
    if !(text.contains("z4") || text.starts_with("/tmp/") || text.starts_with("/var/folders/") || text.starts_with("/private/tmp/")) {
        return Err("evidence directory must be an explicit Z4/scratch path".to_string());
    }
    Ok(p)
}

#[pg_guard]
pub extern "C-unwind" fn _PG_init() {
    #[cfg(feature = "positive-control")]
    {
        if let Ok(engine) = make_engine(false, false, true, true) {
            let id = format!("z4-pre-fork-engine-p{}-{}", unsafe { libc::getpid() }, unix_ms());
            std::mem::forget(engine);
            let mut slot = lock_unpoison(&PRE_FORK_ENGINE);
            if slot.is_none() {
                *slot = Some(id);
            }
        }
    }
}

#[pg_extern]
fn z4_configure_evidence_dir(path: &str) -> String {
    match validate_scratch_dir(path) {
        Ok(p) => {
            *lock_unpoison(&EVIDENCE_DIR) = Some(p.clone());
            format!("evidence_dir_configured={}", p.display())
        }
        Err(e) => external_error(format!("z4 evidence dir rejected: {e}")),
    }
}

#[pg_extern]
fn z4_configure_runtime(epoch_interruption: bool, consume_fuel: bool, ticker_enabled: bool, interval_ms: i64) -> String {
    if lock_unpoison(&RUNTIME).is_some() {
        external_error("z4 runtime already initialized; runtime config must be set before first wasm use".to_string());
    }
    if interval_ms < 1 || interval_ms > 10_000 {
        external_error("z4 ticker interval must be in [1,10000] ms".to_string());
    }
    *lock_unpoison(&DESIRED_CONFIG) = DesiredRuntimeConfig {
        epoch: epoch_interruption,
        fuel: consume_fuel,
        ticker: ticker_enabled,
        interval_ms: interval_ms as u64,
    };
    format!("runtime_configured epoch={epoch_interruption} fuel={consume_fuel} ticker={ticker_enabled} interval_ms={interval_ms}")
}

#[pg_extern]
fn z4_inspect() -> String {
    runtime_info_json()
}

#[pg_extern]
fn z4_persistent_info() -> String {
    if let Err(e) = ensure_runtime() { external_error(format!("z4 runtime initialization failed: {e}")); }
    runtime_info_json()
}

#[pg_extern]
fn z4_debug_xact_state() -> String {
    unsafe {
        format!(
            "nest_level={} is_subtransaction={} interrupt_pending={} query_cancel_pending={}",
            pg_sys::GetCurrentTransactionNestLevel(),
            pg_sys::IsSubTransaction(),
            pg_sys::InterruptPending,
            pg_sys::QueryCancelPending
        )
    }
}

#[pg_extern]
fn z4_residue_probe() -> String {
    let notes = lock_unpoison(&PROBE_NOTES).clone();
    let notes_json = notes.iter().map(|n| format!("\"{}\"", json_escape(n))).collect::<Vec<_>>().join(",");
    format!("{{\"debug\":\"{}\",\"probe_notes\":[{}]}}", json_escape(&z4_debug_xact_state()), notes_json)
}

#[pg_extern]
fn z4_hello(input: Vec<u8>) -> Vec<u8> {
    let outcome = match invoke_persistent(ComponentKind::Hello, HostMode::Normal, &input, Some(DEFAULT_FUEL), Some(100000)) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 persistent hello setup failed: {e}")),
    };
    match outcome.result {
        Ok(output) => output,
        Err(ref e) => guest_boundary_error(e.clone(), "persistent_hello", &outcome),
    }
}

#[pg_extern]
fn z4_hello_metrics(input: Vec<u8>) -> String {
    let outcome = match invoke_persistent(ComponentKind::Hello, HostMode::Normal, &input, Some(DEFAULT_FUEL), Some(100000)) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 persistent hello metrics setup failed: {e}")),
    };
    let (success, output_hex, trap, stage, error_message) = match &outcome.result {
        Ok(bytes) => (true, hex_encode(bytes), "none".to_string(), "success".to_string(), "".to_string()),
        Err(e) => (false, "".to_string(), e.trap_variant.clone().unwrap_or_else(|| "none".to_string()), e.stage.clone(), e.message.clone()),
    };
    format!(
        "{{\"schema\":\"v26-z4-hello-row-v1\",\"input_bytes_hex\":\"{}\",\"output_bytes_hex\":\"{}\",\"success\":{},\"trap_variant\":\"{}\",\"stage\":\"{}\",\"error_message\":\"{}\",\"fuel_before\":{},\"fuel_after\":{},\"instantiate_ns\":{},\"typed_call_wall_ns\":{},\"memory_growing_calls\":{},\"table_growing_calls\":{}}}",
        hex_encode(&input),
        output_hex,
        success,
        json_escape(&trap),
        json_escape(&stage),
        json_escape(&error_message),
        opt_u64_json(outcome.fuel_before),
        opt_u64_json(outcome.fuel_after),
        outcome.instantiate_ns,
        outcome.call_ns,
        outcome.memory_growing_calls,
        outcome.table_growing_calls
    )
}

#[pg_extern]
fn z4_trap(input: Vec<u8>) -> Vec<u8> {
    let outcome = match invoke_persistent(ComponentKind::Trap, HostMode::Normal, &input, Some(DEFAULT_FUEL), Some(100000)) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 persistent trap setup failed: {e}")),
    };
    match outcome.result {
        Ok(output) => output,
        Err(ref e) => guest_boundary_error(e.clone(), "persistent_trap", &outcome),
    }
}

#[pg_extern]
fn z4_fresh_hello(input: Vec<u8>, mach: bool, signals: bool, epoch: bool, fuel: bool) -> Vec<u8> {
    let outcome = match invoke_fresh(ComponentKind::Hello, &input, mach, signals, epoch, fuel, if fuel { Some(DEFAULT_FUEL) } else { None }, if epoch { Some(100000) } else { None }) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 fresh hello setup failed: {e}")),
    };
    match outcome.result {
        Ok(output) => output,
        Err(ref e) => guest_boundary_error(e.clone(), "fresh_hello", &outcome),
    }
}

#[pg_extern]
fn z4_fresh_trap(input: Vec<u8>, mach: bool, signals: bool, epoch: bool, fuel: bool) -> Vec<u8> {
    let outcome = match invoke_fresh(ComponentKind::Trap, &input, mach, signals, epoch, fuel, if fuel { Some(DEFAULT_FUEL) } else { None }, if epoch { Some(100000) } else { None }) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 fresh trap setup failed: {e}")),
    };
    match outcome.result {
        Ok(output) => output,
        Err(ref e) => guest_boundary_error(e.clone(), "fresh_trap", &outcome),
    }
}

#[pg_extern]
fn z4_prepare_idle_store(epoch_deadline_ticks: i64) -> String {
    if epoch_deadline_ticks < 0 { external_error("epoch deadline must be non-negative".to_string()); }
    let (engine, component, engine_id) = match persistent_parts(ComponentKind::Hello) {
        Ok(v) => v,
        Err(e) => external_error(format!("z4 prepare idle setup failed: {e}")),
    };
    let mut store = Store::new(&engine, HostState { limiter: AuditLimiter::new(), events: Vec::new() });
    store.limiter(|state| &mut state.limiter);
    let _ = store.set_fuel(DEFAULT_FUEL);
    store.epoch_deadline_trap();
    store.set_epoch_deadline(epoch_deadline_ticks as u64);
    let linker = Linker::<HostState>::new(&engine);
    match linker.instantiate(&mut store, &component) {
        Ok(_) => format!("idle_store_prepared engine_id={engine_id} deadline={epoch_deadline_ticks}; store_dropped_without_typed_call"),
        Err(e) => external_error(format!("z4 idle store instantiate failed: {e:#}")),
    }
}

fn shutdown_current_ticker() -> Option<TickerShutdown> {
    let ticker = {
        let mut guard = lock_unpoison(&RUNTIME);
        guard.as_mut().and_then(|rt| rt.ticker.take())
    };
    ticker.map(|t| t.shutdown())
}

#[pg_extern]
fn z4_ticker_status() -> String {
    runtime_info_json()
}

#[pg_extern]
fn z4_ticker_stop() -> String {
    match shutdown_current_ticker() {
        Some(s) => format!("ticker_stopped id={} join_error={} latency_ms={} ticks={} signal_mask_rc={}", s.id, s.join_error, s.join_latency_ms, s.ticks, s.signal_mask_rc.map(|x| x.to_string()).unwrap_or_else(|| "null".to_string())),
        None => "ticker_not_present".to_string(),
    }
}

fn restart_ticker_with_hook(interval_ms: i64, hook: Option<unsafe fn()>) -> Result<String, String> {
    ensure_runtime()?;
    let old = shutdown_current_ticker();
    let mut guard = lock_unpoison(&RUNTIME);
    let rt = guard.as_mut().ok_or_else(|| "runtime missing".to_string())?;
    let id = format!("{}-t{}", rt.engine_id, unix_ms());
    rt.ticker = Some(spawn_ticker(rt.engine.clone(), interval_ms as u64, id.clone(), hook));
    Ok(format!("ticker_restarted id={id} interval_ms={interval_ms} old={:?}", old.map(|s| (s.join_error, s.join_latency_ms, s.ticks))))
}

#[pg_extern]
fn z4_ticker_restart(interval_ms: i64) -> String {
    if interval_ms < 1 || interval_ms > 10_000 { external_error("ticker interval out of range".to_string()); }
    match restart_ticker_with_hook(interval_ms, None) {
        Ok(s) => s,
        Err(e) => external_error(format!("ticker restart failed: {e}")),
    }
}

#[pg_extern]
fn z4_shutdown_runtime() -> String {
    let ticker = shutdown_current_ticker();
    let mut guard = lock_unpoison(&RUNTIME);
    let had = guard.take().is_some();
    format!("runtime_shutdown had_runtime={had} ticker={:?}", ticker.map(|s| (s.join_error, s.join_latency_ms, s.ticks)))
}

#[pg_extern]
fn z4_finite_work(iterations: i64, fuel_units: i64, epoch_deadline_ticks: i64) -> String {
    if iterations < 0 { external_error("iterations must be non-negative".to_string()); }
    let input = (iterations as u64).to_le_bytes();
    let fuel = if fuel_units >= 0 { Some(fuel_units as u64) } else { None };
    let deadline = if epoch_deadline_ticks >= 0 { Some(epoch_deadline_ticks as u64) } else { None };
    let outcome = match invoke_persistent(ComponentKind::FiniteWork, HostMode::Normal, &input, fuel, deadline) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 finite setup failed: {e}")),
    };
    let (success, output_hex, completed, trap, stage, error_message) = match &outcome.result {
        Ok(bytes) => {
            let done = if bytes.len() == 8 { u64::from_le_bytes(bytes[..8].try_into().unwrap()) } else { u64::MAX };
            (true, hex_encode(bytes), done, "none".to_string(), "success".to_string(), "".to_string())
        }
        Err(e) => (false, "".to_string(), 0, e.trap_variant.clone().unwrap_or_else(|| "none".to_string()), e.stage.clone(), e.message.clone()),
    };
    let consumed = match (outcome.fuel_before, outcome.fuel_after) {
        (Some(before), Some(after)) => format!("{}", before.saturating_sub(after)),
        _ => "null".to_string(),
    };
    format!(
        "{{\"schema\":\"v26-z4-finite-work-row-v1\",\"iterations\":{},\"input_bytes_hex\":\"{}\",\"output_bytes_hex\":\"{}\",\"completed_iterations\":{},\"success\":{},\"trap_variant\":\"{}\",\"stage\":\"{}\",\"error_message\":\"{}\",\"fuel_before\":{},\"fuel_after\":{},\"consumed_fuel\":{},\"instantiate_ns\":{},\"typed_call_wall_ns\":{},\"memory_growing_calls\":{},\"table_growing_calls\":{}}}",
        iterations,
        hex_encode(&input),
        output_hex,
        completed,
        success,
        json_escape(&trap),
        json_escape(&stage),
        json_escape(&error_message),
        opt_u64_json(outcome.fuel_before),
        opt_u64_json(outcome.fuel_after),
        consumed,
        outcome.instantiate_ns,
        outcome.call_ns,
        outcome.memory_growing_calls,
        outcome.table_growing_calls
    )
}

#[pg_extern]
fn z4_guest_spin(epoch_deadline_ticks: i64, fuel_units: i64) -> String {
    let fuel = if fuel_units >= 0 { Some(fuel_units as u64) } else { None };
    let deadline = if epoch_deadline_ticks >= 0 { Some(epoch_deadline_ticks as u64) } else { None };
    let outcome = match invoke_persistent(ComponentKind::Spin, HostMode::Normal, &[], fuel, deadline) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 spin setup failed: {e}")),
    };
    match outcome.result {
        Ok(_) => external_error("z4 spin component unexpectedly returned normally".to_string()),
        Err(ref e) => guest_boundary_error(e.clone(), "guest_spin", &outcome),
    }
}

#[pg_extern]
fn z4_manual_epoch_spin(epoch_deadline_ticks: i64) -> String {
    if epoch_deadline_ticks < 0 { external_error("deadline must be non-negative".to_string()); }
    let (engine, component, _) = match persistent_parts(ComponentKind::Spin) {
        Ok(v) => v,
        Err(e) => external_error(format!("z4 manual epoch setup failed: {e}")),
    };
    let outcome = invoke_component(&engine, &component, HostMode::Normal, &[], Some(DEFAULT_FUEL), Some(epoch_deadline_ticks as u64), true);
    match outcome.result {
        Ok(_) => external_error("z4 manual spin unexpectedly returned".to_string()),
        Err(ref e) => guest_boundary_error(e.clone(), "manual_epoch_spin", &outcome),
    }
}

#[pg_extern]
fn z4_host_import_pg_error_probe() -> String {
    let outcome = match invoke_persistent(ComponentKind::HostImport, HostMode::ProtectedPgError, b"z4-host", Some(DEFAULT_FUEL), Some(100000)) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 host pg-error setup failed: {e}")),
    };
    format!("host_pg_error_result={} metrics={}", outcome_metrics(&outcome), outcome.result.err().map(|e| e.message).unwrap_or_else(|| "unexpected-success".to_string()))
}

#[pg_extern]
fn z4_host_import_cancel_probe() -> String {
    let outcome = match invoke_persistent(ComponentKind::HostImport, HostMode::CancelLoop, b"z4-cancel", None, None) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 host cancel setup failed: {e}")),
    };
    match outcome.result {
        Ok(bytes) => format!("host_cancel_completed_without_cancel output={} events={:?}", String::from_utf8_lossy(&bytes), outcome.events),
        Err(e) if e.message.contains("query_canceled_host_import") => {
            let report = format!(
                "{{\"schema\":\"v26-z4-boundary-receipt-v1\",\"probe_label\":\"host_import_cancel\",\"cancel_requested_at_ns\":null,\"cancel_observed_at_ns\":{},\"typed_trap\":null,\"trap_observed_at_ns\":null,\"fuel_before\":null,\"fuel_remaining\":null,\"epoch_at_trap\":{},\"sqlstate\":\"57014\",\"class_tag\":\"query_canceled_host_import\",\"ordering_source\":\"protected host cancel conversion plus observer timeout/cancel timestamp merged by harness\",\"typed_call_returned_error\":true,\"guest_output_after_interruption\":false,\"host_error_message\":\"{}\"}}",
                unix_ns(),
                opt_u64_json(current_ticker_ticks()),
                json_escape(&e.message)
            );
            store_last_boundary_report(report);
            query_cancel_error(format!("z4 query_canceled_host_import converted at outer SQL boundary; class_tag=query_canceled_host_import"))
        }
        Err(e) => external_error(format!("z4 host cancel unexpected error: {}", e.message)),
    }
}

#[pg_extern]
fn z4_future_reentry_probe() -> String {
    let outcome = match invoke_persistent(ComponentKind::HostImport, HostMode::FutureReentry, b"z4-reentry", None, Some(60)) {
        Ok(o) => o,
        Err(e) => external_error(format!("z4 future reentry setup failed: {e}")),
    };
    match outcome.result {
        Ok(ref bytes) => format!("future_reentry_outer_completed output={} events={:?} metrics={}", String::from_utf8_lossy(bytes), outcome.events.clone(), outcome_metrics(&outcome)),
        Err(e) => format!("future_reentry_outer_error trap={} message={} events={:?}", e.trap_variant.unwrap_or_else(|| "none".to_string()), e.message, outcome.events),
    }
}

#[pg_extern]
fn z4_last_boundary_report() -> String {
    lock_unpoison(&LAST_BOUNDARY_REPORT).clone().unwrap_or_else(|| "{}".to_string())
}

#[pg_extern]
fn z4_host_drop_events() -> String {
    host_drop_events_json()
}

#[pg_extern]
fn z4_direct_sql_cancel_probe() -> String {
    interruptible_host_loop_ms(5000);
    "completed without cancellation".to_string()
}

fn hazard_armed(case_id: &str) -> bool {
    lock_unpoison(&HAZARD_ARMED_CASE).as_deref() == Some(case_id)
}

#[pg_extern]
fn z4_arm_hazard(case_id: &str, token: &str) -> String {
    if token != HAZARD_TOKEN {
        external_error("z4 hazard token mismatch; hazard probes are scratch-only and remain disarmed".to_string());
    }
    if !(case_id.starts_with("HAZ-") || case_id.starts_with("L2-POSITIVE") || case_id.starts_with("L6") || case_id.starts_with("S3-TICKER")) {
        external_error("z4 hazard arm case id is not a registered hazard/destructive case".to_string());
    }
    *lock_unpoison(&HAZARD_ARMED_CASE) = Some(case_id.to_string());
    format!("hazard_armed case={case_id}; scratch-only; normal probes unaffected")
}

#[pg_extern]
fn z4_controlled_fatal(case_id: &str) -> String {
    if !hazard_armed(case_id) || case_id != "L6" {
        external_error("z4 controlled FATAL is not armed for this backend/case".to_string());
    }
    ereport!(PgLogLevel::FATAL, PgSqlErrorCode::ERRCODE_INTERNAL_ERROR, "z4 controlled scratch FATAL probe");
    unreachable!("controlled FATAL returned to Rust");
}

#[pg_extern]
fn z4_hazard_mixed_policy(case_id: &str, first_mach: bool, first_signals: bool, second_mach: bool, second_signals: bool) -> String {
    if !hazard_armed(case_id) || !case_id.starts_with("HAZ-MIX-") {
        external_error("z4 mixed-policy hazard is not armed for this backend/case".to_string());
    }
    let first = invoke_fresh(ComponentKind::Hello, b"mixed", first_mach, first_signals, false, true, Some(DEFAULT_FUEL), None);
    let second = invoke_fresh(ComponentKind::Trap, b"mixed", second_mach, second_signals, false, true, Some(DEFAULT_FUEL), None);
    format!("mixed hazard completed first={} second={}",
        first.map(|o| outcome_metrics(&o)).unwrap_or_else(|e| format!("setup-error {e}")),
        second.map(|o| outcome_metrics(&o)).unwrap_or_else(|e| format!("setup-error {e}")))
}

#[cfg(feature = "ticker-hazards")]
unsafe fn ticker_memctx_hook() {
    let ctx = pg_sys::CurrentMemoryContext;
    if !ctx.is_null() {
        let old = (*ctx).isReset;
        (*ctx).isReset = old;
        let _read = (*ctx).mem_allocated;
    }
}

#[cfg(feature = "ticker-hazards")]
unsafe fn ticker_ereport_hook() {
    if errstart(17, std::ptr::null()) {
        errmsg(c"z4 hazard ticker PostgreSQL logging path probe".as_ptr());
        errfinish(c"z4_epoch_probe.rs".as_ptr(), 0, c"ticker_ereport_hook".as_ptr());
    }
}

#[cfg(feature = "ticker-hazards")]
unsafe extern "C" {
    fn errstart(elevel: i32, domain: *const c_char) -> bool;
    fn errfinish(filename: *const c_char, lineno: i32, funcname: *const c_char);
    fn errmsg(fmt: *const c_char, ...) -> i32;
}

#[pg_extern]
fn z4_hazard_ticker_memctx(case_id: &str) -> String {
    if !hazard_armed(case_id) || case_id != "S3-TICKER-MEMCTX" {
        external_error("z4 ticker memory-context hazard is not armed".to_string());
    }
    #[cfg(feature = "ticker-hazards")]
    unsafe {
        match restart_ticker_with_hook(10, Some(ticker_memctx_hook)) {
            Ok(s) => return format!("memctx hazard ticker started: {s}"),
            Err(e) => external_error(format!("memctx hazard start failed: {e}")),
        }
    }
    #[cfg(not(feature = "ticker-hazards"))]
    "ticker memctx hazard not compiled; rebuild scratch probe with --features ticker-hazards".to_string()
}

#[pg_extern]
fn z4_hazard_ticker_ereport(case_id: &str) -> String {
    if !hazard_armed(case_id) || case_id != "S3-TICKER-EREPORT" {
        external_error("z4 ticker ereport hazard is not armed".to_string());
    }
    #[cfg(feature = "ticker-hazards")]
    unsafe {
        match restart_ticker_with_hook(10, Some(ticker_ereport_hook)) {
            Ok(s) => return format!("ereport hazard ticker started: {s}"),
            Err(e) => external_error(format!("ereport hazard start failed: {e}")),
        }
    }
    #[cfg(not(feature = "ticker-hazards"))]
    "ticker ereport hazard not compiled; rebuild scratch probe with --features ticker-hazards".to_string()
}

#[pg_extern]
fn z4_positive_control_inspect() -> String {
    #[cfg(feature = "positive-control")]
    {
        let value = lock_unpoison(&PRE_FORK_ENGINE).clone();
        return format!("positive_control_compiled=true inherited_pre_fork_engine={value:?} backend_pid={} backend_boot={}", backend_pid(), backend_boot());
    }
    #[cfg(not(feature = "positive-control"))]
    "positive_control_compiled=false inherited_pre_fork_engine=null".to_string()
}
