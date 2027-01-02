//! pgagent_wasm asynchronous execution set (V29 G9-2).
//!
//! The library is a C-ABI module: PostgreSQL loads it through the separate
//! async library member declared by the 1.2.0 extension script. Every entry
//! accepts bounded bytes and returns bounded bytes; it never exposes engine
//! pointers, Store handles, futures or guest memory to SQL. PostgreSQL calls
//! happen only in C between `v29_async_poll` invocations.

#[cfg(not(test))]
unsafe extern "C" {
    // Defined in async_guard.c; referencing it keeps the archive member (and
    // therefore PG_MODULE_MAGIC plus the SQL wrapper) in the final cdylib.
    fn _execute_async_step_native_wrapper(fcinfo: *mut c_void) -> usize;
}

#[cfg(not(test))]
#[used]
static KEEP_GUARD_WRAPPER: unsafe extern "C" fn(*mut c_void) -> usize = _execute_async_step_native_wrapper;

mod async_guard;
pub mod async_continuation;
pub mod async_executor;
pub mod async_import;
pub mod async_reentry;
pub mod async_runtime;
pub mod async_trust_chain;

use std::ffi::{c_int, c_void};
use std::future::Future;
use std::panic::{AssertUnwindSafe, catch_unwind};
use std::pin::Pin;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, AtomicU8, Ordering};

use async_guard::{Driver, Request, Suspend, Turn};
use async_executor::StepOutcome;
use async_import::{ChildRole, FuelStats};

/// Request frame: `component_len:u32be, input_len:u32be, component, input`.
/// Response frame: `status:u8, payload_len:u32be, payload`.
/// Status: 0 ok, 1 guest error, 2 invalid request, 3 limit, 4 guest trap.
pub const REQUEST_HEADER: usize = 8;
pub const COMPONENT_LIMIT: usize = 64 * 1024;
pub const INPUT_LIMIT: usize = 64 * 1024;

fn read_u32(bytes: &[u8], at: usize) -> Option<usize> {
    bytes.get(at..at + 4).map(|slice| {
        u32::from_be_bytes([slice[0], slice[1], slice[2], slice[3]]) as usize
    })
}

pub fn decode_request(request: &[u8]) -> Result<(&[u8], &[u8]), &'static str> {
    if request.len() < REQUEST_HEADER {
        return Err("request_truncated");
    }
    let component_len = read_u32(request, 0).ok_or("request_truncated")?;
    let input_len = read_u32(request, 4).ok_or("request_truncated")?;
    if component_len == 0 || component_len > COMPONENT_LIMIT {
        return Err("component_limit");
    }
    if input_len > INPUT_LIMIT {
        return Err("input_limit");
    }
    let end = REQUEST_HEADER
        .checked_add(component_len)
        .and_then(|n| n.checked_add(input_len))
        .ok_or("request_length_overflow")?;
    if end != request.len() {
        return Err("request_length_mismatch");
    }
    Ok((
        &request[REQUEST_HEADER..REQUEST_HEADER + component_len],
        &request[REQUEST_HEADER + component_len..end],
    ))
}

// Private C/Rust scheduling protocol. Turn payload is a final response frame
// for DONE, bound parameter bytes for QUERY, handle+op+payload for CHILD, and
// empty for YIELD/RETRY.
const DONE: c_int = 0;
const RETRY: c_int = 1;
const YIELD: c_int = 2;
const QUERY: c_int = 3;
const CHILD: c_int = 4;
const BROKEN: c_int = -1;
const PARKED_CHILD: c_int = -2;
/// Reported via `phase` when a child frame retired and its parent is woken.
pub(crate) const PHASE_CHILD_RETURN: u8 = 0xF2;

enum FrameOutput {
    Root(u8, Vec<u8>),
    Child { tag: u8, body: Vec<u8> },
}

struct Frame {
    suspend: Suspend,
    driver: Driver,
    future: Pin<Box<dyn Future<Output = FrameOutput>>>,
    phase: Arc<AtomicU8>,
    spent: Arc<AtomicU64>,
    slice: u64,
    waiting: Option<(u64, c_int)>,
    meta: Option<async_reentry::ChildFrameMeta>,
}

struct Execution {
    frames: Vec<Frame>,
    terminal: bool,
    fuel_stats: Arc<FuelStats>,
    child_started: u32,
    child_completed: u32,
    pending_child_handle: u64,
}

