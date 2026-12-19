//! V29 G3 native crate.
//!
//! G3-S1 exposes only the probe surface: it proves the Rust <-> Python callback
//! protocol before any production path depends on it.  Production modules
//! (`pg_ledger`, `owner_runtime`, `process_*`) arrive in later stages and must not
//! be added here early.

pub mod ffi;
pub mod evidence_store;
pub mod pg_ledger;
#[cfg(feature = "v29_custody")]
pub mod pg_owner_ledger;
pub mod process_security;
pub mod tool_result;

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

/// Admit a script against the declared trusted roots.
///
/// Writes the refusal code into `out` and returns `0` when admitted, `1` when refused.
///
/// # Safety
/// `path` must point to `path_len` readable bytes and `out` must be writable for
/// `out_cap` bytes.
#[no_mangle]
pub unsafe extern "C" fn v29_process_admit(
    path: *const u8,
    path_len: usize,
    roots: *const u8,
    roots_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    if path.is_null() || roots.is_null() {
        return 1;
    }
    let script = std::str::from_utf8_unchecked(std::slice::from_raw_parts(path, path_len));
    let root_text = std::str::from_utf8_unchecked(std::slice::from_raw_parts(roots, roots_len));
    let mut trusted = Vec::new();
    for entry in root_text.split('\n').filter(|line| !line.is_empty()) {
        // Each entry is "<path>\t<uid>".
        let mut parts = entry.split('\t');
        let root_path = parts.next().unwrap_or("");
        let uid: u32 = parts.next().and_then(|value| value.parse().ok()).unwrap_or(0);
        match process_security::TrustedRoot::new(root_path, uid) {
            Ok(root) => trusted.push(root),
            Err(refusal) => {
                let message = refusal.code().as_bytes();
                let length = message.len().min(out_cap);
                std::ptr::copy_nonoverlapping(message.as_ptr(), out, length);
                return 1;
            }
        }
    }
    let admission = process_security::admit(script, &trusted);
    let code = admission.code().as_bytes();
    let length = code.len().min(out_cap);
    std::ptr::copy_nonoverlapping(code.as_ptr(), out, length);
    if admission.admitted() { 0 } else { 1 }
}

/// Append one evidence entry and fsync it. Returns the byte length, or a negative code.
///
/// # Safety
/// `store` must come from `v29_evidence_open`; `reference` and `payload` must be
/// readable for their stated lengths.
#[no_mangle]
pub unsafe extern "C" fn v29_evidence_append(
    store: *mut std::ffi::c_void,
    reference: *const u8,
    reference_len: usize,
    payload: *const u8,
    payload_len: usize,
) -> i64 {
    if store.is_null() || reference.is_null() {
        return -1;
    }
    let store = &mut *(store as *mut evidence_store::EvidenceStore);
    let reference = std::str::from_utf8_unchecked(std::slice::from_raw_parts(reference, reference_len));
    let bytes = if payload_len == 0 {
        &[][..]
    } else {
        std::slice::from_raw_parts(payload, payload_len)
    };
    match store.append(reference, bytes) {
        Ok(length) => length as i64,
        Err(evidence_store::StoreError::Duplicate) => -2,
        Err(evidence_store::StoreError::Io(_)) => -3,
    }
}

/// Open an evidence store rooted at `directory`.
///
/// # Safety
/// `directory` must be valid UTF-8 of `length` bytes.
#[no_mangle]
pub unsafe extern "C" fn v29_evidence_open(directory: *const u8, length: usize) -> *mut std::ffi::c_void {
    if directory.is_null() {
        return std::ptr::null_mut();
    }
    let path = std::str::from_utf8_unchecked(std::slice::from_raw_parts(directory, length));
    match evidence_store::EvidenceStore::open(path) {
        Ok(store) => Box::into_raw(Box::new(store)) as *mut std::ffi::c_void,
        Err(_) => std::ptr::null_mut(),
    }
}

/// # Safety
/// `store` must come from `v29_evidence_open`.
#[no_mangle]
pub unsafe extern "C" fn v29_evidence_close(store: *mut std::ffi::c_void) {
    if !store.is_null() {
        drop(Box::from_raw(store as *mut evidence_store::EvidenceStore));
    }
}

