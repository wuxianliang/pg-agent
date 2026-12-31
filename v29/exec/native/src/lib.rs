//! V29 G3 native crate.
//!
//! G3-S1 exposes only the probe surface: it proves the Rust <-> Python callback
//! protocol before any production path depends on it.  Production modules
//! (`pg_ledger`, `owner_runtime`, `process_*`) arrive in later stages and must not
//! be added here early.

pub mod ffi;
pub mod evidence_store;
pub mod pg_ledger;
pub mod pg_clock;
#[cfg(feature = "v29_custody")]
pub mod pg_owner_ledger;
pub mod process_security;
#[cfg(feature = "v29_custody")]
pub mod process_executor;
#[cfg(feature = "v29_custody")]
pub mod tool_result;

#[cfg(feature = "v29_custody")]
pub mod idle_guard;

pub const PROTOCOL_VERSION: &str = "v29-exec-native-probe-v1";

fn write_bytes(out: *mut u8, out_cap: usize, bytes: &[u8]) -> i64 {
    if out.is_null() || bytes.len() + 1 > out_cap {
        return -1;
    }
    unsafe {
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, bytes.len());
        *out.add(bytes.len()) = 0;
    }
    bytes.len() as i64
}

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
    if write_bytes(out, out_cap, b"") < 0 {
        return -1;
    }
    let id_bytes = std::slice::from_raw_parts(external_execution_id, id_len);
    let Ok(id) = std::str::from_utf8(id_bytes) else {
        return 1;
    };
    if id.contains('\u{1f}') {
        return 1;
    }
    let runtime = pg_ledger::OwnerRuntime::new(callback);
    match runtime.dispatch(id, expected_generation) {
        Ok((step, body)) => {
            if write_bytes(out, out_cap, body.as_bytes()) < 0 {
                return -1;
            }
            match step {
                pg_ledger::Step::Committed => 0,
                pg_ledger::Step::Unknown => 3,
                pg_ledger::Step::Conflict => 2,
                pg_ledger::Step::Refused => 1,
            }
        }
        Err((step, _where)) => {
            if write_bytes(out, out_cap, b"") < 0 {
                return -1;
            }
            match step {
                pg_ledger::Step::Conflict => 2,
                pg_ledger::Step::Unknown => 3,
                _ => 1,
            }
        }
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
        let uid: u32 = match parts.next().and_then(|value| value.parse().ok()) {
            Some(uid) => uid,
            None => {
                let _ = write_bytes(out, out_cap, b"root_entry_malformed");
                return 1;
            }
        };
        match process_security::TrustedRoot::new(root_path, uid) {
            Ok(root) => trusted.push(root),
            Err(refusal) => {
                let _ = write_bytes(out, out_cap, refusal.code().as_bytes());
                return 1;
            }
        }
    }
    let admission = process_security::admit(script, &trusted);
    if write_bytes(out, out_cap, admission.code().as_bytes()) < 0 {
        return -1;
    }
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
    let write_outcome = |text: &str, code: i64| -> i64 {
        if write_bytes(out, out_cap, text.as_bytes()) < 0 {
            return -1;
        }
        code
    };

    let mut permit = match port.claim(record, auth) {
        ClaimResult::Claimed(permit) => permit,
        ClaimResult::Invalid(reason) => {
            if write_bytes(out, out_cap, reason.as_bytes()) < 0 {
                return -1;
            }
            return 1;
        }
        ClaimResult::Unknown(reason) => {
            if write_bytes(out, out_cap, reason.as_bytes()) < 0 {
                return -1;
            }
            return 3;
        }
    };

    let first = port.commit_boundary(&mut permit);
    let boundary = match first {
        BoundaryCommitResult::Committed(receipt) => receipt,
        BoundaryCommitResult::Conflict(reason) => return write_outcome(reason, 2),
        BoundaryCommitResult::Unknown(reason) => return write_outcome(reason, 3),
        BoundaryCommitResult::Replay(receipt) => receipt,
    };

    // Publication is delayed until the second presentation validates as an exact
    // replay of the first receipt.  Every other completed outcome exports its
    // invocation-local validated diagnostic rather than a boundary fact: reusing
    // initialized output storage must not expose an earlier invocation's boundary
    // ID as the current result.  A delivery failure still reports -1, in which
    // case the caller must discard whatever bytes the buffer already held.
    match port.commit_boundary(&mut permit) {
        BoundaryCommitResult::Replay(replay) if replay == boundary => {
            write_outcome(&boundary.boundary_id, 4)
        }
        BoundaryCommitResult::Conflict(reason) => write_outcome(reason, 2),
        BoundaryCommitResult::Unknown(reason) => write_outcome(reason, 3),
        BoundaryCommitResult::Committed(_) => write_outcome("second_presentation_fresh_mint", 3),
        BoundaryCommitResult::Replay(_) => write_outcome("boundary_response_unvalidated", 3),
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
    if write_bytes(out, out_cap, b"") < 0 {
        return -1;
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
            lease_until_ms: 1 << 62,
            sample: LedgerTimeSample {
                ledger_time_upper_bound_ms: 0,
                captured_at_mono_ms: 0,
                rtt_upper_bound_ms: None,
                valid_until_mono_ms: 1 << 62,
            },
        },
    };
    let mut record = record;
    let mut auth = auth;
    v29_owner_permit_round_trip(callback, &mut record, &mut auth, out, out_cap)
}

// ---------------------------------------------------------------------------
// D-G3-01 owner session ABI.
//
// The exported handle is a session object, not a permit.  It is thread-confined,
// owns at most one Rust permit internally, and never exposes that permit through
// a pointer, integer, string, or serialization.
// ---------------------------------------------------------------------------

#[cfg(feature = "v29_custody")]
pub struct OwnerSession {
    ledger: pg_owner_ledger::PgOwnerLedger,
    permit: Option<v25_core::types::DispatchPermit>,
    thread: std::thread::ThreadId,
}

#[cfg(feature = "v29_custody")]
fn emit_typed(op: u32, export: &pg_owner_ledger::TypedExport, out: *mut u8, out_cap: usize) -> i64 {
    let body = export.body(op);
    if write_bytes(out, out_cap, body.as_bytes()) < 0 {
        return -1;
    }
    export.status.abi_code()
}

#[cfg(feature = "v29_custody")]
fn emit_local(op: u32, status: pg_owner_ledger::ExportStatus, reason: &'static str,
              out: *mut u8, out_cap: usize) -> i64 {
    let export = pg_owner_ledger::TypedExport::failure(status, reason);
    emit_typed(op, &export, out, out_cap)
}

#[cfg(feature = "v29_custody")]
unsafe fn session_from<'a>(handle: *mut std::ffi::c_void) -> Option<&'a mut OwnerSession> {
    if handle.is_null() { return None; }
    let session = &mut *(handle as *mut OwnerSession);
    if session.thread != std::thread::current().id() {
        return None;
    }
    Some(session)
}

#[cfg(feature = "v29_custody")]
unsafe fn input_bytes<'a>(pointer: *const u8, length: usize) -> Option<&'a [u8]> {
    if pointer.is_null() { return None; }
    Some(std::slice::from_raw_parts(pointer, length))
}

/// Create a thread-confined owner session. `owner_route != 0` means the session is
/// expected to preserve the ExternalObligation CAS chain and `expected_generation`
/// is its first claim generation; zero means no generation binding.
///
/// # Safety
/// `callback` must be a valid callback for the lifetime of the returned handle.
#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_create(
    callback: pg_ledger::LedgerCall,
    owner_route: u32,
    expected_generation: u64,
) -> *mut std::ffi::c_void {
    if callback as usize == 0 {
        return std::ptr::null_mut();
    }
    let generation = if expected_generation == 0 { None } else { Some(expected_generation) };
    let _owner_route = owner_route != 0;
    let session = OwnerSession {
        ledger: pg_owner_ledger::PgOwnerLedger::with_obligation(callback, generation),
        permit: None,
        thread: std::thread::current().id(),
    };
    Box::into_raw(Box::new(session)) as *mut std::ffi::c_void
}