fn parent_waiting_peek(run: &Execution) -> Option<u64> {
    match run.frames.last()?.waiting {
        Some((id, kind)) if kind == PARKED_CHILD => Some(id),
        _ => None,
    }
}

/// # Safety
/// `request` is readable for `request_len` bytes. The returned handle belongs
/// to the calling backend and must be released once with `v29_async_drop`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn v29_async_start(
    request: *const u8,
    request_len: usize,
    query_handle: u64,
    child_mode: u8,
    grain: u32,
) -> *mut c_void {
    if request.is_null() || request_len > REQUEST_HEADER + COMPONENT_LIMIT + INPUT_LIMIT {
        return std::ptr::null_mut();
    }
    catch_unwind(AssertUnwindSafe(|| {
        let role = match child_mode {
            0 => ChildRole::V1Root,
            1 => ChildRole::V2Root,
            2..=16 => ChildRole::ChildLeaf,
            _ => return std::ptr::null_mut(),
        };
        let suspend = Suspend::default();
        let driver = Driver::new(suspend.clone());
        let host = suspend.clone();
        let suspend_for_vector = suspend.clone();
        let phase = Arc::new(AtomicU8::new(0));
        let guest_phase = Arc::clone(&phase);
        let spent = Arc::new(AtomicU64::new(0));
        let spent_for_future = Arc::clone(&spent);
        let fuel_stats = Arc::new(FuelStats::default());
        // Own all data before awaiting anything. `prepare_step_role` loads a
        // sealed AOT image but does not instantiate or execute guest code.
        let prepared = decode_request(unsafe { std::slice::from_raw_parts(request, request_len) })
            .map_err(|code| (2, code))
            .and_then(|(component, input)| {
                async_executor::prepare_step_role(component, host, if child_mode >= 2 { None } else if query_handle != 0 { Some(query_handle) } else { None }, role, Arc::clone(&fuel_stats))
                    .map(|prepared| (prepared, input.to_vec()))
                    .map_err(|error| (4, error.0))
            });
        let vector_mode = child_mode >= 2;
        let future = Box::pin(async move {
            if vector_mode {
                return match prepared {
                    Err((status, code)) => FrameOutput::Root(status, code.as_bytes().to_vec()),
                    Ok((prepared, _input)) => match async_executor::vector_future(
                        prepared, child_mode, grain, guest_phase, spent_for_future, suspend_for_vector,
                    ).await {
                        Ok(result) => match result.outcome {
                            StepOutcome::Ok(value) => FrameOutput::Root(0, value),
                            StepOutcome::Err(value) => FrameOutput::Root(1, value),
                        },
                        Err(error) => FrameOutput::Root(4, error.0.as_bytes().to_vec()),
                    },
                };
            }
            match prepared {
                Err((status, code)) => FrameOutput::Root(status, code.as_bytes().to_vec()),
                Ok((prepared, input)) => match async_executor::step_future(prepared, input, guest_phase, spent_for_future).await {
                    Ok(result) => match result.outcome {
                        StepOutcome::Ok(value) => FrameOutput::Root(0, value),
                        StepOutcome::Err(value) => FrameOutput::Root(1, value),
                    },
                    Err(error) => FrameOutput::Root(4, error.0.as_bytes().to_vec()),
                },
            }
        });
        let root_frame = Frame {
            suspend, driver, future, phase, spent, slice: 0,
            waiting: None, meta: None,
        };
        Box::into_raw(Box::new(Execution {
            frames: vec![root_frame], terminal: false, fuel_stats, child_started: 0, child_completed: 0,
            pending_child_handle: 0,
        })).cast()
    })).unwrap_or(std::ptr::null_mut())
}

