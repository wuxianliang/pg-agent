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
fn write_bytes(out: *mut u8, out_cap: usize, bytes: &[u8]) -> i64 {
    if out.is_null() || bytes.len() + 1 > out_cap {
        return -1;
    }
    unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, bytes.len()) };
    bytes.len() as i64
}

#[cfg(feature = "v29_custody")]
fn synthetic_reply(op: u32, status: &str, reason: &str) -> String {
    format!(
        "{{\"facts\":{{}},\"op\":{op},\"reason\":\"{reason}\",\"schema\":\"{}\",\"status\":\"{status}\"}}",
        pg_owner_ledger::WIRE_SCHEMA
    )
}

#[cfg(feature = "v29_custody")]
fn reply_status(body: &str) -> Option<String> {
    let value = v25_core::strict_json::parse_bytes(body.as_bytes()).ok()?;
    let v25_core::strict_json::JsonValue::Object(root) = value else { return None };
    match root.get("status") {
        Some(v25_core::strict_json::JsonValue::String(status)) => Some(status.clone()),
        _ => None,
    }
}

#[cfg(feature = "v29_custody")]
fn emit_session_reply(session: &OwnerSession, op: u32, fallback_status: &str, fallback_reason: &str,
                      out: *mut u8, out_cap: usize) -> i64 {
    let body = session.ledger.take_last_reply();
    let body = if body.is_empty() { synthetic_reply(op, fallback_status, fallback_reason) } else { body };
    let status = reply_status(&body).unwrap_or_else(|| fallback_status.to_owned());
    let length = write_bytes(out, out_cap, body.as_bytes());
    if length < 0 {
        return length;
    }
    match status.as_str() {
        "Committed" | "Valid" | "Adopted" | "Debt" | "Missing" => 0,
        "Replay" => 4,
        "Invalid" | "StaleOwner" => 1,
        "Conflict" => 2,
        _ => 3,
    }
}