/// # Safety
/// `handle` must be a live session handle created on this thread.
#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_free(handle: *mut std::ffi::c_void) {
    if !handle.is_null() {
        drop(Box::from_raw(handle as *mut OwnerSession));
    }
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_claim(
    handle: *mut std::ffi::c_void,
    record_ptr: *const u8,
    record_len: usize,
    auth_ptr: *const u8,
    auth_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use v25_core::ports::ClaimResult;
    let op = pg_owner_ledger::OP_CLAIM_CORE;
    let Some(session) = session_from(handle) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "thread_affinity_violated", out, out_cap);
    };
    let (Some(record_bytes), Some(auth_bytes)) = (input_bytes(record_ptr, record_len), input_bytes(auth_ptr, auth_len)) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    let (Some(record), Some(auth)) = (
        pg_owner_ledger::parse_execution_record_bytes(record_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
    ) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    let (result, export) = session.ledger.claim_with_export(&record, &auth);
    if let ClaimResult::Claimed(permit) = result {
        session.permit = Some(permit);
    }
    emit_typed(op, &export, out, out_cap)
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_boundary(
    handle: *mut std::ffi::c_void,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    let op = pg_owner_ledger::OP_BOUNDARY_CORE;
    let Some(session) = session_from(handle) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "thread_affinity_violated", out, out_cap);
    };
    let Some(permit) = session.permit.as_mut() else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Conflict, "missing_rust_permit", out, out_cap);
    };
    let (_result, export) = session.ledger.commit_boundary_with_export(permit);
    emit_typed(op, &export, out, out_cap)
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_revalidate(
    handle: *mut std::ffi::c_void,
    record_ptr: *const u8,
    record_len: usize,
    auth_ptr: *const u8,
    auth_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    let op = pg_owner_ledger::OP_REVALIDATE;
    let Some(session) = session_from(handle) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "thread_affinity_violated", out, out_cap);
    };
    let (Some(record_bytes), Some(auth_bytes)) = (input_bytes(record_ptr, record_len), input_bytes(auth_ptr, auth_len)) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    let (Some(record), Some(auth)) = (
        pg_owner_ledger::parse_execution_record_bytes(record_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
    ) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    let (_result, export) = session.ledger.revalidate_with_export(&auth, &record);
    emit_typed(op, &export, out, out_cap)
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_settle(
    handle: *mut std::ffi::c_void,
    identity_ptr: *const u8,
    identity_len: usize,
    auth_ptr: *const u8,
    auth_len: usize,
    outcome_ptr: *const std::ffi::c_char,
    digest_ptr: *const std::ffi::c_char,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use v25_core::types::ExternalOutcome;
    let op = pg_owner_ledger::OP_SETTLE;
    let Some(session) = session_from(handle) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "thread_affinity_violated", out, out_cap);
    };
    let (Some(identity_bytes), Some(auth_bytes)) = (input_bytes(identity_ptr, identity_len), input_bytes(auth_ptr, auth_len)) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    if outcome_ptr.is_null() || digest_ptr.is_null() {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    }
    let outcome_text = std::ffi::CStr::from_ptr(outcome_ptr).to_string_lossy();
    let outcome = match outcome_text.as_ref() {
        "known_not_sent" => ExternalOutcome::KnownNotSent,
        "responded_ok" => ExternalOutcome::RespondedOk,
        "responded_error" => ExternalOutcome::RespondedError,
        "send_uncertain" => ExternalOutcome::SendUncertain,
        _ => return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "invalid_outcome", out, out_cap),
    };
    let digest = std::ffi::CStr::from_ptr(digest_ptr).to_string_lossy();
    if digest.len() != 64 || !digest.bytes().all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f')) {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    }
    let (Some(identity), Some(auth)) = (
        pg_owner_ledger::parse_identity_bytes(identity_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
    ) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    let (_result, export) = session.ledger.settle_with_export(&identity, &auth, outcome, &digest);
    emit_typed(op, &export, out, out_cap)
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_reconcile(
    handle: *mut std::ffi::c_void,
    identity_ptr: *const u8,
    identity_len: usize,
    auth_ptr: *const u8,
    auth_len: usize,
    evidence_ptr: *const u8,
    evidence_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    let op = pg_owner_ledger::OP_RECONCILE;
    let Some(session) = session_from(handle) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "thread_affinity_violated", out, out_cap);
    };
    let (Some(identity_bytes), Some(auth_bytes), Some(evidence_bytes)) = (
        input_bytes(identity_ptr, identity_len), input_bytes(auth_ptr, auth_len), input_bytes(evidence_ptr, evidence_len)
    ) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    let (Some(identity), Some(auth), Some(evidence)) = (
        pg_owner_ledger::parse_identity_bytes(identity_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
        pg_owner_ledger::parse_evidence_array_bytes(evidence_bytes),
    ) else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
    };
    let (_result, export) = session.ledger.reconcile_with_export(&identity, &auth, &evidence);
    emit_typed(op, &export, out, out_cap)
}