/// # Safety
/// `handle` is an exclusive backend-owned execution pointer. Output pointers
/// must be non-null and non-overlapping.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn v29_async_poll(
    handle: *mut c_void,
    out: *mut u8,
    capacity: usize,
    written: *mut usize,
    ticket: *mut u64,
    phase: *mut u8,
    depth: *mut u8,
) -> c_int {
    if handle.is_null() || out.is_null() || written.is_null() || ticket.is_null() || phase.is_null() || depth.is_null() {
        return BROKEN;
    }
    catch_unwind(AssertUnwindSafe(|| {
        unsafe { *written = 0; *ticket = 0; }
        let run = unsafe { &mut *handle.cast::<Execution>() };
        if run.terminal { return BROKEN; }
        unsafe { *depth = run.frames.len().min(255) as u8; }
        let leaf = run.frames.last_mut().unwrap();
        if leaf.waiting.is_some() { return BROKEN; }
        let outcome = leaf.driver.poll(leaf.future.as_mut());
        let leaf_slice = leaf.slice;
        unsafe { *phase = leaf.phase.load(Ordering::Relaxed); }
        let (tag, body, slice) = match outcome {
            Ok(Turn::Retry) => return RETRY,
            Ok(Turn::Service(id, Request::Yield)) => {
                leaf.waiting = Some((id, YIELD));
                unsafe { *ticket = id; }
                return YIELD;
            }
            Ok(Turn::Service(id, Request::Query(bytes))) => {
                if bytes.len() > capacity { run.terminal = true; return BROKEN; }
                unsafe {
                    std::ptr::copy_nonoverlapping(bytes.as_ptr(), out, bytes.len());
                    *written = bytes.len();
                    *ticket = id;
                }
                leaf.waiting = Some((id, QUERY));
                return QUERY;
            }
            Ok(Turn::Service(id, Request::ChildInvoke { handle: child_handle, op, payload, fuel_slice })) => {
                let total = 12 + payload.len();
                if total > capacity { run.terminal = true; return BROKEN; }
                unsafe {
                    std::ptr::copy_nonoverlapping(child_handle.to_be_bytes().as_ptr(), out, 8);
                    std::ptr::copy_nonoverlapping(op.to_be_bytes().as_ptr(), out.add(8), 4);
                    std::ptr::copy_nonoverlapping(payload.as_ptr(), out.add(12), payload.len());
                    *written = total;
                    *ticket = id;
                }
                leaf.waiting = Some((id, CHILD));
                leaf.slice = fuel_slice;
                run.pending_child_handle = child_handle;
                return CHILD;
            }
            Ok(Turn::Ready(FrameOutput::Child { tag, body })) => {
                if run.frames.len() < 2 { run.terminal = true; return BROKEN; }
                (tag, body, leaf_slice)
            }
            Ok(Turn::Ready(FrameOutput::Root(status, payload))) => {
                let total = 5 + payload.len();
                if total > capacity { return BROKEN; }
                unsafe {
                    *out = status;
                    std::ptr::copy_nonoverlapping((payload.len() as u32).to_be_bytes().as_ptr(), out.add(1), 4);
                    std::ptr::copy_nonoverlapping(payload.as_ptr(), out.add(5), payload.len());
                    *written = total;
                }
                run.terminal = true;
                return DONE;
            }
            Err(reason) => {
                if run.frames.len() == 1 {
                    let payload = reason.as_bytes();
                    let total = 5 + payload.len();
                    if total > capacity { return BROKEN; }
                    unsafe {
                        *out = 4;
                        std::ptr::copy_nonoverlapping((payload.len() as u32).to_be_bytes().as_ptr(), out.add(1), 4);
                        std::ptr::copy_nonoverlapping(payload.as_ptr(), out.add(5), payload.len());
                        *written = total;
                    }
                    run.terminal = true;
                    return DONE;
                }
                (2u8, reason.as_bytes().to_vec(), leaf_slice)
            }
        };
        // A child frame retired: fold its result into the parked parent's slot.
        let (spent, meta) = {
            let finished = run.frames.pop().unwrap();
            (finished.spent.load(Ordering::Relaxed), finished.meta)
        };
        let Some(meta) = meta else { run.terminal = true; return BROKEN; };
        if meta.fuel_slice != slice { run.terminal = true; return BROKEN; }
        let Some(parent_ticket_expected) = parent_waiting_peek(run) else { run.terminal = true; return BROKEN; };
        if async_reentry::validate_child_return_binding(&meta, run.pending_child_handle, parent_ticket_expected).is_err() {
            run.terminal = true;
            return BROKEN;
        }
        let refund = match async_reentry::child_refund_for_outcome(tag, slice, spent) {
            Ok(r) => r,
            Err(_) => { run.terminal = true; return BROKEN; },
        };
        let mut envelope = Vec::with_capacity(9 + body.len());
        envelope.push(tag);
        envelope.extend_from_slice(&refund.to_be_bytes());
        envelope.extend_from_slice(&body);
        run.child_completed = run.child_completed.saturating_add(1);
        let parent = run.frames.last_mut().unwrap();
        let parent_ticket = match parent.waiting.take() {
            Some((id, kind)) if kind == PARKED_CHILD && id == meta.parent_ticket => id,
            _ => { run.terminal = true; return BROKEN; }
        };
        if parent.suspend.complete(parent_ticket, envelope).is_err() {
            run.terminal = true;
            return BROKEN;
        }
        unsafe { *phase = PHASE_CHILD_RETURN; *depth = run.frames.len() as u8; }
        RETRY
    })).unwrap_or(BROKEN)
}

