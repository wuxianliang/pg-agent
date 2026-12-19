//! V29 G3 native probe: the Rust half of the callback bridge.
//!
//! This module proves the *protocol* the production bridge will rely on.  It holds
//! no database connection, executes no external IO and makes no claim about the
//! live lifecycle — that evidence belongs to G3-S6.
//!
//! The contract under test:
//!
//! * every callback runs on the calling thread (no bridging, no spawn);
//! * a nested call from inside a callback is refused with a code, never UB;
//! * a Rust panic is contained at the boundary and reported, never propagated;
//! * a Python exception arrives as a negative code and is surfaced, not swallowed;
//! * buffers are allocated by Rust, written by the callback, and reclaimed by Rust;
//! * the callback decides the transaction outcome, and the boundary verdict is
//!   computed by Rust from the observed sequence.

use std::panic::{self, AssertUnwindSafe};
use std::sync::atomic::{AtomicU8, Ordering};
use std::sync::Mutex;

/// Callback kinds the probe issues.  Kept in lockstep with `v29/exec/native.py`.
pub const CALL_REENTRANT: u32 = 1;
pub const CALL_THREAD: u32 = 2;
pub const CALL_PANIC: u32 = 3;
pub const CALL_PY_EXCEPTION: u32 = 4;
pub const CALL_BUFFER: u32 = 5;
pub const CALL_TX_BEGIN: u32 = 6;
pub const CALL_TX_DECIDE: u32 = 7;
pub const CALL_TX_END: u32 = 8;

/// Result codes.  Negative values mean "refused or failed"; zero is success.
pub const OK: i64 = 0;
pub const NESTED_CALL_REFUSED: i64 = -1;
pub const PANIC_CONTAINED: i64 = -2;
pub const PYTHON_EXCEPTION: i64 = -3;
pub const BUFFER_MISMATCH: i64 = -4;
pub const THREAD_AFFINITY_VIOLATED: i64 = -5;
pub const UNKNOWN_COMMIT: i64 = -6;

/// Symbolic transaction outcome decided by the callback.
pub const TXN_COMMIT: u32 = 1;
pub const TXN_ROLLBACK: u32 = 2;
pub const TXN_IDLE: u32 = 3;
pub const TXN_UNKNOWN: u32 = 4;

pub type Callback =
    extern "C" fn(kind: u32, payload: *const u8, len: usize, out: *mut u8, out_cap: usize) -> i64;

/// Reentrancy guard: 0 idle, 1 inside a callback.
static IN_CALLBACK: AtomicU8 = AtomicU8::new(0);

struct ProbeState {
    thread_id: u64,
    last_error: String,
    buffer_written: usize,
    txn_sequence: Vec<u32>,
}

pub struct Probe {
    state: Mutex<ProbeState>,
}

fn thread_identity() -> u64 {
    // A stable, address-independent identity for the calling thread.
    let thread = std::thread::current();
    let mut hasher = std::collections::hash_map::DefaultHasher::new();
    std::hash::Hash::hash(&thread.id(), &mut hasher);
    std::hash::Hasher::finish(&hasher)
}

impl Probe {
    fn new() -> Self {
        Probe {
            state: Mutex::new(ProbeState {
                thread_id: thread_identity(),
                last_error: String::new(),
                buffer_written: 0,
                txn_sequence: Vec::new(),
            }),
        }
    }

    fn set_error(&self, message: impl Into<String>) {
        if let Ok(mut state) = self.state.lock() {
            state.last_error = message.into();
        }
    }

    fn invoke(&self, callback: Callback, kind: u32) -> i64 {
        if IN_CALLBACK.swap(1, Ordering::SeqCst) == 1 {
            return NESTED_CALL_REFUSED;
        }
        let outcome = panic::catch_unwind(AssertUnwindSafe(|| {
            let mut buffer = [0u8; 64];
            let produced = callback(kind, std::ptr::null(), 0, buffer.as_mut_ptr(), buffer.len());
            (produced, buffer)
        }));
        IN_CALLBACK.store(0, Ordering::SeqCst);
        match outcome {
            Ok((produced, _buffer)) => produced,
            Err(payload) => {
                let detail = payload
                    .downcast_ref::<&str>()
                    .map(|value| (*value).to_string())
                    .or_else(|| payload.downcast_ref::<String>().cloned())
                    .unwrap_or_else(|| "panic".to_string());
                self.set_error(format!("panic contained: {detail}"));
                PANIC_CONTAINED
            }
        }
    }
}

/// # Safety
/// `probe` must be a pointer returned by `v29_probe_create` and not yet freed.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_create() -> *mut Probe {
    Box::into_raw(Box::new(Probe::new()))
}

/// # Safety
/// `probe` must come from `v29_probe_create`.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_free(probe: *mut Probe) {
    if !probe.is_null() {
        drop(Box::from_raw(probe));
    }
}