#[cfg(feature = "v29_custody")]
fn session_reread(
    handle: *mut std::ffi::c_void,
    execution_ptr: *const u8,
    execution_len: usize,
    attempt: u32,
    boundary: bool,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    unsafe {
        let op = if boundary { pg_owner_ledger::OP_REREAD_BOUNDARY } else { pg_owner_ledger::OP_REREAD_RECORD };
        let Some(session) = session_from(handle) else {
            return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "thread_affinity_violated", out, out_cap);
        };
        let Some(bytes) = input_bytes(execution_ptr, execution_len) else {
            return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
        };
        let Ok(execution_id) = std::str::from_utf8(bytes) else {
            return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
        };
        if execution_id.is_empty() {
            return emit_local(op, pg_owner_ledger::ExportStatus::Invalid, "malformed_request", out, out_cap);
        }
        let export = if boundary {
            session.ledger.reread_boundary_with_export(execution_id, attempt).1
        } else {
            session.ledger.reread_record_with_export(execution_id, attempt).1
        };
        emit_typed(op, &export, out, out_cap)
    }
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_reread_record(
    handle: *mut std::ffi::c_void,
    execution_ptr: *const u8,
    execution_len: usize,
    attempt: u32,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    session_reread(handle, execution_ptr, execution_len, attempt, false, out, out_cap)
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_reread_boundary(
    handle: *mut std::ffi::c_void,
    execution_ptr: *const u8,
    execution_len: usize,
    attempt: u32,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    session_reread(handle, execution_ptr, execution_len, attempt, true, out, out_cap)
}


// ---------------------------------------------------------------------------
// Owner execute lanes.
//
// One implementation serves both exported entries:
//
//   * `v29_owner_execute`          – `v29-owner-execute/v1`
//     (deterministic offline fixture, or one guarded child process)
//   * `v29_owner_execute_model_v1` – `v29-owner-execute-model/v1`
//     (B3-M: the same custody with one parent-process model callback action)
//
// The frozen sequence is create-before-claim -> claim -> boundary -> visibility
// reread -> trusted clock sample -> revalidate/obligation executing -> IDLE gate ->
// approval checkpoint -> exactly one action -> durable evidence -> op31 outcome ->
// settle.  Only the action slot differs.  Every gate, callback op, ordering, and
// report field is shared, so the legacy entry keeps its schema, call sequence, and
// observable behaviour.
// ---------------------------------------------------------------------------

#[cfg(feature = "v29_custody")]
fn wire_string(value: &str) -> v25_core::strict_json::JsonValue {
    v25_core::strict_json::JsonValue::String(value.to_owned())
}

#[cfg(feature = "v29_custody")]
fn wire_bool(value: bool) -> v25_core::strict_json::JsonValue {
    v25_core::strict_json::JsonValue::Bool(value)
}

#[cfg(feature = "v29_custody")]
fn wire_object(entries: Vec<(&str, v25_core::strict_json::JsonValue)>) -> v25_core::strict_json::JsonValue {
    v25_core::strict_json::JsonValue::Object(entries.into_iter().map(|(key, value)| (key.to_owned(), value)).collect())
}

#[cfg(feature = "v29_custody")]
fn owner_report(stage: &str, action_attempted: bool, reason: &str, extra: Vec<(&str, v25_core::strict_json::JsonValue)>) -> String {
    let mut fields = vec![
        ("action_attempted", wire_bool(action_attempted)),
        ("reason", wire_string(reason)),
        ("schema", wire_string("v29-owner-execute-report/v1")),
        ("stage", wire_string(stage)),
    ];
    fields.extend(extra);
    wire_object(fields).canonical_string()
}

#[cfg(feature = "v29_custody")]
fn owner_envelope(op: u32, entries: Vec<(&str, v25_core::strict_json::JsonValue)>) -> String {
    let mut fields = vec![
        ("op", v25_core::strict_json::JsonValue::Integer((op as i64).try_into().expect("op fits safe integer"))),
        ("schema", wire_string(pg_owner_ledger::WIRE_SCHEMA)),
    ];
    fields.extend(entries);
    wire_object(fields).canonical_string()
}

/// Write one owner report into `out` and return `code` (`-1` when it cannot fit).
#[cfg(feature = "v29_custody")]
fn owner_report_at(stage: &str, action_attempted: bool, reason: &str, code: i64,
                   extra: Vec<(&str, v25_core::strict_json::JsonValue)>, out: *mut u8, out_cap: usize) -> i64 {
    let body = owner_report(stage, action_attempted, reason, extra);
    if write_bytes(out, out_cap, body.as_bytes()) < 0 { -1 } else { code }
}

/// Closed, validated fields both owner entries share after their own schema check.
#[cfg(feature = "v29_custody")]
struct OwnerRequestParts {
    record: v25_core::types::ExecutionRecord,
    auth: v25_core::types::CurrentAuth,
    evidence_dir: String,
    envelope_value: v25_core::strict_json::JsonValue,
    expected_obligation_id: String,
    expected_effect_id: String,
    approval_binding: Option<(String, String, String)>,
    process_invocation_value: Option<v25_core::strict_json::JsonValue>,
}

/// Validate `record`, `auth`, and the caller-supplied `obligation_envelope` exactly
/// as the frozen owner entry always did.  The envelope must name this record's
/// execution identity and the exact obligation whose acknowledgement authorises
/// continuing; a generated or foreign obligation id is not a binding.
///
/// `approval_ref` is the only optional payload addition: when present it selects the
/// OA-EXPIRY-002 action-edge checkpoint while leaving all other payload shape and
/// permit/custody semantics unchanged.  `process_invocation` is passed through to the
/// legacy lane only; the model lane refuses it before any ledger mutation.
#[cfg(feature = "v29_custody")]
fn parse_owner_request_parts(
    root: &v25_core::strict_json::JsonObject,
) -> Result<OwnerRequestParts, (&'static str, &'static str)> {
    use v25_core::strict_json::JsonValue;

    let (Some(record_value), Some(auth_value), Some(JsonValue::String(evidence_dir)), Some(envelope_value)) = (
        root.get("record"), root.get("auth"), root.get("evidence_dir"), root.get("obligation_envelope"),
    ) else {
        return Err(("input", "malformed_request"));
    };
    let record_bytes = record_value.canonical_bytes();
    let auth_bytes = auth_value.canonical_bytes();
    let (Some(record), Some(auth)) = (
        pg_owner_ledger::parse_execution_record_bytes(&record_bytes),
        pg_owner_ledger::parse_auth_bytes(&auth_bytes),
    ) else {
        return Err(("input", "malformed_record_or_auth"));
    };

    let (expected_obligation_id, expected_effect_id, approval_binding, process_invocation_value) = match envelope_value {
        JsonValue::Object(envelope) => {
            let envelope_shape = envelope.len() == 6
                && envelope.get("schema") == Some(&wire_string("v29-exec-seam/v1"))
                && envelope.get("method") == Some(&wire_string("create"))
                && match envelope.get("v") {
                    Some(JsonValue::Integer(value)) => i64::from(*value) == 1,
                    _ => false,
                }
                && matches!(envelope.get("principal"), Some(JsonValue::String(value)) if !value.is_empty())
                && matches!(envelope.get("request_key"), Some(JsonValue::String(value)) if !value.is_empty());
            if !envelope_shape {
                return Err(("input", "obligation_envelope_mismatch"));
            }
            match envelope.get("payload") {
                Some(JsonValue::Object(payload)) => {
                    let required = [
                        "obligation_id", "external_execution_id", "origin_execution_id",
                        "effect_id", "run_id", "episode_id", "fiber_id",
                        "compensation_policy_id", "compensation_parameters",
                    ];
                    let has_approval = payload.contains_key("approval_ref");
                    let has_process_invocation = payload.contains_key("process_invocation");
                    let optional_count = usize::from(has_approval) + usize::from(has_process_invocation);
                    let exact_payload = payload.len() == required.len() + optional_count
                        && required.iter().all(|key| payload.contains_key(*key));
                    let strings_valid = [
                        "obligation_id", "external_execution_id", "origin_execution_id",
                        "effect_id", "run_id", "episode_id", "fiber_id", "compensation_policy_id",
                    ].iter().all(|key| matches!(payload.get(*key), Some(JsonValue::String(value)) if !value.is_empty()));
                    let identity_matches = matches!(payload.get("external_execution_id"), Some(JsonValue::String(value)) if value == record.execution_id());
                    let parameters_valid = matches!(payload.get("compensation_parameters"), Some(JsonValue::Object(_)));
                    let approval_valid = !has_approval
                        || matches!(payload.get("approval_ref"), Some(JsonValue::String(value)) if !value.is_empty());
                    if !(exact_payload && strings_valid && identity_matches && parameters_valid && approval_valid) {
                        return Err(("input", "obligation_envelope_mismatch"));
                    }
                    let obligation_id = match payload.get("obligation_id") {
                        Some(JsonValue::String(value)) => value.clone(),
                        _ => return Err(("input", "obligation_envelope_mismatch")),
                    };
                    let effect_id = match payload.get("effect_id") {
                        Some(JsonValue::String(value)) => value.clone(),
                        _ => return Err(("input", "obligation_envelope_mismatch")),
                    };
                    let binding = if has_approval {
                        match (payload.get("approval_ref"), payload.get("run_id"), payload.get("compensation_policy_id")) {
                            (Some(JsonValue::String(approval_ref)), Some(JsonValue::String(run_id)), Some(JsonValue::String(policy_id))) => {
                                Some((approval_ref.clone(), run_id.clone(), policy_id.clone()))
                            }
                            _ => return Err(("input", "obligation_envelope_mismatch")),
                        }
                    } else {
                        None
                    };
                    (obligation_id, effect_id, binding, payload.get("process_invocation").cloned())
                }
                _ => return Err(("input", "obligation_envelope_mismatch")),
            }
        }
        _ => return Err(("input", "obligation_envelope_mismatch")),
    };

    Ok(OwnerRequestParts {
        record,
        auth,
        evidence_dir: evidence_dir.clone(),
        envelope_value: envelope_value.clone(),
        expected_obligation_id,
        expected_effect_id,
        approval_binding,
        process_invocation_value,
    })
}

/// Durable local metadata handed to op31 as `tool_result` or `model_result`.
#[cfg(feature = "v29_custody")]
enum OwnerMetadata {
    Tool { path: String, local_buffer_digest: String, response_digest: String },
    Model { path: String, local_buffer_digest: String, response_digest: String },
}

#[cfg(feature = "v29_custody")]
struct OwnerActionDone {
    facts: process_executor::ProcessEvidenceFacts,
    action_attempted: bool,
    legacy_fixture: bool,
    metadata: Option<OwnerMetadata>,
    /// Stage name used by the frozen known_not_sent refusal branch.
    action_stage: &'static str,
}

#[cfg(feature = "v29_custody")]
struct OwnerActionRefusal {
    stage: &'static str,
    action_attempted: bool,
    reason: String,
    code: i64,
    extra: Vec<(&'static str, v25_core::strict_json::JsonValue)>,
}

/// One-shot model action callback (B3-M frozen ABI).
///
/// `remaining_ms` is the validated action budget at the action edge.  A zero return
/// means the callback produced a canonical `v29-model-action-response/v1` document in
/// `response`; any nonzero return means the callback could not classify its own send
/// and is treated as `send_uncertain`.
#[cfg(feature = "v29_custody")]
pub type ModelActionV1 = unsafe extern "C" fn(
    context: *mut std::ffi::c_void,
    request: *const u8,
    request_len: usize,
    remaining_ms: u64,
    response: *mut u8,
    response_cap: usize,
    response_len: *mut usize,
) -> i32;

/// Canonical model-action response cap, shared with the Python adapter.
#[cfg(feature = "v29_custody")]
pub const MODEL_ACTION_RESPONSE_MAX_BYTES: usize = 64 * 1024;

/// Opaque A4 model request cap.
#[cfg(feature = "v29_custody")]
pub const MODEL_ACTION_REQUEST_MAX_BYTES: usize = 64 * 1024;

/// Domain separator used for `wire_sha256` when no callback bytes exist at all, so the
/// evidence row still carries a well-formed 64-hex digest without claiming a wire one.
#[cfg(feature = "v29_custody")]
const MODEL_WIRE_ABSENT_DOMAIN: &[u8] = b"v29-model-action-response/absent\0";

#[cfg(feature = "v29_custody")]
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum ModelActionStatus {
    RespondedOk,
    RespondedError,
    SendUncertain,
    KnownNotSent,
}

#[cfg(feature = "v29_custody")]
impl ModelActionStatus {
    fn as_str(self) -> &'static str {
        match self {
            Self::RespondedOk => "responded_ok",
            Self::RespondedError => "responded_error",
            Self::SendUncertain => "send_uncertain",
            Self::KnownNotSent => "known_not_sent",
        }
    }

    fn from_wire(value: &str) -> Option<Self> {
        match value {
            "responded_ok" => Some(Self::RespondedOk),
            "responded_error" => Some(Self::RespondedError),
            "send_uncertain" => Some(Self::SendUncertain),
            "known_not_sent" => Some(Self::KnownNotSent),
            _ => None,
        }
    }

    fn outcome(self) -> v25_core::types::ExternalOutcome {
        match self {
            Self::RespondedOk => v25_core::types::ExternalOutcome::RespondedOk,
            Self::RespondedError => v25_core::types::ExternalOutcome::RespondedError,
            Self::SendUncertain => v25_core::types::ExternalOutcome::SendUncertain,
            Self::KnownNotSent => v25_core::types::ExternalOutcome::KnownNotSent,
        }
    }
}

#[cfg(feature = "v29_custody")]
struct ModelActionResult {
    status: ModelActionStatus,
    response_digest: Option<String>,
    wire_sha256: Option<String>,
    residual_debt: Option<String>,
}

/// Validate one canonical `v29-model-action-response/v1` document.
///
/// Closed set: `{schema,v,status,body,error,wire_sha256,residual_debt}`.  Bytes must be
/// canonical JSON, so a hostile or buggy producer cannot smuggle two encodings of the
/// same document past the owner.  `response_digest` is `sha256(canonical body bytes)`
/// for the two definite response statuses and absent for the non-response statuses.
#[cfg(feature = "v29_custody")]
fn parse_model_action_response(bytes: &[u8]) -> Result<ModelActionResult, &'static str> {
    use v25_core::strict_json::{JsonValue, ParseLimits};

    let Ok(value) = v25_core::strict_json::parse_bytes_with_limits(bytes, ParseLimits::process_invoke_v1()) else {
        return Err("model_response_malformed");
    };
    let JsonValue::Object(root) = &value else { return Err("model_response_malformed") };
    const RESPONSE_KEYS: [&str; 7] = ["schema", "v", "status", "body", "error", "wire_sha256", "residual_debt"];
    if root.len() != RESPONSE_KEYS.len() || !RESPONSE_KEYS.iter().all(|key| root.contains_key(*key)) {
        return Err("model_response_shape");
    }
    if value.canonical_bytes() != bytes {
        return Err("model_response_not_canonical");
    }
    if root.get("schema") != Some(&wire_string("v29-model-action-response/v1")) {
        return Err("model_response_schema");
    }
    match root.get("v") {
        Some(JsonValue::Integer(version)) if i64::from(*version) == 1 => {}
        _ => return Err("model_response_version"),
    }
    let Some(JsonValue::String(status_text)) = root.get("status") else {
        return Err("model_response_status");
    };
    let Some(status) = ModelActionStatus::from_wire(status_text) else {
        return Err("model_response_status");
    };
    match root.get("wire_sha256") {
        Some(JsonValue::Null) => {}
        Some(JsonValue::String(digest))
            if digest.len() == 64 && digest.bytes().all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f')) => {}
        _ => return Err("model_response_wire_digest"),
    }
    match root.get("residual_debt") {
        Some(JsonValue::Null) | Some(JsonValue::Object(_)) => {}
        _ => return Err("model_response_residual_debt"),
    }
    let body = root.get("body").expect("closed response key set");
    let error = root.get("error").expect("closed response key set");
    let response_digest = match (status, body, error) {
        (ModelActionStatus::RespondedOk, JsonValue::Object(body_object), JsonValue::Null) => {
            if body_object.len() != 2
                || body_object.get("kind") != Some(&wire_string("model_call"))
                || !matches!(body_object.get("result"), Some(JsonValue::Object(_)))
            {
                return Err("model_response_body");
            }
            Some(v25_core::digest::sha256_hex(&body.canonical_bytes()))
        }
        (ModelActionStatus::RespondedError, JsonValue::Object(body_object), JsonValue::Null) => {
            if body_object.len() != 2
                || body_object.get("kind") != Some(&wire_string("model_call"))
                || !matches!(body_object.get("error"), Some(JsonValue::Object(_)))
            {
                return Err("model_response_body");
            }
            Some(v25_core::digest::sha256_hex(&body.canonical_bytes()))
        }
        (ModelActionStatus::SendUncertain | ModelActionStatus::KnownNotSent, JsonValue::Null, JsonValue::Null)
        | (ModelActionStatus::SendUncertain | ModelActionStatus::KnownNotSent, JsonValue::Null, JsonValue::Object(_)) => None,
        _ => return Err("model_response_body"),
    };
    Ok(ModelActionResult {
        status,
        response_digest,
        wire_sha256: match root.get("wire_sha256") {
            Some(JsonValue::String(digest)) => Some(digest.clone()),
            _ => None,
        },
        residual_debt: match root.get("residual_debt") {
            Some(JsonValue::Object(_)) => root.get("residual_debt").map(|value| value.canonical_string()),
            _ => None,
        },
    })
}

