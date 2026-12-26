//! Guest `step` for world `fiber` of package `pgagent:fiber-core@1.0.0`.
//!
//! Called only after the trust chain returns a prepared cwasm. Each call uses
//! a new store and a new instance, then drops both before returning. The linker
//! import set is empty. No receipt is written here.

use std::sync::atomic::{AtomicU64, Ordering};

use pgrx::prelude::*;
use wasmtime::component::types::{ComponentItem, Type};
use wasmtime::component::{Component, Linker};
use wasmtime::{Engine, Store};

use crate::budget::{GuestLimiter, BYTE_CEILING, DEPTH_CEILING};
use crate::runtime::{self, RuntimeError};
use crate::trust_chain::Prepared;

static GUEST_ENTRIES: AtomicU64 = AtomicU64::new(0);

struct HostState {
    limiter: GuestLimiter,
}

pub fn guest_entries() -> u64 {
    GUEST_ENTRIES.load(Ordering::SeqCst)
}

pub fn execute(prepared: Prepared) -> Vec<u8> {
    if prepared.budget.depth > DEPTH_CEILING {
        return refusal("depth_exceeded", 0);
    }
    if prepared.input.len() as u64 > prepared.budget.input_bytes
        || prepared.input.len() as u64 > BYTE_CEILING
    {
        return refusal("input_too_large", 0);
    }
    let Ok((step_id, backend_pid)) = host_identity() else {
        return refusal("catalog_unreadable", 0);
    };
    let engine = match runtime::engine() {
        Ok(engine) => engine,
        Err(_) => return refusal("engine_unavailable", 0),
    };
    let component = match runtime::load_component(&prepared.cwasm_digest, &prepared.cwasm) {
        Ok(component) => component,
        Err(RuntimeError::Invalid) => return refusal("cwasm_invalid", 0),
        Err(RuntimeError::Engine) => return refusal("engine_unavailable", 0),
    };
    if has_import(engine, &component) {
        return refusal("import_refused", 0);
    }
    if !export_is_step(engine, &component) {
        return refusal("unknown_export", 0);
    }
    let output = match invoke(engine, &component, &prepared) {
        Ok(bytes) => bytes,
        Err((code, entered)) => return refusal(code, entered),
    };
    if output.len() as u64 > prepared.budget.output_bytes || output.len() as u64 > BYTE_CEILING {
        return refusal("output_too_large", 1);
    }
    success(backend_pid, &step_id, &output)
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
    let ComponentItem::ComponentFunc(func) = &exports[0].1 else {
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

fn invoke(
    engine: &Engine,
    component: &Component,
    prepared: &Prepared,
) -> Result<Vec<u8>, (&'static str, u8)> {
    let mut store = Store::new(
        engine,
        HostState {
            limiter: GuestLimiter::new(prepared.budget.memory_bytes, prepared.budget.table_elements),
        },
    );
    store.set_fuel(prepared.budget.fuel).map_err(|_| ("trap", 0))?;
    store.limiter(|state| &mut state.limiter);
    store.epoch_deadline_trap();
    store.set_epoch_deadline(1_000_000_000);
    let linker = Linker::<HostState>::new(engine);
    let instance = linker
        .instantiate(&mut store, component)
        .map_err(|err| (classify(&err), 0))?;
    let func = instance
        .get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(&mut store, "step")
        .map_err(|_| ("unknown_export", 0))?;
    GUEST_ENTRIES.fetch_add(1, Ordering::SeqCst);
    let called = func.call(&mut store, (prepared.input.clone(),));
    #[allow(deprecated)]
    let _ = func.post_return(&mut store);
    match called {
        Ok((Ok(bytes),)) => Ok(bytes),
        Ok((Err(_guest),)) => Err(("guest_error", 1)),
        Err(err) => Err((classify(&err), 1)),
    }
}

fn classify(err: &wasmtime::Error) -> &'static str {
    // wasmtime::Error is not std::error::Error. downcast_ref and chain walk
    // its own context list. The trap text is used only to pick a reason code.
    if let Some(trap) = err.downcast_ref::<wasmtime::Trap>() {
        if *trap == wasmtime::Trap::OutOfFuel {
            return "fuel_exhausted";
        }
    }
    let mut text = String::new();
    for item in err.chain() {
        if !text.is_empty() {
            text.push(' ');
        }
        text.push_str(&item.to_string());
    }
    let text = text.to_ascii_lowercase();
    if text.contains("fuel") {
        "fuel_exhausted"
    } else if text.contains("table") {
        "table_exceeded"
    } else if text.contains("memory") {
        "memory_exceeded"
    } else {
        "trap"
    }
}

fn host_identity() -> Result<(String, u64), ()> {
    Spi::connect_mut(|client| {
        let table = client
            .update(
                "SELECT pg_catalog.gen_random_uuid()::text, pg_catalog.pg_backend_pid()::text",
                Some(1),
                &[],
            )
            .map_err(|_| ())?;
        let mut found = None;
        for tuple in table {
            if found.is_some() {
                return Err(());
            }
            let step_id = tuple.get::<String>(1).map_err(|_| ())?.ok_or(())?;
            let pid_text = tuple.get::<String>(2).map_err(|_| ())?.ok_or(())?;
            let pid = pid_text.parse::<u64>().map_err(|_| ())?;
            if !uuid_ok(&step_id) {
                return Err(());
            }
            found = Some((step_id, pid));
        }
        found.ok_or(())
    })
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

fn success(pid: u64, step_id: &str, output: &[u8]) -> Vec<u8> {
    format!(
        r#"{{"backend_pid":{pid},"disposition":"ok","entered":1,"output_b64":"{}","step_execution_id":"{step_id}"}}"#,
        base64_encode(output)
    )
    .into_bytes()
}

fn refusal(code: &str, entered: u8) -> Vec<u8> {
    let code = if code_ok(code) { code } else { "trap" };
    let entered = if entered == 0 { 0 } else { 1 };
    format!(r#"{{"disposition":"refused","entered":{entered},"reason_code":"{code}"}}"#).into_bytes()
}

fn code_ok(code: &str) -> bool {
    let mut chars = code.chars();
    match chars.next() {
        Some(first) if first.is_ascii_lowercase() => {}
        _ => return false,
    }
    chars.all(|ch| ch.is_ascii_lowercase() || ch.is_ascii_digit() || ch == '_') && code.len() <= 64
}

fn base64_encode(bytes: &[u8]) -> String {
    const TABLE: &[u8] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::new();
    let mut index = 0;
    while index + 3 <= bytes.len() {
        let chunk = ((bytes[index] as u32) << 16) | ((bytes[index + 1] as u32) << 8) | bytes[index + 2] as u32;
        out.push(TABLE[((chunk >> 18) & 63) as usize] as char);
        out.push(TABLE[((chunk >> 12) & 63) as usize] as char);
        out.push(TABLE[((chunk >> 6) & 63) as usize] as char);
        out.push(TABLE[(chunk & 63) as usize] as char);
        index += 3;
    }
    if index < bytes.len() {
        let remain = bytes.len() - index;
        let mut chunk = (bytes[index] as u32) << 16;
        if remain == 2 {
            chunk |= (bytes[index + 1] as u32) << 8;
        }
        out.push(TABLE[((chunk >> 18) & 63) as usize] as char);
        out.push(TABLE[((chunk >> 12) & 63) as usize] as char);
        if remain == 2 {
            out.push(TABLE[((chunk >> 6) & 63) as usize] as char);
            out.push('=');
        } else {
            out.push('=');
            out.push('=');
        }
    }
    out
}
