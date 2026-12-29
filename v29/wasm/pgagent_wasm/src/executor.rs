//! Guest `step` for world `fiber`.
//!
//! Two worlds share this loop and differ only in the linker:
//!
//! * `pgagent:fiber-core@1.0.0` — the empty import set. Any import is refused
//!   before instantiation (`import_refused`).
//! * `pgagent:fiber-host@1.1.0` — exactly `invoke` and `query` are linked, and
//!   the surface must be exactly those two imports plus `step`.
//!
//! Called only after the matching trust chain returns a prepared cwasm. Each
//! call uses a new store and a new instance. Store and Instance are dropped
//! before any receipt is written. There is no catalog replay short circuit.

use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::thread::JoinHandle;
use std::time::Duration;

use pgrx::prelude::*;
use wasmtime::component::types::{ComponentItem, Type};
use wasmtime::component::{Component, Linker};
use wasmtime::{Engine, Store, UpdateDeadline};

use crate::budget::{GuestLimiter, BYTE_CEILING, DEPTH_CEILING};
use crate::firewall::{self, Committed, Interrupt};
use crate::reentry::{HostState, Level};
use crate::runtime::{self, RuntimeError};
use crate::trust_chain::Prepared;

static GUEST_ENTRIES: AtomicU64 = AtomicU64::new(0);

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum World {
    Core,
    Host,
}

struct EpochTicker {
    stop: Arc<AtomicBool>,
    join: Option<JoinHandle<()>>,
}

impl EpochTicker {
    fn start() -> Self {
        let stop = Arc::new(AtomicBool::new(false));
        let flag = Arc::clone(&stop);
        let join = std::thread::Builder::new()
            .name("pgagent-wasm-epoch".to_string())
            .spawn(move || {
                let Ok(engine) = runtime::engine() else {
                    return;
                };
                while !flag.load(Ordering::SeqCst) {
                    engine.increment_epoch();
                    std::thread::sleep(Duration::from_millis(10));
                }
            })
            .ok();
        Self { stop, join }
    }
}

impl Drop for EpochTicker {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::SeqCst);
        if let Some(join) = self.join.take() {
            let _ = join.join();
        }
    }
}

enum CallEnd {
    Interrupt(Interrupt),
    Ready(Committed),
}

pub fn guest_entries() -> u64 {
    GUEST_ENTRIES.load(Ordering::SeqCst)
}

/// Core entry. Unchanged: the empty linker and its import refusal stay.
pub fn execute(prepared: Prepared) -> Vec<u8> {
    if prepared.budget.depth > DEPTH_CEILING {
        return firewall::refusal("depth_exceeded", 0);
    }
    if prepared.input.len() as u64 > prepared.budget.input_bytes || prepared.input.len() as u64 > BYTE_CEILING {
        return firewall::refusal("input_too_large", 0);
    }
    firewall::host_spi_before_guest();
    let (step_id, backend_pid) = match host_identity() {
        Ok(pair) => pair,
        Err(_) => return firewall::refusal("host_identity_unavailable", 0),
    };
    let guest_input = prepared.input.clone();
    let result = run(prepared, guest_input, step_id, backend_pid, World::Core, None);
    if result.interrupt != Interrupt::None {
        firewall::raise_interrupt(result.interrupt);
    }
    match result.committed {
        Some(committed) => match committed.reason_code {
            "ok" => firewall::commit_ok(&committed),
            "output_too_large" | "guest_error" => firewall::commit_denied(&committed),
            "unknown_export" => firewall::refusal("unknown_export", committed.entered),
            _ => firewall::commit_trap(&committed),
        },
        None => result.document,
    }
}

/// Host entry. The tree is built before the guest is entered, and every child
/// target it can reach was resolved at that point.
pub(crate) fn execute_host(
    prepared: Prepared,
    level: Box<Level>,
    guest_input: Vec<u8>,
    step_id: String,
    backend_pid: u64,
) -> HostRun {
    if prepared.budget.depth > DEPTH_CEILING {
        return HostRun {
            document: firewall::refusal("depth_exceeded", 0),
            committed: None,
            interrupt: Interrupt::None,
            entered: 0,
        };
    }
    if guest_input.len() as u64 > prepared.budget.input_bytes || guest_input.len() as u64 > BYTE_CEILING {
        return HostRun {
            document: firewall::refusal("input_too_large", 0),
            committed: None,
            interrupt: Interrupt::None,
            entered: 0,
        };
    }
    let result = run(prepared, guest_input, step_id, backend_pid, World::Host, Some(level));
    HostRun {
        document: result.document,
        committed: result.committed,
        interrupt: result.interrupt,
        entered: 1,
    }
}

pub(crate) struct HostRun {
    pub document: Vec<u8>,
    pub committed: Option<Committed>,
    pub interrupt: Interrupt,
    pub entered: u8,
}

struct RunResult {
    document: Vec<u8>,
    committed: Option<Committed>,
    interrupt: Interrupt,
}

impl RunResult {
    fn early(document: Vec<u8>) -> Self {
        Self { document, committed: None, interrupt: Interrupt::None }
    }
}

