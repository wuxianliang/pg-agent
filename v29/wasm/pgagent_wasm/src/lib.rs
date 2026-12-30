//! V29 G5 in-database WebAssembly executor extension.
//!
//! The native binding runs the trust chain. Only a successful chain enters
//! the executor. Denial paths do not instantiate a guest and do not write a
//! receipt.

mod budget;
mod capability;
mod cbor;
mod executor;
mod firewall;
mod host_import;
mod pg_guard;
mod query_log;
mod receipt;
mod reentry;
mod resolver;
mod runtime;
mod trust_chain;

use pgrx::guc::{GucContext, GucFlags, GucRegistry};
use pgrx::prelude::*;

pgrx::pg_module_magic!();

#[pg_guard]
pub extern "C-unwind" fn _PG_init() {
    GucRegistry::define_string_guc(
        c"pgagent_wasm.cas_root",
        c"CAS root for admitted WebAssembly bytes.",
        c"Cluster setting. Object paths are derived only from digests.",
        &trust_chain::CAS_ROOT,
        GucContext::Suset,
        GucFlags::default(),
    );
    GucRegistry::define_string_guc(
        c"pgagent_wasm.pre_guest_fault",
        c"Test-only host SQLSTATE raised before Wasmtime.",
        c"Empty by default. 22012 runs a division by zero before the guest.",
        &firewall::PRE_GUEST_FAULT,
        GucContext::Suset,
        GucFlags::default(),
    );
}

/// Load probe. Proves the extension SQL script and shared library are callable.
#[pg_extern]
fn pgagent_wasm_smoke() -> &'static str {
    "pgagent_wasm 1.0.0"
}

/// Private step binding. Enters the guest only after the trust chain succeeds.
#[pg_extern]
fn _execute_step_native(payload: Vec<u8>) -> Vec<u8> {
    match trust_chain::prepare(&payload) {
        Ok(prepared) => executor::execute(prepared),
        Err(denial) => denial,
    }
}

/// Differential hook for the pinned resolver oracle. Not an extension member.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn pgagent_wasm_surface_payload(
    input: *const u8,
    input_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i32 {
    if input.is_null() && input_len != 0 {
        return -1;
    }
    let bytes = if input_len == 0 {
        &[]
    } else {
        unsafe { std::slice::from_raw_parts(input, input_len) }
    };
    match resolver::canonical_payload(bytes) {
        Ok(payload) => {
            if payload.len() > out_cap || payload.len() > i32::MAX as usize || out.is_null() {
                return -2;
            }
            unsafe {
                std::ptr::copy_nonoverlapping(payload.as_ptr(), out, payload.len());
            }
            payload.len() as i32
        }
        Err(_) => -3,
    }
}

/// Guest-entry counter. The trust-chain half stays at zero.
#[unsafe(no_mangle)]
pub extern "C" fn pgagent_wasm_guest_entries() -> u64 {
    executor::guest_entries()
        .saturating_add(trust_chain::guest_entries())
        .saturating_add(reentry::child_entries())
}