#[cfg(feature = "v29_custody")]
struct OwnerActionContext<'a> {
    boundary: &'a v25_core::types::BoundaryReceipt,
    record: &'a v25_core::types::ExecutionRecord,
    buffer: &'a tool_result::ToolResultBuffer,
    action_deadline_ms: u64,
}

/// The only slot that differs between the two owner profiles.
#[cfg(feature = "v29_custody")]
enum OwnerAction {
    /// Legacy entry without a process invocation: the deterministic offline fixture.
    OfflineFixture,
    /// Legacy entry with one guarded child process.
    Process {
        prepared: process_executor::PreparedProcessInvocation,
        root_specs: Vec<process_executor::TrustedRootSpec>,
    },
    /// B3-M entry: one parent-process model callback.
    Model {
        callback: ModelActionV1,
        context: *mut std::ffi::c_void,
        request: Vec<u8>,
    },
}

#[cfg(feature = "v29_custody")]
impl OwnerAction {
    fn perform(self, context: &OwnerActionContext<'_>) -> Result<OwnerActionDone, OwnerActionRefusal> {
        use v25_core::types::ExternalOutcome;
        let boundary = context.boundary;
        let record = context.record;
        let buffer = context.buffer;
        let action_deadline_ms = context.action_deadline_ms;
        match self {
            OwnerAction::OfflineFixture => {
                let response_seed = [boundary.boundary_id.as_bytes(), record.canonical_bytes().as_slice()].concat();
                let response_digest = v25_core::digest::sha256_hex(&response_seed);
                Ok(OwnerActionDone {
                    facts: process_executor::ProcessEvidenceFacts {
                        outcome: ExternalOutcome::RespondedOk,
                        observation: "responded_ok".to_owned(),
                        response_digest: Some(response_digest),
                        wire_sha256: String::new(),
                        exit_code: Some(0),
                        signal: None,
                        timed_out: Some(false),
                        stderr_truncated: Some(false),
                        cleanup_status: "verified_clean".to_owned(),
                        manual_debt: false,
                        residual_debt: None,
                        external_io_count: 0,
                    },
                    action_attempted: true,
                    legacy_fixture: true,
                    metadata: None,
                    action_stage: "process_action",
                })
            }
            OwnerAction::Process { prepared, root_specs } => match prepared.execute_once(boundary, record, &root_specs) {
                Ok(result) => {
                    let mut facts = process_executor::evidence_facts(&result);
                    let attempted = facts.external_io_count > 0;
                    let mut metadata = None;
                    if matches!(facts.outcome, ExternalOutcome::RespondedOk | ExternalOutcome::RespondedError) {
                        let Some(response) = result.report.response.as_ref() else {
                            return Err(OwnerActionRefusal {
                                stage: "tool_result_buffer",
                                action_attempted: true,
                                reason: "process_response_unvalidated".to_owned(),
                                code: 3,
                                extra: vec![],
                            });
                        };
                        // The vendored observation's raw-frame digest has already been
                        // validated inside execute_once.  The public V29 outcome digest
                        // instead authenticates the deterministic semantic ToolResultRecord
                        // body consumed by settlement projection; the raw frame remains
                        // exact guard-local evidence authenticated by local_buffer_digest.
                        let projection_bytes = process_executor::tool_result_projection_bytes(response);
                        let response_digest = v25_core::digest::sha256_hex(&projection_bytes);
                        facts.response_digest = Some(response_digest.clone());
                        let buffered = match buffer.write_exact_once(&result.report.stdout) {
                            Ok(buffered) => buffered,
                            Err(error) => {
                                return Err(OwnerActionRefusal {
                                    stage: "tool_result_buffer",
                                    action_attempted: true,
                                    reason: error.code().to_owned(),
                                    code: 3,
                                    extra: vec![],
                                });
                            }
                        };
                        let Some(path) = buffered.path.to_str().map(str::to_owned) else {
                            return Err(OwnerActionRefusal {
                                stage: "tool_result_buffer",
                                action_attempted: true,
                                reason: "tool_result_path_not_utf8".to_owned(),
                                code: 3,
                                extra: vec![],
                            });
                        };
                        metadata = Some(OwnerMetadata::Tool {
                            path,
                            local_buffer_digest: buffered.digest,
                            response_digest,
                        });
                    }
                    Ok(OwnerActionDone {
                        facts,
                        action_attempted: attempted,
                        legacy_fixture: false,
                        metadata,
                        action_stage: "process_action",
                    })
                }
                Err(error) => {
                    let mut extra = Vec::new();
                    if let Some(detail) = error.detail.as_deref() {
                        extra.push(("detail", wire_string(detail)));
                    }
                    let validation_after_spawn = matches!(
                        error.code,
                        "process_report_missing" | "process_response_unvalidated"
                    );
                    Err(OwnerActionRefusal {
                        stage: error.stage,
                        action_attempted: validation_after_spawn,
                        reason: error.code.to_owned(),
                        code: 1,
                        extra,
                    })
                }
            },
            OwnerAction::Model { callback, context: model_context, request } => {
                let mut response_buffer = vec![0u8; MODEL_ACTION_RESPONSE_MAX_BYTES];
                let mut response_len: usize = 0;
                // Safety: the callback pointer was supplied by the caller for this call,
                // the request slice lives for the call, and the response buffer is owned
                // here for exactly `MODEL_ACTION_RESPONSE_MAX_BYTES` bytes.
                let callback_code = unsafe {
                    callback(
                        model_context,
                        request.as_ptr(),
                        request.len(),
                        action_deadline_ms,
                        response_buffer.as_mut_ptr(),
                        response_buffer.len(),
                        &mut response_len,
                    )
                };
                let response = if callback_code == 0 && response_len > 0 && response_len <= response_buffer.len() {
                    response_buffer.truncate(response_len);
                    Some(response_buffer)
                } else {
                    None
                };
                // A callback failure, an empty/oversize length, or a document that fails
                // the closed schema can only mean "not a definite response": it is
                // `send_uncertain`, never a success and never a resend.
                let parsed = response.as_deref().and_then(|bytes| parse_model_action_response(bytes).ok());
                let status = parsed.as_ref().map_or(ModelActionStatus::SendUncertain, |value| value.status);
                let wire_sha256 = match parsed.as_ref().and_then(|value| value.wire_sha256.clone()) {
                    Some(digest) => digest,
                    None => match response.as_deref() {
                        Some(bytes) => v25_core::digest::sha256_hex(bytes),
                        None => v25_core::digest::sha256_hex(MODEL_WIRE_ABSENT_DOMAIN),
                    },
                };
                let facts = process_executor::ProcessEvidenceFacts {
                    outcome: status.outcome(),
                    observation: status.as_str().to_owned(),
                    response_digest: parsed.as_ref().and_then(|value| value.response_digest.clone()),
                    wire_sha256,
                    exit_code: None,
                    signal: None,
                    timed_out: None,
                    stderr_truncated: None,
                    cleanup_status: match status {
                        ModelActionStatus::SendUncertain => "unknown".to_owned(),
                        _ => "not_applicable".to_owned(),
                    },
                    manual_debt: false,
                    residual_debt: parsed.as_ref().and_then(|value| value.residual_debt.clone()),
                    external_io_count: u32::from(status != ModelActionStatus::KnownNotSent),
                };
                match status {
                    ModelActionStatus::RespondedOk | ModelActionStatus::RespondedError => {
                        let Some(bytes) = response.as_deref() else {
                            return Err(OwnerActionRefusal {
                                stage: "model_action",
                                action_attempted: true,
                                reason: "model_response_missing".to_owned(),
                                code: 3,
                                extra: vec![],
                            });
                        };
                        let Some(response_digest) = parsed.as_ref().and_then(|value| value.response_digest.clone()) else {
                            return Err(OwnerActionRefusal {
                                stage: "model_action",
                                action_attempted: true,
                                reason: "model_response_digest_missing".to_owned(),
                                code: 3,
                                extra: vec![],
                            });
                        };
                        let buffered = match buffer.write_exact_once(bytes) {
                            Ok(buffered) => buffered,
                            Err(error) => {
                                return Err(OwnerActionRefusal {
                                    stage: "model_result_buffer",
                                    action_attempted: true,
                                    reason: error.code().to_owned(),
                                    code: 3,
                                    extra: vec![],
                                });
                            }
                        };
                        let Some(path) = buffered.path.to_str().map(str::to_owned) else {
                            return Err(OwnerActionRefusal {
                                stage: "model_result_buffer",
                                action_attempted: true,
                                reason: "model_result_path_not_utf8".to_owned(),
                                code: 3,
                                extra: vec![],
                            });
                        };
                        Ok(OwnerActionDone {
                            facts,
                            action_attempted: true,
                            legacy_fixture: false,
                            metadata: Some(OwnerMetadata::Model {
                                path,
                                local_buffer_digest: buffered.digest,
                                response_digest,
                            }),
                            action_stage: "model_action",
                        })
                    }
                    ModelActionStatus::SendUncertain => Ok(OwnerActionDone {
                        facts,
                        action_attempted: true,
                        legacy_fixture: false,
                        metadata: None,
                        action_stage: "model_action",
                    }),
                    ModelActionStatus::KnownNotSent => Ok(OwnerActionDone {
                        facts,
                        action_attempted: false,
                        legacy_fixture: false,
                        metadata: None,
                        action_stage: "model_action",
                    }),
                }
            }
        }
    }
}