fn run(
    prepared: Prepared,
    guest_input: Vec<u8>,
    step_id: String,
    backend_pid: u64,
    world: World,
    level: Option<Box<Level>>,
) -> RunResult {
    let engine = match runtime::engine() {
        Ok(engine) => engine,
        Err(_) => return RunResult::early(firewall::refusal("engine_unavailable", 0)),
    };
    let component = match runtime::load_component(&prepared.cwasm_digest, &prepared.cwasm) {
        Ok(component) => component,
        Err(RuntimeError::Invalid) => return RunResult::early(firewall::refusal("cwasm_invalid", 0)),
        Err(RuntimeError::Engine) => return RunResult::early(firewall::refusal("engine_unavailable", 0)),
    };
    match world {
        World::Core => {
            if has_import(engine, &component) {
                return RunResult::early(firewall::refusal("import_refused", 0));
            }
            if !export_is_step(engine, &component) {
                return RunResult::early(firewall::refusal("unknown_export", 0));
            }
        }
        World::Host => {
            if !host_surface(engine, &component) {
                return RunResult::early(firewall::refusal("host_surface_mismatch", 0));
            }
        }
    }
    let ticker = EpochTicker::start();
    let ended = invoke(engine, &component, &prepared, guest_input, step_id, backend_pid, world, level);
    drop(ticker);
    // Store and Instance are dropped before any receipt.
    match ended {
        CallEnd::Interrupt(kind) => RunResult {
            document: Vec::new(),
            committed: None,
            interrupt: kind,
        },
        CallEnd::Ready(committed) => RunResult {
            document: Vec::new(),
            committed: Some(committed),
            interrupt: Interrupt::None,
        },
    }
}

fn has_import(engine: &Engine, component: &Component) -> bool {
    component.component_type().imports(engine).next().is_some()
}

/// Surface gate shared with the reentry child path: a host child must resolve
/// to exactly `invoke` and `query` plus `step`; a core child must import
/// nothing.
pub(crate) fn child_surface(engine: &Engine, component: &Component, host: bool) -> bool {
    if host {
        host_surface(engine, component)
    } else {
        !has_import(engine, component)
    }
}

/// The host world must resolve to exactly `invoke` and `query`, and to `step`.
fn host_surface(engine: &Engine, component: &Component) -> bool {
    let ty = component.component_type();
    let mut imports: Vec<&str> = ty.imports(engine).map(|(name, _)| name).collect();
    imports.sort_unstable();
    if imports != ["invoke", "query"] {
        return false;
    }
    export_is_step(engine, component)
}

fn export_is_step(engine: &Engine, component: &Component) -> bool {
    let ty = component.component_type();
    let exports: Vec<_> = ty.exports(engine).collect();
    if exports.len() != 1 || exports[0].0 != "step" {
        return false;
    }
    let ComponentItem::ComponentFunc(func) = &exports[0].1.ty else {
        return false;
    };
    let params: Vec<_> = func.params().collect();
    if params.len() != 1 || params[0].0 != "input" || !is_u8_list(&params[0].1) {
        return false;
    }
    let results: Vec<_> = func.results().collect();
    let Some(result_ty) = results.first() else {
        return false;
    };
    if results.len() != 1 {
        return false;
    }
    match result_ty {
        Type::Result(result) => match (result.ok(), result.err()) {
            (Some(ok), Some(Type::String)) => is_u8_list(&ok),
            _ => false,
        },
        _ => false,
    }
}

fn is_u8_list(ty: &Type) -> bool {
    match ty {
        Type::List(list) => matches!(list.ty(), Type::U8),
        _ => false,
    }
}