/// Push a fresh child Store/Instance for a pending `ASYNC_CHILD` service turn.
/// The payload passed by C is the exact bytes returned in `out` after byte 12.
///
/// # Safety
/// Caller owns `handle` exclusively on this backend; buffers are readable for
/// the declared lengths and non-null when non-empty.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn v29_async_child_start(
    handle: *mut c_void,
    digest_hex: *const u8,
    digest_hex_len: usize,
    generation: u64,
    query_handle: u64,
    payload: *const u8,
    payload_len: usize,
) -> c_int {
    if handle.is_null() || digest_hex.is_null() || digest_hex_len != 64
        || payload_len > INPUT_LIMIT || (payload_len > 0 && payload.is_null()) {
        return BROKEN;
    }
    catch_unwind(AssertUnwindSafe(|| {
        let run = unsafe { &mut *handle.cast::<Execution>() };
        let prepared: Result<(u64, u64, Vec<u8>, String), &'static str> = (|| {
            if run.terminal || run.frames.len() >= async_reentry::PROFILE_MAX_CHILD_DEPTH + 1
                || run.pending_child_handle == 0 {
                return Err("child_frame_state_invalid");
            }
            let slice = {
                let parent = run.frames.last().unwrap();
                match parent.waiting.as_ref() {
                    Some((_, kind)) if *kind == CHILD => parent.slice,
                    _ => return Err("child_parent_not_waiting"),
                }
            };
            async_reentry::validate_child_reentry(run.frames.len(), run.child_started, generation, slice)?;
            let hex_bytes = unsafe { std::slice::from_raw_parts(digest_hex, digest_hex_len) };
            if !hex_bytes.iter().all(|b| b.is_ascii_hexdigit()) { return Err("child_digest_encoding"); }
            let digest = std::str::from_utf8(hex_bytes).map_err(|_| "child_digest_encoding")?.to_ascii_lowercase();
            let input = if payload_len == 0 { Vec::new() } else { unsafe { std::slice::from_raw_parts(payload, payload_len) }.to_vec() };
            let parent = run.frames.last().unwrap();
            Ok((parent.waiting.as_ref().map(|w| w.0).ok_or("child_ticket_absent")?, slice, input, digest))
        })();
        let Ok((ticket, slice, input, digest)) = prepared else {
            run.terminal = true;
            return BROKEN;
        };
        let child_suspend = Suspend::default();
        let child_driver = Driver::new(child_suspend.clone());
        let child_suspend_in_host = child_suspend.clone();
        let child_phase = Arc::new(AtomicU8::new(0));
        let guest_phase = Arc::clone(&child_phase);
        let spent = Arc::new(AtomicU64::new(0));
        let child_spent = Arc::clone(&spent);
        let prepared_child = async_executor::prepare_child_with_fuel(
            &digest, child_suspend_in_host, (query_handle != 0).then_some(query_handle), slice,
        );
        let future = Box::pin(async move {
            match prepared_child {
                Ok(prepared) => match async_executor::step_future(prepared, input, guest_phase, child_spent).await {
                    Ok(result) => match result.outcome {
                        StepOutcome::Ok(value) => FrameOutput::Child { tag: 0, body: value },
                        StepOutcome::Err(value) => FrameOutput::Child { tag: 1, body: value },
                    },
                    Err(error) => FrameOutput::Child { tag: 2, body: error.0.as_bytes().to_vec() },
                },
                Err(error) => FrameOutput::Child { tag: 2, body: error.0.as_bytes().to_vec() },
            }
        });
        let child_frame = Frame {
            suspend: child_suspend, driver: child_driver, future, phase: child_phase, spent,
            slice, waiting: None,
            meta: Some(async_reentry::ChildFrameMeta {
                generation, fuel_slice: slice, parent_ticket: ticket,
                handle: run.pending_child_handle,
            }),
        };
        run.frames.last_mut().unwrap().waiting = Some((ticket, PARKED_CHILD));
        run.frames.push(child_frame);
        run.child_started = run.child_started.saturating_add(1);
        DONE
    })).unwrap_or(BROKEN)
}

