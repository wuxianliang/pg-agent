//! V29 G5 in-database WebAssembly executor extension.
//!
//! WP1 installs the extension and a fail-closed native binding. This file does
//! not decode an execution envelope, call Wasmtime, or instantiate a guest.

use pgrx::prelude::*;

pgrx::pg_module_magic!();

/// Canonical closed denial. Key order matches `pgagent_wasm.canonical_json`.
const EXECUTOR_UNWIRED: &[u8] =
    br#"{"disposition":"refused","reason_code":"executor_unwired"}"#;

/// Load probe. Proves the extension SQL script and shared library are callable.
#[pg_extern]
fn pgagent_wasm_smoke() -> &'static str {
    "pgagent_wasm 1.0.0"
}

/// Private step binding. Returns `executor_unwired` until the trust chain is wired.
#[pg_extern]
fn _execute_step_native(_payload: Vec<u8>) -> Vec<u8> {
    EXECUTOR_UNWIRED.to_vec()
}