#[allow(clippy::too_many_arguments)]
fn invoke(
    engine: &Engine,
    component: &Component,
    prepared: &Prepared,
    guest_input: Vec<u8>,
    step_id: String,
    backend_pid: u64,
    world: World,
    level: Option<Box<Level>>,
) -> CallEnd {
    let mut committed = firewall::from_prepared(prepared, step_id, backend_pid, 0);
    let mut entered = 0u8;
    let mut interrupt = Interrupt::None;
    let mut call_result = None;
    let mut tree_pending = Interrupt::None;
    let mut tree_finish: Option<&'static str> = None;
    {
        let mut store = Store::new(
            engine,
            HostState {
                limiter: GuestLimiter::new(prepared.budget.memory_bytes, prepared.budget.table_elements),
                interrupt: Interrupt::None,
                level: level.map(|boxed| *boxed),
            },
        );
        if store.set_fuel(prepared.budget.fuel).is_err() {
            committed.reason_code = "trap";
            committed.entered = 0;
            return CallEnd::Ready(committed);
        }
        store.limiter(|state| &mut state.limiter);
        store.epoch_deadline_callback(|mut ctx| {
            let kind = firewall::observe_interrupt();
            if kind != Interrupt::None {
                ctx.data_mut().interrupt = kind;
                return Ok(UpdateDeadline::Interrupt);
            }
            Ok(UpdateDeadline::Continue(1))
        });
        store.set_epoch_deadline(1);
        let mut linker = Linker::<HostState>::new(engine);
        if world == World::Host {
            if crate::host_import::link_host(&mut linker).is_err() {
                committed.reason_code = "trap";
                committed.entered = 0;
                return CallEnd::Ready(committed);
            }
        }
        let instance = match linker.instantiate(&mut store, component) {
            Ok(instance) => instance,
            Err(err) => {
                interrupt = store.data().interrupt;
                committed.reason_code = firewall::classify_trap(&err);
                committed.entered = 0;
                committed.fuel_consumed = fuel_used(prepared.budget.fuel, store.get_fuel().ok());
                if let Some(level) = store.data().level.as_ref() {
                    level.charge_store(store.get_fuel().unwrap_or(0));
                    committed.fuel_consumed = level.total_fuel();
                }
                drop(store);
                if interrupt != Interrupt::None {
                    return CallEnd::Interrupt(interrupt);
                }
                return CallEnd::Ready(committed);
            }
        };
        let func = match instance.get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step") {
            Ok(func) => func,
            Err(_) => {
                committed.reason_code = "unknown_export";
                committed.entered = 0;
                if let Some(level) = store.data().level.as_ref() {
                    level.charge_store(store.get_fuel().unwrap_or(0));
                    committed.fuel_consumed = level.total_fuel();
                }
                return CallEnd::Ready(committed);
            }
        };
        GUEST_ENTRIES.fetch_add(1, Ordering::SeqCst);
        entered = 1;
        let called = func.call(&mut store, (guest_input,));
        #[allow(deprecated)]
        let _ = func.post_return(&mut store);
        interrupt = store.data().interrupt;
        if let Some(level) = store.data().level.as_ref() {
            level.charge_store(store.get_fuel().unwrap_or(0));
            committed.fuel_consumed = level.total_fuel();
            tree_pending = level.pending();
            if level.must_finish() {
                tree_finish = Some(level.finish_reason());
            }
        } else {
            committed.fuel_consumed = fuel_used(prepared.budget.fuel, store.get_fuel().ok());
        }
        call_result = Some(called);
    }
    if interrupt == Interrupt::None {
        interrupt = tree_pending;
    }
    if interrupt != Interrupt::None {
        return CallEnd::Interrupt(interrupt);
    }
    if let Some(reason) = tree_finish {
        committed.reason_code = reason;
        committed.entered = entered;
        committed.output.clear();
        return CallEnd::Ready(committed);
    }
    let Some(called) = call_result else {
        committed.entered = entered;
        return CallEnd::Ready(committed);
    };
    match called {
        Ok((Ok(bytes),)) => {
            if bytes.len() as u64 > prepared.budget.output_bytes || bytes.len() as u64 > BYTE_CEILING {
                committed.reason_code = "output_too_large";
                committed.entered = 1;
                committed.output.clear();
                return CallEnd::Ready(committed);
            }
            committed.reason_code = "ok";
            committed.entered = 1;
            committed.output = bytes;
            CallEnd::Ready(committed)
        }
        Ok((Err(guest),)) => {
            if guest.len() as u64 > prepared.budget.output_bytes || guest.len() as u64 > BYTE_CEILING {
                committed.reason_code = "output_too_large";
            } else {
                committed.reason_code = "guest_error";
            }
            committed.entered = 1;
            CallEnd::Ready(committed)
        }
        Err(err) => {
            let pending = firewall::observe_interrupt();
            if pending != Interrupt::None {
                return CallEnd::Interrupt(pending);
            }
            committed.reason_code = firewall::classify_trap(&err);
            committed.entered = entered;
            CallEnd::Ready(committed)
        }
    }
}

fn fuel_used(limit: u64, remaining: Option<u64>) -> u64 {
    match remaining {
        Some(remaining) => limit.saturating_sub(remaining),
        None => limit,
    }
}

fn host_identity() -> Result<(String, u64), String> {
    let found = Spi::connect_mut(|client| {
        let table = client.update(
            "SELECT pg_catalog.gen_random_uuid()::text, pg_catalog.pg_backend_pid()::text",
            Some(1),
            &[],
        )?;
        let mut pair = None;
        for tuple in table {
            if pair.is_some() {
                pgrx::error!("host identity returned more than one row");
            }
            let step_id = tuple
                .get::<String>(1)?
                .ok_or(pgrx::spi::SpiError::NoTupleTable)?;
            let pid_text = tuple
                .get::<String>(2)?
                .ok_or(pgrx::spi::SpiError::NoTupleTable)?;
            let pid = pid_text.parse::<u64>().unwrap_or(0);
            if !uuid_ok(&step_id) || pid == 0 {
                pgrx::error!("host identity was not a uuid and backend pid");
            }
            pair = Some((step_id, pid));
        }
        pair.ok_or(pgrx::spi::SpiError::NoTupleTable)
    });
    match found {
        Ok(pair) => Ok(pair),
        Err(err) => {
            pgrx::error!("host SPI failed before guest: {err}");
        }
    }
}

fn uuid_ok(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() != 36 {
        return false;
    }
    bytes.iter().enumerate().all(|(index, byte)| match index {
        8 | 13 | 18 | 23 => *byte == b'-',
        _ => byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase(),
    })
}
