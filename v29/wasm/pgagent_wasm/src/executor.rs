//! Guest `step` for world `fiber` of package `pgagent:fiber-core@1.0.0`.
//!
//! Called only after the trust chain returns a prepared cwasm. Each call uses
//! a new store and a new instance. Both are dropped before a receipt is written.
//! The linker import set is empty. There is no catalog replay short circuit.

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
use crate::runtime::{self, RuntimeError};
use crate::trust_chain::Prepared;

static GUEST_ENTRIES: AtomicU64 = AtomicU64::new(0);

struct HostState {
    limiter: GuestLimiter,
    interrupt: Interrupt,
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

pub fn execute(prepared: Prepared) -> Vec<u8> {
    if prepared.budget.depth > DEPTH_CEILING {
        return firewall::refusal("depth_exceeded", 0);
    }
    if prepared.input.len() as u64 > prepared.budget.input_bytes || prepared.input.len() as u64 > BYTE_CEILING {
        return firewall::refusal("input_too_large", 0);
    }
    firewall::host_spi_before_guest();
    let (step_id, backend_pid) = host_identity();
    let engine = match runtime::engine() {
        Ok(engine) => engine,
        Err(_) => return firewall::refusal("engine_unavailable", 0),
    };
    let component = match runtime::load_component(&prepared.cwasm_digest, &prepared.cwasm) {
        Ok(component) => component,
        Err(RuntimeError::Invalid) => return firewall::refusal("cwasm_invalid", 0),
        Err(RuntimeError::Engine) => return firewall::refusal("engine_unavailable", 0),
    };
    if has_import(engine, &component) {
        return firewall::refusal("import_refused", 0);
    }
    if !export_is_step(engine, &component) {
        return firewall::refusal("unknown_export", 0);
    }
    let ticker = EpochTicker::start();
    let ended = invoke(engine, &component, &prepared, step_id, backend_pid);
    drop(ticker);
    // Store and Instance are dropped before any receipt.
    match ended {
        CallEnd::Interrupt(kind) => firewall::raise_interrupt(kind),
        CallEnd::Ready(committed) => match committed.reason_code {
            "ok" => firewall::commit_ok(&committed),
            "output_too_large" | "guest_error" => firewall::commit_denied(&committed),
            "unknown_export" => firewall::refusal("unknown_export", committed.entered),
            _ => firewall::commit_trap(&committed),
        },
    }
}

fn has_import(engine: &Engine, component: &Component) -> bool {
    component.component_type().imports(engine).next().is_some()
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

fn invoke(engine: &Engine, component: &Component, prepared: &Prepared, step_id: String, backend_pid: u64) -> CallEnd {
    let mut committed = firewall::from_prepared(prepared, step_id, backend_pid, 0);
    let mut entered = 0u8;
    let mut interrupt = Interrupt::None;
    let mut call_result = None;
    {
        let mut store = Store::new(
            engine,
            HostState {
                limiter: GuestLimiter::new(prepared.budget.memory_bytes, prepared.budget.table_elements),
                interrupt: Interrupt::None,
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
        let linker = Linker::<HostState>::new(engine);
        let instance = match linker.instantiate(&mut store, component) {
            Ok(instance) => instance,
            Err(err) => {
                interrupt = store.data().interrupt;
                committed.reason_code = firewall::classify_trap(&err);
                committed.entered = 0;
                committed.fuel_consumed = fuel_used(prepared.budget.fuel, store.get_fuel().ok());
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
                return CallEnd::Ready(committed);
            }
        };
        GUEST_ENTRIES.fetch_add(1, Ordering::SeqCst);
        entered = 1;
        let called = func.call(&mut store, (prepared.input.clone(),));
        #[allow(deprecated)]
        let _ = func.post_return(&mut store);
        interrupt = store.data().interrupt;
        committed.fuel_consumed = fuel_used(prepared.budget.fuel, store.get_fuel().ok());
        call_result = Some(called);
    }
    if interrupt != Interrupt::None {
        return CallEnd::Interrupt(interrupt);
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
        Ok((Err(_guest),)) => {
            committed.reason_code = "guest_error";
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

fn host_identity() -> (String, u64) {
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
        Ok(pair) => pair,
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
