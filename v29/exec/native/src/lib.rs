//! V29 G3 native crate.
//!
//! G3-S1 exposes only the probe surface: it proves the Rust <-> Python callback
//! protocol before any production path depends on it.  Production modules
//! (`pg_ledger`, `owner_runtime`, `process_*`) arrive in later stages and must not
//! be added here early.

pub mod ffi;
pub mod pg_ledger;

#[cfg(feature = "v29_custody")]
pub mod idle_guard;

pub const PROTOCOL_VERSION: &str = "v29-exec-native-probe-v1";

/// Run one owner dispatch step through the callback ledger.
///
/// Returns a packed status: `0` committed, `1` refused, `2` conflict, `3` unknown.
/// The response text is written into `out` for the caller to inspect.
///
/// # Safety
/// `callback` must be a valid function pointer and `out` writable for `out_cap` bytes.
#[no_mangle]
pub unsafe extern "C" fn v29_owner_dispatch(
    callback: pg_ledger::LedgerCall,
    external_execution_id: *const u8,
    id_len: usize,
    expected_generation: u64,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    if callback as usize == 0 || external_execution_id.is_null() {
        return 1;
    }
    let id = std::str::from_utf8_unchecked(std::slice::from_raw_parts(external_execution_id, id_len));
    let runtime = pg_ledger::OwnerRuntime::new(callback);
    match runtime.dispatch(id, expected_generation) {
        Ok((step, body)) => {
            let bytes = body.as_bytes();
            let length = bytes.len().min(out_cap);
            std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, length);
            match step {
                pg_ledger::Step::Committed => 0,
                pg_ledger::Step::Unknown => 3,
                pg_ledger::Step::Conflict => 2,
                pg_ledger::Step::Refused => 1,
            }
        }
        Err((step, _where)) => match step {
            pg_ledger::Step::Conflict => 2,
            pg_ledger::Step::Unknown => 3,
            _ => 1,
        },
    }
}

/// Report whether the transport can prove no transaction is open.
#[no_mangle]
pub unsafe extern "C" fn v29_owner_is_idle(callback: pg_ledger::LedgerCall) -> i64 {
    if callback as usize == 0 {
        return -1;
    }
    let guard = pg_ledger::IdleGuard::new(callback);
    if guard.is_idle() { 0 } else { 1 }
}

/// Milliseconds from the transport's clock.
#[no_mangle]
pub unsafe extern "C" fn v29_owner_clock_ms(callback: pg_ledger::LedgerCall) -> i64 {
    if callback as usize == 0 {
        return -1;
    }
    match pg_ledger::clock_ms(callback) {
        Ok(value) => value as i64,
        Err(code) => code,
    }
}