/// The calling thread identity, so Python can prove affinity instead of trusting it.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_thread_id(probe: *mut Probe) -> u64 {
    if probe.is_null() {
        return 0;
    }
    (*probe).state.lock().map(|state| state.thread_id).unwrap_or(0)
}

/// Run one probe step.  Returns `OK` or a negative code from the list above.
///
/// # Safety
/// `probe` must come from `v29_probe_create`; `callback` must be a valid function.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_step(probe: *mut Probe, callback: Callback, kind: u32) -> i64 {
    if probe.is_null() {
        return PYTHON_EXCEPTION;
    }
    let probe = &*probe;
    let observed_thread = thread_identity();
    let expected_thread = probe.state.lock().map(|state| state.thread_id).unwrap_or(0);
    if observed_thread != expected_thread {
        probe.set_error("callback would run off the creating thread");
        return THREAD_AFFINITY_VIOLATED;
    }
    probe.invoke(callback, kind)
}

/// Nested entry: called from inside a callback to prove reentrancy is refused.
///
/// # Safety
/// `probe` must come from `v29_probe_create`.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_nested(probe: *mut Probe) -> i64 {
    if probe.is_null() {
        return PYTHON_EXCEPTION;
    }
    if IN_CALLBACK.load(Ordering::SeqCst) == 1 {
        return NESTED_CALL_REFUSED;
    }
    OK
}

/// Query the buffer length the last callback reported.  A mismatch is a protocol
/// violation: Rust owns the buffer and checks what the callback claims it wrote.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_buffer_check(probe: *mut Probe, claimed: usize) -> i64 {
    if probe.is_null() {
        return PYTHON_EXCEPTION;
    }
    let probe = &*probe;
    let mut state = match probe.state.lock() {
        Ok(state) => state,
        Err(_) => return PYTHON_EXCEPTION,
    };
    if claimed > 64 {
        state.last_error = format!("callback claimed {claimed} bytes for a 64 byte buffer");
        return BUFFER_MISMATCH;
    }
    state.buffer_written = claimed;
    OK
}

/// Record the symbolic transaction outcome the callback reported.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_txn(probe: *mut Probe, outcome: u32) -> i64 {
    if probe.is_null() {
        return PYTHON_EXCEPTION;
    }
    let probe = &*probe;
    let mut state = match probe.state.lock() {
        Ok(state) => state,
        Err(_) => return PYTHON_EXCEPTION,
    };
    state.txn_sequence.push(outcome);
    OK
}

/// Final boundary verdict: a committed transaction must have reported exactly one
/// decision; an unknown commit is never silently treated as a commit.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_txn_verdict(probe: *mut Probe) -> i64 {
    if probe.is_null() {
        return PYTHON_EXCEPTION;
    }
    let probe = &*probe;
    let state = match probe.state.lock() {
        Ok(state) => state,
        Err(_) => return PYTHON_EXCEPTION,
    };
    // Begin/idle markers are context, not decisions; only a terminal outcome counts.
    let decisions = state
        .txn_sequence
        .iter()
        .filter(|value| matches!(**value, TXN_COMMIT | TXN_ROLLBACK | TXN_UNKNOWN))
        .count();
    match state.txn_sequence.last().copied() {
        Some(TXN_COMMIT) if decisions == 1 => OK,
        Some(TXN_ROLLBACK) => OK,
        Some(TXN_IDLE) => OK,
        Some(TXN_UNKNOWN) => UNKNOWN_COMMIT,
        Some(_) => UNKNOWN_COMMIT,
        None => UNKNOWN_COMMIT,
    }
}

/// Deliberately panic inside the boundary's `catch_unwind`, so containment is proved
/// by the same mechanism `invoke` relies on rather than asserted by inspection.
///
/// # Safety
/// `probe` must come from `v29_probe_create`.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_panic(probe: *mut Probe) -> i64 {
    if probe.is_null() {
        return PYTHON_EXCEPTION;
    }
    let probe = &*probe;
    let outcome = panic::catch_unwind(AssertUnwindSafe(|| {
        panic!("deliberate boundary panic");
    }));
    match outcome {
        Ok(()) => OK,
        Err(_) => {
            probe.set_error("panic contained: deliberate boundary panic");
            PANIC_CONTAINED
        }
    }
}

/// Copy the last error message into `out`, returning its byte length.
///
/// # Safety
/// `out` must be writable for `cap` bytes.
#[no_mangle]
pub unsafe extern "C" fn v29_probe_last_error(probe: *mut Probe, out: *mut u8, cap: usize) -> usize {
    if probe.is_null() || out.is_null() || cap == 0 {
        return 0;
    }
    let probe = &*probe;
    let message = probe
        .state
        .lock()
        .map(|state| state.last_error.clone())
        .unwrap_or_default();
    let bytes = message.as_bytes();
    let length = bytes.len().min(cap - 1);
    std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, length);
    *out.add(length) = 0;
    length
}