/// Read exact parent fuel before and after the last child invocation.
///
/// # Safety
/// `before` and `after` are non-null writable u64 pointers owned by caller.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn v29_async_fuel_stats(handle: *mut c_void, before: *mut u64, after: *mut u64) -> c_int {
    if handle.is_null() || before.is_null() || after.is_null() { return BROKEN; }
    catch_unwind(AssertUnwindSafe(|| {
        let run = unsafe { &mut *handle.cast::<Execution>() };
        unsafe {
            *before = run.fuel_stats.before_child.load(Ordering::SeqCst);
            *after = run.fuel_stats.after_child.load(Ordering::SeqCst);
        }
        DONE
    })).unwrap_or(BROKEN)
}

/// # Safety
/// `handle` is owned exclusively by the caller. Completion ticket must match
/// the active leaf frame's outstanding service request.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn v29_async_complete(
    handle: *mut c_void, ticket: u64, bytes: *const u8, len: usize,
) -> c_int {
    if handle.is_null() || len > INPUT_LIMIT || (len > 0 && bytes.is_null()) { return BROKEN; }
    catch_unwind(AssertUnwindSafe(|| {
        let run = unsafe { &mut *handle.cast::<Execution>() };
        let leaf = run.frames.last_mut().unwrap();
        match leaf.waiting {
            Some((id, kind)) if id == ticket && !run.terminal && (kind == QUERY || (kind == YIELD && len == 0)) => (),
            _ => return BROKEN,
        }
        let copy = if len == 0 { Vec::new() } else { unsafe { std::slice::from_raw_parts(bytes, len) }.to_vec() };
        if leaf.suspend.complete(ticket, copy).is_err() { return BROKEN; }
        leaf.waiting = None;
        DONE
    })).unwrap_or(BROKEN)
}

/// # Safety
/// Only the owner may drop a live handle, exactly once, on its original backend.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn v29_async_drop(handle: *mut c_void) -> c_int {
    if handle.is_null() { return BROKEN; }
    catch_unwind(AssertUnwindSafe(|| drop(unsafe { Box::from_raw(handle.cast::<Execution>()) })))
        .map_or(BROKEN, |()| DONE)
}

#[cfg(test)]
mod frame_tests {
    use super::{Arc, AtomicU64, AtomicU8, ChildRole, Driver, Execution, Frame, FrameOutput, FuelStats, StepOutcome, Suspend, async_executor, COMPONENT_LIMIT, decode_request};

    #[test]
    fn rejects_truncated_and_mismatched_frames() {
        assert_eq!(decode_request(&[]).unwrap_err(), "request_truncated");
        let mut short = vec![0u8; 8];
        short[0..4].copy_from_slice(&1u32.to_be_bytes());
        short[4..8].copy_from_slice(&0u32.to_be_bytes());
        assert_eq!(decode_request(&short).unwrap_err(), "request_length_mismatch");
    }

    #[test]
    #[ignore = "requires G9_ASYNC_COMPONENT"]
    fn c_entry_roundtrip_echo() {
        let path = std::env::var("G9_ASYNC_COMPONENT").expect("G9_ASYNC_COMPONENT");
        let component = std::fs::read(path).expect("read component");
        let mut frame = Vec::new();
        frame.extend_from_slice(&(component.len() as u32).to_be_bytes());
        frame.extend_from_slice(&4u32.to_be_bytes());
        frame.extend_from_slice(&component);
        frame.extend_from_slice(b"\x00abc");
        let mut out = vec![0u8; 70_000];
        let mut out_len = 0usize;
        let handle = unsafe { super::v29_async_start(frame.as_ptr(), frame.len(), 0, 0, 0) };
        assert!(!handle.is_null());
        loop {
            let mut ticket = 0;
            let mut phase = 0;
            let mut depth = 0;
            let rc = unsafe { super::v29_async_poll(handle, out.as_mut_ptr(), out.len(), &mut out_len, &mut ticket, &mut phase, &mut depth) };
            match rc {
                super::DONE => break,
                super::RETRY => continue,
                super::YIELD => unsafe {
                    let ticket_val = ticket;
                    assert_eq!(super::v29_async_complete(handle, ticket_val, std::ptr::null(), 0), super::DONE);
                },
                _ => {
                    unsafe { super::v29_async_drop(handle) };
                    panic!("echo did not reach a final frame");
                }
            }
        }
        assert_eq!(unsafe { super::v29_async_drop(handle) }, super::DONE);
        assert!(out_len >= 5);
        assert_eq!(out[0], 0);
        let declared = u32::from_be_bytes([out[1], out[2], out[3], out[4]]) as usize;
        assert_eq!(declared, 4);
        assert!(out[5..9] == [0xb0, b'a', b'b', b'c']);
    }