/// Shared owner flow: every gate and handoff both entries use.
#[cfg(feature = "v29_custody")]
fn owner_execute_flow(
    callback: pg_ledger::LedgerCall,
    parts: OwnerRequestParts,
    action: OwnerAction,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use v25_core::ports::{BoundaryCommitResult, ClaimResult, RevalidateResult, SettleResult};
    use v25_core::strict_json::JsonValue;
    use v25_core::types::{EvidenceRecord, ExternalOutcome, OutcomeRecord};

    let OwnerRequestParts {
        record,
        auth,
        evidence_dir,
        envelope_value,
        expected_obligation_id,
        expected_effect_id,
        approval_binding,
        ..
    } = parts;

    let action_deadline_ms = {
        let JsonValue::Object(deadline) = record.deadline() else {
            return owner_report_at("input", false, "missing_action_deadline", 1, vec![], out, out_cap);
        };
        if deadline.len() != 1 {
            return owner_report_at("input", false, "missing_action_deadline", 1, vec![], out, out_cap);
        }
        match deadline.get("action_deadline_ms") {
            Some(JsonValue::Integer(value)) => match u64::try_from(i64::from(*value)) {
                Ok(number) => number,
                Err(_) => return owner_report_at("input", false, "missing_action_deadline", 1, vec![], out, out_cap),
            },
            _ => return owner_report_at("input", false, "missing_action_deadline", 1, vec![], out, out_cap),
        }
    };

    // A durable local action result for this exact execution/attempt is proof that a
    // response production already occurred.  Startup must close into recovery before
    // any ledger mutation or action; it must never overwrite the slot or run again.
    let tool_result_buffer = tool_result::ToolResultBuffer::new(
        &evidence_dir,
        record.execution_id(),
        record.attempt(),
    );
    match tool_result_buffer.inspect() {
        Ok(Some(_)) => return owner_report_at("tool_result_recovery", false, "durable_tool_result_exists", 1, vec![], out, out_cap),
        Ok(None) => {}
        Err(tool_result::BufferError::Corrupt { .. }) => {
            return owner_report_at("tool_result_recovery", false, "durable_tool_result_corrupt", 1, vec![], out, out_cap);
        }
        Err(_) => return owner_report_at("tool_result_recovery", false, "tool_result_probe_failed", 1, vec![], out, out_cap),
    }

    // Create-before-claim uses the existing canonical service entrypoint. Only a
    // validated fresh commit at generation 1 in state planned authorizes continuing:
    // a replay or a contradictory disposition carries no action authority for this
    // invocation.
    let create_request = owner_envelope(30, vec![("envelope", envelope_value.clone())]);
    let create_reply = pg_owner_ledger::call(callback, 30, &create_request);
    // Both dispositions are validated through the same exact-facts shape; the
    // distinction is preserved rather than collapsed, but a replayed create is not
    // itself authority: the downstream claim CAS chain is.  A contradictory or
    // refused disposition fails here.
    let create_valid = match create_reply {
        Ok(ref reply) if matches!(reply.status(), "Committed" | "Replay") => {
            let facts = reply.facts();
            facts.len() == 3
                && reply.reason().is_none()
                && match (facts.get("generation"), facts.get("state"), facts.get("obligation_id")) {
                    (Some(JsonValue::Integer(generation)), Some(JsonValue::String(state)), Some(JsonValue::String(obligation_id))) => {
                        i64::from(*generation) == 1
                            && state == "planned"
                            && obligation_id == &expected_obligation_id
                    }
                    _ => false,
                }
        }
        _ => false,
    };
    if !create_valid {
        return owner_report_at("create_obligation", false, "obligation_create_not_committed", 1, vec![], out, out_cap);
    }

    let mut ledger = pg_owner_ledger::PgOwnerLedger::with_obligation(callback, Some(1));
    let (claim_result, claim_export) = ledger.claim_with_export(&record, &auth);
    let mut permit = match claim_result {
        ClaimResult::Claimed(permit) if claim_export.reason.is_none() => permit,
        ClaimResult::Claimed(_) => return owner_report_at("claim", false, "claim_response_unvalidated", 1, vec![], out, out_cap),
        ClaimResult::Invalid(reason) => return owner_report_at("claim", false, reason, 1, vec![], out, out_cap),
        ClaimResult::Unknown(reason) => return owner_report_at("claim", false, reason, 1, vec![], out, out_cap),
    };
    let (boundary_result, _) = ledger.commit_boundary_with_export(&mut permit);
    let boundary = match boundary_result {
        BoundaryCommitResult::Committed(receipt) => receipt,
        BoundaryCommitResult::Replay(_) => return owner_report_at("boundary", false, "boundary_replay_no_action", 1, vec![], out, out_cap),
        BoundaryCommitResult::Conflict(reason) => return owner_report_at("boundary", false, reason, 1, vec![], out, out_cap),
        BoundaryCommitResult::Unknown(reason) => return owner_report_at("boundary", false, reason, 1, vec![], out, out_cap),
    };
    match ledger.reread_boundary_with_export(record.execution_id(), record.attempt()).0 {
        Ok(Some(stored)) if stored == boundary => {}
        _ => return owner_report_at("boundary_visibility", false, "boundary_visibility_doubt", 1, vec![], out, out_cap),
    }

    // Trusted DB clock sample, bracketed in one owner-local monotonic domain.  The
    // caller-supplied auth sample is deliberately not authority for the action edge.
    // The pure checked interval arithmetic is in pg_clock; this edge only supplies
    // the measured round-trip and post-finish durations.  Everything else handed to
    // pg_clock is DB wall-clock millisecond domain input: the sampled upper bound, the
    // boundary authorization expiry, the lease deadline, and the action/cleanup
    // wall-clock policy durations.  The rate correction therefore applies only to the
    // monotonic-measured sample age, under the private trusted-clock contract premises
    // documented in pg_clock (bounded relative rate error, no forward step inside the
    // bounded horizon); those are stipulated premises, not measurements.
    let clock_started = std::time::Instant::now();
    let clock_request = owner_envelope(pg_owner_ledger::OP_CLOCK_SAMPLE, vec![]);
    let clock_reply = pg_owner_ledger::call(callback, pg_owner_ledger::OP_CLOCK_SAMPLE, &clock_request);
    let clock_finished = std::time::Instant::now();
    let rtt_micros = clock_finished.duration_since(clock_started).as_micros();
    let db_time_upper_ms = match clock_reply {
        Ok(ref reply) if reply.status() == "Committed" && reply.facts().len() == 1 => {
            match reply.facts().get("db_time_upper_bound_ms") {
                Some(JsonValue::String(value)) if !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_digit()) => {
                    match value.parse::<u64>() {
                        Ok(number) if number <= i64::MAX as u64 => number,
                        _ => return owner_report_at("clock_sample", false, "clock_response_unvalidated", 1, vec![], out, out_cap),
                    }
                }
                _ => return owner_report_at("clock_sample", false, "clock_response_unvalidated", 1, vec![], out, out_cap),
            }
        }
        _ => return owner_report_at("clock_sample", false, "clock_response_unvalidated", 1, vec![], out, out_cap),
    };

    let (revalidate_result, revalidate_export) = ledger.revalidate_with_export(&auth, &record);
    let (max_action_deadline_ms, cleanup_margin_ms) = match (&revalidate_result, &revalidate_export.facts) {
        (RevalidateResult::Valid { authorization_expiry_ms, .. }, pg_owner_ledger::TypedFacts::Revalidate {
            authorization_expiry_ms: fact_expiry, max_action_deadline_ms, cleanup_margin_ms, ..
        }) if authorization_expiry_ms == fact_expiry && *fact_expiry == boundary.authorization_expiry_ms => {
            (*max_action_deadline_ms, *cleanup_margin_ms)
        }
        (RevalidateResult::Valid { .. }, _) => return owner_report_at("revalidate", false, "authorization_expiry_mismatch", 1, vec![], out, out_cap),
        (RevalidateResult::Invalid(reason), _) => return owner_report_at("revalidate", false, reason, 1, vec![], out, out_cap),
        (RevalidateResult::Unknown(reason), _) => return owner_report_at("revalidate", false, reason, 1, vec![], out, out_cap),
    };
    if action_deadline_ms > max_action_deadline_ms {
        return owner_report_at("clock_check", false, "action_deadline_exceeds_limit", 1, vec![], out, out_cap);
    }

    // Actual IDLE check. The legacy callback contract returns 0 only when Python can
    // prove the controlled connection is idle.
    let idle = callback(pg_ledger::OP_TXN_OPEN, std::ptr::null(), 0, std::ptr::null_mut(), 0);
    if idle != 0 {
        return owner_report_at("idle_guard", false, "non_idle_connection", 1, vec![], out, out_cap);
    }

    let clock_input = pg_clock::ActionEdgeClockInput {
        db_sample_upper_ms: db_time_upper_ms,
        rtt_micros,
        post_finish_elapsed_micros: clock_finished.elapsed().as_micros(),
        action_deadline_ms,
        cleanup_margin_ms,
        authorization_expiry_ms: boundary.authorization_expiry_ms,
        lease_until_ms: auth.lease.lease_until_ms,
    };
    match pg_clock::evaluate_action_edge_clock(clock_input) {
        Ok(_decision) => {}
        Err(pg_clock::ClockBoundError::StaleClockSample) => {
            return owner_report_at("clock_check", false, "stale_clock_sample", 1, vec![], out, out_cap);
        }
        Err(pg_clock::ClockBoundError::AuthorizationExpired) => {
            return owner_report_at("clock_check", false, "authorization_expired", 1, vec![], out, out_cap);
        }
        Err(pg_clock::ClockBoundError::InsufficientLease) => {
            return owner_report_at("lease_check", false, "insufficient_lease", 1, vec![], out, out_cap);
        }
        Err(pg_clock::ClockBoundError::IntervalOverflow) => {
            return owner_report_at("clock_check", false, "clock_interval_overflow", 1, vec![], out, out_cap);
        }
    }

    // OA-EXPIRY-002 additive checkpoint.  No approval reference means the historical
    // flow is bit-for-bit unchanged; a supplied reference must validate immediately
    // before the action.  The callback's short SQL transaction must itself be
    // entered and left while the controlled connection is IDLE.
    if let Some((approval_ref, run_id, compensation_policy_id)) = approval_binding.as_ref() {
        match pg_owner_ledger::approval_checkpoint(
            callback,
            approval_ref,
            &boundary.boundary_id,
            &expected_obligation_id,
            run_id,
            compensation_policy_id,
        ) {
            pg_owner_ledger::ApprovalCheckpointResult::Valid { .. } => {}
            pg_owner_ledger::ApprovalCheckpointResult::Invalid(reason) => return owner_report_at("approval_checkpoint", false, reason, 1, vec![], out, out_cap),
            pg_owner_ledger::ApprovalCheckpointResult::Unknown(reason) => return owner_report_at("approval_checkpoint", false, reason, 1, vec![], out, out_cap),
        }
        let idle_after_checkpoint = callback(pg_ledger::OP_TXN_OPEN, std::ptr::null(), 0, std::ptr::null_mut(), 0);
        if idle_after_checkpoint != 0 {
            return owner_report_at("approval_checkpoint", false, "non_idle_connection", 1, vec![], out, out_cap);
        }
    }

    // Exactly one action.  Both profiles reach this point only after every
    // ledger/IDLE/clock/approval gate above.
    let action_context = OwnerActionContext {
        boundary: &boundary,
        record: &record,
        buffer: &tool_result_buffer,
        action_deadline_ms,
    };
    let done = match action.perform(&action_context) {
        Ok(done) => done,
        Err(refusal) => {
            return owner_report_at(refusal.stage, refusal.action_attempted, &refusal.reason, refusal.code, refusal.extra, out, out_cap);
        }
    };
    let OwnerActionDone { facts, action_attempted, legacy_fixture, metadata, action_stage } = done;

    let evidence_seed = format!("{}:{}", record.execution_id(), record.attempt());
    let evidence_hex = v25_core::digest::sha256_hex(evidence_seed.as_bytes());
    let evidence_id = format!(
        "{}-{}-{}-{}-{}",
        &evidence_hex[0..8], &evidence_hex[8..12], &evidence_hex[12..16],
        &evidence_hex[16..20], &evidence_hex[20..32]
    );
    let evidence = EvidenceRecord {
        execution_id: record.execution_id().to_owned(),
        attempt: record.attempt(),
        idempotency_key: record.idempotency_key().to_owned(),
        original_fence: record.original_fence().to_owned(),
        current_fence: auth.current_fence.clone(),
        ticket_digest: record.ticket_digest_hex(),
        boundary_id: boundary.boundary_id.clone(),
        observation: facts.observation.clone(),
        response_digest: facts.response_digest.clone(),
        wire_sha256: facts.wire_sha256.clone(),
        monotonic_ms: 0,
        ledger_time_lower_bound_ms: Some(boundary.committed_at_ms),
        ledger_time_upper_bound_ms: boundary.committed_at_ms,
        exit_code: facts.exit_code,
        signal: facts.signal.clone(),
        timed_out: facts.timed_out,
        stderr_truncated: facts.stderr_truncated,
        cleanup_status: facts.cleanup_status.clone(),
        manual_debt: facts.manual_debt,
        residual_debt: facts.residual_debt.clone(),
        artifact_digest: record.artifact_ref().artifact_digest().to_owned(),
        runtime_digest: record.artifact_ref().runtime_digest().to_owned(),
    };
    let mut evidence = evidence;
    if legacy_fixture {
        evidence.wire_sha256 = v25_core::digest::sha256_hex(&evidence.canonical_bytes());
    }
    let payload = evidence.canonical_bytes();
    let mut store = match evidence_store::EvidenceStore::open(&evidence_dir) {
        Ok(store) => store,
        Err(_) => {
            if action_attempted && !legacy_fixture {
                return owner_report_at("evidence_store", true, "evidence_store_open_failed", 3, vec![], out, out_cap);
            }
            return owner_report_at("evidence_store", false, "evidence_store_open_failed", 1, vec![], out, out_cap);
        }
    };
    if store.append(&evidence_id, &payload).is_err() {
        if action_attempted && !legacy_fixture {
            return owner_report_at("evidence_store", true, "evidence_append_failed", 3, vec![], out, out_cap);
        }
        return owner_report_at("fixture_action", false, "evidence_append_failed", 1, vec![], out, out_cap);
    }

    // A visible boundary plus a known-not-sent proof cannot be represented by the
    // frozen ledger transition (that transition is reserved for pre-dispatch
    // no-boundary evidence). Keep the local report evidence durable but fail closed
    // before outcome publication; there is no automatic retry or second action.
    if facts.outcome == ExternalOutcome::KnownNotSent {
        return owner_report_at(action_stage, action_attempted, &facts.observation, 1, vec![
            ("outcome", wire_string(facts.outcome.as_str())),
        ], out, out_cap);
    }

    // The action is durable from here on: every later failure report must carry
    // action_attempted=true. Unknown settlement is reported, never replayed.
    let outcome = facts.outcome;
    let outcome_record = OutcomeRecord::with_facts(
        outcome,
        facts.response_digest.clone(),
        facts.manual_debt,
        facts.residual_debt.is_some(),
    );
    let outcome_digest = outcome_record.digest_hex();
    let generation = ledger.outstanding_obligation_generation();
    let mut outcome_entries = vec![
        ("evidence", evidence.canonical_value()),
        ("evidence_id", wire_string(&evidence_id)),
        ("obligation_generation", generation.map_or(JsonValue::Null, |value| wire_string(&value.to_string()))),
        ("outcome", wire_string(outcome.as_str())),
    ];
    match metadata.as_ref() {
        Some(OwnerMetadata::Tool { path, local_buffer_digest, response_digest }) => {
            outcome_entries.push(("tool_result", wire_object(vec![
                ("effect_id", wire_string(&expected_effect_id)),
                ("local_buffer_digest", wire_string(local_buffer_digest)),
                ("outcome", wire_string(outcome.as_str())),
                ("path", wire_string(path)),
                ("response_digest", wire_string(response_digest)),
            ])));
        }
        Some(OwnerMetadata::Model { path, local_buffer_digest, response_digest }) => {
            // Same field set as `tool_result`, published under its own key so the
            // persistence adapter can pick the model validator instead of the v25
            // process-frame one.
            outcome_entries.push(("model_result", wire_object(vec![
                ("effect_id", wire_string(&expected_effect_id)),
                ("local_buffer_digest", wire_string(local_buffer_digest)),
                ("outcome", wire_string(outcome.as_str())),
                ("path", wire_string(path)),
                ("response_digest", wire_string(response_digest)),
            ])));
        }
        None => {}
    }
    let outcome_request = owner_envelope(31, outcome_entries);
    let outcome_reply = pg_owner_ledger::call(callback, 31, &outcome_request);
    let outcome_valid = match outcome_reply {
        Ok(ref reply) if reply.status() == "Committed" => {
            let facts_from_reply = reply.facts();
            let generation_valid = match (generation, facts_from_reply.get("obligation_generation")) {
                (Some(before), Some(JsonValue::String(after))) => {
                    after.parse::<u64>().ok() == before.checked_add(1)
                }
                (None, Some(JsonValue::Null)) => true,
                _ => false,
            };
            facts_from_reply.len() == 6
                && facts_from_reply.get("evidence_id") == Some(&wire_string(&evidence_id))
                && facts_from_reply.get("outcome_digest") == Some(&wire_string(&outcome_digest))
                && facts_from_reply.get("outcome") == Some(&wire_string(outcome.as_str()))
                && facts_from_reply.get("ticket_digest") == Some(&wire_string(&record.ticket_digest_hex()))
                && facts_from_reply.get("boundary_id") == Some(&wire_string(&boundary.boundary_id))
                && generation_valid
        }
        _ => false,
    };
    if !outcome_valid {
        return owner_report_at("record_outcome", true, "outcome_handoff_unvalidated", 3, vec![], out, out_cap);
    }
    if let Ok(ref reply) = outcome_reply {
        if let Some(JsonValue::String(generation_text)) = reply.facts().get("obligation_generation") {
            if let Ok(next) = generation_text.parse::<u64>() {
                ledger.set_obligation_generation_context(Some(next));
            }
        }
    }

    // Settlement is the point at which the PostgreSQL row becomes visible as a
    // settled result.  Re-authenticate the exact guard-local bytes before that
    // callback, outside every database transaction; corruption in the op31/settle
    // window must leave pending/quarantine recovery work, never a settled success.
    if let Some(local_buffer_digest) = metadata.as_ref().map(|value| match value {
        OwnerMetadata::Tool { local_buffer_digest, .. } => local_buffer_digest,
        OwnerMetadata::Model { local_buffer_digest, .. } => local_buffer_digest,
    }) {
        match tool_result_buffer.inspect() {
            Ok(Some(current)) if &current.digest == local_buffer_digest => {}
            Ok(Some(_)) => return owner_report_at("tool_result_validation", true, "tool_result_digest_mismatch", 3, vec![], out, out_cap),
            Ok(None) => return owner_report_at("tool_result_validation", true, "tool_result_file_missing", 3, vec![], out, out_cap),
            Err(tool_result::BufferError::Corrupt { .. }) => {
                return owner_report_at("tool_result_validation", true, "tool_result_corrupt", 3, vec![], out, out_cap);
            }
            Err(_) => return owner_report_at("tool_result_validation", true, "tool_result_probe_failed", 3, vec![], out, out_cap),
        }
    }

    let identity = record.original_identity();
    let (settle_result, _) = ledger.settle_with_export(&identity, &auth, outcome, &outcome_digest);
    match settle_result {
        SettleResult::Committed(receipt) => {
            let mut extra = vec![
                ("boundary_id", wire_string(&boundary.boundary_id)),
                ("evidence_id", wire_string(&evidence_id)),
            ];
            if !legacy_fixture {
                extra.push(("outcome", wire_string(outcome.as_str())));
            }
            extra.push(("outcome_digest", wire_string(&outcome_digest)));
            extra.push(("settle_receipt_id", wire_string(&receipt.receipt_id)));
            owner_report_at("settled", action_attempted, "committed", 0, extra, out, out_cap)
        }
        SettleResult::Replay(_) => owner_report_at("settle", true, "settle_replay_after_action", 3, vec![], out, out_cap),
        SettleResult::Conflict(reason) => owner_report_at("settle", true, reason, 3, vec![], out, out_cap),
        SettleResult::StaleOwner(reason) => owner_report_at("settle", true, reason, 3, vec![], out, out_cap),
        SettleResult::Unknown(reason) => owner_report_at("settle", true, reason, 3, vec![], out, out_cap),
    }
}

