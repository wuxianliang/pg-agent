//! Minimal pgrx extension skeleton for the V29 G5 native toolchain closure.
//!
//! This crate intentionally implements no executor, trust-chain, budget,
//! firewall or admission logic. It only pins the pgrx 0.20.1 / Rust 1.99.1 /
//! PostgreSQL 18.4 / Wasmtime 44.0.0 toolchain and proves that a PostgreSQL
//! 18.4 backend can load the built extension.

use pgrx::prelude::*;

pgrx::pg_module_magic!();

/// Minimal load probe. Its only purpose is to prove that the extension SQL
/// script and shared library are installed and callable from PostgreSQL 18.4.
#[pg_extern]
fn pgagent_wasm_smoke() -> &'static str {
    "pgagent_wasm 1.0.0"
}