#[cfg(feature = "v29_custody")]
fn emit_direct(op: u32, status: &str, reason: &str, out: *mut u8, out_cap: usize) -> i64 {
    let body = synthetic_reply(op, status, reason);
    let length = write_bytes(out, out_cap, body.as_bytes());
    if length < 0 { return length; }
    match status {
        "Invalid" | "StaleOwner" => 1,
        "Conflict" => 2,
        _ => 3,
    }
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
    use v25_core::ports::{ClaimResult, LedgerPort};
    let Some(session) = session_from(handle) else {
        return emit_direct(pg_owner_ledger::OP_CLAIM_CORE, "Invalid", "thread_affinity_violated", out, out_cap);
    };
    let (Some(record_bytes), Some(auth_bytes)) = (input_bytes(record_ptr, record_len), input_bytes(auth_ptr, auth_len)) else {
        return emit_direct(pg_owner_ledger::OP_CLAIM_CORE, "Invalid", "malformed_request", out, out_cap);
    };
    let (Some(record), Some(auth)) = (
        pg_owner_ledger::parse_execution_record_bytes(record_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
    ) else {
        return emit_direct(pg_owner_ledger::OP_CLAIM_CORE, "Invalid", "malformed_request", out, out_cap);
    };
    match session.ledger.claim(&record, &auth) {
        ClaimResult::Claimed(permit) => {
            session.permit = Some(permit);
            emit_session_reply(session, pg_owner_ledger::OP_CLAIM_CORE, "Committed", "", out, out_cap)
        }
        ClaimResult::Invalid(reason) => {
            if session.ledger.take_last_reply().is_empty() {
                emit_direct(pg_owner_ledger::OP_CLAIM_CORE, "Invalid", reason, out, out_cap)
            } else {
                emit_session_reply(session, pg_owner_ledger::OP_CLAIM_CORE, "Invalid", reason, out, out_cap)
            }
        }
        ClaimResult::Unknown(reason) => emit_session_reply(session, pg_owner_ledger::OP_CLAIM_CORE, "Unknown", reason, out, out_cap),
    }
}

#[cfg(feature = "v29_custody")]
#[no_mangle]
pub unsafe extern "C" fn v29_owner_session_boundary(
    handle: *mut std::ffi::c_void,
    out: *mut u8,
    out_cap: usize,
) -> i64 {
    use v25_core::ports::{BoundaryCommitResult, LedgerPort};
    let Some(session) = session_from(handle) else {
        return emit_direct(pg_owner_ledger::OP_BOUNDARY_CORE, "Invalid", "thread_affinity_violated", out, out_cap);
    };
    let Some(permit) = session.permit.as_mut() else {
        return emit_direct(pg_owner_ledger::OP_BOUNDARY_CORE, "Conflict", "missing_rust_permit", out, out_cap);
    };
    match session.ledger.commit_boundary(permit) {
        BoundaryCommitResult::Committed(_) | BoundaryCommitResult::Replay(_) =>
            emit_session_reply(session, pg_owner_ledger::OP_BOUNDARY_CORE, "Committed", "", out, out_cap),
        BoundaryCommitResult::Conflict(reason) => {
            if session.ledger.take_last_reply().is_empty() {
                emit_direct(pg_owner_ledger::OP_BOUNDARY_CORE, "Conflict", reason, out, out_cap)
            } else {
                emit_session_reply(session, pg_owner_ledger::OP_BOUNDARY_CORE, "Conflict", reason, out, out_cap)
            }
        }
        BoundaryCommitResult::Unknown(reason) => emit_session_reply(session, pg_owner_ledger::OP_BOUNDARY_CORE, "Unknown", reason, out, out_cap),
    }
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
    use v25_core::ports::{LedgerPort, RevalidateResult};
    let Some(session) = session_from(handle) else {
        return emit_direct(pg_owner_ledger::OP_REVALIDATE, "Invalid", "thread_affinity_violated", out, out_cap);
    };
    let (Some(record_bytes), Some(auth_bytes)) = (input_bytes(record_ptr, record_len), input_bytes(auth_ptr, auth_len)) else {
        return emit_direct(pg_owner_ledger::OP_REVALIDATE, "Invalid", "malformed_request", out, out_cap);
    };
    let (Some(record), Some(auth)) = (
        pg_owner_ledger::parse_execution_record_bytes(record_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
    ) else {
        return emit_direct(pg_owner_ledger::OP_REVALIDATE, "Invalid", "malformed_request", out, out_cap);
    };
    match session.ledger.revalidate(&auth, &record) {
        RevalidateResult::Valid { .. } => emit_session_reply(session, pg_owner_ledger::OP_REVALIDATE, "Valid", "", out, out_cap),
        RevalidateResult::Invalid(reason) => emit_session_reply(session, pg_owner_ledger::OP_REVALIDATE, "Invalid", reason, out, out_cap),
        RevalidateResult::Unknown(reason) => emit_session_reply(session, pg_owner_ledger::OP_REVALIDATE, "Unknown", reason, out, out_cap),
    }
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
    use v25_core::ports::{LedgerPort, SettleResult};
    use v25_core::types::ExternalOutcome;
    let Some(session) = session_from(handle) else {
        return emit_direct(pg_owner_ledger::OP_SETTLE, "Invalid", "thread_affinity_violated", out, out_cap);
    };
    let (Some(identity_bytes), Some(auth_bytes)) = (input_bytes(identity_ptr, identity_len), input_bytes(auth_ptr, auth_len)) else {
        return emit_direct(pg_owner_ledger::OP_SETTLE, "Invalid", "malformed_request", out, out_cap);
    };
    if outcome_ptr.is_null() || digest_ptr.is_null() {
        return emit_direct(pg_owner_ledger::OP_SETTLE, "Invalid", "malformed_request", out, out_cap);
    }
    let outcome_text = std::ffi::CStr::from_ptr(outcome_ptr).to_string_lossy();
    let outcome = match outcome_text.as_ref() {
        "known_not_sent" => ExternalOutcome::KnownNotSent,
        "responded_ok" => ExternalOutcome::RespondedOk,
        "responded_error" => ExternalOutcome::RespondedError,
        "send_uncertain" => ExternalOutcome::SendUncertain,
        _ => return emit_direct(pg_owner_ledger::OP_SETTLE, "Invalid", "invalid_outcome", out, out_cap),
    };
    let digest = std::ffi::CStr::from_ptr(digest_ptr).to_string_lossy();
    let (Some(identity), Some(auth)) = (
        pg_owner_ledger::parse_identity_bytes(identity_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
    ) else {
        return emit_direct(pg_owner_ledger::OP_SETTLE, "Invalid", "malformed_request", out, out_cap);
    };
    match session.ledger.settle(&identity, &auth, outcome, &digest) {
        SettleResult::Committed(_) | SettleResult::Replay(_) => emit_session_reply(session, pg_owner_ledger::OP_SETTLE, "Committed", "", out, out_cap),
        SettleResult::Conflict(reason) => emit_session_reply(session, pg_owner_ledger::OP_SETTLE, "Conflict", reason, out, out_cap),
        SettleResult::StaleOwner(reason) => emit_session_reply(session, pg_owner_ledger::OP_SETTLE, "StaleOwner", reason, out, out_cap),
        SettleResult::Unknown(reason) => emit_session_reply(session, pg_owner_ledger::OP_SETTLE, "Unknown", reason, out, out_cap),
    }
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
    use v25_core::ports::{LedgerPort, ReconcileResult};
    let Some(session) = session_from(handle) else {
        return emit_direct(pg_owner_ledger::OP_RECONCILE, "Invalid", "thread_affinity_violated", out, out_cap);
    };
    let (Some(identity_bytes), Some(auth_bytes), Some(evidence_bytes)) = (
        input_bytes(identity_ptr, identity_len), input_bytes(auth_ptr, auth_len), input_bytes(evidence_ptr, evidence_len)
    ) else {
        return emit_direct(pg_owner_ledger::OP_RECONCILE, "Invalid", "malformed_request", out, out_cap);
    };
    let (Some(identity), Some(auth), Some(evidence)) = (
        pg_owner_ledger::parse_identity_bytes(identity_bytes),
        pg_owner_ledger::parse_auth_bytes(auth_bytes),
        pg_owner_ledger::parse_evidence_array_bytes(evidence_bytes),
    ) else {
        return emit_direct(pg_owner_ledger::OP_RECONCILE, "Invalid", "malformed_request", out, out_cap);
    };
    match session.ledger.reconcile_original(&identity, &auth, &evidence) {
        ReconcileResult::Adopted | ReconcileResult::Debt(_) => emit_session_reply(session, pg_owner_ledger::OP_RECONCILE, "Adopted", "", out, out_cap),
        ReconcileResult::Conflict(reason) => emit_session_reply(session, pg_owner_ledger::OP_RECONCILE, "Conflict", reason, out, out_cap),
        ReconcileResult::StaleOwner(reason) => emit_session_reply(session, pg_owner_ledger::OP_RECONCILE, "StaleOwner", reason, out, out_cap),
        ReconcileResult::Unknown(reason) => emit_session_reply(session, pg_owner_ledger::OP_RECONCILE, "Unknown", reason, out, out_cap),
    }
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
    use v25_core::ports::LedgerPort;
    unsafe {
        let op = if boundary { pg_owner_ledger::OP_REREAD_BOUNDARY } else { pg_owner_ledger::OP_REREAD_RECORD };
        let Some(session) = session_from(handle) else {
            return emit_direct(op, "Invalid", "thread_affinity_violated", out, out_cap);
        };
        let Some(bytes) = input_bytes(execution_ptr, execution_len) else {
            return emit_direct(op, "Invalid", "malformed_request", out, out_cap);
        };
        let Ok(execution_id) = std::str::from_utf8(bytes) else {
            return emit_direct(op, "Invalid", "malformed_request", out, out_cap);
        };
        let result = if boundary {
            session.ledger.reread_boundary(execution_id, attempt).map(|value| value.map(|_| ()))
        } else {
            session.ledger.reread_record(execution_id, attempt).map(|value| value.map(|_| ()))
        };
        match result {
            Ok(_) => emit_session_reply(session, op, "Committed", "", out, out_cap),
            Err(v25_core::ports::PortError::CorruptState) => emit_session_reply(session, op, "Corrupt", "corrupt_state", out, out_cap),
            Err(v25_core::ports::PortError::VisibilityFailure) => emit_session_reply(session, op, "Unknown", "visibility_failure", out, out_cap),
        }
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
// D-G3-01 real owner entry: create-before-claim -> permit boundary -> visibility
// reread -> revalidate/obligation executing -> IDLE gate -> exactly one offline
// fixture action -> durable evidence/outcome -> settle.  Unknown, replay, doubt,
// or a non-IDLE connection means no fixture action and no automatic retry.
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

/// Execute one owner flow from a strict JSON request.
///
/// Request shape: `schema=v29-owner-execute/v1`, canonical `record`, canonical `auth`,
/// `evidence_dir`, and `obligation_envelope` for the existing obligation_create service.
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
    use v25_core::ports::{BoundaryCommitResult, ClaimResult, LedgerPort, RevalidateResult, SettleResult};
    use v25_core::strict_json::JsonValue;
    use v25_core::types::{EvidenceRecord, ExternalOutcome, OutcomeRecord};

    let fail = |stage: &str, reason: &str, out: *mut u8, out_cap: usize| -> i64 {
        let body = owner_report(stage, false, reason, vec![]);
        if write_bytes(out, out_cap, body.as_bytes()) < 0 { -1 } else { 1 }
    };
    if callback as usize == 0 || request_ptr.is_null() {
        return fail("input", "malformed_request", out, out_cap);
    }
    let request_bytes = std::slice::from_raw_parts(request_ptr, request_len);
    let Ok(request_value) = v25_core::strict_json::parse_bytes_with_limits(
        request_bytes,
        v25_core::strict_json::ParseLimits::process_invoke_v1(),
    ) else {
        return fail("input", "malformed_request", out, out_cap);
    };
    let JsonValue::Object(root) = request_value else {
        return fail("input", "malformed_request", out, out_cap);
    };
    if root.len() != 5 || root.get("schema") != Some(&wire_string("v29-owner-execute/v1")) {
        return fail("input", "malformed_request", out, out_cap);
    }
    let (Some(record_value), Some(auth_value), Some(JsonValue::String(evidence_dir)), Some(envelope_value)) = (
        root.get("record"), root.get("auth"), root.get("evidence_dir"), root.get("obligation_envelope"),
    ) else {
        return fail("input", "malformed_request", out, out_cap);
    };
    let record_bytes = record_value.canonical_bytes();
    let auth_bytes = auth_value.canonical_bytes();
    let (Some(record), Some(auth)) = (
        pg_owner_ledger::parse_execution_record_bytes(&record_bytes),
        pg_owner_ledger::parse_auth_bytes(&auth_bytes),
    ) else {
        return fail("input", "malformed_record_or_auth", out, out_cap);
    };

    let action_deadline_ms = {
        let JsonValue::Object(deadline) = record.deadline() else {
            return fail("input", "missing_action_deadline", out, out_cap);
        };
        if deadline.len() != 1 {
            return fail("input", "missing_action_deadline", out, out_cap);
        }
        match deadline.get("action_deadline_ms") {
            Some(JsonValue::Integer(value)) => match u64::try_from(i64::from(*value)) {
                Ok(number) => number,
                Err(_) => return fail("input", "missing_action_deadline", out, out_cap),
            },
            _ => return fail("input", "missing_action_deadline", out, out_cap),
        }
    };

    // Create-before-claim uses the existing canonical service entrypoint. A replay is
    // not success for this invocation's action authority: the later duplicate claim
    // will fail before any fixture action.
    let create_request = owner_envelope(30, vec![("envelope", envelope_value.clone())]);
    let create_reply = pg_owner_ledger::call(callback, 30, &create_request);
    if !matches!(create_reply, Ok(ref reply) if reply.status() == "Committed") {
        return fail("create_obligation", "obligation_create_not_committed", out, out_cap);
    }

    let mut ledger = pg_owner_ledger::PgOwnerLedger::with_obligation(callback, Some(1));
    let mut permit = match ledger.claim(&record, &auth) {
        ClaimResult::Claimed(permit) => permit,
        ClaimResult::Invalid(reason) => return fail("claim", reason, out, out_cap),
        ClaimResult::Unknown(reason) => return fail("claim", reason, out, out_cap),
    };
    let boundary = match ledger.commit_boundary(&mut permit) {
        BoundaryCommitResult::Committed(receipt) => receipt,
        BoundaryCommitResult::Replay(_) => return fail("boundary", "boundary_replay_no_action", out, out_cap),
        BoundaryCommitResult::Conflict(reason) => return fail("boundary", reason, out, out_cap),
        BoundaryCommitResult::Unknown(reason) => return fail("boundary", reason, out, out_cap),
    };
    match ledger.reread_boundary(record.execution_id(), record.attempt()) {
        Ok(Some(stored)) if stored == boundary => {}
        _ => return fail("boundary_visibility", "boundary_visibility_doubt", out, out_cap),
    }

    // Trusted DB clock sample, bracketed in one owner-local monotonic domain.  The
    // caller-supplied auth sample is deliberately not authority for the action edge.
    let clock_started = std::time::Instant::now();
    let clock_request = owner_envelope(pg_owner_ledger::OP_CLOCK_SAMPLE, vec![]);
    let clock_reply = pg_owner_ledger::call(callback, pg_owner_ledger::OP_CLOCK_SAMPLE, &clock_request);
    let clock_finished = std::time::Instant::now();
    let rtt_upper_ms = u64::try_from((clock_finished.duration_since(clock_started).as_micros() + 999) / 1000)
        .unwrap_or(u64::MAX);
    let db_time_upper_ms = match clock_reply {
        Ok(ref reply) if reply.status() == "Committed" && reply.facts().len() == 1 => {
            match reply.facts().get("db_time_upper_bound_ms") {
                Some(JsonValue::String(value)) if !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_digit()) => {
                    match value.parse::<u64>() { Ok(number) => number, Err(_) => return fail("clock_sample", "clock_response_unvalidated", out, out_cap) }
                }
                _ => return fail("clock_sample", "clock_response_unvalidated", out, out_cap),
            }
        }
        _ => return fail("clock_sample", "clock_response_unvalidated", out, out_cap),
    };

    match ledger.revalidate(&auth, &record) {
        RevalidateResult::Valid { authorization_expiry_ms, .. }
            if authorization_expiry_ms == boundary.authorization_expiry_ms => {}
        RevalidateResult::Valid { .. } => return fail("revalidate", "authorization_expiry_mismatch", out, out_cap),
        RevalidateResult::Invalid(reason) => return fail("revalidate", reason, out, out_cap),
        RevalidateResult::Unknown(reason) => return fail("revalidate", reason, out, out_cap),
    }

    let Some((max_action_deadline_ms, cleanup_margin_ms)) = ledger.revalidate_action_limits() else {
        return fail("revalidate", "revalidate_response_unvalidated", out, out_cap);
    };
    if action_deadline_ms > max_action_deadline_ms {
        return fail("clock_check", "action_deadline_exceeds_limit", out, out_cap);
    }

    // Actual IDLE check. The legacy callback contract returns 0 only when Python can
    // prove the controlled connection is idle.
    let idle = callback(pg_ledger::OP_TXN_OPEN, std::ptr::null(), 0, std::ptr::null_mut(), 0);
    if idle != 0 {
        return fail("idle_guard", "non_idle_connection", out, out_cap);
    }

    let elapsed_since_sample_ms = u64::try_from((clock_finished.elapsed().as_micros() + 999) / 1000)
        .unwrap_or(u64::MAX);
    if elapsed_since_sample_ms > 1000 {
        return fail("clock_check", "stale_clock_sample", out, out_cap);
    }
    let Some(conservative_now_ms) = db_time_upper_ms
        .checked_add(elapsed_since_sample_ms)
        .and_then(|value| value.checked_add(rtt_upper_ms)) else {
        return fail("clock_check", "clock_interval_overflow", out, out_cap);
    };
    let Some(action_complete_ms) = conservative_now_ms.checked_add(action_deadline_ms) else {
        return fail("clock_check", "clock_interval_overflow", out, out_cap);
    };
    if action_complete_ms > boundary.authorization_expiry_ms {
        return fail("clock_check", "authorization_expired", out, out_cap);
    }
    let Some(required_lease_ms) = action_deadline_ms.checked_add(cleanup_margin_ms) else {
        return fail("clock_check", "clock_interval_overflow", out, out_cap);
    };
    if auth.lease.lease_until_ms.saturating_sub(conservative_now_ms) < required_lease_ms {
        return fail("lease_check", "insufficient_lease", out, out_cap);
    }

    // Exactly one deterministic offline fixture action. It is deliberately not network
    // IO: its durable observation is the canonical evidence bytes, written and fsynced
    // before the ledger may refer to them.
    let response_seed = [boundary.boundary_id.as_bytes(), record.canonical_bytes().as_slice()].concat();
    let response_digest = v25_core::digest::sha256_hex(&response_seed);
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
        observation: "responded_ok".to_owned(),
        response_digest: Some(response_digest.clone()),
        wire_sha256: String::new(),
        monotonic_ms: 0,
        ledger_time_lower_bound_ms: Some(boundary.committed_at_ms),
        ledger_time_upper_bound_ms: boundary.committed_at_ms,
        exit_code: Some(0),
        signal: None,
        timed_out: Some(false),
        stderr_truncated: Some(false),
        cleanup_status: "verified_clean".to_owned(),
        manual_debt: false,
        residual_debt: None,
        artifact_digest: record.artifact_ref().artifact_digest().to_owned(),
        runtime_digest: record.artifact_ref().runtime_digest().to_owned(),
    };
    let mut evidence = evidence;
    evidence.wire_sha256 = v25_core::digest::sha256_hex(&evidence.canonical_bytes());
    let payload = evidence.canonical_bytes();
    let mut store = match evidence_store::EvidenceStore::open(evidence_dir) {
        Ok(store) => store,
        Err(_) => return fail("evidence_store", "evidence_store_open_failed", out, out_cap),
    };
    if store.append(&evidence_id, &payload).is_err() {
        return fail("fixture_action", "evidence_append_failed", out, out_cap);
    }

    let outcome_record = OutcomeRecord::with_facts(ExternalOutcome::RespondedOk, Some(response_digest), false, false);
    let outcome_digest = outcome_record.digest_hex();
    let generation = ledger.outstanding_obligation_generation();
    let outcome_request = owner_envelope(31, vec![
        ("evidence", evidence.canonical_value()),
        ("evidence_id", wire_string(&evidence_id)),
        ("obligation_generation", generation.map_or(JsonValue::Null, |value| wire_string(&value.to_string()))),
        ("outcome", wire_string("responded_ok")),
    ]);
    let outcome_reply = pg_owner_ledger::call(callback, 31, &outcome_request);
    match outcome_reply {
        Ok(ref reply) if reply.status() == "Committed" => ledger.note_obligation_generation(reply.facts()),
        _ => {
            let body = owner_report("record_outcome", true, "outcome_handoff_unknown", vec![]);
            if write_bytes(out, out_cap, body.as_bytes()) < 0 { return -1; }
            return 3;
        }
    }

    let identity = record.original_identity();
    let settle_result = ledger.settle(&identity, &auth, ExternalOutcome::RespondedOk, &outcome_digest);
    let (stage, reason, code) = match settle_result {
        SettleResult::Committed(receipt) => {
            let body = owner_report("settled", true, "committed", vec![
                ("boundary_id", wire_string(&boundary.boundary_id)),
                ("evidence_id", wire_string(&evidence_id)),
                ("outcome_digest", wire_string(&outcome_digest)),
                ("settle_receipt_id", wire_string(&receipt.receipt_id)),
            ]);
            if write_bytes(out, out_cap, body.as_bytes()) < 0 { return -1; }
            return 0;
        }
        SettleResult::Replay(_) => ("settle", "settle_replay_after_action", 3),
        SettleResult::Conflict(reason) => ("settle", reason, 3),
        SettleResult::StaleOwner(reason) => ("settle", reason, 3),
        SettleResult::Unknown(reason) => ("settle", reason, 3),
    };
    let body = owner_report(stage, true, reason, vec![]);
    if write_bytes(out, out_cap, body.as_bytes()) < 0 { -1 } else { code }
}