/// Execute one owner flow from a strict JSON request.
///
/// Request shape: `schema=v29-owner-execute/v1`, canonical `record`, canonical `auth`,
/// `evidence_dir`, and `obligation_envelope` for the existing obligation_create service.
/// Every stage's continuation decision is derived from a validated typed outcome; no
/// raw transport text is reparsed for status, and the export code is nonzero unless
/// each validated stage succeeded in order.
///
/// # Safety
/// All input/output pointers must be valid for their stated lengths; the callback must
/// remain valid for this call.
#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_execute(
    callback: pg_ledger::LedgerCall,
    request_ptr: *const u8,
    request_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use v25_core::strict_json::JsonValue;

    if callback as usize == 0 || request_ptr.is_null() {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    }
    let request_bytes = std::slice::from_raw_parts(request_ptr, request_len);
    let Ok(request_value) = v25_core::strict_json::parse_bytes_with_limits(
        request_bytes,
        v25_core::strict_json::ParseLimits::process_invoke_v1(),
    ) else {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    };
    let JsonValue::Object(root) = request_value else {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    };
    let has_process_context = root.contains_key("process_context");
    if !(root.len() == 5 || (root.len() == 6 && has_process_context))
        || root.get("schema") != Some(&wire_string("v29-owner-execute/v1"))
    {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    }
    let process_context_value = root.get("process_context").cloned();
    let mut parts = match parse_owner_request_parts(&root) {
        Ok(parts) => parts,
        Err((stage, reason)) => return owner_report_at(stage, false, reason, 1, vec![], out, out_cap),
    };

    let action = match parts.process_invocation_value.take() {
        Some(invocation) => {
            let Some(context_value) = process_context_value.as_ref() else {
                return owner_report_at("input", false, "missing_process_context", 1, vec![], out, out_cap);
            };
            let root_specs = match process_executor::parse_process_context(context_value) {
                Ok(specs) => specs,
                Err(error) => return owner_report_at(error.stage, false, error.code, 1, vec![], out, out_cap),
            };
            match process_executor::PreparedProcessInvocation::new(&invocation, &parts.record) {
                Ok(prepared) => OwnerAction::Process { prepared, root_specs },
                Err(error) => return owner_report_at(error.stage, false, error.code, 1, vec![], out, out_cap),
            }
        }
        None => {
            if process_context_value.is_some() {
                return owner_report_at("input", false, "process_context_without_invocation", 1, vec![], out, out_cap);
            }
            OwnerAction::OfflineFixture
        }
    };

    owner_execute_flow(callback, parts, action, out, out_cap)
}

