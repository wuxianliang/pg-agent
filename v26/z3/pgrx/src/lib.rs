use pgrx::pg_sys;
use pgrx::pg_sys::errcodes::PgSqlErrorCode;
use pgrx::pg_sys::panic::CaughtError;
use pgrx::prelude::*;
use std::os::raw::c_char;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::time::{Duration, Instant};
use wasmtime::component::{Component, Linker};
use wasmtime::{Config, Engine, ResourceLimiter, Store, StoreLimits, StoreLimitsBuilder};

::pgrx::pg_module_magic!(name, version);

const HELLO_COMPONENT: &[u8] = include_bytes!("../components/z3-hello-component.wasm");
const TRAP_COMPONENT: &[u8] = include_bytes!("../components/z3-trap-component.wasm");
const HOST_IMPORT_COMPONENT: &[u8] = include_bytes!("../components/z3-host-import-component.wasm");
const FUEL_BUDGET: u64 = 1_000_000;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum ComponentKind {
    Hello,
    Trap,
    HostImport,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
enum HostMode {
    Normal,
    RustPanic,
    CaughtRustPanic,
    GuardedPgError,
    ProtectedPgError,
    RawPgError,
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
                .memory_size(512 * 1024 * 1024)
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
    fn memory_growing(
        &mut self,
        current: usize,
        desired: usize,
        maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        self.memory_growing_calls += 1;
        self.inner.memory_growing(current, desired, maximum)
    }

    fn table_growing(
        &mut self,
        current: usize,
        desired: usize,
        maximum: Option<usize>,
    ) -> wasmtime::Result<bool> {
        self.table_growing_calls += 1;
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

struct InvokeOutcome {
    result: Result<Vec<u8>, String>,
    fuel_before: Option<u64>,
    fuel_after: Option<u64>,
    memory_growing_calls: usize,
    table_growing_calls: usize,
    instantiate_us: u128,
    call_us: u128,
}

fn component_bytes(kind: ComponentKind) -> &'static [u8] {
    match kind {
        ComponentKind::Hello => HELLO_COMPONENT,
        ComponentKind::Trap => TRAP_COMPONENT,
        ComponentKind::HostImport => HOST_IMPORT_COMPONENT,
    }
}

fn engine(conservative: bool, fuel: bool, epoch: bool) -> Result<Engine, String> {
    let mut config = Config::new();
    config.consume_fuel(fuel);
    if epoch {
        config.epoch_interruption(true);
    }
    if conservative {
        config.macos_use_mach_ports(false);
        config.signals_based_traps(false);
    }
    Engine::new(&config).map_err(|e| format!("engine error: {e:#}"))
}

fn invoke_component(
    kind: ComponentKind,
    mode: HostMode,
    input: &[u8],
    conservative: bool,
) -> InvokeOutcome {
    let engine = match engine(conservative, true, false) {
        Ok(engine) => engine,
        Err(e) => {
            return InvokeOutcome {
                result: Err(e),
                fuel_before: None,
                fuel_after: None,
                memory_growing_calls: 0,
                table_growing_calls: 0,
                instantiate_us: 0,
                call_us: 0,
            }
        }
    };

    let result = (|| -> wasmtime::Result<(Vec<u8>, u128, u128, Option<u64>, usize, usize)> {
        let component = Component::new(&engine, component_bytes(kind))?;
        let mut linker = Linker::<HostState>::new(&engine);
        linker.root().func_wrap("trigger-error", move |_store, ()| -> wasmtime::Result<()> {
            match mode {
                HostMode::Normal => Ok(()),
                HostMode::RustPanic => panic!("z3 deliberate Rust panic in host import"),
                HostMode::CaughtRustPanic => trigger_caught_rust_panic(),
                HostMode::GuardedPgError => trigger_guarded_pg_error(),
                HostMode::ProtectedPgError => trigger_protected_pg_error(),
                HostMode::RawPgError => unsafe { trigger_raw_pg_error() },
            }
        })?;
        let state = HostState {
            limiter: AuditLimiter::new(),
        };
        let mut store = Store::new(&engine, state);
        store.limiter(|state| &mut state.limiter);
        store.set_fuel(FUEL_BUDGET)?;
        let instantiate_start = Instant::now();
        let instance = linker.instantiate(&mut store, &component)?;
        let instantiate_us = instantiate_start.elapsed().as_micros();
        let probe = instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "probe")?;
        let input_vec = input.to_vec();
        let call_start = Instant::now();
        let (output,) = probe.call(&mut store, (input_vec,))?;
        let call_us = call_start.elapsed().as_micros();
        let fuel_after = store.get_fuel().ok();
        let data = store.data();
        let memory_growing_calls = data.limiter.memory_growing_calls;
        let table_growing_calls = data.limiter.table_growing_calls;
        Ok((
            output,
            instantiate_us,
            call_us,
            fuel_after,
            memory_growing_calls,
            table_growing_calls,
        ))
    })();

    match result {
        Ok((output, instantiate_us, call_us, fuel_after, memory_growing_calls, table_growing_calls)) => InvokeOutcome {
            result: Ok(output),
            fuel_before: Some(FUEL_BUDGET),
            fuel_after,
            memory_growing_calls,
            table_growing_calls,
            instantiate_us,
            call_us,
        },
        Err(e) => InvokeOutcome {
            result: Err(format!("component error: {e:#}")),
            fuel_before: Some(FUEL_BUDGET),
            fuel_after: None,
            memory_growing_calls: 0,
            table_growing_calls: 0,
            instantiate_us: 0,
            call_us: 0,
        },
    }
}

fn trigger_guarded_pg_error() -> wasmtime::Result<()> {
    Spi::connect(|_client| unsafe {
        pg_sys::SPI_execute(c"select 1/0".as_ptr(), false, 0);
    });
    Ok(())
}

fn trigger_caught_rust_panic() -> wasmtime::Result<()> {
    let outcome = catch_unwind(AssertUnwindSafe(|| {
        panic!("z3 deliberate locally caught Rust panic in host import");
    }));
    match outcome {
        Ok(()) => Err(wasmtime::Error::msg(
            "locally caught host panic probe unexpectedly did not panic",
        )),
        Err(payload) => Err(wasmtime::Error::msg(format!(
            "host Rust panic caught inside host callback and converted to host error: payload_type={:?} panic_message_extractable={}",
            payload.type_id(),
            payload.downcast_ref::<&str>().is_some() || payload.downcast_ref::<String>().is_some()
        ))),
    }
}

fn trigger_protected_pg_error() -> wasmtime::Result<()> {
    let old_context = unsafe { pg_sys::CurrentMemoryContext };
    let old_owner = unsafe { pg_sys::CurrentResourceOwner };
    let before_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    let outcome = PgTryBuilder::new(|| {
        unsafe {
            pg_sys::BeginInternalSubTransaction(std::ptr::null());
        }
        let inner_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
        let trigger_result = trigger_guarded_pg_error();
        unsafe {
            pg_sys::ReleaseCurrentSubTransaction();
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::CurrentResourceOwner = old_owner;
        }
        match trigger_result {
            Ok(()) => format!("unexpected-success inner_nest={inner_nest}"),
            Err(error) => format!("unexpected-host-result inner_nest={inner_nest} error={error:#}"),
        }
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
        if cancel {
            error.rethrow();
        }
        format!("caught {summary}")
    })
    .execute();
    let after_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    if outcome.starts_with("caught ") {
        Err(wasmtime::Error::msg(format!(
            "protected PostgreSQL error converted inside host callback: {outcome}; before_nest={before_nest}; after_nest={after_nest}"
        )))
    } else {
        Err(wasmtime::Error::msg(format!(
            "protected PostgreSQL error probe did not observe expected PostgreSQL error: {outcome}; before_nest={before_nest}; after_nest={after_nest}"
        )))
    }
}

unsafe extern "C" {
    fn errstart(elevel: i32, domain: *const c_char) -> bool;
    fn errfinish(filename: *const c_char, lineno: i32, funcname: *const c_char);
    fn errmsg(fmt: *const c_char, ...) -> i32;
    fn errcode(sqlerrcode: i32) -> i32;
}

unsafe fn trigger_raw_pg_error() -> wasmtime::Result<()> {
    unsafe {
        if errstart(21, std::ptr::null()) {
            errcode(PgSqlErrorCode::ERRCODE_EXTERNAL_ROUTINE_EXCEPTION as i32);
            errmsg(c"z3 raw PostgreSQL error bypassing pgrx guard".as_ptr());
            errfinish(
                c"z3_pgrx.rs".as_ptr(),
                0,
                c"trigger_raw_pg_error".as_ptr(),
            );
        }
    }
    std::process::abort();
}

fn external_error(message: String) -> ! {
    ereport!(
        ERROR,
        PgSqlErrorCode::ERRCODE_EXTERNAL_ROUTINE_EXCEPTION,
        message
    );
}

fn sqlstate_text(code: PgSqlErrorCode) -> String {
    let value = code as i32 as u32;
    (0..5)
        .map(|index| {
            let sixbit = (value >> (index * 6)) & 0x3f;
            char::from_u32(sixbit + u32::from(b'0')).unwrap_or('?')
        })
        .collect()
}

fn summarize_report(kind: &str, report: &pgrx::pg_sys::panic::ErrorReportWithLevel) -> String {
    format!(
        "kind={kind} level={:?} sqlerrcode={:?} sqlstate={} message={}",
        report.level(),
        report.sql_error_code(),
        sqlstate_text(report.sql_error_code()),
        report.message()
    )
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

fn run_pgtry_probe(
    label: &str,
    body: impl FnOnce() -> String + std::panic::UnwindSafe,
) -> String {
    let outcome = PgTryBuilder::new(body)
        .catch_others(|error| summarize_caught(&error))
        .execute();
    format!("{label}=>{outcome}")
}

#[pg_extern]
fn z3_probe(input: Vec<u8>) -> Vec<u8> {
    match invoke_component(ComponentKind::Hello, HostMode::Normal, &input, false).result {
        Ok(output) => output,
        Err(e) => external_error(format!("z3 hello component failed: {e}")),
    }
}

#[pg_extern]
fn z3_probe_conservative(input: Vec<u8>) -> Vec<u8> {
    match invoke_component(ComponentKind::Hello, HostMode::Normal, &input, true).result {
        Ok(output) => output,
        Err(e) => external_error(format!("z3 conservative hello component failed: {e}")),
    }
}

#[pg_extern]
fn z3_trap_probe(input: Vec<u8>) -> Vec<u8> {
    match invoke_component(ComponentKind::Trap, HostMode::Normal, &input, false).result {
        Ok(output) => output,
        Err(e) => external_error(format!("z3 trap component failed as controlled error: {e}")),
    }
}

#[pg_extern]
fn z3_trap_probe_conservative(input: Vec<u8>) -> Vec<u8> {
    match invoke_component(ComponentKind::Trap, HostMode::Normal, &input, true).result {
        Ok(output) => output,
        Err(e) => external_error(format!("z3 conservative trap component failed as controlled error: {e}")),
    }
}

#[pg_extern]
fn z3_error_probe() -> String {
    trigger_guarded_pg_error().expect("ordinary PostgreSQL error unexpectedly returned as host error");
    "z3_error_probe unexpectedly completed".to_string()
}

fn interruptible_host_loop() {
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(5) {
        unsafe {
            if pg_sys::InterruptPending != 0 {
                pg_sys::ProcessInterrupts();
            }
        }
        std::thread::sleep(Duration::from_millis(2));
    }
}

#[pg_extern]
fn z3_cancel_probe() -> String {
    interruptible_host_loop();
    "completed without cancellation".to_string()
}

#[pg_extern]
fn z3_debug_xact_state() -> String {
    unsafe {
        format!(
            "nest_level={} is_subtransaction={} interrupt_pending={}",
            pg_sys::GetCurrentTransactionNestLevel(),
            pg_sys::IsSubTransaction(),
            pg_sys::InterruptPending
        )
    }
}

#[pg_extern]
fn z3_e1_catch_error() -> String {
    run_pgtry_probe("pgrx-spi-select", || {
        Spi::connect(|client| match client.select("select 1/0", None, &[]) {
            Ok(_) => "unexpected successful SPI select".to_string(),
            Err(spi_error) => format!("plain SpiError returned: {spi_error:?}"),
        })
    })
}

#[pg_extern]
fn z3_e1_raw_pgsys_catch_error() -> String {
    run_pgtry_probe("raw-pgsys-spi", || unsafe {
        pg_sys::SPI_connect();
        pg_sys::SPI_execute(c"select 1/0".as_ptr(), false, 0);
        "no-error".to_string()
    })
}

fn run_internal_subtransaction_probe(cancel_loop: bool) -> String {
    let old_context = unsafe { pg_sys::CurrentMemoryContext };
    let old_owner = unsafe { pg_sys::CurrentResourceOwner };
    let before_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    let outcome = PgTryBuilder::new(|| {
        unsafe {
            pg_sys::BeginInternalSubTransaction(std::ptr::null());
        }
        let inner_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
        if cancel_loop {
            interruptible_host_loop();
        } else {
            trigger_guarded_pg_error().expect("guarded pg error unexpectedly returned error");
        }
        unsafe {
            pg_sys::ReleaseCurrentSubTransaction();
            pg_sys::MemoryContextSwitchTo(old_context);
            pg_sys::CurrentResourceOwner = old_owner;
        }
        format!("success inner_nest={inner_nest}")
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
        if cancel {
            error.rethrow();
        }
        format!("caught {summary}")
    })
    .execute();
    let after_nest = unsafe { pg_sys::GetCurrentTransactionNestLevel() };
    format!(
        "{outcome}; before_nest={before_nest}; after_nest={after_nest}; debug={}",
        z3_debug_xact_state()
    )
}

#[pg_extern]
fn z3_e5_error_value() -> String {
    run_internal_subtransaction_probe(false)
}

#[pg_extern]
fn z3_e5_cancel_rethrow_probe() -> String {
    run_internal_subtransaction_probe(true)
}

#[pg_extern]
fn z3_e2_panic() -> String {
    panic!("z3 deliberate uncaught Rust panic at PostgreSQL callback boundary")
}

#[pg_extern]
fn z3_e2_catch_unwind() -> String {
    let outcome = catch_unwind(AssertUnwindSafe(|| {
        panic!("z3 deliberate caught Rust panic");
    }));
    match outcome {
        Ok(()) => "catch_unwind unexpectedly succeeded".to_string(),
        Err(payload) => format!(
            "catch_unwind caught panic payload_type={} panic_message_extractable={}",
            format!("{:?}", payload.type_id()),
            payload.downcast_ref::<&str>().is_some() || payload.downcast_ref::<String>().is_some()
        ),
    }
}

fn invoke_host_probe(mode: HostMode) -> String {
    let outcome = invoke_component(ComponentKind::HostImport, mode, b"z3-host", false);
    match outcome.result {
        Ok(bytes) => format!("success output={}", String::from_utf8_lossy(&bytes)),
        Err(e) => format!(
            "host-call-error={} fuel_before={:?} fuel_after={:?}",
            e, outcome.fuel_before, outcome.fuel_after
        ),
    }
}

#[pg_extern]
fn z3_e2_host_panic() -> String {
    invoke_host_probe(HostMode::RustPanic)
}

#[pg_extern]
fn z3_e2_host_panic_caught() -> String {
    invoke_host_probe(HostMode::CaughtRustPanic)
}

#[pg_extern]
fn z3_f2_host_pg_error_protected() -> String {
    invoke_host_probe(HostMode::ProtectedPgError)
}

#[pg_extern]
fn z3_e3_host_error_natural() -> String {
    invoke_host_probe(HostMode::GuardedPgError)
}

#[pg_extern]
fn z3_e3_longjmp() -> String {
    invoke_host_probe(HostMode::RawPgError)
}

fn p3_fuel_probe_inner() -> Result<String, String> {
    let mut config = Config::new();
    config.consume_fuel(true);
    config.epoch_interruption(true);
    let engine = Engine::new(&config).map_err(|e| format!("engine: {e:#}"))?;
    let component = Component::new(&engine, HELLO_COMPONENT).map_err(|e| format!("component: {e:#}"))?;
    let linker = Linker::<HostState>::new(&engine);
    let mut store = Store::new(
        &engine,
        HostState {
            limiter: AuditLimiter::new(),
        },
    );
    store.limiter(|state| &mut state.limiter);
    store.set_fuel(10_000).map_err(|e| format!("set fuel: {e:#}"))?;
    store.set_epoch_deadline(1);
    store.epoch_deadline_callback(|_| Ok(wasmtime::UpdateDeadline::Continue(1)));
    let instance = linker
        .instantiate(&mut store, &component)
        .map_err(|e| format!("instantiate: {e:#}"))?;
    let probe = instance
        .get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "probe")
        .map_err(|e| format!("typed func: {e:#}"))?;
    let (out,) = probe
        .call(&mut store, (b"fuel".to_vec(),))
        .map_err(|e| format!("call: {e:#}"))?;
    let remaining = store.get_fuel().map_err(|e| format!("get fuel: {e:#}"))?;
    Ok(format!(
        "typed-output={} remaining-fuel={} memory-calls={} table-calls={}",
        String::from_utf8_lossy(&out),
        remaining,
        store.data().limiter.memory_growing_calls,
        store.data().limiter.table_growing_calls
    ))
}


fn describe_wasmtime_error(label: &str, stage: &str, error: &wasmtime::Error) -> String {
    let trap_variant = error
        .downcast_ref::<wasmtime::Trap>()
        .map(|trap| format!("{trap:?}"))
        .unwrap_or_else(|| "none".to_string());
    let chain_preview = error
        .chain()
        .take(4)
        .map(|cause| cause.to_string())
        .collect::<Vec<_>>()
        .join(" | ");
    format!(
        "{label}: stage={stage} error-returned=true downcast_trap={} root_cause_is_trap={} chain_depth={} chain_preview={}",
        trap_variant,
        error.root_cause().is::<wasmtime::Trap>(),
        error.chain().count(),
        chain_preview
    )
}

fn classify_component_invocation(
    label: &str,
    kind: ComponentKind,
    fuel: Option<u64>,
    epoch_interruption: bool,
) -> String {
    let mut config = Config::new();
    config.consume_fuel(fuel.is_some());
    config.epoch_interruption(epoch_interruption);
    let engine = match Engine::new(&config) {
        Ok(engine) => engine,
        Err(error) => return describe_wasmtime_error(label, "engine-new", &error),
    };
    let component = match Component::new(&engine, component_bytes(kind)) {
        Ok(component) => component,
        Err(error) => return describe_wasmtime_error(label, "component-new", &error),
    };
    let linker = Linker::<HostState>::new(&engine);
    let mut store = Store::new(
        &engine,
        HostState {
            limiter: AuditLimiter::new(),
        },
    );
    if let Some(amount) = fuel {
        if let Err(error) = store.set_fuel(amount) {
            return describe_wasmtime_error(label, "set-fuel", &error);
        }
    }
    if epoch_interruption {
        store.epoch_deadline_trap();
        store.set_epoch_deadline(1);
    }
    let instance = match linker.instantiate(&mut store, &component) {
        Ok(instance) => instance,
        Err(error) => return describe_wasmtime_error(label, "instantiate", &error),
    };
    let probe = match instance.get_typed_func::<(Vec<u8>,), (Vec<u8>,)>(&mut store, "probe") {
        Ok(probe) => probe,
        Err(error) => return describe_wasmtime_error(label, "get-typed-func", &error),
    };
    if epoch_interruption {
        engine.increment_epoch();
    }
    match probe.call(&mut store, (b"classify".to_vec(),)) {
        Ok((output,)) => format!(
            "{label}: stage=typed-call unexpected-success output={}",
            String::from_utf8_lossy(&output)
        ),
        Err(error) => describe_wasmtime_error(label, "typed-call", &error),
    }
}

#[pg_extern]
fn z3_p3_trap_classification() -> String {
    let unreachable = classify_component_invocation("unreachable", ComponentKind::Trap, None, false);
    let out_of_fuel = [0_u64, 1, 10, 50, 100, 200, 300, 398]
        .iter()
        .map(|amount| {
            classify_component_invocation(
                &format!("out-of-fuel-budget-{amount}"),
                ComponentKind::Hello,
                Some(*amount),
                false,
            )
        })
        .collect::<Vec<_>>()
        .join("; ");
    let epoch_interrupt = classify_component_invocation("epoch-interrupt", ComponentKind::Hello, None, true);
    format!("{unreachable}; {out_of_fuel}; {epoch_interrupt}")
}

#[pg_extern]
fn z3_p3_api_probe() -> String {
    let default_outcome = invoke_component(ComponentKind::Hello, HostMode::Normal, b"p3", false);
    let conservative_outcome = invoke_component(ComponentKind::Hello, HostMode::Normal, b"p3", true);
    let fuel_probe = match p3_fuel_probe_inner() {
        Ok(value) => format!("success {value}"),
        Err(error) => format!("error {error}"),
    };
    format!(
        "default={:?}; conservative={:?}; fuel_and_epoch={}",
        default_outcome.result.map(|b| String::from_utf8_lossy(&b).into_owned()),
        conservative_outcome.result.map(|b| String::from_utf8_lossy(&b).into_owned()),
        fuel_probe
    )
}