    #[test]
    fn rejects_oversize_component_and_overflow() {
        let mut frame = vec![0u8; 8];
        frame[0..4].copy_from_slice(&((COMPONENT_LIMIT + 1) as u32).to_be_bytes());
        assert_eq!(decode_request(&frame).unwrap_err(), "component_limit");
        let mut overflow = vec![0u8; 8];
        overflow[0..4].copy_from_slice(&u32::MAX.to_be_bytes());
        overflow[4..8].copy_from_slice(&u32::MAX.to_be_bytes());
        assert_eq!(decode_request(&overflow).unwrap_err(), "component_limit");
    }

    fn run_nested_input(input: &[u8]) -> (u8, Vec<u8>, usize, u64, u64, u32, u32) {
        const A_SHA: &str = "3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973";
        const B_SHA: &str = "715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd";
        assert!(crate::async_trust_chain::sealed_image(A_SHA).is_ok() && crate::async_trust_chain::sealed_image(B_SHA).is_ok(),
                "pinned sealed AOT images required for nested tests");
        assert_eq!(A_SHA.len(), 64);
        assert_eq!(B_SHA.len(), 64);
        let suspend = Suspend::default();
        let driver = Driver::new(suspend.clone());
        let host = suspend.clone();
        let phase = Arc::new(AtomicU8::new(0));
        let guest_phase = Arc::clone(&phase);
        let spent = Arc::new(AtomicU64::new(0));
        let fuel_stats = Arc::new(FuelStats::default());
        let prepared = async_executor::prepare_step_digest_role(
            A_SHA, host, None, ChildRole::V2Root, Arc::clone(&fuel_stats),
        ).expect("prepare root A from sealed AOT");
        let input_vec = input.to_vec();
        let root_future = Box::pin(async move {
            match async_executor::step_future(prepared, input_vec, guest_phase, spent).await {
                Ok(result) => match result.outcome {
                    StepOutcome::Ok(v) => FrameOutput::Root(0, v),
                    StepOutcome::Err(v) => FrameOutput::Root(1, v),
                },
                Err(e) => FrameOutput::Root(4, e.0.as_bytes().to_vec()),
            }
        });
        let run = Execution {
            frames: vec![Frame {
                suspend, driver, future: root_future,
                phase, spent: Arc::new(AtomicU64::new(0)), slice: 0, waiting: None, meta: None,
            }],
            terminal: false, fuel_stats: Arc::clone(&fuel_stats), child_started: 0, child_completed: 0,
            pending_child_handle: 0,
        };
        // Put the execution in a Box so we can use the extern "C" functions by raw pointer.
        let ptr = Box::into_raw(Box::new(run)).cast::<std::ffi::c_void>();
        let mut out = vec![0u8; 70_000];
        let mut out_len = 0usize;
        let mut ticket = 0u64;
        let mut phase_out = 0u8;
        let mut depth = 0u8;
        let mut max_depth = 1usize;
        let mut guard = 0usize;
        loop {
            guard += 1;
            assert!(guard < 10_000, "nested loop bounded");
            let rc = unsafe {
                super::v29_async_poll(ptr, out.as_mut_ptr(), out.len(), &mut out_len, &mut ticket, &mut phase_out, &mut depth)
            };
            if rc == super::DONE { break; }
            if depth as usize > max_depth { max_depth = depth as usize; }
            match rc {
                super::RETRY => continue,
                super::YIELD => unsafe {
                    assert_eq!(super::v29_async_complete(ptr, ticket, std::ptr::null(), 0), super::DONE);
                },
                super::CHILD => unsafe {
                    assert_eq!(&out[0..8], &1u64.to_be_bytes(), "child handle is 1");
                    assert_eq!(&out[8..12], &1u32.to_be_bytes(), "child op is 1 (child.step)");
                    let payload = &out[12..out_len];
                    let rc_push = super::v29_async_child_start(
                        ptr, B_SHA.as_ptr(), 64, 1, 0, payload.as_ptr(), payload.len(),
                    );
                    assert_eq!(rc_push, super::DONE, "child push succeeds");
                },
                other => unsafe { super::v29_async_drop(ptr); panic!("unexpected poll rc {other}"); },
            }
        }
        let status = out[0];
        let plen = u32::from_be_bytes([out[1], out[2], out[3], out[4]]) as usize;
        let payload = out[5..5 + plen].to_vec();
        let mut before = 0u64;
        let mut after = 0u64;
        unsafe {
            assert_eq!(super::v29_async_fuel_stats(ptr, &mut before, &mut after), super::DONE);
            let (cc, ccomp) = {
                let r = &*ptr.cast::<Execution>();
                (r.child_started, r.child_completed)
            };
            assert_eq!(super::v29_async_drop(ptr), super::DONE);
            (status, payload, max_depth, before, after, cc, ccomp)
        }
    }

