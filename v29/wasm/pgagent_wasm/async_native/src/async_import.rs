//! Host-mediated imports for the `fiber` world.
//!
//! In frozen v1 root mode, `invoke` keeps the legacy op-1 echo and op-4 yield
//! probes. In successor profile-v2 root mode, `op == 1` (`child.step`) is routed
//! to the outer C/PostgreSQL child gate as an owned service request; no PG call
//! ever runs inside this future. Child leaf frames cannot invoke grandchildren.
//! Query requests also yield to the outer C boundary with a one-use handle.

use std::pin::Pin;
use std::sync::{Arc, atomic::{AtomicU64, Ordering}};

use crate::async_guard::{Request, suspend_for};

use wasmtime::component::{Accessor, Linker};
use wasmtime::{AsContextMut, Engine, Error};

pub const PAYLOAD_LIMIT: usize = 64 * 1024;
pub const ERROR_FRAME_VERSION: u8 = 1;
pub const ERROR_CODE_UNAVAILABLE: u16 = 7;
pub const CHILD_STEP_OP: u32 = 1;
pub const COOPERATIVE_YIELD_OP: u32 = 4;
pub const CHILD_FUEL_SLICE: u64 = 20_000_000;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ChildRole {
    V1Root,
    V2Root,
    ChildLeaf,
}

#[derive(Debug, Default)]
pub struct FuelStats {
    pub before_child: AtomicU64,
    pub after_child: AtomicU64,
    pub child_calls: AtomicU64,
}

/// Mutable host state reachable from the concurrent imports.
#[derive(Debug, Default)]
pub struct HostState {
    pub invoke_calls: u64,
    pub query_calls: u64,
    pub rejected_payloads: u64,
    pub suspend_events: u64,
    pub(crate) query_handle: Option<u64>,
    pub(crate) child_role: ChildRole,
    pub(crate) fuel_stats: Arc<FuelStats>,
    pub(crate) suspend: crate::async_guard::Suspend,
    pub(crate) limits: wasmtime::StoreLimits,
}

impl Default for ChildRole {
    fn default() -> Self {
        Self::V1Root
    }
}

type ImportResult = std::result::Result<Vec<u8>, Vec<u8>>;
type ImportFuture<'a> =
    Pin<Box<dyn Future<Output = std::result::Result<(ImportResult,), Error>> + Send + 'a>>;

pub fn error_frame(code: u16, detail: &[u8]) -> Vec<u8> {
    let mut frame = Vec::with_capacity(7 + detail.len());
    frame.push(ERROR_FRAME_VERSION);
    frame.extend_from_slice(&code.to_be_bytes());
    frame.extend_from_slice(&(detail.len() as u32).to_be_bytes());
    frame.extend_from_slice(detail);
    frame
}

fn closed(detail: &[u8]) -> ImportResult {
    Err(error_frame(ERROR_CODE_UNAVAILABLE, detail))
}

fn admit(state: &mut HostState, payload: &[u8]) -> bool {
    if payload.len() > PAYLOAD_LIMIT {
        state.rejected_payloads += 1;
        return false;
    }
    true
}

/// Child completion envelope: tag(1) || unused_fuel_be(8) || body.
/// tag 0 = child Ok(body); tag 1 = child guest Err(body); tag 2 = child trap/host.
/// Unused slice fuel is returned only on tag 0; failures never refund budget.
fn decode_child_envelope(accessor: &Accessor<HostState>, envelope: Vec<u8>, slice: u64) -> ImportResult {
    if envelope.len() < 9 {
        return closed(b"child_envelope_invalid");
    }
    let tag = envelope[0];
    let Ok(raw_u) = <[u8; 8]>::try_from(&envelope[1..9]) else {
        return closed(b"child_envelope_invalid");
    };
    let unused = u64::from_be_bytes(raw_u);
    if tag > 2 || unused > slice || (tag != 0 && unused != 0) {
        return closed(b"child_envelope_refund_invalid");
    }
    let body = envelope[9..].to_vec();
    if body.len() > PAYLOAD_LIMIT {
        return closed(b"child_reply_limit");
    }
    let updated: Result<(), ()> = accessor.with(|mut access| {
        let mut ctx = access.as_context_mut();
        if tag == 0 && unused > 0 {
            let current = ctx.get_fuel().map_err(|_| ())?;
            let next = current.checked_add(unused).ok_or(())?;
            ctx.set_fuel(next).map_err(|_| ())?;
        }
        let after = ctx.get_fuel().map_err(|_| ())?;
        drop(ctx);
        access.data_mut().fuel_stats.after_child.store(after, Ordering::SeqCst);
        Ok(())
    });
    if updated.is_err() {
        return closed(b"child_fuel_unavailable");
    }
    match tag {
        0 => Ok(body),
        1 => Err(body),
        _ => closed(&body),
    }
}

