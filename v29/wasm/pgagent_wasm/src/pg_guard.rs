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
use crate::query_log::{self, CapKind, QueryOutcome, QueryRun, Row};

pub const STATUS_OK: i32 = 0;
pub const STATUS_ERROR: i32 = 1;
pub const STATUS_INTERRUPT: i32 = 2;
pub const STATUS_DRIVER: i32 = 3;

const MAX_PARAMS: usize = 8;

/// G7-4 query ceilings the C guard may never exceed.
const QUERY_MAX_ROWS: i32 = 4096;
const QUERY_MAX_BYTES: i64 = 1024 * 1024;

pub const QUERY_STATUS_OK: i32 = 0;
pub const QUERY_STATUS_ERROR: i32 = 1;
pub const QUERY_STATUS_INTERRUPT: i32 = 2;
pub const QUERY_STATUS_DRIVER: i32 = 3;
pub const QUERY_STATUS_ROWS: i32 = 4;
pub const QUERY_STATUS_BYTES: i32 = 5;
pub const QUERY_STATUS_TIME: i32 = 6;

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
        local_deadline: i64,
        out: *mut GuardResult,
    ) -> i32;
    fn pgaw_guard_begin() -> i32;
    fn pgaw_guard_release() -> i32;
    fn pgaw_guard_rollback() -> i32;
    fn pgaw_guard_depth() -> i32;
    fn pgaw_guard_query(
        request: *const QueryRequest,
        rows: *mut c_char,
        rows_capacity: i64,
        out: *mut QueryResult,
    ) -> i32;
}

/// Fixed-width request the C guard consumes. It mirrors `pgaw_query_request`.
#[repr(C)]
pub struct QueryRequest {
    sql: *const c_char,
    nargs: i32,
    args: [i32; 8],
    role_oid: u32,
    max_rows: i32,
    max_bytes: i64,
    timeout_micros: i64,
    expect_columns: i32,
}

/// Fixed-width outcome the C guard fills. It mirrors `pgaw_query_result`.
#[repr(C)]
pub struct QueryResult {
    status: i32,
    sqlstate: [c_char; 8],
    row_count: i32,
    byte_count: i64,
    elapsed_micros: i64,
    local_deadline: i64,
    out_len: i32,
    identity_restored: i32,
    restored_userid: u32,
    restored_sec_context: i32,
    row_security_on: i32,
    search_path_fixed: i32,
    deadline_source: i32,
}

/// One approved query plus the effective ceilings it may run under.
pub struct ApprovedQuery<'a> {
    pub sql: &'a str,
    pub params: &'a [i32],
    pub role_oid: u32,
    pub max_rows: i64,
    pub max_bytes: i64,
    pub timeout_micros: i64,
    pub expect_columns: usize,
}

/// Run one approved read-only query through the C guard.
///
/// The statement text must already have been matched against the native
/// template allowlist by `query_log`; this function performs no validation of
/// its own and never turns a SQL error message into a guest-visible value.
pub fn query(approved: &ApprovedQuery<'_>) -> QueryRun {
    let refused = || QueryRun {
        outcome: QueryOutcome::Driver,
        observed_rows: 0,
        observed_bytes: 0,
        elapsed_micros: 0,
        local_deadline: 0,
        identity_restored: true,
        row_security_on: false,
        search_path_fixed: false,
        deadline_source: 0,
    };
    if approved.params.len() > 8
        || approved.expect_columns != 2
        || approved.role_oid == 0
        || approved.max_rows <= 0
        || approved.max_rows > QUERY_MAX_ROWS as i64
        || approved.max_bytes < query_log::RESULT_HEADER_BYTES as i64
        || approved.max_bytes > QUERY_MAX_BYTES
        || !(1..=60_000_000).contains(&approved.timeout_micros)
    {
        return refused();
    }
    let Ok(sql) = CString::new(approved.sql) else {
        return refused();
    };
    let mut args = [0i32; 8];
    for (slot, value) in args.iter_mut().zip(approved.params.iter()) {
        *slot = *value;
    }
    let request = QueryRequest {
        sql: sql.as_ptr(),
        nargs: approved.params.len() as i32,
        args,
        role_oid: approved.role_oid,
        max_rows: approved.max_rows as i32,
        max_bytes: approved.max_bytes,
        timeout_micros: approved.timeout_micros,
        expect_columns: approved.expect_columns as i32,
    };
    // The buffer is exactly the effective byte ceiling, so the guard can never
    // write past what the caller is willing to publish.
    let mut rows = vec![0u8; approved.max_bytes as usize];
    let mut out = QueryResult {
        status: QUERY_STATUS_DRIVER,
        sqlstate: [0; 8],
        row_count: 0,
        byte_count: 0,
        elapsed_micros: 0,
        local_deadline: 0,
        out_len: 0,
        identity_restored: 0,
        restored_userid: 0,
        restored_sec_context: 0,
        row_security_on: 0,
        search_path_fixed: 0,
        deadline_source: 0,
    };
    let status = unsafe {
        pgaw_guard_query(
            &request,
            rows.as_mut_ptr() as *mut c_char,
            approved.max_bytes,
            &mut out,
        )
    };
    interpret_query(status, &out, rows)
}

