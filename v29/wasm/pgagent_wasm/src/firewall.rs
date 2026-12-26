//! Trap, cancel, and FATAL boundary for one guest call.
//!
//! A Wasmtime trap becomes `outcome=trap` and a typed denial bytea. Cancel and
//! backend FATAL are raised after the store is gone. This module does not
//! catch an unwind, and it does not turn a backend FATAL into an ok bytea.

use std::ffi::CString;

use pgrx::guc::GucSetting;
use pgrx::prelude::*;
use sha2::{Digest, Sha256};

use crate::budget::Budget;
use crate::receipt::{self, StepReceipt};
use crate::trust_chain::Prepared;

pub static PRE_GUEST_FAULT: GucSetting<Option<CString>> = GucSetting::<Option<CString>>::new(None);

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Interrupt {
    None,
    Cancel,
    Die,
}

pub struct Committed {
    pub step_execution_id: String,
    pub build_id: String,
    pub attestation_id: String,
    pub approval_id: String,
    pub abi_coordinate: String,
    pub fuel_limit: u64,
    pub fuel_consumed: u64,
    pub input: Vec<u8>,
    pub output: Vec<u8>,
    pub budget: Budget,
    pub entered: u8,
    pub reason_code: &'static str,
    pub backend_pid: u64,
}

pub fn observe_interrupt() -> Interrupt {
    // Read the backend flags only. Do not call SPI or CHECK_FOR_INTERRUPTS
    // from a Wasmtime epoch callback; that would longjmp across the guest.
    unsafe {
        if pgrx::pg_sys::ProcDiePending != 0 {
            Interrupt::Die
        } else if pgrx::pg_sys::QueryCancelPending != 0 {
            Interrupt::Cancel
        } else {
            Interrupt::None
        }
    }
}

/// Raise a pending cancel or backend termination. The store must already be dropped.
pub fn raise_interrupt(kind: Interrupt) -> ! {
    pgrx::check_for_interrupts();
    match kind {
        Interrupt::Die => {
            pgrx::ereport!(
                FATAL,
                pgrx::PgSqlErrorCode::ERRCODE_ADMIN_SHUTDOWN,
                "terminating connection due to administrator command"
            );
        }
        Interrupt::Cancel => {
            pgrx::ereport!(
                ERROR,
                pgrx::PgSqlErrorCode::ERRCODE_QUERY_CANCELED,
                "canceling statement due to user request"
            );
        }
        Interrupt::None => unreachable!("interrupt raise without a pending interrupt"),
    }
}

/// Run the host probe before Wasmtime. A Postgres error leaves this function by SQLSTATE.
pub fn host_spi_before_guest() {
    let Some(value) = PRE_GUEST_FAULT.get() else {
        return;
    };
    let Ok(text) = value.to_str() else {
        pgrx::error!("pre-guest fault GUC is not UTF-8");
    };
    if text.is_empty() {
        return;
    }
    if text == "22012" {
        // Count rows inside the closure. Returning the tuple table would borrow the client.
        let outcome = Spi::connect_mut(|client| -> Result<i64, pgrx::spi::SpiError> {
            let table = client.update("SELECT (1 / 0)::int4", Some(1), &[])?;
            let mut rows = 0i64;
            for _tuple in table {
                rows += 1;
            }
            Ok(rows)
        });
        match outcome {
            Ok(rows) => pgrx::error!("pre-guest division by zero returned {rows} rows"),
            Err(err) => pgrx::error!("pre-guest host SPI failed: {err}"),
        }
    }
    pgrx::error!("pre-guest fault GUC is unsupported");
}

pub fn classify_trap(err: &wasmtime::Error) -> &'static str {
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

pub fn commit_ok(committed: &Committed) -> Vec<u8> {
    write_receipt(committed, "ok");
    ok_document(committed.backend_pid, &committed.step_execution_id, &committed.output)
}

pub fn commit_trap(committed: &Committed) -> Vec<u8> {
    write_receipt(committed, "trap");
    typed_denial(committed.reason_code, committed.entered, "trap", &committed.step_execution_id)
}

pub fn commit_denied(committed: &Committed) -> Vec<u8> {
    write_receipt(committed, "denied");
    typed_denial(committed.reason_code, committed.entered, "denied", &committed.step_execution_id)
}

pub fn from_prepared(prepared: &Prepared, step_execution_id: String, backend_pid: u64, fuel_consumed: u64) -> Committed {
    Committed {
        step_execution_id,
        build_id: prepared.build_id.clone(),
        attestation_id: prepared.attestation_id.clone(),
        approval_id: prepared.approval_id.clone(),
        abi_coordinate: prepared.abi_coordinate.clone(),
        fuel_limit: prepared.budget.fuel,
        fuel_consumed,
        input: prepared.input.clone(),
        output: Vec::new(),
        budget: prepared.budget,
        entered: 0,
        reason_code: "trap",
        backend_pid,
    }
}

fn write_receipt(committed: &Committed, outcome: &str) {
    receipt::append(&StepReceipt {
        step_execution_id: committed.step_execution_id.clone(),
        build_id: committed.build_id.clone(),
        attestation_id: committed.attestation_id.clone(),
        approval_id: committed.approval_id.clone(),
        abi_coordinate: committed.abi_coordinate.clone(),
        input_commitment: sha256_hex(&committed.input),
        output_commitment: sha256_hex(&committed.output),
        fuel_limit: committed.fuel_limit,
        fuel_consumed: committed.fuel_consumed,
        budget: committed.budget,
        outcome: outcome.to_string(),
    });
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    let mut hasher = Sha256::new();
    hasher.update(bytes);
    let digest = hasher.finalize();
    let mut out = String::with_capacity(digest.len() * 2);
    for byte in digest {
        out.push(HEX[(byte >> 4) as usize] as char);
        out.push(HEX[(byte & 0x0f) as usize] as char);
    }
    out
}

const HEX: &[u8] = b"0123456789abcdef";

fn ok_document(pid: u64, step_id: &str, output: &[u8]) -> Vec<u8> {
    format!(
        r#"{{"backend_pid":{pid},"disposition":"ok","entered":1,"output_b64":"{}","step_execution_id":"{step_id}"}}"#,
        base64_encode(output)
    )
    .into_bytes()
}

fn typed_denial(code: &str, entered: u8, outcome: &str, step_id: &str) -> Vec<u8> {
    let code = if code_ok(code) { code } else { "trap" };
    let outcome = if outcome == "denied" { "denied" } else { "trap" };
    let entered = if entered == 0 { 0 } else { 1 };
    format!(
        r#"{{"disposition":"refused","entered":{entered},"outcome":"{outcome}","reason_code":"{code}","step_execution_id":"{step_id}"}}"#
    )
    .into_bytes()
}

pub fn refusal(code: &str, entered: u8) -> Vec<u8> {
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