async fn request_query(accessor: &Accessor<HostState>, handle: u64, payload: Vec<u8>) -> ImportResult {
    let Some(suspend) = accessor.with(|mut access| {
        let state = access.data_mut();
        if state.query_handle != Some(handle) { return None; }
        state.query_handle = None;
        Some(state.suspend.clone())
    }) else {
        return closed(b"query_handle_refused");
    };
    if payload.len() != 9 || payload[0] != 1 {
        return closed(b"query_params_invalid");
    }
    match suspend_for(&suspend, Request::Query(payload)).await {
        Ok(bytes) => Ok(bytes),
        Err(_) => closed(b"pg_query_unavailable"),
    }
}

/// Attach the two async imports. A missing or mismatched import surface fails at
/// instantiation time, never as a silent success.
pub fn attach(linker: &mut Linker<HostState>, _engine: &Engine) -> Result<(), String> {
    linker
        .root()
        .func_wrap_concurrent(
            "invoke",
            |accessor: &Accessor<HostState>, (handle, op, payload): (u64, u32, Vec<u8>)| -> ImportFuture<'_> {
                Box::pin(async move {
                    let admitted = accessor.with(|mut access| {
                        let state = access.data_mut();
                        state.invoke_calls += 1;
                        admit(state, &payload)
                    });
                    if !admitted {
                        return Ok((closed(b"payload_limit"),));
                    }
                    let role = accessor.with(|mut access| access.data_mut().child_role);
                    let outcome = match op {
                        CHILD_STEP_OP => match role {
                            ChildRole::V1Root => Ok(payload),
                            ChildRole::ChildLeaf => closed(b"child_depth_refused"),
                            ChildRole::V2Root => {
                                let deduction: Result<(u64, u64, crate::async_guard::Suspend), ()> = accessor.with(|mut access| {
                                    let (remaining, slice) = {
                                        let mut ctx = access.as_context_mut();
                                        let remaining = ctx.get_fuel().map_err(|_| ())?;
                                        let slice = remaining.min(CHILD_FUEL_SLICE);
                                        ctx.set_fuel(remaining.checked_sub(slice).ok_or(())?).map_err(|_| ())?;
                                        (remaining, slice)
                                    };
                                    Ok((remaining, slice, access.data_mut().suspend.clone()))
                                });
                                let Ok((remaining_before, slice, suspend)) = deduction else {
                                    return Ok((closed(b"child_fuel_unavailable"),));
                                };
                                if slice == 0 {
                                    closed(b"child_budget_exhausted")
                                } else {
                                    accessor.with(|mut access| {
                                        let stats = access.data_mut().fuel_stats.clone();
                                        stats.before_child.store(remaining_before, Ordering::SeqCst);
                                        stats.child_calls.fetch_add(1, Ordering::SeqCst);
                                    });
                                    match suspend_for(&suspend, Request::ChildInvoke {
                                        handle, op, payload, fuel_slice: slice,
                                    }).await {
                                        Ok(envelope) => {
                                            decode_child_envelope(accessor, envelope, slice)
                                        }
                                        Err(_) => closed(b"child_unavailable"),
                                    }
                                }
                            }
                        },
                        COOPERATIVE_YIELD_OP => {
                            let suspend = accessor.with(|mut access| access.data_mut().suspend.clone());
                            let completion = suspend_for(&suspend, Request::Yield).await;
                            if completion.is_ok() {
                                accessor.with(|mut access| access.data_mut().suspend_events += 1);
                                Ok(payload)
                            } else {
                                closed(b"suspend_stalled")
                            }
                        }
                        _ => closed(b"host_bridge_unavailable"),
                    };
                    Ok((outcome,))
                })
            },
        )
        .map_err(|err| format!("invoke_import_invalid: {err}"))?;
    linker
        .root()
        .func_wrap_concurrent(
            "query",
            |accessor: &Accessor<HostState>, (handle, payload): (u64, Vec<u8>)| -> ImportFuture<'_> {
                Box::pin(async move {
                    let ok = accessor.with(|mut access| {
                        let state = access.data_mut();
                        state.query_calls += 1;
                        admit(state, &payload)
                    });
                    Ok((if ok { request_query(accessor, handle, payload).await } else { closed(b"payload_limit") },))
                })
            },
        )
        .map_err(|err| format!("query_import_invalid: {err}"))?;
    Ok(())
}