    #[test]
    fn nested_a_to_b_aot_result_changes_a_output() {
        // Input [1, 'A', 'B']: A maps byte 0 to 0 and invokes handle=1 op=1 with [0,'A','B'].
        // Real B.step([0,'A','B']) returns [0xb0,'A','B']; A prepends 0xa0.
        // Host echo would have produced [0xa0, 0x00, 'A', 'B'] instead.
        let result = run_nested_input(b"\x01AB");
        assert_eq!((result.5, result.6), (1, 1), "real child started/completed counters");
        assert_eq!(result.0, 0);
        assert_eq!(result.1, vec![0xa0, 0xb0, b'A', b'B']);
        assert_eq!(result.2, 2, "child Store reached frame depth 2");
        assert!(result.3 > result.4 && result.3 - result.4 < 5_000_000, "fuel conserved and unused slice refunded on success");
    }

    #[test]
    fn nested_child_typed_error_and_nonrefunded_budget() {
        // Input [6]: A subtracts 3 -> payload [3]. B.step([3]) returns error(3).
        let result = run_nested_input(b"\x06");
        assert_eq!((result.5, result.6), (1, 1), "real child counters on error");
        assert_eq!(result.0, 1, "child guest error maps to status=1");
        assert_eq!(result.1, vec![1, 0, 3, 0, 0, 0, 0]);
        assert!(result.4 < result.3 && result.3 - result.4 >= 15_000_000, "failed child budget not refunded");
    }


    #[test]
    fn fifth_child_push_is_refused_and_wrong_ticket_completion_rejected() {
        const B_SHA: &str = "715efa46c51e469d321332d3a4bfb2d71498faa2e37663e91871b8fc8ac3e9bd";
        let suspend = Suspend::default();
        let driver = Driver::new(suspend.clone());
        let f = Box::pin(async { FrameOutput::Root(0, Vec::new()) });
        let run = Execution {
            frames: vec![Frame {
                suspend: suspend.clone(), driver, future: f,
                phase: Arc::new(AtomicU8::new(2)), spent: Arc::new(AtomicU64::new(0)), slice: 0,
                waiting: Some((41, super::CHILD)), meta: None,
            }],
            terminal: false, fuel_stats: Arc::new(FuelStats::default()), child_started: 4, child_completed: 4,
            pending_child_handle: 1,
        };
        let ptr = Box::into_raw(Box::new(run)).cast::<std::ffi::c_void>();
        unsafe {
            assert_eq!(super::v29_async_complete(ptr, 41, std::ptr::null(), 0), super::BROKEN);
            assert_eq!(super::v29_async_complete(ptr, 99, std::ptr::null(), 0), super::BROKEN);
            assert_eq!(super::v29_async_child_start(ptr, B_SHA.as_ptr(), 64, 1, 0, std::ptr::null(), 0), super::BROKEN);
            let r = &*ptr.cast::<Execution>();
            assert!(r.terminal, "refused child push marks execution terminal");
            let mut out = [0u8; 128];
            let mut w = 0usize;
            let mut t = 0u64;
            let mut ph = 0u8;
            let mut d = 1u8;
            assert_eq!(super::v29_async_poll(ptr, out.as_mut_ptr(), out.len(), &mut w, &mut t, &mut ph, &mut d), super::BROKEN);
            assert_eq!(super::v29_async_drop(ptr), super::DONE);
        }
    }
}