/// Execute one owner flow whose single external action is a parent-process model
/// callback (B3-M, default off).
///
/// Request shape: `schema=v29-owner-execute-model/v1`, canonical `record`, canonical
/// `auth`, `evidence_dir`, `obligation_envelope` (same closed create-only shape and
/// identity/approval validation as the frozen entry), and `model_request` — the opaque
/// canonical JSON bytes A4 hands to the callback, supplied as a JSON string of at most
/// `MODEL_ACTION_REQUEST_MAX_BYTES` UTF-8 bytes.  The envelope must not carry
/// `process_invocation`: this lane never spawns a child.
///
/// The callback owns only HTTP/SSE/sink work.  Claim, boundary, visibility, clock,
/// revalidation, IDLE, approval, evidence, outcome, and settle remain owner custody.
/// A callback failure or an invalid/oversize/non-canonical response is
/// `send_uncertain`; it can never become a success and is never retried here.
///
/// # Safety
/// All input/output pointers must be valid for their stated lengths; both callbacks must
/// remain valid for this call.
#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_execute_model_v1(
    callback: pg_ledger::LedgerCall,
    model_callback: ModelActionV1,
    model_context: *mut std::ffi::c_void,
    request_ptr: *const u8,
    request_len: usize,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use v25_core::strict_json::JsonValue;

    if callback as usize == 0 || request_ptr.is_null() {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    }
    let request_bytes = std::slice::from_raw_parts(request_ptr, request_len);
    let Ok(request_value) = v25_core::strict_json::parse_bytes_with_limits(
        request_bytes,
        v25_core::strict_json::ParseLimits::process_invoke_v1(),
    ) else {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    };
    let JsonValue::Object(root) = request_value else {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    };
    if root.len() != 6 || root.get("schema") != Some(&wire_string("v29-owner-execute-model/v1")) {
        return owner_report_at("input", false, "malformed_request", 1, vec![], out, out_cap);
    }
    let Some(JsonValue::String(model_request_text)) = root.get("model_request") else {
        return owner_report_at("input", false, "malformed_model_request", 1, vec![], out, out_cap);
    };
    let model_request = model_request_text.as_bytes();
    if model_request.is_empty() || model_request.len() > MODEL_ACTION_REQUEST_MAX_BYTES {
        return owner_report_at("input", false, "malformed_model_request", 1, vec![], out, out_cap);
    }
    // The layer does not interpret the model request, but it refuses non-canonical
    // bytes so the callback always sees the one encoding A4 committed to.
    match v25_core::strict_json::parse_bytes_with_limits(
        model_request,
        v25_core::strict_json::ParseLimits::process_invoke_v1(),
    ) {
        Ok(value) if value.canonical_bytes() == model_request => {}
        _ => return owner_report_at("input", false, "malformed_model_request", 1, vec![], out, out_cap),
    }
    let parts = match parse_owner_request_parts(&root) {
        Ok(parts) => parts,
        Err((stage, reason)) => return owner_report_at(stage, false, reason, 1, vec![], out, out_cap),
    };
    if parts.process_invocation_value.is_some() {
        return owner_report_at("input", false, "process_invocation_not_allowed", 1, vec![], out, out_cap);
    }
    let action = OwnerAction::Model {
        callback: model_callback,
        context: model_context,
        request: model_request.to_vec(),
    };
    owner_execute_flow(callback, parts, action, out, out_cap)
}

