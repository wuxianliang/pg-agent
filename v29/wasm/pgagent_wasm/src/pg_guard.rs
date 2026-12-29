//! Value-returning bridge to the PostgreSQL C guard in `pg_guard.c`.
//!
//! This module declares the C functions and turns their value result into a
//! Rust enum. It never runs `PG_TRY` itself, never calls `SPI` directly while a
//! guest frame may be live, and never unwinds across the C boundary. A
//! PostgreSQL error is data here: `sqlstate` plus a bounded message.
//!
//! Interrupts are not data the guest can handle. `Outcome::Interrupt` only
//! records that the backend was cancelled or is shutting down; the caller must
//! drop every Store and Instance before re-raising it through
//! `firewall::raise_interrupt`.

use std::ffi::{CStr, CString};
use std::os::raw::c_char;

use crate::firewall::{self, Interrupt};

pub const STATUS_OK: i32 = 0;
pub const STATUS_ERROR: i32 = 1;
pub const STATUS_INTERRUPT: i32 = 2;
pub const STATUS_DRIVER: i32 = 3;

const MAX_PARAMS: usize = 8;

#[repr(C)]
pub struct GuardResult {
    status: i32,
    sqlstate: [c_char; 8],
    text_len: i32,
    text: *mut c_char,
}

unsafe extern "C" {
    fn pgaw_guard_exec(
        sql: *const c_char,
        params: *const *const c_char,
        nparams: i32,
        out: *mut GuardResult,
    ) -> i32;
    fn pgaw_guard_begin() -> i32;
    fn pgaw_guard_release() -> i32;
    fn pgaw_guard_rollback() -> i32;
    fn pgaw_guard_depth() -> i32;
}

/// One guarded PostgreSQL operation's outcome.
pub enum Outcome {
    /// Statement succeeded. The payload is the first column of the first row.
    Ok(String),
    /// Recoverable PostgreSQL error. Safe to hand to the parent as a value.
    PgError { sqlstate: String, message: String },
    /// Cancel or shutdown. Must be re-raised only after all guests are dropped.
    Interrupt { sqlstate: String },
    /// The guard was called incorrectly, or the C shim could not run at all.
    Driver,
}

impl Outcome {
    pub fn is_ok(&self) -> bool {
        matches!(self, Outcome::Ok(_))
    }

    pub fn text(&self) -> &str {
        match self {
            Outcome::Ok(text) => text,
            _ => "",
        }
    }

    pub fn reason(&self) -> &'static str {
        match self {
            Outcome::Ok(_) => "ok",
            Outcome::PgError { .. } => "pg_error",
            Outcome::Interrupt { .. } => "pg_interrupt",
            Outcome::Driver => "guard_driver_error",
        }
    }
}

/// Run one statement through the C guard with all-text parameters.
pub fn exec(sql: &str, params: &[&str]) -> Outcome {
    if params.len() > MAX_PARAMS {
        return Outcome::Driver;
    }
    let Ok(sql) = CString::new(sql) else {
        return Outcome::Driver;
    };
    let mut owned: Vec<CString> = Vec::with_capacity(params.len());
    for value in params {
        match CString::new(*value) {
            Ok(text) => owned.push(text),
            Err(_) => return Outcome::Driver,
        }
    }
    let mut pointers: Vec<*const c_char> = owned.iter().map(|text| text.as_ptr()).collect();
    let pointer = if pointers.is_empty() {
        std::ptr::null()
    } else {
        pointers.as_mut_ptr()
    };
    let mut out = GuardResult {
        status: STATUS_DRIVER,
        sqlstate: [0; 8],
        text_len: 0,
        text: std::ptr::null_mut(),
    };
    let status = unsafe { pgaw_guard_exec(sql.as_ptr(), pointer, owned.len() as i32, &mut out) };
    interpret(status, &out)
}

fn interpret(status: i32, out: &GuardResult) -> Outcome {
    match status {
        STATUS_OK => Outcome::Ok(text_of(out)),
        STATUS_ERROR => Outcome::PgError {
            sqlstate: sqlstate_of(out),
            message: text_of(out),
        },
        STATUS_INTERRUPT => Outcome::Interrupt {
            sqlstate: sqlstate_of(out),
        },
        _ => Outcome::Driver,
    }
}

fn sqlstate_of(out: &GuardResult) -> String {
    unsafe { CStr::from_ptr(out.sqlstate.as_ptr()) }
        .to_string_lossy()
        .into_owned()
}

fn text_of(out: &GuardResult) -> String {
    if out.text.is_null() || out.text_len <= 0 {
        return String::new();
    }
    let bytes = unsafe {
        std::slice::from_raw_parts(out.text as *const u8, out.text_len as usize)
    };
    String::from_utf8_lossy(bytes).into_owned()
}

fn boundary_outcome(status: i32) -> Outcome {
    if status == STATUS_OK {
        return Outcome::Ok(String::new());
    }
    match firewall::observe_interrupt() {
        Interrupt::Cancel => Outcome::Interrupt { sqlstate: "57014".to_string() },
        Interrupt::Die => Outcome::Interrupt { sqlstate: "57P01".to_string() },
        Interrupt::None => Outcome::PgError {
            sqlstate: "XX000".to_string(),
            message: "guard boundary operation failed".to_string(),
        },
    }
}

/// Begin one guard-owned internal subtransaction.
pub fn begin() -> Outcome {
    boundary_outcome(unsafe { pgaw_guard_begin() })
}

/// Release the innermost guard-owned subtransaction, merging its work upward.
pub fn release() -> Outcome {
    boundary_outcome(unsafe { pgaw_guard_release() })
}

/// Roll back the innermost guard-owned subtransaction and discard its work.
pub fn rollback() -> Outcome {
    boundary_outcome(unsafe { pgaw_guard_rollback() })
}

/// Current guard-owned subtransaction depth, used only by the qualification matrix.
pub fn depth() -> i32 {
    unsafe { pgaw_guard_depth() }
}