/// Prove the independent `LedgerPort`: claim, then commit one boundary.
///
/// Returns `0` when a permit was issued and exactly one boundary was committed, `1` when
/// the claim was refused, `2` when the boundary conflicted, `3` when the outcome is
/// unknown, and `4` when a replay returned the original boundary instead of a new one.
///
/// # Safety
/// `callback` must be a valid function pointer; `out` must be writable for `out_cap`.
#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_permit_round_trip(
    callback: pg_ledger::LedgerCall,
    record: *mut v25_core::types::ExecutionRecord,
    auth: *mut v25_core::types::CurrentAuth,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use v25_core::ports::{BoundaryCommitResult, ClaimResult, LedgerPort};

    if callback as usize == 0 || record.is_null() || auth.is_null() {
        return 1;
    }
    let record = &*record;
    let auth = &*auth;
    let mut port = pg_owner_ledger::PgOwnerLedger::new(callback);

    let mut permit = match port.claim(record, auth) {
        ClaimResult::Claimed(permit) => permit,
        ClaimResult::Invalid(reason) => {
            let bytes = reason.as_bytes();
            let length = bytes.len().min(out_cap);
            std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, length);
            return 1;
        }
        ClaimResult::Unknown(reason) => {
            let bytes = reason.as_bytes();
            let length = bytes.len().min(out_cap);
            std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, length);
            return 3;
        }
    };

    let first = port.commit_boundary(&mut permit);
    let boundary = match first {
        BoundaryCommitResult::Committed(receipt) => receipt,
        BoundaryCommitResult::Conflict(_) => return 2,
        BoundaryCommitResult::Unknown(_) => return 3,
        BoundaryCommitResult::Replay(receipt) => receipt,
    };
    let bytes = boundary.boundary_id.as_bytes();
    let length = bytes.len().min(out_cap);
    std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, length);

    // A second presentation must replay the original boundary, never mint a second one.
    match port.commit_boundary(&mut permit) {
        BoundaryCommitResult::Replay(replay) if replay.boundary_id == boundary.boundary_id => 4,
        _ => 0,
    }
}

/// Build a record and an auth from plain strings, then run the permit round trip.
///
/// The C ABI cannot construct Rust structs, so this entry point owns the construction:
/// it takes the minimum identity a caller can legitimately supply and fills the rest
/// with the v1 defaults the reference ledger also uses.
///
/// Returns the same codes as `v29_owner_permit_round_trip`.
///
/// # Safety
/// All pointers must be valid for their stated lengths; `out` must be writable.
#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_permit_round_trip_owned(
    callback: pg_ledger::LedgerCall,
    execution_id: *const u8,
    execution_id_len: usize,
    idempotency_key: *const u8,
    idempotency_key_len: usize,
    fence: *const u8,
    fence_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use std::collections::BTreeMap;
    use v25_core::strict_json::JsonValue;
    use v25_core::types::{
        ArtifactMode, ArtifactRef, CurrentAuth, ExecutionRecord, LeaseObservation, LedgerTimeSample,
        RetryPolicy,
    };

    if callback as usize == 0 || execution_id.is_null() || idempotency_key.is_null() || fence.is_null() {
        return 1;
    }
    let slice = |ptr: *const u8, len: usize| std::str::from_utf8_unchecked(std::slice::from_raw_parts(ptr, len));
    let execution_id = slice(execution_id, execution_id_len);
    let idempotency_key = slice(idempotency_key, idempotency_key_len);
    let fence = slice(fence, fence_len);

    let artifact = match ArtifactRef::new("a".repeat(64), ArtifactMode::Script, "b".repeat(64),
                                         "no-approval", "c".repeat(64)) {
        Ok(artifact) => artifact,
        Err(_) => return 1,
    };
    let empty = JsonValue::Object(BTreeMap::new());
    let record = match ExecutionRecord::new(execution_id, 1, idempotency_key, fence, "owner-1",
                                            artifact, "d".repeat(64), empty.clone(), empty,
                                            RetryPolicy::v1()) {
        Ok(record) => record,
        Err(_) => return 1,
    };
    let auth = CurrentAuth {
        owner: "owner-1".to_string(),
        current_fence: fence.to_string(),
        lease: LeaseObservation {
            lease_until_ms: u64::MAX,
            sample: LedgerTimeSample {
                ledger_time_upper_bound_ms: 0,
                captured_at_mono_ms: 0,
                rtt_upper_bound_ms: None,
                valid_until_mono_ms: u64::MAX,
            },
        },
    };
    let mut record = record;
    let mut auth = auth;
    v29_owner_permit_round_trip(callback, &mut record, &mut auth, out, out_cap)
}