#[cfg(all(test, feature = "v29_custody"))]
mod model_action_response_tests {
    use super::*;
    use v25_core::strict_json::JsonValue;

    fn object(entries: Vec<(&str, JsonValue)>) -> JsonValue {
        v25_core::strict_json::JsonValue::Object(
            entries.into_iter().map(|(key, value)| (key.to_owned(), value)).collect(),
        )
    }

    fn response(status: &str, body: JsonValue, error: JsonValue) -> Vec<u8> {
        object(vec![
            ("schema", wire_string("v29-model-action-response/v1")),
            ("v", JsonValue::Integer(1.try_into().expect("safe integer"))),
            ("status", wire_string(status)),
            ("body", body),
            ("error", error),
            ("wire_sha256", JsonValue::Null),
            ("residual_debt", JsonValue::Null),
        ])
        .canonical_bytes()
    }

    fn model_body() -> JsonValue {
        object(vec![
            ("kind", wire_string("model_call")),
            ("result", object(vec![("text", wire_string("hello"))])),
        ])
    }

    #[test]
    fn definite_responses_are_digested_from_the_canonical_body() {
        let bytes = response("responded_ok", model_body(), JsonValue::Null);
        let parsed = parse_model_action_response(&bytes).expect("valid responded_ok");
        assert_eq!(parsed.status, ModelActionStatus::RespondedOk);
        assert_eq!(
            parsed.response_digest.as_deref(),
            Some(v25_core::digest::sha256_hex(&model_body().canonical_bytes()).as_str())
        );
        let error_body = object(vec![
            ("kind", wire_string("model_call")),
            ("error", object(vec![("code", wire_string("provider_rate_limited"))])),
        ]);
        let parsed = parse_model_action_response(&response("responded_error", error_body, JsonValue::Null))
            .expect("valid responded_error");
        assert_eq!(parsed.status, ModelActionStatus::RespondedError);
        assert!(parsed.response_digest.is_some());
    }

    #[test]
    fn non_response_statuses_have_no_body_digest() {
        for status in ["send_uncertain", "known_not_sent"] {
            let parsed = parse_model_action_response(&response(status, JsonValue::Null, JsonValue::Null))
                .expect("valid non-response status");
            assert!(parsed.response_digest.is_none());
        }
    }

    #[test]
    fn noncanonical_or_malformed_documents_are_refused() {
        let canonical = response("responded_ok", model_body(), JsonValue::Null);
        let mut spaced = canonical.clone();
        spaced.insert(1, b' ');
        assert_eq!(parse_model_action_response(&spaced).err(), Some("model_response_not_canonical"));
        assert!(parse_model_action_response(b"not json").is_err());
        assert!(parse_model_action_response(b"").is_err());
    }

    #[test]
    fn status_body_and_error_must_agree() {
        assert_eq!(
            parse_model_action_response(&response("unknown_status", JsonValue::Null, JsonValue::Null)).err(),
            Some("model_response_status")
        );
        assert_eq!(
            parse_model_action_response(&response("responded_ok", JsonValue::Null, JsonValue::Null)).err(),
            Some("model_response_body")
        );
        assert_eq!(
            parse_model_action_response(&response("send_uncertain", model_body(), JsonValue::Null)).err(),
            Some("model_response_body")
        );
        // A definite response status never carries the diagnostic error object.
        assert_eq!(
            parse_model_action_response(&response(
                "responded_ok",
                model_body(),
                object(vec![("code", wire_string("unexpected"))]),
            )).err(),
            Some("model_response_body")
        );
        // A dropped closed-set key is a shape refusal.
        let missing = object(vec![
            ("schema", wire_string("v29-model-action-response/v1")),
            ("v", JsonValue::Integer(1.try_into().expect("safe integer"))),
            ("status", wire_string("responded_ok")),
            ("body", model_body()),
            ("error", JsonValue::Null),
            ("wire_sha256", JsonValue::Null),
        ])
        .canonical_bytes();
        assert_eq!(parse_model_action_response(&missing).err(), Some("model_response_shape"));
        let wrong_wire = String::from_utf8(response("responded_ok", model_body(), JsonValue::Null))
            .expect("utf8")
            .replace("\"wire_sha256\":null", "\"wire_sha256\":\"zz\"");
        assert_eq!(parse_model_action_response(wrong_wire.as_bytes()).err(), Some("model_response_wire_digest"));
        let residual = String::from_utf8(response("known_not_sent", JsonValue::Null, JsonValue::Null))
            .expect("utf8")
            .replace("\"residual_debt\":null", "\"residual_debt\":\"debt\"");
        assert_eq!(parse_model_action_response(residual.as_bytes()).err(), Some("model_response_residual_debt"));
    }
}