fn interpret_query(status: i32, out: &QueryResult, rows: Vec<u8>) -> QueryRun {
    let observed_rows = out.row_count.max(0) as u64;
    let observed_bytes = out.byte_count.max(0) as u64;
    let elapsed_micros = out.elapsed_micros.max(0) as u64;
    let identity_restored = out.identity_restored != 0;
    let row_security_on = out.row_security_on != 0;
    let search_path_fixed = out.search_path_fixed != 0;
    let deadline_source = out.deadline_source;
    let measured = |outcome| QueryRun {
        outcome,
        observed_rows,
        observed_bytes,
        elapsed_micros,
        local_deadline: out.local_deadline,
        identity_restored,
        row_security_on,
        search_path_fixed,
        deadline_source,
    };
    let outcome = match status {
        QUERY_STATUS_OK => {
            let length = out.out_len as usize;
            if length < query_log::RESULT_HEADER_BYTES
                || length > rows.len()
                || out.row_count < 0
            {
                return measured(QueryOutcome::Driver);
            }
            let body = &rows[..length];
            if body[0] != query_log::RESULT_CODEC_VERSION {
                return measured(QueryOutcome::Driver);
            }
            let declared = u32::from_be_bytes([body[1], body[2], body[3], body[4]]) as usize;
            if declared != out.row_count as usize {
                return measured(QueryOutcome::Driver);
            }
            if length != query_log::RESULT_HEADER_BYTES + declared * query_log::RESULT_ROW_BYTES {
                return measured(QueryOutcome::Driver);
            }
            let mut parsed = Vec::with_capacity(declared);
            for index in 0..declared {
                let offset = query_log::RESULT_HEADER_BYTES + index * query_log::RESULT_ROW_BYTES;
                let first = i32::from_be_bytes([
                    body[offset],
                    body[offset + 1],
                    body[offset + 2],
                    body[offset + 3],
                ]);
                let second = i32::from_be_bytes([
                    body[offset + 4],
                    body[offset + 5],
                    body[offset + 6],
                    body[offset + 7],
                ]);
                parsed.push(Row { first, second });
            }
            QueryOutcome::Ok {
                rows: parsed,
                bytes: body.to_vec(),
            }
        }
        QUERY_STATUS_ERROR => QueryOutcome::SqlError {
            sqlstate: query_sqlstate_of(out),
        },
        QUERY_STATUS_ROWS => QueryOutcome::Limit {
            kind: CapKind::Rows,
        },
        QUERY_STATUS_BYTES => QueryOutcome::Limit {
            kind: CapKind::Bytes,
        },
        QUERY_STATUS_TIME => QueryOutcome::Limit {
            kind: CapKind::Time,
        },
        // An interrupt keeps its own kind. It is never reduced to a plain
        // SQL error the guest could handle as data.
        QUERY_STATUS_INTERRUPT => QueryOutcome::Interrupt {
            sqlstate: query_sqlstate_of(out),
        },
        _ => QueryOutcome::Driver,
    };
    measured(outcome)
}

/// Whether a caught SQLSTATE is a terminal interrupt rather than a value.
pub fn is_interrupt_sqlstate(sqlstate: &str) -> bool {
    matches!(sqlstate, "57014" | "57P01" | "57P02" | "57P03")
}

/// The interrupt kind a terminal SQLSTATE maps to.
///
/// `57P01` is a backend termination and keeps `Die`; a plain cancel keeps
/// `Cancel`. The two are never collapsed into one another, because the outer
/// layer re-raises them differently: `Die` becomes a FATAL that ends the
/// session, `Cancel` an ERROR the backend can survive.
pub fn interrupt_of(sqlstate: &str) -> Interrupt {
    match sqlstate {
        "57P01" | "57P02" | "57P03" => Interrupt::Die,
        _ => Interrupt::Cancel,
    }
}

fn query_sqlstate_of(out: &QueryResult) -> String {
    unsafe { CStr::from_ptr(out.sqlstate.as_ptr()) }
        .to_string_lossy()
        .into_owned()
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
    exec_inner(sql, params, 0).unwrap_or(Outcome::Driver)
}

pub struct QueryTimeout;

/// Only the query log may reuse a query's absolute PostgreSQL TimestampTz.
/// Never interpret a missing deadline as permission for an unbounded INSERT.
pub fn exec_log(sql: &str, params: &[&str], deadline: i64) -> Result<Outcome, QueryTimeout> {
    if deadline <= 0 {
        return Ok(Outcome::Driver);
    }
    exec_inner(sql, params, deadline)
}

fn exec_inner(sql: &str, params: &[&str], deadline: i64) -> Result<Outcome, QueryTimeout> {
    if params.len() > MAX_PARAMS {
        return Ok(Outcome::Driver);
    }
    let Ok(sql) = CString::new(sql) else {
        return Ok(Outcome::Driver);
    };
    let mut owned: Vec<CString> = Vec::with_capacity(params.len());
    for value in params {
        match CString::new(*value) {
            Ok(text) => owned.push(text),
            Err(_) => return Ok(Outcome::Driver),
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
    let status = unsafe { pgaw_guard_exec(sql.as_ptr(), pointer, owned.len() as i32, deadline, &mut out) };
    if status == QUERY_STATUS_TIME {
        Err(QueryTimeout)
    } else {
        Ok(interpret(status, &out))
    }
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
